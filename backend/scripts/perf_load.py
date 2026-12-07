"""只读 API 并发压测：P50/P95/P99、RPS 与错误率。

用法（令牌从 600 权限文件读取，不打印内容）：
    .venv/bin/python scripts/perf_load.py \
        --token-file=/tmp/pf-access-token \
        --users=1,5,10,20 \
        --seconds=10 \
        --path=/perf/dashboard --path=/perf/inbox/counts
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

import httpx


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(p * (len(ordered) - 1)))))
    return ordered[index]


async def _worker(
    client: httpx.AsyncClient,
    path: str,
    headers: dict[str, str],
    deadline: float,
    latencies: list[float],
    errors: list[int],
) -> int:
    count = 0
    while time.perf_counter() < deadline:
        started = time.perf_counter()
        try:
            response = await client.get(path, headers=headers)
            latencies.append((time.perf_counter() - started) * 1000)
            if response.status_code >= 400:
                errors.append(response.status_code)
        except Exception:
            errors.append(-1)
            latencies.append((time.perf_counter() - started) * 1000)
        count += 1
    return count


async def run_level(
    base: str,
    path: str,
    token: str,
    users: int,
    seconds: float,
    keepalive: bool = True,
) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    limits = httpx.Limits(
        max_connections=max(1, users),
        max_keepalive_connections=max(1, users) if keepalive else 0,
    )
    latencies: list[float] = []
    errors: list[int] = []
    async with httpx.AsyncClient(base_url=base, timeout=30.0, limits=limits) as client:
        for _ in range(3):
            await client.get(path, headers=headers)
        started = time.perf_counter()
        deadline = started + seconds
        counts = await asyncio.gather(
            *(_worker(client, path, headers, deadline, latencies, errors) for _ in range(users))
        )
        elapsed = time.perf_counter() - started
    total = sum(counts)
    return {
        "path": path,
        "users": users,
        "requests": total,
        "rps": round(total / elapsed, 2) if elapsed else 0,
        "errors": len(errors),
        "p50": round(_percentile(latencies, 0.50), 1),
        "p95": round(_percentile(latencies, 0.95), 1),
        "p99": round(_percentile(latencies, 0.99), 1),
        "avg": round(statistics.fmean(latencies), 1) if latencies else 0,
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8001")
    parser.add_argument("--token-file", default="/tmp/pf-access-token")
    parser.add_argument("--users", default="1,5,10,20")
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--path", action="append", required=True)
    parser.add_argument("--json-out", default="")
    parser.add_argument("--no-keepalive", action="store_true", help="每次请求新建连接，用于排除 keep-alive 客户端假象")
    args = parser.parse_args()

    token = Path(args.token_file).read_text(encoding="utf-8").strip()
    users = [int(item) for item in args.users.split(",") if item.strip()]
    results = []
    for path in args.path:
        for level in users:
            row = await run_level(args.base, path, token, level, args.seconds, keepalive=not args.no_keepalive)
            results.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
