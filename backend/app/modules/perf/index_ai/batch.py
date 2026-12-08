"""指标健康度批量诊断的持久任务接入。

批量诊断是确定性计算（无模型调用），只需要排队与执行权，因此复用现有
``TaskStore``（租约/fencing/取消/恢复）与 Harness worker：任务里用
``resolved_scope["kind"]`` 标记业务类型，由本模块登记的 runner 执行。

每个分段独立短会话，避免任务运行期间长期占用数据库连接。
"""

from __future__ import annotations

import asyncio
from time import monotonic
from uuid import uuid4

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.ai.harness.contracts import Principal, RunContext, persist_reserved_budget
from app.modules.ai.harness.tasks import TaskStore
from app.modules.ai.harness.worker import register_task_runner
from app.modules.perf.index_ai.health import BATCH_CHUNK, IndexHealthService, rule_version
from app.modules.perf.index_ai.schema import IndexHealthBatchOut, IndexHealthOut

KIND = "index_health_batch"
REQUIRED_PERMISSION = "module_perf:index:query"


class IndexHealthBatchRunner:
    """批量诊断的任务执行器；身份由 worker 重新加载，不接受任务快照。"""

    async def __call__(self, task, ctx: RunContext, checkpointer, generation) -> dict:
        if not ctx.principal.allows({REQUIRED_PERMISSION}):
            raise PermissionError("缺少指标查询权限，批量诊断已拒绝")
        # 延迟导入：index_ai 不反向依赖 ai_tools 的模块加载顺序。
        from app.modules.perf.ai_tools.context import tool_auth

        index_ids = [int(value) for value in (task.resolved_scope or {}).get("index_ids") or []]
        items: list[IndexHealthOut] = []
        failed: list[dict] = []
        started = monotonic()
        # 有界并发：每段一个短会话，段前续租；取消后下一段立即停止。
        semaphore = asyncio.Semaphore(max(1, settings.INDEX_HEALTH_BATCH_CONCURRENCY))

        async def run_chunk(chunk: list[int]) -> list[IndexHealthOut]:
            async with semaphore:
                await persist_reserved_budget()
                async with async_db_session() as db:
                    return await IndexHealthService(tool_auth(), db).diagnose(chunk, include_semantic=False)

        chunks = [index_ids[start : start + BATCH_CHUNK] for start in range(0, len(index_ids), BATCH_CHUNK)]
        results = await asyncio.gather(*(run_chunk(chunk) for chunk in chunks), return_exceptions=True)
        for chunk, result in zip(chunks, results, strict=True):
            if isinstance(result, BaseException):
                logger.warning(f"指标批量诊断分段失败 错误类型={type(result).__name__}")
                failed.extend({"index_id": index_id, "error": "诊断失败"} for index_id in chunk)
            else:
                items.extend(result)
        order = {index_id: position for position, index_id in enumerate(index_ids)}
        items.sort(key=lambda item: order.get(item.index_id, len(order)))
        return {
            "status": "ok",
            "items": [item.model_dump(mode="json") for item in items],
            "failed": failed,
            "summary": _summary(items, failed, started),
            "rule_version": rule_version(),
            "truncated": bool((task.resolved_scope or {}).get("truncated")),
        }


def _summary(items: list[IndexHealthOut], failed: list[dict], started: float) -> dict:
    assessed = [item.score for item in items if item.score is not None]
    return {
        "total": len(items),
        "assessed": len(assessed),
        "unassessed": len(items) - len(assessed),
        "average_score": round(sum(assessed) / len(assessed), 1) if assessed else None,
        "high_risk": sum(1 for score in assessed if score < 50),
        "failed": len(failed),
        "rule_version": rule_version(),
        "elapsed_ms": int((monotonic() - started) * 1000),
    }


def register_health_batch_runner() -> None:
    """登记批量诊断任务执行器；重复调用保持幂等，便于启动与测试共用。"""
    from app.modules.ai.harness.worker import TASK_RUNNERS

    if KIND not in TASK_RUNNERS:
        register_task_runner(KIND, IndexHealthBatchRunner())


async def enqueue_health_batch(
    *,
    principal: Principal,
    index_ids: list[int],
    truncated: bool,
):
    """把较大批量的诊断放进持久任务队列；返回任务行。"""
    return await TaskStore().create(
        principal,
        session_id=f"index-health-batch:{principal.user_id}",
        request_key=f"{uuid4()}",
        prompt=f"指标健康度批量诊断（{len(index_ids)} 条）",
        resolved_scope={"kind": KIND, "index_ids": index_ids, "truncated": truncated},
    )


def batch_from_task(task) -> IndexHealthBatchOut:
    """把任务状态映射为批量诊断响应；失败/取消不伪装成完成。"""
    if task.status == "completed" and isinstance(task.result, dict):
        return IndexHealthBatchOut(
            status="completed",
            task_id=task.task_id,
            total=len(task.result.get("items") or []),
            items=[IndexHealthOut.model_validate(item) for item in task.result.get("items") or []],
            failed=list(task.result.get("failed") or []),
            summary=dict(task.result.get("summary") or {}),
            truncated=bool(task.result.get("truncated")),
            rule_version=str(task.result.get("rule_version") or rule_version()),
            elapsed_ms=int((task.result.get("summary") or {}).get("elapsed_ms") or 0),
        )
    status = {
        "queued": "queued",
        "created": "queued",
        "running": "running",
        "cancelled": "cancelled",
        "cancelling": "cancelled",
        "failed": "failed",
    }.get(task.status, "running")
    return IndexHealthBatchOut(
        status=status,  # type: ignore[arg-type]
        task_id=task.task_id,
        summary={"error": task.error} if task.error else {},
        rule_version=rule_version(),
    )
