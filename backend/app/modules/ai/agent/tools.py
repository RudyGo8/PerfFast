"""Agent 运行时内置的通用工具：制度知识库检索与文档清单。

这里只接入 AI 通用能力（制度知识库），不包含任何业务工具；业务工具由各自模块注册。
检索与清单范围都由当前执行身份决定：未授权文档在 SQL 层就被排除，既不会被召回，
也不会进入模型上下文；Embedding 不可用时自动降级为关键词检索。
"""

import re

from app.core.database import async_db_session
from app.core.locale import english
from app.core.logger import logger
from app.modules.ai.agent.rules import register_business_rule
from app.modules.ai.harness.agents import AGENT_REGISTRY, register_agent
from app.modules.ai.harness.artifact import Artifact, register_artifact_extractor
from app.modules.ai.harness.contracts import current_run
from app.modules.ai.harness.evidence import KNOWLEDGE_TOOLS, register_knowledge_extractor
from app.modules.ai.harness.intent import IntentDecision
from app.modules.ai.harness.tools.registry import register_tool
from app.modules.ai.knowledge.access import KnowledgeAccess
from app.modules.ai.knowledge.search import search_knowledge as knowledge_search
from app.modules.ai.knowledge.service import KnowledgeService

KNOWLEDGE_TOOL = "search_knowledge"
LIST_TOOL = "list_knowledge_documents"
KNOWLEDGE_AGENT = "knowledge"
EMPTY = {"hits": [], "sources": [], "conflicts": []}
STATUS_LABELS = {"effective": "现行", "draft": "草稿", "superseded": "已被替代", "expired": "已失效"}
LIST_FIELDS = ("document_id", "title", "filename", "category", "doc_no", "version_label", "effective_date", "page_count", "clause_count")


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


@register_tool(
    LIST_TOOL,
    description="列出当前身份可查看的制度文档清单（标题、类别、文号、版本、生效日期、状态），用于「有哪些制度、文件清单、文档目录」类问题；不返回条款原文",
    tags=["制度", "知识库", "清单", "只读"],
    required_permissions=frozenset({"module_ai:rag:query"}),
    side_effect="read",
)
async def list_knowledge_documents(category: str = "", keyword: str = "", limit: int = 20) -> dict:
    """复用 KnowledgeService 的可见性过滤：清单与检索看到同一批文档。"""
    context = current_run.get()
    if context is None:
        return {"status": "unavailable", "query": keyword, "data": {"documents": [], "total": 0, "reason": "no_principal"}}
    access = KnowledgeAccess.from_principal(context.principal)
    try:
        async with async_db_session() as db:
            rows = await KnowledgeService(access, db).list_documents(category=category, keyword=keyword)
    except Exception as exc:  # noqa: BLE001 - 知识库不可用不能打断整轮执行
        logger.warning(f"制度文档清单不可用 错误类型={type(exc).__name__}")
        return {"status": "unavailable", "query": keyword, "data": {"documents": [], "total": 0, "reason": type(exc).__name__}}
    size = max(1, min(int(limit or 20), 50))
    documents = [
        {
            **{key: row.get(key) or "" for key in LIST_FIELDS},
            "status": STATUS_LABELS.get(str(row.get("status") or ""), str(row.get("status") or "")),
        }
        for row in rows[:size]
    ]
    total = len(rows)
    return {
        "status": "ok" if documents else "empty",
        "query": keyword,
        "data": {
            "documents": documents,
            "total": total,
            "returned": len(documents),
            "truncated": total > len(documents),
        },
        "answer": _catalog_answer(total, len(documents), category=category, keyword=keyword),
    }


def _catalog_answer(total: int, returned: int, *, category: str = "", keyword: str = "") -> str:
    """清单答复保持确定性：命中、空结果与筛选为空分别表述，不推断未列出的文档。"""
    if english():
        if total == 0:
            scope = f' matching "{keyword or category}"' if keyword or category else ""
            return f"No policy documents{scope} are available to your account."
        more = f" Showing the first {returned}." if returned < total else ""
        return f"Accessible policy documents: {total}.{more}"
    if total == 0:
        scope = f"「{keyword or category}」范围内" if (keyword or category) else "当前身份下"
        return f"{scope}没有可查看的制度文档：知识库可能尚未上传，或现有制度未授权给本账号。"
    more = f"，此处列出前 {returned} 份" if returned < total else ""
    return f"知识库共有 {total} 份可查看的制度文档{more}（详见文档清单）。"


