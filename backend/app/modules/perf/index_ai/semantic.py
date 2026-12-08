"""指标语义检索：复用 RAG 的 pgvector 存储，不新建向量表。

指标目录以一篇稳定文档写入 ``ai_vector_chunk``（tenant=perf_index），
每个指标块首尾都带 ``[INDEX:id]`` 标记，命中后按标记回查指标库。
向量服务不可用或嵌入失败时只降级为关键词检索，不影响推荐主流程。
"""

from __future__ import annotations

import asyncio
import re
from hashlib import sha256
from time import monotonic

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.database import async_db_session, release_db_session
from app.core.logger import logger
from app.modules.ai.rag.chunker import lexical_embedding
from app.modules.ai.rag.embedding import embed_texts
from app.modules.ai.rag.model import VectorChunkModel
from app.modules.ai.rag.store import VectorStore
from app.modules.perf.index.constants import normalize_index_type
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.index.schema import IndexDuplicateItem

INDEX_TENANT = "perf_index"
CATALOG_PREFIX = "perf-index:"
_INDEX_MARKER = re.compile(r"\[INDEX:(\d+)\]")
_CACHE_TTL_SECONDS = 300


def duplicate_threshold() -> float:
    """语义查重阈值：低于该值只作为相似候选，不报“疑似重复”。

    取自 ``settings.INDEX_SEMANTIC_DUPLICATE_THRESHOLD``；未用人工标注样本校准，
    因此只作为辅助建议，不替代精确同名等强制校验。
    """
    return settings.INDEX_SEMANTIC_DUPLICATE_THRESHOLD



def _enabled() -> bool:
    return settings.VECTOR_STORE_ENABLE and settings.DATABASE_TYPE == "postgres"


def enabled() -> bool:
    """向量检索是否可用；健康度据此区分「无重复」与「重复性未评估」。"""
    return _enabled()


