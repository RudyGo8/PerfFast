"""合约文档解析与审核简报的持久任务接入。

复用 P2 的 ``TaskStore`` 与 worker：框架只按 ``resolved_scope['kind']`` 分发，
不 import 本模块；解析与简报执行都使用短会话，不长期占用数据库连接。
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.core.database import async_db_session
from app.modules.ai.harness.contracts import RunContext
from app.modules.ai.harness.tasks import TaskStore
from app.modules.ai.harness.worker import TASK_RUNNERS, register_task_runner
from app.modules.perf.ai_tools.context import tool_auth

from .document import parse_document_async
from .schema import ContractAiBriefOut, ContractDocumentOut
from .service import ContractAiService

KIND_DOCUMENT = "contract_doc_parse"
KIND_BRIEF = "contract_ai_brief"


class ContractDocumentRunner:
    """解析上传的合约文档；只读取上传目录内的文件，结果只回写任务。"""

    async def __call__(self, task, ctx: RunContext, checkpointer, generation: int) -> dict[str, Any]:
        if not ctx.principal.allows({"module_perf:contract:edit"}) and not ctx.principal.allows(
            {"module_perf:contract:query"}
        ):
            raise PermissionError("当前身份无权解析合约文档")
        scope = dict(task.resolved_scope or {})
        path = str(scope.get("path") or "")
        if not path:
            raise ValueError("解析任务缺少文件路径")
        document = await parse_document_async(
            path,
            file_name=str(scope.get("file_name") or ""),
            file_hash=str(scope.get("file_hash") or ""),
            file_size=int(scope.get("file_size") or 0),
        )
        return document.model_dump(mode="json")


class ContractBriefRunner:
    """生成审核简报（可选 AI 风险分析）；结果同时写入版本绑定缓存。"""

    async def __call__(self, task, ctx: RunContext, checkpointer, generation: int) -> dict[str, Any]:
        if not ctx.principal.allows({"module_perf:contract:query"}):
            raise PermissionError("当前身份无权生成合约审核简报")
        scope = dict(task.resolved_scope or {})
        contract_id = int(scope.get("contract_id") or 0)
        if contract_id <= 0:
            raise ValueError("简报任务缺少合约ID")
        async with async_db_session() as db:
            service = ContractAiService(tool_auth(), db)
            return await service.brief_by_contract(
                contract_id,
                semantic=bool(scope.get("semantic")),
                refresh=bool(scope.get("refresh")),
            )


def register_contract_ai_runners() -> None:
    """启动时登记；重复调用保持幂等，便于测试与生产共用。"""
    for kind, runner in ((KIND_DOCUMENT, ContractDocumentRunner()), (KIND_BRIEF, ContractBriefRunner())):
        if kind not in TASK_RUNNERS:
            register_task_runner(kind, runner)


async def enqueue_document(principal, scope: dict[str, Any]) -> Any:
    store = TaskStore()
    return await store.create(
        principal,
        session_id=f"contract-doc:{principal.user_id}",
        request_key=f"{scope.get('file_hash') or uuid4().hex}:{uuid4().hex[:8]}",
        prompt="[contract-document-parse]",
        resolved_scope={"kind": KIND_DOCUMENT, **scope},
    )


async def enqueue_brief(principal, contract_id: int, *, semantic: bool, refresh: bool) -> Any:
    store = TaskStore()
    return await store.create(
        principal,
        session_id=f"contract-brief:{principal.user_id}",
        request_key=f"{contract_id}:{uuid4().hex}",
        prompt="[contract-ai-brief]",
        resolved_scope={"kind": KIND_BRIEF, "contract_id": contract_id, "semantic": semantic, "refresh": refresh},
    )


async def find_document_task(principal, file_hash: str) -> Any | None:
    """同一用户同一文件已完成解析时直接复用，避免重复算力。"""
    store = TaskStore()
    for task in await store.list(principal.user_id, session_id=f"contract-doc:{principal.user_id}", limit=50):
        scope = dict(task.resolved_scope or {})
        if scope.get("kind") == KIND_DOCUMENT and scope.get("file_hash") == file_hash and task.status == "completed":
            return task
    return None


_STATUS = {
    "completed": "completed",
    "queued": "queued",
    "running": "running",
    "failed": "failed",
    "cancelled": "cancelled",
}


def document_from_task(task) -> ContractDocumentOut:
    status = _STATUS.get(task.status, "failed")
    if status == "completed" and isinstance(task.result, dict):
        out = ContractDocumentOut.model_validate(task.result)
        out.task_id = task.task_id
        out.status = "completed"
        return out
    scope = dict(task.resolved_scope or {})
    return ContractDocumentOut(
        task_id=task.task_id,
        status=status,
        file_name=str(scope.get("file_name") or ""),
        file_hash=str(scope.get("file_hash") or ""),
        file_size=int(scope.get("file_size") or 0),
        error=(task.error or "") if status in {"failed", "cancelled"} else "",
    )


def brief_from_task(task) -> ContractAiBriefOut:
    status = _STATUS.get(task.status, "failed")
    if status == "completed" and isinstance(task.result, dict):
        out = ContractAiBriefOut.model_validate(task.result)
        out.task_id = task.task_id
        out.status = "completed"
        return out
    scope = dict(task.resolved_scope or {})
    return ContractAiBriefOut(
        contract_id=int(scope.get("contract_id") or 0),
        status=status,
        task_id=task.task_id,
        error=(task.error or "") if status in {"failed", "cancelled"} else "",
    )


async def cancel_task(principal, task_id: str) -> bool:
    return await TaskStore().cancel(task_id, principal.user_id)


async def retry_document(principal, task) -> Any:
    scope = dict(task.resolved_scope or {})
    if scope.get("kind") != KIND_DOCUMENT or not scope.get("path"):
        raise ValueError("该任务不支持重试")
    await TaskStore().cancel(task.task_id, principal.user_id)
    return await enqueue_document(principal, scope)


async def retry_brief(principal, task) -> Any:
    scope = dict(task.resolved_scope or {})
    if scope.get("kind") != KIND_BRIEF or not scope.get("contract_id"):
        raise ValueError("该任务不支持重试")
    await TaskStore().cancel(task.task_id, principal.user_id)
    return await enqueue_brief(
        principal,
        int(scope["contract_id"]),
        semantic=bool(scope.get("semantic")),
        refresh=True,
    )
