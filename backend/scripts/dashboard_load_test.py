"""工作台只读压测脚本。

对隔离环境执行 1/5/10/20 并发用户的 dashboard 请求，输出 RPS、平均/分位延迟与错误数。
只发 GET，不写库；账号密码通过参数传入，避免脚本内硬编码。

用法：
    uv run python scripts/dashboard_load_test.py \
        --base-url http://127.0.0.1:8010 --username super --password 123456
"""

import argparse
import asyncio
import statistics
import time
from dataclasses import dataclass, field

import httpx


@dataclass
class Result:
    total: int = 0
    errors: int = 0
    latencies: list[float] = field(default_factory=list)


async def _login(client: httpx.AsyncClient, username: str, password: str) -> str:
    response = await client.post(
        "/system/auth/login",
        data={"username": username, "password": password, "grant_type": "password"},
    )
    response.raise_for_status()
    payload = response.json()
    token = (payload.get("data") or {}).get("access_token")
    if not token:
        raise RuntimeError(f"登录失败: {payload.get('msg')}")
    return token


async def _worker(client: httpx.AsyncClient, path: str, deadline: float, result: Result) -> None:
    while time.perf_counter() < deadline:
        started = time.perf_counter()
        try:
            response = await client.get(path)
            if response.status_code != 200:
                result.errors += 1
            else:
                result.total += 1
        except httpx.HTTPError:
            result.errors += 1
        result.latencies.append((time.perf_counter() - started) * 1000)


async def _run_level(base_url: str, path: str, token: str, concurrency: int, duration: float) -> Result:
    result = Result()
    timeout = httpx.Timeout(30.0)
    async with httpx.AsyncClient(base_url=base_url, timeout=timeout, headers={"Authorization": f"Bearer {token}"}) as client:
        # 预热，避免把首个请求的建连/首次查询算进分位延迟
        await client.get(path)
        deadline = time.perf_counter() + duration
        await asyncio.gather(*[_worker(client, path, deadline, result) for _ in range(concurrency)])
    return result


def _summary(level: int, result: Result, duration: float) -> dict:
    latencies = sorted(result.latencies)
    p95_index = max(0, int(len(latencies) * 0.95) - 1) if latencies else 0
    return {
        "concurrency": level,
        "requests": result.total,
        "errors": result.errors,
        "rps": round(result.total / duration, 1),
        "avg_ms": round(statistics.fmean(latencies), 1) if latencies else 0,
        "p95_ms": round(latencies[p95_index], 1) if latencies else 0,
        "max_ms": round(latencies[-1], 1) if latencies else 0,
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description="工作台只读压测")
    parser.add_argument("--base-url", default="http://127.0.0.1:8010")
    parser.add_argument("--username", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--path", default="/perf/dashboard")
    parser.add_argument("--levels", default="1,5,10,20", help="并发梯度，逗号分隔")
    parser.add_argument("--duration", type=float, default=8.0, help="每档压测秒数")
    args = parser.parse_args()

    levels = [int(item) for item in args.levels.split(",") if item.strip()]
    async with httpx.AsyncClient(base_url=args.base_url, timeout=httpx.Timeout(30.0)) as client:
        token = await _login(client, args.username, args.password)

    print(f"{'并发':>4} {'请求':>6} {'错误':>6} {'RPS':>8} {'平均ms':>8} {'P95ms':>8} {'最大ms':>8}")
    for level in levels:
        result = await _run_level(args.base_url, args.path, token, level, args.duration)
        row = _summary(level, result, args.duration)
        print(f"{row['concurrency']:>4} {row['requests']:>6} {row['errors']:>6} {row['rps']:>8} {row['avg_ms']:>8} {row['p95_ms']:>8} {row['max_ms']:>8}")


if __name__ == "__main__":
    asyncio.run(main())
