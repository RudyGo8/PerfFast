"""可选的事件循环延迟采样（性能验收专用）。

默认完全关闭；仅当设置 ``PERF_LOOP_LAG_FILE`` 时启动一个 1s 间隔的采样协程，
把 ``时间戳,延迟秒`` 追加到文件供压测脚本汇总。生产不开启，避免额外 I/O。
"""

from __future__ import annotations

import asyncio
import os
import time

_sampler: asyncio.Task | None = None


def _append(path: str, text: str) -> None:
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text)


async def _sample(path: str, interval: float = 1.0) -> None:
    loop = asyncio.get_running_loop()
    buffer: list[str] = []
    while True:
        started = loop.time()
        await asyncio.sleep(interval)
        lag = max(0.0, loop.time() - started - interval)
        buffer.append(f"{time.time():.3f},{lag:.6f}\n")
        if len(buffer) >= 10:
            await asyncio.to_thread(_append, path, "".join(buffer))
            buffer.clear()


def start_loop_lag_sampler() -> None:
    """按环境变量启动采样；重复调用只启动一次。"""
    global _sampler
    path = os.getenv("PERF_LOOP_LAG_FILE", "").strip()
    if not path or (_sampler is not None and not _sampler.done()):
        return
    _sampler = asyncio.create_task(_sample(path), name="perf-loop-lag")


async def stop_loop_lag_sampler() -> None:
    global _sampler
    if _sampler is not None:
        _sampler.cancel()
        try:
            await _sampler
        except asyncio.CancelledError:
            pass
        _sampler = None
