"""Harness worker 调度：有界并发与背压。"""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

from app.modules.ai.harness import worker as worker_module


class _FakeStore:
    """按容量发放候选任务，模拟数据库队列。"""

    def __init__(self, total: int) -> None:
        self.total = total
        self.issued = 0
        self.lock = asyncio.Lock()

    async def pending(self, *, limit: int):
        async with self.lock:
            batch = []
            while self.issued < self.total and len(batch) < limit:
                self.issued += 1
                batch.append(SimpleNamespace(task_id=f"t{self.issued}"))
            return batch


@asynccontextmanager
async def _fake_checkpointer():
    yield object()


def test_worker_limits_concurrency_and_drains(monkeypatch):
    monkeypatch.setattr(worker_module.settings, "AI_HARNESS_ENABLE", True)
    monkeypatch.setattr(worker_module, "open_checkpointer", _fake_checkpointer)

    state = {"running": 0, "peak": 0, "finished": 0, "issued_at_once": []}

    async def fake_execute(candidate, *, store, checkpointer, runner):
        state["running"] += 1
        state["peak"] = max(state["peak"], state["running"])
        await asyncio.sleep(0.05)
        state["running"] -= 1
        state["finished"] += 1

    monkeypatch.setattr(worker_module, "execute_task", fake_execute)

    async def scenario():
        store = _FakeStore(7)
        original_pending = store.pending

        async def pending(*, limit):
            batch = await original_pending(limit=limit)
            state["issued_at_once"].append(len(batch))
            return batch

        store.pending = pending
        stop = asyncio.Event()
        loop_task = asyncio.create_task(
            worker_module.run_worker_loop(stop, store=store, interval=0.01, concurrency=3)
        )
        for _ in range(200):
            if state["finished"] >= 7:
                break
            await asyncio.sleep(0.01)
        stop.set()
        await asyncio.wait_for(loop_task, timeout=3)
        return store

    store = asyncio.run(scenario())

    assert state["finished"] == 7
    assert state["peak"] == 3
    assert max(state["issued_at_once"]) <= 3
    assert store.issued == 7


def test_worker_cancels_children_when_stopped(monkeypatch):
    """取消 worker 时子任务必须被回收，且不抛 RuntimeError。"""
    monkeypatch.setattr(worker_module.settings, "AI_HARNESS_ENABLE", True)
    monkeypatch.setattr(worker_module, "open_checkpointer", _fake_checkpointer)
    monkeypatch.setattr(worker_module, "DRAIN_SECONDS", 0.05)

    started = asyncio.Event()
    child_cancelled = {"value": False}

    async def fake_execute(candidate, *, store, checkpointer, runner):
        started.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            child_cancelled["value"] = True
            raise

    monkeypatch.setattr(worker_module, "execute_task", fake_execute)

    async def scenario():
        stop = asyncio.Event()
        loop_task = asyncio.create_task(
            worker_module.run_worker_loop(stop, store=_FakeStore(1), interval=0.01, concurrency=1)
        )
        await asyncio.wait_for(started.wait(), timeout=2)
        loop_task.cancel()
        try:
            await loop_task
        except asyncio.CancelledError:
            pass
        await asyncio.sleep(0.05)

    asyncio.run(scenario())
    assert child_cancelled["value"] is True
