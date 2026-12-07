"""Agent Harness 集成测试（需要真实 PostgreSQL + pgvector）。

默认跳过；显式开启后才会连接数据库：

    AI_INTEGRATION_PG=1 \
    DATABASE_HOST=127.0.0.1 DATABASE_PORT=5434 \
    DATABASE_USER=postgres DATABASE_PASSWORD=123456 DATABASE_NAME=perf_fast \
    uv run pytest tests/test_ai_integration.py -q

覆盖：Checkpoint schema 初始化 → 工作流落盘 → 同线程恢复 → 任务队列租约与抢占。
"""

import asyncio
import os
import uuid

import pytest
from langchain_core.messages import AIMessage, HumanMessage

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1",
    reason="集成测试需要真实 PostgreSQL：设置 AI_INTEGRATION_PG=1 后运行",
)


class _FakeModel:
    def bind(self, **kwargs):
        return self

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages, **kwargs):
        latest = str(messages[-1].content)
        return AIMessage(content="步骤一\n步骤二" if "步骤清单" in latest else "最终结论")


def _context():
    from app.modules.ai.harness.contracts import Principal, RunContext

    return RunContext(
        principal=Principal(user_id=1, username="integration", permissions=frozenset(), is_superuser=True),
        allowed_tools=frozenset(),
    )


def test_checkpoint_schema_initializes_and_persists_thread():
    from app.modules.ai.harness.checkpoint import initialize_checkpoint_schema, open_checkpointer
    from app.modules.ai.harness.contracts import current_run
    from app.modules.ai.harness.runtime import build_workflow

    thread_id = f"it-{uuid.uuid4()}"

    async def run():
        await initialize_checkpoint_schema()
        async with open_checkpointer() as saver:
            workflow = build_workflow(_FakeModel(), tools=[], checkpointer=saver)
            ctx = _context()
            token = current_run.set(ctx)
            try:
                state = await workflow.ainvoke(
                    {"messages": [HumanMessage(content="请处理")], "plan": [], "step": 0, "evidence": []},
                    {"configurable": {"thread_id": thread_id}},
                )
            finally:
                current_run.reset(token)
            # 同一线程可再次读取到已落盘的状态
            snapshot = await saver.aget_tuple({"configurable": {"thread_id": thread_id}})
            return state, snapshot

    state, snapshot = asyncio.run(run())
    assert state["answer"]
    assert snapshot is not None, "Checkpoint 未落盘"


def test_worker_uses_injected_runner():
    """应用层 runner 接管执行：worker 只负责租约、身份重载与结果回写。"""
    from app.modules.ai.harness.contracts import Principal
    from app.modules.ai.harness.tasks import TaskStore
    from app.modules.ai.harness.worker import execute_task

    store = TaskStore()
    principal = Principal(user_id=1, username="integration", permissions=frozenset(), is_superuser=True)
    session_id = f"it-{uuid.uuid4()}"
    calls = {}

    async def runner(task, ctx, checkpointer, generation):
        calls.update(task_id=task.task_id, generation=generation, allowed=ctx.allowed_tools)
        return {"answer": "runner 结果", "plan": [{"step_id": "s1"}], "trace": {"model": "fake"}}

    async def run():
        task = await store.create(principal, session_id, f"req-{uuid.uuid4()}", "集成测试任务", {})
        result = await execute_task(task, store=store, runner=runner)
        refreshed = await store.get(task.task_id, principal.user_id)
        await store.cancel(task.task_id, principal.user_id)
        await _cleanup_tasks([task.task_id])
        return task, result, refreshed

    task, result, refreshed = asyncio.run(run())
    assert result["status"] == "completed"
    assert calls["task_id"] == task.task_id
    assert refreshed.result["answer"] == "runner 结果"
    assert refreshed.steps == [{"step_id": "s1"}]


def test_task_resume_after_failure_then_runner_completes():
    """失败任务可重新入队，worker 用新代次执行并通过 runner 回写结果。"""
    from app.modules.ai.harness.contracts import Principal
    from app.modules.ai.harness.tasks import TaskStore
    from app.modules.ai.harness.worker import execute_task

    store = TaskStore()
    principal = Principal(user_id=1, username="integration", permissions=frozenset(), is_superuser=True)
    session_id = f"it-{uuid.uuid4()}"

    async def runner(task, ctx, checkpointer, generation):
        return {"answer": "resumed", "plan": []}

    async def run():
        task = await store.create(principal, session_id, f"req-{uuid.uuid4()}", "恢复测试", {})
        claimed = await store.claim(task.task_id, principal.user_id, "worker-a", lease_seconds=30)
        await store.commit(task.task_id, claimed.generation, "worker-a", status="failed", error="模拟失败")
        resumed = await store.resume(task.task_id, principal.user_id)
        refreshed = await store.get(task.task_id, principal.user_id)
        result = await execute_task(refreshed, store=store, runner=runner)
        final = await store.get(task.task_id, principal.user_id)
        await store.cancel(task.task_id, principal.user_id)
        await _cleanup_tasks([task.task_id])
        return resumed, result, final

    resumed, result, final = asyncio.run(run())
    assert resumed is True
    assert result["status"] == "completed"
    assert final.result["answer"] == "resumed"
    assert final.generation >= 2


