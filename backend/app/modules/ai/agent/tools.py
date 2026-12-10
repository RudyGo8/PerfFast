"""Agent 运行时内置的通用工具：制度知识库检索。

这里只接入 AI 通用能力（制度知识库），不包含任何业务工具；业务工具由各自模块注册。
检索范围由当前执行身份决定：未授权文档在 SQL 层就被排除，既不会被召回，也不会进入
模型上下文；Embedding 不可用时自动降级为关键词检索。
"""

from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.ai.harness.agents import AGENT_REGISTRY, register_agent
from app.modules.ai.harness.contracts import current_run
from app.modules.ai.harness.evidence import register_knowledge_extractor
from app.modules.ai.harness.tools.registry import register_tool
from app.modules.ai.knowledge.access import KnowledgeAccess
from app.modules.ai.knowledge.search import search_knowledge as knowledge_search

KNOWLEDGE_TOOL = "search_knowledge"
KNOWLEDGE_AGENT = "knowledge"
EMPTY = {"hits": [], "sources": [], "conflicts": []}


@register_tool(
    KNOWLEDGE_TOOL,
    description="检索现行制度原文（按条款），返回可引用的条款、页码与版本；不生成业务数值",
    tags=["制度", "知识库", "条款", "引用"],
    required_permissions=frozenset({"module_ai:rag:query"}),
    side_effect="read",
)
async def search_knowledge(query: str, top_k: int = 5, category: str = "") -> dict:
    """按问题检索制度原文；无执行身份时拒绝检索，未命中时返回空结果而不是编造。"""
    context = current_run.get()
    if context is None:
        # 工具必须在执行上下文内调用：没有身份就无法做权限过滤，只能拒绝。
        return {"status": "unavailable", "query": query, "data": {**EMPTY, "reason": "no_principal"}}
    access = KnowledgeAccess.from_principal(context.principal)
    try:
        async with async_db_session() as db:
            result = await knowledge_search(
                db,
                access,
                query,
                top_k=max(1, min(int(top_k), 20)),
                categories=[category] if category else None,
            )
    except Exception as exc:  # noqa: BLE001 - 知识库不可用不能打断整轮执行
        logger.warning(f"制度知识库检索不可用 错误类型={type(exc).__name__}")
        return {"status": "unavailable", "query": query, "data": {**EMPTY, "reason": type(exc).__name__}}
    hits = result.get("hits") or []
    return {
        "status": "ok" if hits else "empty",
        "query": query,
        "data": {
            "hits": hits,
            "sources": result.get("sources") or [],
            "conflicts": result.get("conflicts") or [],
            "trace": result.get("trace") or {},
        },
    }


@register_knowledge_extractor(KNOWLEDGE_TOOL)
def _knowledge_evidence(payload: dict) -> dict:
    """把检索命中转成知识引用：保留文件、条款、页码与原文，不提取文档中的数字。"""
    data = payload.get("data") or {}
    hits = [item for item in data.get("hits") or [] if isinstance(item, dict)]
    docs = [
        {
            "title": hit.get("title") or "",
            "filename": hit.get("filename") or "",
            "page_number": hit.get("page_number"),
            "text": hit.get("text") or hit.get("parent_text") or "",
            "chunk_id": hit.get("clause_id") or hit.get("chunk_id") or "",
            "clause_no": hit.get("clause_no") or "",
            "section_path": hit.get("section_path") or "",
            "version_label": hit.get("version_label") or "",
            "effective_date": hit.get("effective_date") or "",
            # 来源版本：检索返回的真实入库时间，用于区分同一文件的不同批次。
            "indexed_at": hit.get("indexed_at") or "",
        }
        for hit in hits
    ]
    return {
        "status": "sufficient" if docs else "insufficient",
        "query": payload.get("query") if isinstance(payload.get("query"), str) else "",
        "docs": docs,
        "warnings": _conflict_warnings(data.get("conflicts") or []),
    }


def _conflict_warnings(conflicts: list) -> list[str]:
    """多份现行制度并存时明确告知版本与适用范围，避免把不同制度混成一条结论。"""
    warnings = []
    for item in conflicts:
        if not isinstance(item, dict):
            continue
        labels = [
            f"{doc.get('title') or doc.get('document_id')}"
            f"（{doc.get('version_label') or '未标版本'}，生效 {doc.get('effective_date') or '未标'}）"
            for doc in item.get("documents") or []
            if isinstance(doc, dict)
        ]
        if labels:
            warnings.append("检索命中多份现行制度，请分别按版本与适用范围引用：" + "；".join(labels))
    return warnings


def register_knowledge_agent() -> None:
    """知识检索归属独立智能体：检索口径与业务数据口径分开，便于单独授权与追踪。"""
    if AGENT_REGISTRY.get(KNOWLEDGE_AGENT) is not None:
        return
    register_agent(
        KNOWLEDGE_AGENT,
        title="智识",
        description="现行制度、口径与条款原文检索；只回答有原文支持的部分。",
        tools=frozenset({KNOWLEDGE_TOOL}),
        skills=frozenset({"knowledge-query"}),
        required_permissions=frozenset({"module_ai:rag:query"}),
    )


register_knowledge_agent()
