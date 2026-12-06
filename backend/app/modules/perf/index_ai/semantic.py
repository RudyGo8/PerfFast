"""指标语义检索：复用 RAG 的 pgvector 存储，不新建向量表。

指标目录以一篇稳定文档写入 ``ai_vector_chunk``（tenant=perf_index），
每个指标块首尾都带 ``[INDEX:id]`` 标记，命中后按标记回查指标库。
向量服务不可用或嵌入失败时只降级为关键词检索，不影响推荐主流程。
"""

from __future__ import annotations

import re
from hashlib import sha256
from time import monotonic

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.logger import logger
from app.modules.ai.rag.chunker import lexical_embedding
from app.modules.ai.rag.embedding import embed_texts
from app.modules.ai.rag.store import VectorStore
from app.modules.perf.index.constants import normalize_index_type
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.index.schema import IndexDuplicateItem

INDEX_TENANT = "perf_index"
CATALOG_PREFIX = "perf-index:"
_INDEX_MARKER = re.compile(r"\[INDEX:(\d+)\]")
_CACHE_TTL_SECONDS = 300
# 语义查重阈值：低于该值只作为关键词命中，不报“疑似重复”。
SEMANTIC_DUPLICATE_THRESHOLD = 0.72


def _enabled() -> bool:
    return settings.VECTOR_STORE_ENABLE and settings.DATABASE_TYPE == "postgres"


class IndexSemanticCatalog:
    """指标目录的向量化、检索与查重入口。"""

    _cache: tuple[str, float] | None = None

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
        """每个指标写成一个独立文档，保证稠密相似度按指标而不是按目录块计算。"""
        if not _enabled():
            return False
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
        documents = {
            f"{CATALOG_PREFIX}{row.id}": cls.catalog_text([row]) for row in rows
        }
        digest = sha256("\n".join(f"{name}\n{text}" for name, text in documents.items()).encode("utf-8")).hexdigest()
        if cls._cache and cls._cache[0] == digest and monotonic() - cls._cache[1] < _CACHE_TTL_SECONDS:
            return True
        try:
            existing = await VectorStore.document_stats(db, tenant_id=INDEX_TENANT)
            for item in existing:
                filename = str(item.get("filename") or "")
                if filename.startswith(CATALOG_PREFIX) or filename == "perf-index-catalog":
                    await VectorStore.delete_document(db, tenant_id=INDEX_TENANT, filename=filename)
            names = list(documents)
            vectors = await embed_texts([documents[name] for name in names])
            for name, vector in zip(names, vectors, strict=True):
                text = documents[name]
                await VectorStore.replace_document(
                    db,
                    tenant_id=INDEX_TENANT,
                    filename=name,
                    children=[
                        {
                            "chunk_id": name,
                            "text": text,
                            "filename": name,
                            "file_type": "index_catalog",
                            "page_number": None,
                            "parent_chunk_id": "",
                            "chunk_level": 1,
                            "dense_embedding": vector,
                            "sparse_embedding": lexical_embedding(text),
                        }
                    ],
                    parents=[],
                )
        except Exception as exc:
            logger.warning(f"指标目录向量化失败 错误类型={type(exc).__name__}")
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
        threshold: float = SEMANTIC_DUPLICATE_THRESHOLD,
    ) -> list[IndexDuplicateItem]:
        """语义查重；同名精确匹配由调用方负责，这里只返回相似指标。"""
        matched = [
            (index_id, score)
            for index_id, score in await cls.search_dense(db, query, top_k=top_k)
            if score >= threshold
        ]
        if not matched:
            return []
        rows = list(
            (
                await db.scalars(
                    select(IndexLibraryModel).where(
                        IndexLibraryModel.id.in_([index_id for index_id, _ in matched]),
                        IndexLibraryModel.is_deleted.is_(False),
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