def _principal():
    from app.modules.ai.harness.contracts import Principal

    return Principal(user_id=1, username="integration", permissions=frozenset(), is_superuser=True)


async def _cleanup_tasks(task_ids):
    from sqlalchemy import delete

    from app.core.database import async_db_session
    from app.modules.ai.harness.model import AgentTaskModel

    async with async_db_session() as db, db.begin():
        await db.execute(delete(AgentTaskModel).where(AgentTaskModel.task_id.in_(task_ids)))


def test_task_store_lease_and_fencing():
    """同一任务不能被两个 worker 同时持有；旧代次提交必须失败。"""
    from app.modules.ai.harness.tasks import TaskStore

    store = TaskStore()
    principal = _principal()
    session_id = f"it-{uuid.uuid4()}"

    async def run():
        task = await store.create(principal, session_id, f"req-{uuid.uuid4()}", "集成测试任务", {})
        first = await store.claim(task.task_id, principal.user_id, "worker-a", lease_seconds=30)
        second = await store.claim(task.task_id, principal.user_id, "worker-b", lease_seconds=30)
        heartbeat = await store.heartbeat(task.task_id, first.generation, "worker-a", lease_seconds=30)
        stale = await store.commit(task.task_id, first.generation, "worker-b", status="completed", result={})
        await store.cancel(task.task_id, principal.user_id)
        await _cleanup_tasks([task.task_id])
        return first, second, heartbeat, stale

    first, second, heartbeat, stale = asyncio.run(run())
    assert first is not None, "首个 worker 应领取成功"
    assert second is None, "第二个 worker 不应重复领取"
    assert heartbeat is True, "持锁 worker 应能续租"
    assert stale is False, "非持锁 worker 的提交必须被拒绝"


def test_task_store_concurrent_claim_only_one_wins():
    """两个 worker 同时 claim 同一任务，只能有一个成功（进程重启后的重复领取防线）。"""
    from app.modules.ai.harness.tasks import TaskStore

    store = TaskStore()
    principal = _principal()

    async def run():
        task = await store.create(principal, f"it-{uuid.uuid4()}", f"req-{uuid.uuid4()}", "并发领取", {})
        first, second = await asyncio.gather(
            store.claim(task.task_id, principal.user_id, "worker-a", lease_seconds=30),
            store.claim(task.task_id, principal.user_id, "worker-b", lease_seconds=30),
        )
        await store.cancel(task.task_id, principal.user_id)
        await _cleanup_tasks([task.task_id])
        return first, second

    first, second = asyncio.run(run())
    assert (first is None) ^ (second is None), "并发 claim 必须只有一个成功"


def test_task_store_lease_expiry_allows_takeover():
    """租约过期后其他 worker 可接管，旧 worker 的提交被 fencing 拒绝。"""
    from app.modules.ai.harness.tasks import TaskStore

    store = TaskStore()
    principal = _principal()

    async def run():
        task = await store.create(principal, f"it-{uuid.uuid4()}", f"req-{uuid.uuid4()}", "租约接管", {})
        first = await store.claim(task.task_id, principal.user_id, "worker-a", lease_seconds=1)
        await asyncio.sleep(1.2)
        candidates = await store.pending(limit=50)
        visible = [row.task_id for row in candidates if row.task_id == task.task_id]
        second = await store.claim(task.task_id, principal.user_id, "worker-b", lease_seconds=30)
        late = await store.commit(
            task.task_id, first.generation, "worker-a", status="completed", result={"answer": "late"}
        )
        await store.cancel(task.task_id, principal.user_id)
        await _cleanup_tasks([task.task_id])
        return first, visible, second, late

    first, visible, second, late = asyncio.run(run())
    assert first is not None
    assert visible == [first.task_id], "过期租约任务应重新出现在 pending"
    assert second is not None and second.generation == first.generation + 1
    assert late is False, "旧代次提交必须被拒绝"


def test_task_store_cancel_blocks_running_worker_commit():
    """取消运行中的任务后，worker 迟到的结果不得写入。"""
    from app.modules.ai.harness.tasks import TaskStore

    store = TaskStore()
    principal = _principal()

    async def run():
        task = await store.create(principal, f"it-{uuid.uuid4()}", f"req-{uuid.uuid4()}", "取消任务", {})
        claimed = await store.claim(task.task_id, principal.user_id, "worker-a", lease_seconds=30)
        cancelled = await store.cancel(task.task_id, principal.user_id)
        late = await store.commit(
            task.task_id, claimed.generation, "worker-a", status="completed", result={"answer": "late"}
        )
        final = await store.get(task.task_id, principal.user_id)
        await _cleanup_tasks([task.task_id])
        return cancelled, late, final

    cancelled, late, final = asyncio.run(run())
    assert cancelled is True
    assert late is False
    assert final.status == "cancelled" and final.result is None
