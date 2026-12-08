"""Agent 运行时内置的通用工具：知识库检索。

这里只接入 AI 通用能力（RAG），不包含任何业务工具；业务工具由各自模块注册。
"""

from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.ai.harness.agents import AGENT_REGISTRY, register_agent
from app.modules.ai.harness.evidence import register_knowledge_extractor
from app.modules.ai.harness.tools.registry import register_tool
from app.modules.ai.rag.service import RagService

KNOWLEDGE_TOOL = "search_knowledge"
KNOWLEDGE_AGENT = "knowledge"


@register_tool(
    KNOWLEDGE_TOOL,
    description="检索已入库的知识文档，返回可引用的原文片段与来源；不生成业务数值",
    tags=["知识库", "文档", "RAG", "引用"],
    required_permissions=frozenset({"module_ai:rag:query"}),
    side_effect="read",
)
async def search_knowledge(query: str, top_k: int = 5) -> dict:
    """按问题检索知识库；未启用向量检索时返回 unavailable，不抛出到工作流。"""
    try:
        async with async_db_session() as db:
            result = await RagService.search(db, query=query, top_k=max(1, min(int(top_k), 20)))
    except Exception as exc:
        logger.warning(f"知识库检索不可用 错误类型={type(exc).__name__}")
        return {"status": "unavailable", "query": query, "data": {"hits": [], "sources": []}}
    hits = result.get("hits") or []
    return {
        "status": "ok" if hits else "empty",
        "query": query,
        "data": {"hits": hits, "sources": result.get("sources") or []},
    }


@register_knowledge_extractor(KNOWLEDGE_TOOL)
def _knowledge_evidence(payload: dict) -> dict:
    """把检索命中转成知识引用：保留文件名、页码与原文，不提取文档中的数字。"""
    data = payload.get("data") or {}
    hits = [item for item in data.get("hits") or [] if isinstance(item, dict)]
    docs = [
        {
            "filename": hit.get("filename") or "",
            "page_number": hit.get("page_number"),
            "text": hit.get("parent_text") or hit.get("text") or "",
            "chunk_id": hit.get("chunk_id") or "",
            # 来源版本：检索返回的真实入库时间，用于区分同一文件的不同批次。
            "indexed_at": hit.get("indexed_at") or "",
        }
        for hit in hits
    ]
    return {
        "status": "sufficient" if docs else "insufficient",
        "query": payload.get("query") if isinstance(payload.get("query"), str) else "",
        "docs": docs,
    }


def register_knowledge_agent() -> None:
    """知识检索归属独立智能体：检索口径与业务数据口径分开，便于单独授权与追踪。"""
    if AGENT_REGISTRY.get(KNOWLEDGE_AGENT) is not None:
        return
    register_agent(
        KNOWLEDGE_AGENT,
        title="智识",
        description="制度、口径与文档原文检索；只回答有原文支持的部分。",
        tools=frozenset({KNOWLEDGE_TOOL}),
        skills=frozenset({"knowledge-query"}),
        required_permissions=frozenset({"module_ai:rag:query"}),
    )


register_knowledge_agent()
