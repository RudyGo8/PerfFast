"""制度文档访问控制：一次计算「当前身份能看到哪些文档」，检索与文档接口共用。

规则都来自服务端身份，不接受前端参数：
- 只认现行有效制度（``status=effective`` + ``is_current`` + 生效/失效日期）；
- 适用范围：组织级对已登录用户可见，部门级限本部门，个人级限本人；
- 文档要求的三段式权限必须全部满足；超级管理员不受限。

权限在每次请求时重新计算，因此角色撤销后立刻失效，不做任何缓存。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.modules.ai.knowledge.model import (
    SCOPE_DEPT,
    SCOPE_ORG,
    SCOPE_PERSONAL,
    STATUS_EFFECTIVE,
    KnowledgeDocumentModel,
)


@dataclass(frozen=True)
class KnowledgeAccess:
    """当前身份的知识库可见性输入。"""

    user_id: int
    permissions: frozenset[str] = frozenset()
    is_admin: bool = False
    dept_id: int | None = None

    @classmethod
    def from_auth(cls, auth) -> KnowledgeAccess:
        """与工具网关共用同一份身份解析，避免接口和智能体看到不同范围。"""
        from app.modules.ai.harness.contracts import Principal

        return cls.from_principal(Principal.from_auth(auth))

    @classmethod
    def from_principal(cls, principal) -> KnowledgeAccess:
        return cls(
            user_id=int(principal.user_id),
            permissions=frozenset(principal.permissions or ()),
            is_admin=bool(principal.is_superuser),
            dept_id=getattr(principal, "dept_id", None),
        )

    def visible(self, row: KnowledgeDocumentModel, *, today: date | None = None) -> bool:
        """单份文档是否可读；判定顺序与检索过滤保持一致。"""
        if row.is_deleted or row.status != STATUS_EFFECTIVE or not row.is_current:
            return False
        day = today or datetime.now(UTC).date()
        if row.effective_date and row.effective_date > day:
            return False
        if row.expiry_date and row.expiry_date < day:
            return False
        if self.is_admin:
            return True
        required = set(row.required_permissions or [])
        if not required.issubset(self.permissions):
            return False
        if row.scope_type == SCOPE_ORG:
            return True
        if row.scope_type == SCOPE_DEPT:
            return bool(self.dept_id is not None and self.dept_id in set(row.scope_ids or []))
        if row.scope_type == SCOPE_PERSONAL:
            return bool(self.user_id in set(row.scope_ids or []))
        return False


async def visible_documents(db: AsyncSession, access: KnowledgeAccess, *, limit: int | None = None) -> list[KnowledgeDocumentModel]:
    """现行有效且当前身份可读的文档；检索与文档清单复用同一结果。"""
    rows = list(
        (
            await db.scalars(
                select(KnowledgeDocumentModel)
                .where(
                    KnowledgeDocumentModel.is_deleted.is_(False),
                    KnowledgeDocumentModel.status == STATUS_EFFECTIVE,
                    KnowledgeDocumentModel.is_current.is_(True),
                )
                .order_by(KnowledgeDocumentModel.updated_time.desc())
                .limit(max(1, limit or settings.KNOWLEDGE_DOC_SCAN_LIMIT))
            )
        ).all()
    )
    return [row for row in rows if access.visible(row)]


async def visible_document_ids(db: AsyncSession, access: KnowledgeAccess) -> list[str]:
    return [row.document_id for row in await visible_documents(db, access)]


async def readable_document(db: AsyncSession, access: KnowledgeAccess, document_id: str) -> KnowledgeDocumentModel | None:
    """按标识取一份文档；不可读时与不存在同样处理，不泄漏文档是否存在。"""
    row = await db.scalar(
        select(KnowledgeDocumentModel).where(
            KnowledgeDocumentModel.document_id == document_id,
            KnowledgeDocumentModel.is_deleted.is_(False),
        )
    )
    if row is None:
        return None
    # 管理接口需要看到草稿/已失效文档，检索接口只认现行有效；这里交由调用方决定。
    return row if access.is_admin or access.visible(row) or row.created_by == access.user_id else None
