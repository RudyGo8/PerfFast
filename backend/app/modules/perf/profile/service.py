"""个人与部门档案：登记、编辑、附件、失效与检索。

权限口径与制度知识库一致（``KnowledgeAccess``）：个人档案仅本人可见，部门档案限本部门，
管理动作限创建人或管理员；状态、生效日期与有效期都在读取时校验，撤销权限后立即失效。

推荐上下文只读取「当前有效且当前身份可见」的档案，并且只返回命中的字段摘要，
不把整份档案塞进模型上下文。
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.modules.ai.knowledge.access import KnowledgeAccess
from app.modules.ai.knowledge.chunker import knowledge_terms
from app.modules.perf.profile.model import (
    PROFILE_FIELDS,
    PROFILE_INDEX_VERSION,
    SCOPE_DEPT,
    SCOPE_PERSONAL,
    STATUS_ACTIVE,
    STATUS_ARCHIVED,
    ProfileModel,
)
from app.modules.perf.profile.schema import ProfileCreateSchema, ProfileUpdateSchema

AUDIT_LIMIT = 50
RETRIEVE_SCAN_LIMIT = 200
SNIPPET_CHARS = 120


def _now() -> datetime:
    return datetime.now(UTC)


def profile_text(row: ProfileModel) -> str:
    """档案的可检索正文：标题、摘要与已填写的字段拼成一段文本。"""
    parts = [row.title, row.summary]
    parts.extend(str((row.content or {}).get(field) or "") for field in PROFILE_FIELDS)
    return "\n".join(part for part in parts if part)


def _audit(row: ProfileModel, action: str, *, user_id: int, detail: str = "") -> None:
    row.audit = [*(row.audit or []), {"action": action, "by": user_id, "at": _now().isoformat(), "detail": detail}][
        -AUDIT_LIMIT:
    ]


def _reindex(row: ProfileModel) -> None:
    terms = knowledge_terms(profile_text(row))
    row.terms = terms
    row.keywords = " ".join(terms)
    row.index_version = PROFILE_INDEX_VERSION


def _active_condition(now: datetime):
    return (
        ProfileModel.is_deleted.is_(False),
        ProfileModel.status == STATUS_ACTIVE,
        ProfileModel.is_current.is_(True),
        or_(ProfileModel.expires_at.is_(None), ProfileModel.expires_at > now),
    )


def _visible_condition(access: KnowledgeAccess):
    """个人档案只给本人与管理员，部门档案只给本部门与管理员。"""
    personal = (ProfileModel.scope_type == SCOPE_PERSONAL) & (ProfileModel.owner_id == access.user_id)
    if access.dept_id is None:
        return personal
    department = (ProfileModel.scope_type == SCOPE_DEPT) & (ProfileModel.dept_id == access.dept_id)
    return or_(personal, department)


class ProfileService:
    def __init__(self, auth, db: AsyncSession) -> None:
        self.auth = auth
        self.access = KnowledgeAccess.from_auth(auth)
        self.db = db

    # ── 查询 ──

    async def page(self, page_no: int, page_size: int, query) -> dict:
        conditions = [ProfileModel.is_deleted.is_(False), _visible_condition(self.access)]
        if query.scope_type:
            conditions.append(ProfileModel.scope_type == query.scope_type)
        if query.status:
            conditions.append(ProfileModel.status == query.status)
        if query.keyword:
            like = f"%{query.keyword}%"
            conditions.append(or_(ProfileModel.title.like(like), ProfileModel.summary.like(like)))
        total = int(await self.db.scalar(select(func.count()).select_from(ProfileModel).where(*conditions)) or 0)
        rows = list(
            (
                await self.db.scalars(
                    select(ProfileModel)
                    .where(*conditions)
                    .order_by(ProfileModel.updated_time.desc())
                    .offset(max(0, (page_no - 1) * page_size))
                    .limit(page_size)
                )
            ).all()
        )
        return {
            "page_no": page_no,
            "page_size": page_size,
            "total": total,
            "has_next": page_no * page_size < total,
            "items": [row for row in rows if self._readable(row)],
        }

    async def get(self, profile_id: str) -> ProfileModel:
        row = await self.db.scalar(
            select(ProfileModel).where(ProfileModel.profile_id == profile_id, ProfileModel.is_deleted.is_(False))
        )
        if row is None:
            raise CustomException(msg="档案不存在")
        if not self._readable(row):
            raise CustomException(msg="无权访问该档案")
        return row

    # ── 治理 ──

    async def create(self, data: ProfileCreateSchema) -> ProfileModel:
        scope = data.scope_type
        owner_id = int(data.owner_id or self.access.user_id)
        dept_id = data.dept_id if scope == SCOPE_DEPT else None
        if scope == SCOPE_DEPT and dept_id is None:
            raise CustomException(msg="部门档案必须指定部门")
        if scope == SCOPE_PERSONAL and not (self.access.is_admin or owner_id == self.access.user_id):
            raise CustomException(msg="只能为本人登记个人档案")
        row = ProfileModel(
            profile_id=str(uuid4()),
            scope_type=scope,
            owner_id=owner_id,
            dept_id=dept_id,
            title=data.title or f"{'部门' if scope == SCOPE_DEPT else '个人'}档案",
            summary=data.summary,
            content=data.content.model_dump(),
            status=STATUS_ACTIVE,
            is_current=True,
            effective_date=data.effective_date,
            expires_at=data.expires_at,
            required_permissions=list(data.required_permissions),
            document_ids=list(data.document_ids),
            created_by=self.access.user_id,
        )
        _reindex(row)
        _audit(row, "create", user_id=self.access.user_id)
        self.db.add(row)
        await self.db.flush()
        return row

    async def update(self, profile_id: str, data: ProfileUpdateSchema) -> ProfileModel:
        row = await self._manageable(profile_id)
        payload = data.model_dump(exclude_unset=True)
        for field in ("title", "summary", "status", "effective_date", "expires_at"):
            if payload.get(field) is not None:
                setattr(row, field, payload[field])
        if payload.get("content") is not None:
            # 只覆盖调用方传了的字段：部分编辑不能把没传的职责/目标清空。
            row.content = {**(row.content or {}), **data.content.model_dump(exclude_unset=True)}
        if payload.get("required_permissions") is not None:
            row.required_permissions = list(data.required_permissions or [])
        if payload.get("document_ids") is not None:
            row.document_ids = list(data.document_ids or [])
        # 内容或范围变化即抬版本号：旧内容不再参与推荐，调用方也能从版本号看出已更新。
        row.version = int(row.version or 1) + 1
        row.is_current = row.status == STATUS_ACTIVE
        _reindex(row)
        _audit(row, "update", user_id=self.access.user_id, detail=f"v{row.version}")
        await self.db.flush()
        return row

    async def archive(self, profile_id: str) -> ProfileModel:
        row = await self._manageable(profile_id)
        row.status = STATUS_ARCHIVED
        row.is_current = False
        _audit(row, "archive", user_id=self.access.user_id)
        await self.db.flush()
        return row

    async def delete(self, profile_id: str) -> None:
        row = await self._manageable(profile_id)
        row.is_deleted = True
        row.deleted_time = _now()
        row.is_current = False
        _audit(row, "delete", user_id=self.access.user_id)
        await self.db.flush()

    async def attach(self, profile_id: str, document_id: str) -> ProfileModel:
        row = await self._manageable(profile_id)
        # 附件是知识库文档：必须当前身份可读，避免挂别人的文件。
        if not await self._document_readable(document_id):
            raise CustomException(msg="附件不存在或无权访问")
        if document_id not in (row.document_ids or []):
            row.document_ids = [*(row.document_ids or []), document_id]
            row.version = int(row.version or 1) + 1
            _audit(row, "attach", user_id=self.access.user_id, detail=document_id)
            await self.db.flush()
        return row

    async def detach(self, profile_id: str, document_id: str) -> ProfileModel:
        row = await self._manageable(profile_id)
        if document_id in (row.document_ids or []):
            row.document_ids = [item for item in row.document_ids or [] if item != document_id]
            row.version = int(row.version or 1) + 1
            _audit(row, "detach", user_id=self.access.user_id, detail=document_id)
            await self.db.flush()
        return row

    # ── 推荐上下文读取 ──

    @classmethod
    async def retrieve_dept(
        cls,
        db: AsyncSession,
        access: KnowledgeAccess,
        dept_id: int | None,
        *,
        limit: int = 3,
    ) -> list[dict]:
        """读取目标部门的有效档案；不依赖关键词，供智约在空关键词时继承部门职责。"""
        if dept_id is None:
            return []
        rows = list(
            (
                await db.scalars(
                    select(ProfileModel)
                    .where(
                        *_active_condition(_now()),
                        ProfileModel.scope_type == SCOPE_DEPT,
                        ProfileModel.dept_id == dept_id,
                    )
                    .order_by(ProfileModel.updated_time.desc())
                    .limit(RETRIEVE_SCAN_LIMIT)
                )
            ).all()
        )
        visible = [
            row
            for row in rows
            if access.is_admin or set(row.required_permissions or []).issubset(access.permissions)
        ]
        return [_summary(row, 0, {}) for row in visible[: max(1, limit)]]

    @classmethod
    async def retrieve(
        cls,
        db: AsyncSession,
        access: KnowledgeAccess,
        query: str,
        *,
        dept_id: int | None = None,
        limit: int = 3,
    ) -> list[dict]:
        """按当前身份检索相关档案，返回命中字段摘要与来源；不返回整份档案。"""
        if not (query or "").strip():
            return []
        conditions = [*_active_condition(_now())]
        visible = _visible_condition(access)
        # 推荐场景锁定当前部门：部门档案按目标部门取，个人档案仍只取本人的。
        if dept_id is not None:
            visible = or_(visible, (ProfileModel.scope_type == SCOPE_DEPT) & (ProfileModel.dept_id == dept_id))
        conditions.append(visible)
        rows = list(
            (
                await db.scalars(
                    select(ProfileModel).where(*conditions).order_by(ProfileModel.updated_time.desc()).limit(RETRIEVE_SCAN_LIMIT)
                )
            ).all()
        )
        terms = knowledge_terms(query)
        scored: list[tuple[ProfileModel, float]] = []
        for row in rows:
            if not set(row.required_permissions or []).issubset(access.permissions) and not access.is_admin:
                continue
            score = sum(weight for term, weight in terms.items() if term in (row.terms or {}))
            if score > 0:
                scored.append((row, score))
        scored.sort(key=lambda item: (-item[1], item[0].profile_id))
        return [_summary(row, score, terms) for row, score in scored[: max(1, limit)]]

    # ── 内部 ──

    def _readable(self, row: ProfileModel) -> bool:
        if self.access.is_admin:
            return True
        if not set(row.required_permissions or []).issubset(self.access.permissions):
            return False
        if row.scope_type == SCOPE_PERSONAL:
            return row.owner_id == self.access.user_id
        return row.dept_id is not None and row.dept_id == self.access.dept_id

    async def _manageable(self, profile_id: str) -> ProfileModel:
        row = await self.get(profile_id)
        if self.access.is_admin or row.created_by == self.access.user_id:
            return row
        raise CustomException(msg="无权管理该档案")

    async def _document_readable(self, document_id: str) -> bool:
        from app.modules.ai.knowledge.model import KnowledgeDocumentModel

        row = await self.db.scalar(
            select(KnowledgeDocumentModel).where(
                KnowledgeDocumentModel.document_id == document_id,
                KnowledgeDocumentModel.is_deleted.is_(False),
            )
        )
        if row is None:
            return False
        return self.access.is_admin or row.created_by == self.access.user_id or self.access.visible(row)


def _summary(row: ProfileModel, score: float, query_terms: dict[str, float]) -> dict:
    """命中的字段摘要：只回摘要与来源定位，不把整份档案注入推荐上下文。"""
    wanted = set(query_terms)
    matched = [
        {"field": field, "text": str((row.content or {}).get(field) or "")[:SNIPPET_CHARS]}
        for field in PROFILE_FIELDS
        if (row.content or {}).get(field) and wanted & set(knowledge_terms(str(row.content[field])))
    ][:3]
    return {
        "profile_id": row.profile_id,
        "scope_type": row.scope_type,
        "owner_id": row.owner_id,
        "dept_id": row.dept_id,
        "title": row.title,
        "version": row.version,
        "score": round(score, 4),
        "matched": matched,
        # 推荐引擎按该文本计算词项命中；空关键词的部门档案用职责摘要兜底。
        "text": " ".join(item["text"] for item in matched)[: SNIPPET_CHARS * 2]
        if matched
        else profile_text(row)[: SNIPPET_CHARS * 3],
    }
