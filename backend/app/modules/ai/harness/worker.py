"""持久任务执行器。

职责边界：
- 领取任务前**重新加载身份与权限**，不信任任务里的 principal 快照；
- 每次外部调用前通过 ``persist_budget`` 续租，租约丢失立即中止；
- 结果只经 ``TaskStore.commit`` 回写，代次不匹配即视为被抢占。
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.config.setting import settings
from app.core.locale import locale, parse_locale
from app.core.logger import logger
from app.modules.ai.harness.checkpoint import open_checkpointer
from app.modules.ai.harness.contracts import Budget, Principal, RunContext, current_run
from app.modules.ai.harness.policy import load_principal
from app.modules.ai.harness.runtime import run_agent
from app.modules.ai.harness.tasks import MAX_GENERATIONS, TaskStore

LEASE_SECONDS = 60
# 停止信号后给在跑任务的优雅完成窗口（秒）；超时后立即取消
DRAIN_SECONDS = 5

# 业务登记的确定性任务执行器：``resolved_scope["kind"]`` → 协程。
# 框架只做分发，不 import 任何业务模块；业务在启动时自行登记。
TaskRunner = Callable[[object, RunContext, object, int], Awaitable[dict]]
TASK_RUNNERS: dict[str, TaskRunner] = {}


def register_task_runner(kind: str, runner: TaskRunner) -> None:
    """登记按 ``resolved_scope['kind']`` 分发的业务任务；重复登记直接拒绝。"""
    if not kind or kind in TASK_RUNNERS:
        raise ValueError(f"任务类型为空或重复登记: {kind}")
    TASK_RUNNERS[kind] = runner


def task_kind(task) -> str:
    return str((task.resolved_scope or {}).get("kind") or "")


class LeaseLost(RuntimeError):
    """租约已失效：本 worker 不应再写入任何结果。"""


def _budget_from_snapshot(snapshot: dict) -> Budget:
    budget = Budget(
        max_models=int(snapshot.get("max_models", settings.AI_HARNESS_MAX_MODEL_CALLS)),
        max_tools=int(snapshot.get("max_tools", settings.AI_HARNESS_MAX_TOOL_CALLS)),
        max_steps=int(snapshot.get("max_steps", settings.AI_HARNESS_MAX_STEPS)),
        max_tokens=int(snapshot.get("max_tokens", settings.AI_HARNESS_MAX_TOKENS)),
        max_seconds=float(snapshot.get("max_seconds", settings.AI_HARNESS_TIMEOUT_SECONDS)),
    )
    used = snapshot.get("used") or {}
    for kind, value in used.items():
        if kind in budget.used and isinstance(value, int) and value >= 0:
            budget.used[kind] = value
    return budget


async def execute_task(
    candidate,
    *,
    store: TaskStore | None = None,
    model=None,
    checkpointer=None,
    worker_id: str | None = None,
    runner=None,
) -> dict:
    """领取并执行一个任务；返回执行结果摘要。

    ``runner(task, ctx, checkpointer, generation)`` 由应用层注入计划工作流；
    未提供时沿用简单 ``run_agent``，框架本身不依赖任何应用模块。
    """
    store = store or TaskStore()
    worker_id = worker_id or f"worker-{uuid4()}"
    if settings.DATABASE_TYPE != "postgres":
        raise RuntimeError("持久任务仅支持 PostgreSQL")

    task = await store.claim(candidate.task_id, candidate.owner_id, worker_id, lease_seconds=LEASE_SECONDS)
    if task is None:
        return {"task_id": candidate.task_id, "status": "skipped"}

    generation = task.generation
    if generation > MAX_GENERATIONS:
        await store.commit(task.task_id, generation, worker_id, status="failed", error="执行代次超限")
        return {"task_id": task.task_id, "status": "failed"}

    async def _renew() -> bool:
        return await store.heartbeat(task.task_id, generation, worker_id, lease_seconds=LEASE_SECONDS)

    try:
        # 恢复任务一律重新鉴权，任务里的权限快照只作审计用。
        principal: Principal = await load_principal(task.owner_id)
        budget = _budget_from_snapshot(task.budget or {})
        language = parse_locale((task.resolved_scope or {}).get("locale"))
        ctx = RunContext(
            locale=language,
            principal=principal,
            allowed_tools=frozenset(),
            task_id=task.task_id,
            session_id=task.session_id,
            resolved_scope=dict(task.resolved_scope or {}),
            budget=budget,
            persist_budget=_renew,
        )
        language_token = locale.set(language)
        token = current_run.set(ctx)
        try:
            registered = TASK_RUNNERS.get(task_kind(task))
            if registered is not None:
                result = await registered(task, ctx, checkpointer, generation)
            elif runner is not None:
                result = await runner(task, ctx, checkpointer, generation)
            else:
                result = await run_agent(
                    task.prompt,
                    model=model,
                    tools=None,
                    checkpointer=checkpointer,
                    thread_id=f"{task.thread_id}-{generation}",
                )
        finally:
            current_run.reset(token)
            locale.reset(language_token)

        ok = await store.commit(
            task.task_id,
            generation,
            worker_id,
            status="completed",
            result=result,
            budget={**ctx.budget.snapshot(), "max_seconds": ctx.budget.max_seconds},
            steps=result.get("plan", []),
        )
        if not ok:
            raise LeaseLost("租约已失效，结果未写入")
        return {"task_id": task.task_id, "status": "completed", "answer": result.get("answer", "")}
    except Exception as exc:
        logger.warning(f"Agent 任务执行失败 task={task.task_id} 错误类型={type(exc).__name__}")
        await store.commit(
            task.task_id,
            generation,
            worker_id,
            status="failed",
            error=f"{type(exc).__name__}: {exc}"[:500],
        )
        return {"task_id": task.task_id, "status": "failed", "error": type(exc).__name__}


async def run_worker_loop(
    stop_event: asyncio.Event | None = None,
    *,
    store: TaskStore | None = None,
    interval: float = 2.0,
    runner=None,
    concurrency: int | None = None,
):
    """常驻 worker：有界并发领取任务，直到 stop_event 置位。

    并发上限即背压：只在有空闲槽位时按剩余容量领取，不会一次性把队列取空。
    每个任务独立租约与代次，取消/超时由 ``TaskStore`` 的 fencing 保证不会误写。
    """
    store = store or TaskStore()
    stop_event = stop_event or asyncio.Event()
    if not settings.AI_HARNESS_ENABLE:
        logger.info("AI_HARNESS_ENABLE 未开启，worker 不启动")
        return
    limit = max(1, int(concurrency or settings.AI_AGENT_WORKER_CONCURRENCY))
    inflight: set[asyncio.Task] = set()

    async def _idle() -> None:
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            pass

    async def _run(candidate) -> None:
        """每个任务独立 Checkpoint 连接（psycopg 连接不可并发复用）。"""
        async with open_checkpointer() as checkpointer:
            await execute_task(candidate, store=store, checkpointer=checkpointer, runner=runner)

    try:
        while not stop_event.is_set():
            for task in [item for item in inflight if item.done()]:
                inflight.discard(task)
                if task.cancelled():
                    continue
                exc = task.exception()
                if exc is not None:
                    logger.warning(f"Agent 任务执行异常 错误类型={type(exc).__name__}")
            capacity = limit - len(inflight)
            if capacity > 0:
                try:
                    candidates = await store.pending(limit=capacity)
                except Exception as exc:
                    logger.warning(f"Agent worker 轮询失败 错误类型={type(exc).__name__}")
                    candidates = []
                for candidate in candidates:
                    if stop_event.is_set():
                        break
                    inflight.add(
                        asyncio.create_task(_run(candidate), name=f"agent-task-{candidate.task_id}")
                    )
            await _idle()
    finally:
        # 停止信号后给在跑任务 5s 完成窗口；超时或再次取消则立即取消子任务，
        # 避免 worker 退出后仍有任务继续占用模型与数据库连接。
        pending = inflight
        cancelled: asyncio.CancelledError | None = None
        if inflight:
            try:
                _, pending = await asyncio.wait(inflight, timeout=DRAIN_SECONDS)
            except asyncio.CancelledError as exc:
                cancelled = exc
                pending = inflight
            for task in pending:
                task.cancel()
            await asyncio.gather(*inflight, return_exceptions=True)
        if cancelled is not None:
            raise cancelled


def next_expiry(seconds: int = 60) -> datetime:
    return datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=seconds)
