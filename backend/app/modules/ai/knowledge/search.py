"""制度检索：权限过滤 → 关键词召回 →（可选）向量召回 → RRF 融合 → 原文引用。

设计取舍：
- 权限在 SQL 层生效：先把可见文档解析成 ID 集合，条款按 ``document_id``、向量按来源键
  （知识库用文档 ID 作为来源键）收窄候选，未授权文档既不会进入召回结果，也不会进入模型上下文。
- 关键词是主路径，向量是增强：Embedding 服务未配置、超时或关闭向量检索时自动降级为
  关键词检索，只记录降级原因，不影响回答。
- 单次检索的候选条款数、返回条数与注入字符数都有上限，避免把整库塞进上下文。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.ai.knowledge.access import KnowledgeAccess, visible_documents
from app.modules.ai.knowledge.chunker import keyword_prefilter, knowledge_terms
from app.modules.ai.knowledge.model import KnowledgeClauseModel, KnowledgeDocumentModel
from app.modules.ai.rag.store import VectorStore


@dataclass
class KnowledgeHit:
    """一条可引用的制度原文：文件名、条款号、页码与版本都可回溯。"""

    document_id: str
    clause_id: str
    title: str
    filename: str
    category: str
    version_label: str
    effective_date: str
    clause_no: str
    section_path: str
    page_number: int
    location: str
    text: str
    score: float
    indexed_at: str = ""


def _document_meta(row: KnowledgeDocumentModel) -> dict[str, Any]:
    return {
        "title": row.title or row.filename,
        "filename": row.filename,
        "category": row.category,
        "version_label": row.version_label,
        "effective_date": row.effective_date.isoformat() if row.effective_date else "",
        "indexed_at": row.indexed_at.isoformat() if row.indexed_at else "",
    }


def _hit(clause: dict, document: KnowledgeDocumentModel, score: float) -> KnowledgeHit:
    meta = _document_meta(document)
    return KnowledgeHit(
        document_id=clause["document_id"],
        clause_id=clause["clause_id"],
        title=meta["title"],
        filename=meta["filename"],
        category=meta["category"],
        version_label=meta["version_label"],
        effective_date=meta["effective_date"],
        clause_no=clause["clause_no"],
        section_path=clause["section_path"],
        page_number=clause["page_number"],
        location=clause["location"],
        text=clause["text"],
        score=round(score, 6),
        indexed_at=meta["indexed_at"],
    )


def _score(terms: dict[str, float], clause_terms: dict) -> float:
    """词项加权重合度：查询词项在条款中出现的比例，按查询权重归一。"""
    if not terms or not clause_terms:
        return 0.0
    matched = sum(weight for term, weight in terms.items() if term in clause_terms)
    return matched


CLAUSE_COLUMNS = (
    KnowledgeClauseModel.clause_id,
    KnowledgeClauseModel.document_id,
    KnowledgeClauseModel.seq,
    KnowledgeClauseModel.clause_no,
    KnowledgeClauseModel.section_path,
    KnowledgeClauseModel.page_number,
    KnowledgeClauseModel.location,
    KnowledgeClauseModel.text,
    KnowledgeClauseModel.terms,
)


async def _keyword_hits(
    db: AsyncSession,
    *,
    document_ids: list[str],
    terms: dict[str, float],
    limit: int,
) -> list[dict]:
    """只取打分与引用需要的列：整行 ORM 会把正文、词项与治理字段全部水化一遍。"""
    tokens = keyword_prefilter(terms)
    if not tokens:
        return []
    statement = (
        select(*CLAUSE_COLUMNS)
        .where(
            KnowledgeClauseModel.is_deleted.is_(False),
            KnowledgeClauseModel.document_id.in_(document_ids),
            or_(*(KnowledgeClauseModel.keywords.like(f"%{token}%") for token in tokens)),
        )
        .limit(max(1, settings.KNOWLEDGE_CANDIDATE_LIMIT))
    )
    scored = []
    for row in (await db.execute(statement)).mappings():
        score = _score(terms, row["terms"] or {})
        if score > 0:
            scored.append(({**row, "score": score}, score))
    scored.sort(key=lambda item: (-item[1], item[0]["seq"]))
    return [item[0] for item in scored[: max(1, limit)]]


async def _load_clauses(db: AsyncSession, clause_ids: list[str]) -> dict[str, dict]:
    if not clause_ids:
        return {}
    statement = select(*CLAUSE_COLUMNS).where(
        KnowledgeClauseModel.is_deleted.is_(False),
        KnowledgeClauseModel.clause_id.in_(clause_ids),
    )
    return {row["clause_id"]: dict(row) for row in (await db.execute(statement)).mappings()}


async def _vector_hits(
    db: AsyncSession, *, document_ids: list[str], query: str, limit: int
) -> tuple[list[dict], str]:
    """稠密召回；任何不可用（未启用/未配置/超时）都返回降级原因而不是抛错。"""
    if not settings.KNOWLEDGE_VECTOR_ENABLE:
        return [], "vector_disabled"
    if not settings.VECTOR_STORE_ENABLE or settings.DATABASE_TYPE != "postgres":
        return [], "vector_store_unavailable"
    try:
        from app.modules.ai.rag.embedding import embed_texts

        vector = (await embed_texts([query]))[0]
        # 知识库向量按 document_id 作为来源键写入，这里直接用可见文档 ID 做权限过滤。
        hits = await VectorStore.dense_search(
            db,
            tenant_id=settings.KNOWLEDGE_TENANT_ID,
            dense=vector,
            top_k=max(1, limit),
            source_keys=document_ids,
        )
    except Exception as exc:  # noqa: BLE001 - 向量不可用时降级为关键词
        logger.warning(f"制度向量检索不可用，已降级为关键词 错误类型={type(exc).__name__}")
        return [], f"degraded:{type(exc).__name__}"
    return hits, ""


async def search_knowledge(
    db: AsyncSession,
    access: KnowledgeAccess,
    query: str,
    *,
    top_k: int | None = None,
    categories: list[str] | None = None,
    document_ids: list[str] | None = None,
) -> dict[str, Any]:
    """按当前身份检索现行制度，返回可直接引用的原文片段。"""
    if not settings.KNOWLEDGE_ENABLE:
        raise CustomException(msg="制度知识库未启用：请设置 KNOWLEDGE_ENABLE=True")
    text = (query or "").strip()
    limit = max(1, min(top_k or settings.KNOWLEDGE_TOP_K, 20))
    trace: dict[str, Any] = {"query": text, "vector_used": False, "degraded": ""}
    if not text:
        return {"hits": [], "sources": [], "conflicts": [], "trace": {**trace, "reason": "empty_query"}}

    documents = await visible_documents(db, access)
    if categories:
        wanted = set(categories)
        documents = [row for row in documents if row.category in wanted]
    if document_ids:
        wanted_ids = set(document_ids)
        documents = [row for row in documents if row.document_id in wanted_ids]
    trace["documents"] = len(documents)
    if not documents:
        return {"hits": [], "sources": [], "conflicts": [], "trace": {**trace, "reason": "no_visible_document"}}

    by_id = {row.document_id: row for row in documents}
    ids = list(by_id)
    terms = knowledge_terms(text)
    keyword = await _keyword_hits(db, document_ids=ids, terms=terms, limit=limit * 2)
    dense, degraded = await _vector_hits(db, document_ids=ids, query=text, limit=limit * 2)
    trace["degraded"] = degraded
    trace["vector_used"] = bool(dense)

    clauses = {row["clause_id"]: row for row in keyword}
    scores: dict[str, float] = {row["clause_id"]: row["score"] for row in keyword}
    if dense:
        # RRF 按名次融合两路结果，避免稠密分数与词项分数直接比较。
        merged = VectorStore._merge(
            dense,
            [{"chunk_id": clause_id, "score": score} for clause_id, score in scores.items()],
            top_k=limit * 2,
        )
        scores = {item["chunk_id"]: float(item["score"]) for item in merged}
        missing = [clause_id for clause_id in scores if clause_id not in clauses]
        clauses.update(await _load_clauses(db, missing))

    if not scores:
        return {"hits": [], "sources": [], "conflicts": [], "trace": {**trace, "reason": "no_match"}}

    hits: list[KnowledgeHit] = []
    used = 0
    for clause_id, score in sorted(scores.items(), key=lambda item: -item[1]):
        clause = clauses.get(clause_id)
        document = by_id.get(clause["document_id"]) if clause else None
        if clause is None or document is None:
            continue
        if hits and used + len(clause["text"]) > settings.KNOWLEDGE_CONTEXT_MAX_CHARS:
            break
        used += len(clause["text"])
        hits.append(_hit(clause, document, score))
        if len(hits) >= limit:
            break

    conflicts = _conflicts(hits, by_id)
    trace.update(matched=len(scores), returned=len(hits), tokens=max(0, used // 2))
    return {
        "hits": [asdict(hit) for hit in hits],
        "sources": sorted({hit.filename for hit in hits}),
        "conflicts": conflicts,
        "trace": trace,
    }


def _conflicts(hits: list[KnowledgeHit], documents: dict[str, KnowledgeDocumentModel]) -> list[dict]:
    """同一类别出现多份现行制度时提示版本与适用范围，由回答侧明确告知用户。"""
    grouped: dict[str, set[str]] = {}
    for hit in hits:
        grouped.setdefault(hit.category, set()).add(hit.document_id)
    conflicts = []
    for category, doc_ids in grouped.items():
        if len(doc_ids) < 2:
            continue
        conflicts.append(
            {
                "category": category,
                "documents": [
                    {
                        "document_id": document_id,
                        "title": documents[document_id].title or documents[document_id].filename,
                        "version_label": documents[document_id].version_label,
                        "effective_date": documents[document_id].effective_date.isoformat()
                        if documents[document_id].effective_date
                        else "",
                        "scope_type": documents[document_id].scope_type,
                    }
                    for document_id in sorted(doc_ids)
                ],
            }
        )
    return conflicts