@register_knowledge_extractor(KNOWLEDGE_TOOL)
def _knowledge_evidence(payload: dict) -> dict:
    """把检索命中转成知识引用：保留文件、条款、页码与原文，不提取文档中的数字。"""
    data = payload.get("data") or {}
    query = payload.get("query") if isinstance(payload.get("query"), str) else ""
    if payload.get("error_type") == "permission_denied":
        # 权限不足由步骤状态说明，不生成知识条目，也不假装未命中。
        return {"status": "unknown", "query": query, "docs": [], "warnings": ["当前账号无权检索该制度"]}
    if payload.get("status") in {"unavailable", "error"}:
        # 服务不可用与「检索无命中」是两回事，回答里要分别说明。
        return {"status": "unavailable", "query": query, "docs": []}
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
        "query": query,
        "docs": docs,
        "warnings": _conflict_warnings(data.get("conflicts") or []),
    }


@register_artifact_extractor(LIST_TOOL)
def _catalog_artifact(payload: dict) -> list[Artifact]:
    """文档清单一律以表格呈现：用户直接看到全部可读制度，正文只做结论概述。"""
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    rows = [item for item in data.get("documents") or [] if isinstance(item, dict)][:50]
    if not rows:
        return []
    keys = ("title", "category", "doc_no", "version_label", "effective_date", "status")
    labels = ("制度名称", "类别", "文号", "版本", "生效日期", "状态")
    return [
        Artifact.build(
            artifact_type="table",
            title="制度文档清单",
            status="verified",
            data={
                "columns": [{"key": key, "label": label} for key, label in zip(keys, labels, strict=True)],
                "rows": [{key: str(row.get(key) or "") for key in keys} for row in rows],
                "total_count": max(int(data.get("total") or 0), len(rows)),
            },
        )
    ]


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


# 文件清单/文档目录类问法：固定走清单工具，避免模型在检索与清单之间摇摆。
KNOWLEDGE_CATALOG = re.compile(
    r"(知识库|制度库|文档库).{0,8}(有哪些|有什么|多少|收录|清单|目录|列表)"
    r"|(制度|文档|文件).{0,4}(清单|目录|列表)"
    r"|(有哪些|列出|查看).{0,8}(制度|文档|文件)(?!.{0,6}(规定|条款|要求|内容|怎么|如何))"
)


def _match_catalog(text: str, history: list[str], context: dict) -> bool:
    # 「有哪些制度规定…」是在问条款内容，不是要清单；页面类问法属导航。
    return "页面" not in text and "界面" not in text and bool(KNOWLEDGE_CATALOG.search(text))


def _decide_catalog(text: str, history: list[str], context: dict) -> IntentDecision:
    return IntentDecision(intent="knowledge", goal="knowledge_catalog", tools=[LIST_TOOL])


def register_knowledge_agent() -> None:
    """知识检索与文档清单归属独立智能体：口径与业务数据分开，便于单独授权与追踪。"""
    KNOWLEDGE_TOOLS.update({KNOWLEDGE_TOOL, LIST_TOOL})
    register_business_rule("knowledge_catalog", _match_catalog, _decide_catalog)
    if AGENT_REGISTRY.get(KNOWLEDGE_AGENT) is not None:
        return
    register_agent(
        KNOWLEDGE_AGENT,
        title="智识",
        description="现行制度、口径、条款原文检索与文档清单；只回答有原文支持的部分。",
        tools=frozenset({KNOWLEDGE_TOOL, LIST_TOOL}),
        skills=frozenset({"knowledge-query"}),
        required_permissions=frozenset({"module_ai:rag:query"}),
    )


register_knowledge_agent()
