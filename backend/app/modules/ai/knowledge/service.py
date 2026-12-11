"""制度知识库服务：文档登记、解析入库、版本治理与清单查询。

入库分三段，每段用短会话，解析与嵌入期间不占用数据库连接：
1. 读文档登记 → 线程池解析（不连库）；
2. 写条款（一次事务内整篇替换）；
3. 需要向量时批量嵌入后原子替换向量；失败只降级为关键词检索，不丢条款。

版本治理只有一条规则：同类别同文号只保留一份现行制度，其余置为「已被替代」，
检索只认现行有效，因此旧版本不会混进现行制度的回答。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.ai.knowledge.access import KnowledgeAccess
from app.modules.ai.knowledge.chunker import build_clauses, index_fingerprint, knowledge_terms
from app.modules.ai.knowledge.model import (
    INDEX_VERSION,
    PARSE_FAILED,
    PARSE_INDEXED,
    PARSE_PENDING,
    PARSE_RUNNING,
    SCOPE_ORG,
    SENSITIVITY_RESTRICTED,
    STATUS_EFFECTIVE,
    STATUS_SUPERSEDED,
    KnowledgeClauseModel,
    KnowledgeDocumentModel,
)
from app.modules.ai.knowledge.parser import DocumentError, assert_upload_path, parse_document_async, save_upload
from app.modules.ai.knowledge.search import search_knowledge
from app.modules.ai.rag.store import VectorStore

AUDIT_LIMIT = 50


def _now() -> datetime:
    return datetime.now(UTC)


def _file_ready(path: str) -> bool:
    """原始文件仍在上传目录内才可复用；目录切换或文件被清理时必须重新落盘。"""
    try:
        assert_upload_path(path)
    except DocumentError:
        return False
    return True


def _audit(row: KnowledgeDocumentModel, action: str, *, user_id: int, detail: str = "") -> None:
    row.audit = [*(row.audit or []), {"action": action, "by": user_id, "at": _now().isoformat(), "detail": detail}][
        -AUDIT_LIMIT:
    ]


class KnowledgeService:
    """面向接口层的知识库服务；身份只来自当前登录用户。"""

    def __init__(self, access: KnowledgeAccess, db: AsyncSession) -> None:
        self.access = access
        self.db = db

    # ── 查询 ──

    async def list_documents(self, *, category: str = "", status: str = "", keyword: str = "") -> list[dict]:
        statement = select(KnowledgeDocumentModel).where(
            KnowledgeDocumentModel.is_deleted.is_(False),
            KnowledgeDocumentModel.tenant_id == settings.KNOWLEDGE_TENANT_ID,
        )
        if category:
            statement = statement.where(KnowledgeDocumentModel.category == category)
        if status:
            statement = statement.where(KnowledgeDocumentModel.status == status)
        if keyword:
            statement = statement.where(
                or_(
                    KnowledgeDocumentModel.title.icontains(keyword, autoescape=True),
                    KnowledgeDocumentModel.filename.icontains(keyword, autoescape=True),
                    KnowledgeDocumentModel.doc_no.icontains(keyword, autoescape=True),
                )
            )
        rows = list(
            (await self.db.scalars(statement.order_by(KnowledgeDocumentModel.updated_time.desc()).limit(200))).all()
        )
        # 非管理员只能看到自己上传的，以及按范围/权限可见的现行制度。
        visible = rows if self.access.is_admin else [row for row in rows if self.access.visible(row)]
        own = [] if self.access.is_admin else [row for row in rows if row.created_by == self.access.user_id]
        merged = {row.document_id: row for row in [*visible, *own]}
        return [self._dump(row) for row in merged.values()]

    async def get_document(self, document_id: str) -> dict:
        row = await self._readable(document_id)
        return self._dump(row)

    async def clauses(self, document_id: str, *, page: int = 1, size: int = 30) -> dict:
        await self._readable(document_id)
        offset = max(0, (page - 1) * size)
        rows = list(
            (
                await self.db.scalars(
                    select(KnowledgeClauseModel)
                    .where(
                        KnowledgeClauseModel.document_id == document_id,
                        KnowledgeClauseModel.is_deleted.is_(False),
                    )
                    .order_by(KnowledgeClauseModel.seq)
                    .offset(offset)
                    .limit(size)
                )
            ).all()
        )
        return {
            "items": [
                {
                    "clause_id": row.clause_id,
                    "seq": row.seq,
                    "clause_no": row.clause_no,
                    "section_path": row.section_path,
                    "page_number": row.page_number,
                    "location": row.location,
                    "text": row.text,
                }
                for row in rows
            ],
            "total": await self._clause_total(document_id),
        }

    async def search(self, query: str, *, top_k: int | None = None, category: str = "") -> dict:
        return await search_knowledge(
            self.db,
            self.access,
            query,
            top_k=top_k,
            categories=[category] if category else None,
        )

    # ── 治理 ──

    def _apply(self, row: KnowledgeDocumentModel, payload: dict) -> None:
        """把调用方显式给出的字段写到文档上；未给出的字段保持原值。"""
        # 标题为空表示「沿用文件名」，不能把已有标题清成空串。
        if payload.get("title"):
            row.title = payload["title"]
        for field in (
            "category",
            "doc_no",
            "version_label",
            "effective_date",
            "expiry_date",
            "sensitivity",
            "supersedes",
        ):
            if payload.get(field) is not None:
                setattr(row, field, payload[field])
        if payload.get("scope_type") is not None:
            row.scope_type = payload["scope_type"]
        if payload.get("scope_ids") is not None:
            row.scope_ids = list(payload["scope_ids"])
        if payload.get("required_permissions") is not None:
            row.required_permissions = list(payload["required_permissions"])
        if payload.get("is_current") is not None:
            row.is_current = bool(payload["is_current"])
        if payload.get("status") is not None:
            row.status = payload["status"]
        # 生效即现行：上传时只要给了 effective 且没显式否定，就进入现行制度集合。
        if row.status == STATUS_EFFECTIVE and payload.get("is_current") is None:
            row.is_current = True

    async def register(self, payload: dict, *, storage: dict[str, Any], publish_new: bool = False) -> KnowledgeDocumentModel:
        """登记文档（不解析）；相同内容已登记且当前身份可管理时复用，不重复占算力。"""
        existing = await self._by_hash(storage["file_hash"])
        if existing is not None:
            self._apply(existing, payload)
            if not _file_ready(existing.storage_path):
                # 原始文件可能已被清理：内容一致就用本次落盘路径，条款仍在则无需重建。
                existing.storage_path = storage["path"]
                existing.file_size = storage["file_size"]
                if existing.parse_status != PARSE_INDEXED:
                    existing.parse_status = PARSE_PENDING
            _audit(existing, "reuse", user_id=self.access.user_id, detail="相同内容已入库")
            await self.db.flush()
            if existing.status == STATUS_EFFECTIVE:
                await self._supersede_previous(existing)
            return existing
        if publish_new and "status" not in payload:
            payload = {**payload, "status": STATUS_EFFECTIVE}
        row = KnowledgeDocumentModel(
            document_id=str(uuid4()),
            tenant_id=settings.KNOWLEDGE_TENANT_ID,
            title=(payload.get("title") or storage["file_name"])[:255],
            filename=storage["file_name"],
            file_type=storage["file_type"],
            file_hash=storage["file_hash"],
            file_size=storage["file_size"],
            storage_path=storage["path"],
            category="other",
            status="draft",
            scope_type=SCOPE_ORG,
            sensitivity="internal",
            parse_status=PARSE_PENDING,
            created_by=self.access.user_id,
        )
        self._apply(row, payload)
        _audit(row, "upload", user_id=self.access.user_id, detail=storage["file_name"])
        self.db.add(row)
        await self.db.flush()
        if row.status == STATUS_EFFECTIVE:
            await self._supersede_previous(row)
        return row

    async def update_document(self, document_id: str, payload: dict) -> dict:
        row = await self._readable(document_id, manage=True)
        before = self._dump(row)
        self._apply(row, payload)
        # 生效或设回现行版本时按文号收回旧版本，避免两份制度同时被当作现行制度。
        if row.status == STATUS_EFFECTIVE and row.is_current and (payload.get("status") or payload.get("is_current") is not None):
            await self._supersede_previous(row)
        _audit(row, "update", user_id=self.access.user_id, detail=f"{before.get('status')} -> {row.status}")
        await self.db.flush()
        return self._dump(row)

    async def delete_document(self, document_id: str) -> dict:
        row = await self._readable(document_id, manage=True)
        row.is_deleted = True
        row.deleted_time = _now()
        _audit(row, "delete", user_id=self.access.user_id)
        await self.db.execute(
            delete(KnowledgeClauseModel).where(KnowledgeClauseModel.document_id == document_id)
        )
        await self.db.flush()
        await self._drop_vectors(document_id)
        return {"document_id": document_id, "deleted": True}

    async def reindex(self, document_id: str) -> dict:
        row = await self._readable(document_id, manage=True)
        return await index_document(row.document_id, force=True)

    # ── 内部 ──

    async def _readable(self, document_id: str, *, manage: bool = False) -> KnowledgeDocumentModel:
        row = await self.db.scalar(
            select(KnowledgeDocumentModel).where(
                KnowledgeDocumentModel.document_id == document_id,
                KnowledgeDocumentModel.is_deleted.is_(False),
            )
        )
        if row is None:
            raise CustomException(msg="制度文档不存在")
        if self.access.is_admin:
            return row
        if manage and row.created_by != self.access.user_id and not self.access.visible(row):
            raise CustomException(msg="无权管理该制度文档")
        if not manage and not (self.access.visible(row) or row.created_by == self.access.user_id):
            raise CustomException(msg="无权访问该制度文档")
        return row

    async def _by_hash(self, file_hash: str) -> KnowledgeDocumentModel | None:
        """同内容复用只针对当前身份能管理的文档，避免把别人的制度并到自己的登记上。"""
        rows = list(
            (
                await self.db.scalars(
                    select(KnowledgeDocumentModel)
                    .where(
                        KnowledgeDocumentModel.tenant_id == settings.KNOWLEDGE_TENANT_ID,
                        KnowledgeDocumentModel.file_hash == file_hash,
                        KnowledgeDocumentModel.is_deleted.is_(False),
                    )
                    .order_by(KnowledgeDocumentModel.updated_time.desc())
                    .limit(20)
                )
            ).all()
        )
        for row in rows:
            if self.access.is_admin or row.created_by == self.access.user_id or self.access.visible(row):
                return row
        return None

    async def _clause_total(self, document_id: str) -> int:
        return int(
            await self.db.scalar(
                select(func.count()).select_from(KnowledgeClauseModel).where(
                    KnowledgeClauseModel.document_id == document_id,
                    KnowledgeClauseModel.is_deleted.is_(False),
                )
            )
            or 0
        )

    async def _supersede_previous(self, row: KnowledgeDocumentModel) -> None:
        """同类别同文号的旧版本置为已替代；没有文号时按显式 supersedes 处理。"""
        conditions = [
            KnowledgeDocumentModel.document_id != row.document_id,
            KnowledgeDocumentModel.is_deleted.is_(False),
            KnowledgeDocumentModel.status == STATUS_EFFECTIVE,
            KnowledgeDocumentModel.is_current.is_(True),
        ]
        if row.doc_no:
            conditions += [
                KnowledgeDocumentModel.category == row.category,
                KnowledgeDocumentModel.doc_no == row.doc_no,
            ]
        elif row.supersedes:
            conditions.append(KnowledgeDocumentModel.document_id == row.supersedes)
        else:
            return
        previous = list((await self.db.scalars(select(KnowledgeDocumentModel).where(*conditions))).all())
        for old in previous:
            old.status = STATUS_SUPERSEDED
            old.is_current = False
            old.superseded_by = row.document_id
            _audit(old, "superseded", user_id=self.access.user_id, detail=row.document_id)
        if previous:
            await self.db.flush()

    async def _drop_vectors(self, document_id: str) -> None:
        await _drop_vectors(document_id)

    @staticmethod
    def _dump(row: KnowledgeDocumentModel) -> dict:
        return {
            "document_id": row.document_id,
            "title": row.title,
            "filename": row.filename,
            "file_type": row.file_type,
            "file_size": row.file_size,
            "category": row.category,
            "doc_no": row.doc_no,
            "version_label": row.version_label,
            "effective_date": row.effective_date.isoformat() if row.effective_date else "",
            "expiry_date": row.expiry_date.isoformat() if row.expiry_date else "",
            "status": row.status,
            "is_current": row.is_current,
            "scope_type": row.scope_type,
            "scope_ids": list(row.scope_ids or []),
            "required_permissions": list(row.required_permissions or []),
            "sensitivity": row.sensitivity,
            "parse_status": row.parse_status,
            "parse_error": row.parse_error,
            "parse_warnings": list(row.parse_warnings or []),
            "parser": row.parser,
            "page_count": row.page_count,
            "clause_count": row.clause_count,
            "char_count": row.char_count,
            "vector_indexed": row.vector_indexed,
            "index_version": row.index_version,
            "indexed_at": row.indexed_at.isoformat() if row.indexed_at else "",
            "supersedes": row.supersedes,
            "superseded_by": row.superseded_by,
            "created_by": row.created_by,
            "audit": list(row.audit or []),
            "created_time": row.created_time.isoformat() if row.created_time else "",
            "updated_time": row.updated_time.isoformat() if row.updated_time else "",
        }


# ─────────────────────────── 入库 ───────────────────────────


async def _drop_vectors(document_id: str) -> None:
    """清掉某份制度的稠密向量；未启用向量检索时不做任何事。"""
    if not (settings.VECTOR_STORE_ENABLE and settings.DATABASE_TYPE == "postgres"):
        return
    try:
        async with async_db_session() as db, db.begin():
            await VectorStore.delete_document(db, tenant_id=settings.KNOWLEDGE_TENANT_ID, filename=document_id)
    except Exception as exc:  # noqa: BLE001 - 向量清理失败不阻断文档删除
        logger.warning(f"制度向量清理失败 错误类型={type(exc).__name__}")


async def index_document(document_id: str, *, force: bool = False) -> dict[str, Any]:
    """解析并写入条款；需要且允许时再建向量。全程不改动业务数据。"""
    async with async_db_session() as db, db.begin():
        row = await db.scalar(
            select(KnowledgeDocumentModel).where(
                KnowledgeDocumentModel.document_id == document_id,
                KnowledgeDocumentModel.is_deleted.is_(False),
            )
        )
        if row is None:
            raise CustomException(msg="制度文档不存在")
        if not row.storage_path:
            raise CustomException(msg="制度文档缺少原始文件，无法解析")
        # 这里只读不改状态：跳过判断需要解析后的索引指纹，提前置 running 会掩盖「无需重建」。
        path, sensitivity = row.storage_path, row.sensitivity

    try:
        parsed = await parse_document_async(
            path,
            max_pages=settings.KNOWLEDGE_DOC_MAX_PAGES,
            parser=settings.KNOWLEDGE_DOC_PARSER,
            timeout=settings.KNOWLEDGE_DOC_TIMEOUT_SECONDS,
        )
        clauses = build_clauses(parsed, document_id=document_id)
        if not clauses:
            raise DocumentError(msg="未提取到可检索正文；扫描件请先做 OCR，或改用可复制文本的文件")
    except Exception as exc:
        message = getattr(exc, "msg", "") or str(exc) or type(exc).__name__
        async with async_db_session() as db, db.begin():
            row = await db.scalar(
                select(KnowledgeDocumentModel).where(KnowledgeDocumentModel.document_id == document_id)
            )
            if row is not None:
                row.parse_status = PARSE_FAILED
                row.parse_error = message[:500]
                _audit(row, "index_failed", user_id=row.created_by, detail=message[:200])
                await db.flush()
        raise CustomException(msg=f"制度文档解析失败：{message}") from exc

    fingerprint = index_fingerprint(clauses, INDEX_VERSION)
    async with async_db_session() as db, db.begin():
        row = await db.scalar(
            select(KnowledgeDocumentModel).where(KnowledgeDocumentModel.document_id == document_id)
        )
        if row is None:
            raise CustomException(msg="制度文档不存在")
        if not force and row.parse_status == PARSE_INDEXED and row.index_version == fingerprint:
            return {"document_id": document_id, "skipped": True, "clauses": row.clause_count}
        row.parse_status = PARSE_RUNNING
        row.parse_error = ""
        await db.execute(delete(KnowledgeClauseModel).where(KnowledgeClauseModel.document_id == document_id))
        for clause in clauses:
            terms = knowledge_terms(clause.text)
            db.add(
                KnowledgeClauseModel(
                    clause_id=clause.clause_id,
                    document_id=document_id,
                    tenant_id=settings.KNOWLEDGE_TENANT_ID,
                    seq=clause.seq,
                    page_number=clause.page_number,
                    location=clause.location[:255],
                    section_path=clause.section_path,
                    clause_no=clause.clause_no,
                    text=clause.text,
                    keywords=" ".join(terms),
                    terms=terms,
                    char_count=len(clause.text),
                )
            )
        row.parse_status = PARSE_INDEXED
        row.parser = parsed.parser
        row.page_count = max((clause.page_number for clause in clauses), default=0)
        row.clause_count = len(clauses)
        row.char_count = sum(len(clause.text) for clause in clauses)
        row.parse_warnings = list(parsed.warnings)
        row.index_version = fingerprint
        row.indexed_at = _now()
        row.vector_indexed = False
        _audit(row, "indexed", user_id=row.created_by, detail=f"{len(clauses)} 条")
        await db.flush()

    vector = await _index_vectors(document_id, clauses, sensitivity=sensitivity)
    return {
        "document_id": document_id,
        "clauses": len(clauses),
        "warnings": list(parsed.warnings),
        **vector,
    }


async def _index_vectors(document_id: str, clauses: list, *, sensitivity: str) -> dict[str, Any]:
    """批量嵌入并原子替换向量；不可用或敏感时明确降级为关键词检索。"""
    if sensitivity == SENSITIVITY_RESTRICTED and not settings.KNOWLEDGE_EMBEDDING_RESTRICTED:
        return {"vector_indexed": False, "degraded": "restricted_document"}
    if not (settings.KNOWLEDGE_VECTOR_ENABLE and settings.VECTOR_STORE_ENABLE and settings.DATABASE_TYPE == "postgres"):
        return {"vector_indexed": False, "degraded": "vector_unavailable"}
    try:
        from app.modules.ai.rag.embedding import embed_texts

        vectors = await embed_texts([clause.text for clause in clauses])
    except Exception as exc:  # noqa: BLE001 - 向量失败只降级，不丢已入库条款
        logger.warning(f"制度向量化失败，已降级为关键词检索 错误类型={type(exc).__name__}")
        # 条款已整篇替换，旧向量指向已不存在的条款：清掉，避免稠密召回拿到失效片段。
        await _drop_vectors(document_id)
        return {"vector_indexed": False, "degraded": type(exc).__name__}
    rows = [
        {
            "chunk_id": clause.clause_id,
            "text": clause.text,
            "filename": document_id,
            "file_type": "clause",
            "page_number": clause.page_number,
            "parent_chunk_id": "",
            "chunk_level": 3,
            "dense_embedding": vector,
            "sparse_embedding": {},
        }
        for clause, vector in zip(clauses, vectors, strict=True)
    ]
    async with async_db_session() as db, db.begin():
        await VectorStore.replace_document(
            db, tenant_id=settings.KNOWLEDGE_TENANT_ID, filename=document_id, children=rows, parents=[]
        )
        row = await db.scalar(
            select(KnowledgeDocumentModel).where(KnowledgeDocumentModel.document_id == document_id)
        )
        if row is not None:
            row.vector_indexed = True
            await db.flush()
    return {"vector_indexed": True, "degraded": ""}


async def prepare_upload(access: KnowledgeAccess, file, payload: dict, *, publish_new: bool = False) -> dict[str, Any]:
    """保存原始文件并登记文档；解析入库由调用方决定同步执行还是交给持久任务。"""
    storage = await save_upload(file, subdir="knowledge", max_mb=settings.KNOWLEDGE_DOC_MAX_MB)
    async with async_db_session() as db, db.begin():
        row = await KnowledgeService(access, db).register(payload, storage=storage, publish_new=publish_new)
        result = KnowledgeService._dump(row)
    return {**result, "file_size": storage["file_size"]}
