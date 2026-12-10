"""制度文档解析入库的持久任务接入。

复用 Harness 的 ``TaskStore`` 与 worker：框架只按 ``resolved_scope['kind']`` 分发，
不 import 知识库；入库本身用短会话，解析与嵌入期间不长期占用数据库连接。
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.modules.ai.harness.contracts import RunContext
from app.modules.ai.harness.tasks import TaskStore
from app.modules.ai.harness.worker import TASK_RUNNERS, register_task_runner
from app.modules.ai.knowledge.service import index_document

KIND_INDEX = "knowledge_doc_index"
STATUS_MAP = {"completed": "completed", "queued": "queued", "running": "running", "failed": "failed", "cancelled": "cancelled"}


class KnowledgeIndexRunner:
    """后台解析并索引制度文档；结果只回写任务，不改动任何业务数据。"""

    async def __call__(self, task, ctx: RunContext, checkpointer, generation: int) -> dict[str, Any]:
        if not ctx.principal.allows({"module_ai:rag:upload"}):
            raise PermissionError("当前身份无权入库制度文档")
        document_id = str((task.resolved_scope or {}).get("document_id") or "")
        if not document_id:
            raise ValueError("入库任务缺少文档标识")
        return await index_document(document_id)


def register_knowledge_runners() -> None:
    """启动时登记；重复调用保持幂等，便于测试与生产共用。"""
    if KIND_INDEX not in TASK_RUNNERS:
        register_task_runner(KIND_INDEX, KnowledgeIndexRunner())


async def enqueue_index(principal, document_id: str) -> Any:
    return await TaskStore().create(
        principal,
        session_id=f"knowledge-index:{principal.user_id}",
        request_key=f"{document_id}:{uuid4().hex[:8]}",
        prompt="[knowledge-document-index]",
        resolved_scope={"kind": KIND_INDEX, "document_id": document_id},
    )


async def index_task_status(principal, task_id: str) -> dict[str, Any]:
    task = await TaskStore().get(task_id, principal.user_id)
    if task is None or (task.resolved_scope or {}).get("kind") != KIND_INDEX:
        return {}
    scope = dict(task.resolved_scope or {})
    return {
        "task_id": task.task_id,
        "document_id": str(scope.get("document_id") or ""),
        "status": STATUS_MAP.get(task.status, "failed"),
        "error": task.error or "",
        "result": task.result if isinstance(task.result, dict) else {},
    }