class IndexSemanticCatalog:
    """指标目录的向量化、检索与查重入口。"""

    _cache: tuple[str, float] | None = None
    _sync_lock = asyncio.Lock()

    @classmethod
    def invalidate(cls) -> None:
        cls._cache = None

    @classmethod
    def catalog_text(cls, rows: list[IndexLibraryModel]) -> str:
        blocks: list[str] = []
        for row in rows:
            block = "\n".join(
                [
                    f"[INDEX:{row.id}]",
                    f"名称：{row.name}",
                    f"编号：{row.code or ''}",
                    f"类型：{normalize_index_type(row.index_type)} / 分类：{row.category}",
                    f"属性：{row.attribute or ''}",
                    f"定义：{row.definition or ''}",
                    f"目标参考：{row.target_ref or ''}",
                    f"适用组织：{row.depts or '通用'}",
                    f"[INDEX:{row.id}]",
                ]
            )
            blocks.append(block)
        return "\n\n".join(blocks)

    @classmethod
    async def ensure_synced(cls, db: AsyncSession) -> bool:
        """按指标增量同步目录：只重建新增/变更指标，删除已下线指标。

        目录写入使用独立短会话，不占用请求连接；进程内串行、数据库咨询锁防止
        多实例重复全量重建。调用方传入的 ``db`` 仅用于兼容签名。
        """
        if not _enabled():
            return False
        async with cls._sync_lock:
            return await cls._sync()

    @classmethod
    async def _sync(cls) -> bool:
        # 新鲜期内直接命中，避免每次 AI 请求都全量读取指标目录计算摘要。
        if cls._cache and monotonic() - cls._cache[1] < _CACHE_TTL_SECONDS:
            return True
        try:
            async with async_db_session() as db, db.begin():
                rows = list(
                    (
                        await db.scalars(
                            select(IndexLibraryModel)
                            .where(
                                IndexLibraryModel.is_deleted.is_(False),
                                IndexLibraryModel.status == 0,
                            )
                            .order_by(IndexLibraryModel.id)
                        )
                    ).all()
                )
                if not rows:
                    return False
                documents: dict[str, tuple[str, str]] = {}
                for row in rows:
                    name = f"{CATALOG_PREFIX}{row.id}"
                    content = cls.catalog_text([row])
                    documents[name] = (content, sha256(content.encode("utf-8")).hexdigest()[:16])
                digest = sha256(
                    "\n".join(f"{name}\n{content}" for name, (content, _) in documents.items()).encode("utf-8")
                ).hexdigest()
                if cls._cache and cls._cache[0] == digest:
                    # 目录未变：仅刷新新鲜期，不做任何向量读写。
                    cls._cache = (digest, monotonic())
                    return True
                # 咨询锁随事务释放：另一个实例正在同步时直接复用已有向量。
                locked = await db.scalar(
                    text("SELECT pg_try_advisory_xact_lock(hashtext(:key))"),
                    {"key": f"{INDEX_TENANT}:catalog-sync"},
                )
                if not locked:
                    return True
                existing = dict(
                    (
                        await db.execute(
                            select(VectorChunkModel.filename, VectorChunkModel.chunk_id).where(
                                VectorChunkModel.tenant_id == INDEX_TENANT,
                                or_(
                                    VectorChunkModel.filename.like(f"{CATALOG_PREFIX}%"),
                                    VectorChunkModel.filename == "perf-index-catalog",
                                ),
                            )
                        )
                    ).all()
                )
                stale = [
                    (name, content, version)
                    for name, (content, version) in documents.items()
                    if existing.get(name) != f"{name}@{version}"
                ]
                removed = [name for name in existing if name not in documents]
                vectors = await embed_texts([content for _, content, _ in stale]) if stale else []
                for (name, content, version), vector in zip(stale, vectors, strict=True):
                    await VectorStore.replace_document(
                        db,
                        tenant_id=INDEX_TENANT,
                        filename=name,
                        children=[
                            {
                                "chunk_id": f"{name}@{version}",
                                "text": content,
                                "filename": name,
                                "file_type": "index_catalog",
                                "page_number": None,
                                "parent_chunk_id": "",
                                "chunk_level": 1,
                                "dense_embedding": vector,
                                "sparse_embedding": lexical_embedding(content),
                            }
                        ],
                        parents=[],
                    )
                for name in removed:
                    await VectorStore.delete_document(db, tenant_id=INDEX_TENANT, filename=name)
        except Exception as exc:
            logger.warning(f"指标目录向量化失败 错误类型={type(exc).__name__} 错误={str(exc)[:200]}")
            return False
        cls._cache = (digest, monotonic())
        return True

    @classmethod
    async def search_dense(cls, db: AsyncSession, query: str, *, top_k: int = 10) -> list[tuple[int, float]]:
        """稠密检索，返回 (指标ID, 余弦相似度)；同一指标取最高分。"""
        text = query.strip()
        if not text or not await cls.ensure_synced(db):
            return []
        try:
            await release_db_session(db)
            vector = (await embed_texts([text]))[0]
            hits = await VectorStore.dense_search(
                db, tenant_id=INDEX_TENANT, dense=vector, top_k=max(top_k * 3, 10)
            )
        except Exception as exc:
            logger.warning(f"指标语义检索失败 错误类型={type(exc).__name__}")
            return []
        scores: dict[int, float] = {}
        for hit in hits:
            ids = {int(value) for value in _INDEX_MARKER.findall(str(hit.get("text") or ""))}
            for index_id in ids:
                scores[index_id] = max(scores.get(index_id, 0.0), float(hit.get("score") or 0.0))
        return sorted(scores.items(), key=lambda item: -item[1])[:top_k]

    @classmethod
    async def semantic_duplicates(
        cls,
        db: AsyncSession,
        query: str,
        *,
        top_k: int = 5,
        threshold: float | None = None,
    ) -> list[IndexDuplicateItem]:
        """语义查重；同名精确匹配由调用方负责，这里只返回相似指标。"""
        floor = duplicate_threshold() if threshold is None else threshold
        matched = [
            (index_id, score)
            for index_id, score in await cls.search_dense(db, query, top_k=top_k)
            if score >= floor
        ]
        if not matched:
            return []
        rows = list(
            (
                await db.scalars(
                    select(IndexLibraryModel).where(
                        IndexLibraryModel.id.in_([index_id for index_id, _ in matched]),
                        IndexLibraryModel.is_deleted.is_(False),
                        IndexLibraryModel.status == 0,
                    )
                )
            ).all()
        )
        by_id = {row.id: row for row in rows}
        result: list[IndexDuplicateItem] = []
        for index_id, score in matched:
            row = by_id.get(index_id)
            if row is None:
                continue
            result.append(
                IndexDuplicateItem(
                    id=row.id,
                    uuid=row.uuid,
                    name=row.name,
                    code=row.code,
                    index_type=normalize_index_type(row.index_type),
                    definition=row.definition,
                    status=row.status,
                    version=row.version,
                    similarity=round(score, 4),
                    match_type="semantic",
                )
            )
        return result
