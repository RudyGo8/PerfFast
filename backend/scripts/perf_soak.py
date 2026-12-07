"""持续混合负载压测：延迟分位、资源占用、连接池状态与事件循环延迟。

用法（服务端需以 DEBUG=false 启动，并可设置 PERF_LOOP_LAG_FILE=/tmp/loop-lag.csv）：
    .venv/bin/python scripts/perf_soak.py \
        --token-file=/tmp/pf-access-token --pid=<server_pid> \
        --users=15 --minutes=30 --loop-lag-file=/tmp/loop-lag.csv
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

import httpx
import psycopg
from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config.setting import settings  # noqa: E402

MIX = [
    ("/perf/dashboard", 40),
    ("/perf/inbox/counts", 20),
    ("/perf/summary/list", 20),
    ("/perf/strategy/tree?level=full", 10),
    ("/perf/contract/options", 10),
]


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(p * (len(ordered) - 1)))))
    return ordered[index]


def _read_proc(pid: int) -> dict:
    stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").split()
    status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    rss = next((int(line.split()[1]) for line in status.splitlines() if line.startswith("VmRSS:")), 0)
    threads = next((int(line.split()[1]) for line in status.splitlines() if line.startswith("Threads:")), 0)
    # utime/stime 单位为 clock tick（通常 100/s）
    return {"cpu_ticks": int(stat[13]) + int(stat[14]), "rss_kb": rss, "threads": threads, "at": time.time()}


async def _db_states() -> dict[str, int]:
    url = make_url(settings.DB_URI).set(drivername="postgresql").render_as_string(hide_password=False)
    async with await psycopg.AsyncConnection.connect(url) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT coalesce(state,'unknown'), count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() GROUP BY state"
            )
            return {row[0]: row[1] for row in await cur.fetchall()}


async def _worker(client, headers, deadline, results, counter) -> None:
    total = sum(weight for _, weight in MIX)
    while time.perf_counter() < deadline:
        pick = counter[0] % total
        counter[0] += 1
        path = MIX[-1][0]
        for candidate, weight in MIX:
            if pick < weight:
                path = candidate
                break
            pick -= weight
        started = time.perf_counter()
        status = 0
        try:
            response = await client.get(path, headers=headers)
            status = response.status_code
        except Exception:
            status = -1
        results.append((time.time(), path, (time.perf_counter() - started) * 1000, status))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8001")
    parser.add_argument("--token-file", default="/tmp/pf-access-token")
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--users", type=int, default=15)
    parser.add_argument("--minutes", type=float, default=30)
    parser.add_argument("--loop-lag-file", default="")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    token = Path(args.token_file).read_text(encoding="utf-8").strip()
    headers = {"Authorization": f"Bearer {token}"}
    results: list[tuple] = []
    resources: list[dict] = []
    db_states: list[dict] = []
    stop = asyncio.Event()

    async def sampler():
        while not stop.is_set():
            try:
                resources.append(_read_proc(args.pid))
            except OSError:
                pass
            try:
                db_states.append({"at": time.time(), **(await _db_states())})
            except Exception as exc:  # noqa: BLE001 - 采样失败不中断压测
                db_states.append({"at": time.time(), "error": type(exc).__name__})
            await asyncio.sleep(5)

    sampler_task = asyncio.create_task(sampler())
    limits = httpx.Limits(max_connections=args.users, max_keepalive_connections=args.users)
    started = time.perf_counter()
    deadline = started + args.minutes * 60
    async with httpx.AsyncClient(base_url=args.base, timeout=30.0, limits=limits) as client:
        counter = [0]
        await asyncio.gather(*(_worker(client, headers, deadline, results, counter) for _ in range(args.users)))
    stop.set()
    await sampler_task
    elapsed = time.perf_counter() - started

    per_path: dict[str, list[float]] = defaultdict(list)
    intervals: dict[int, list[float]] = defaultdict(list)
    all_ms: list[float] = []
    errors = 0
    for ts, path, ms, status in results:
        per_path[path].append(ms)
        all_ms.append(ms)
        intervals[int((ts - results[0][0]) // 10)].append(ms)
        if status < 200 or status >= 400:
            errors += 1

    cpu0, cpu1 = resources[0]["cpu_ticks"], resources[-1]["cpu_ticks"]
    cpu_seconds = (cpu1 - cpu0) / 100.0
    summary = {
        "base": args.base,
        "users": args.users,
        "minutes": round(elapsed / 60, 2),
        "requests": len(results),
        "rps": round(len(results) / elapsed, 2),
        "errors": errors,
        "overall": {
            "p50": round(_percentile(all_ms, 0.50), 1),
            "p95": round(_percentile(all_ms, 0.95), 1),
            "p99": round(_percentile(all_ms, 0.99), 1),
            "avg": round(statistics.fmean(all_ms), 1),
        },
        "cpu_avg_cores": round(cpu_seconds / elapsed, 2),
        "rss_min_kb": min(r["rss_kb"] for r in resources),
        "rss_max_kb": max(r["rss_kb"] for r in resources),
        "threads_min": min(r["threads"] for r in resources),
        "threads_max": max(r["threads"] for r in resources),
        "db_states_max": {
            key: max((row.get(key, 0) for row in db_states), default=0)
            for key in ("active", "idle", "idle in transaction", "error")
        },
        "intervals": {
            str(k * 10): {
                "requests": len(v),
                "p95": round(_percentile(v, 0.95), 1),
                "p99": round(_percentile(v, 0.99), 1),
            }
            for k, v in sorted(intervals.items())
        },
        "endpoints": {
            path: {
                "count": len(values),
                "p50": round(_percentile(values, 0.5), 1),
                "p95": round(_percentile(values, 0.95), 1),
                "p99": round(_percentile(values, 0.99), 1),
                "avg": round(statistics.fmean(values), 1),
            }
            for path, values in per_path.items()
        },
    }
    if args.loop_lag_file and Path(args.loop_lag_file).exists():
        lags = []
        for line in Path(args.loop_lag_file).read_text(encoding="utf-8").splitlines():
            try:
                lags.append(float(line.split(",")[1]))
            except (IndexError, ValueError):
                continue
        if lags:
            summary["loop_lag"] = {
                "samples": len(lags),
                "p50_ms": round(_percentile(lags, 0.5) * 1000, 2),
                "p95_ms": round(_percentile(lags, 0.95) * 1000, 2),
                "max_ms": round(max(lags) * 1000, 2),
            }
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
