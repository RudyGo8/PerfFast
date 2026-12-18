"""AI Agent 会话与消息的数据访问；所有查询强制带 owner 条件。"""

from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema
from app.core.locale import locale
from app.modules.ai.agent.model import AiAgentMessageModel, AiAgentSessionModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class AgentSessionCRUD:
    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @property
    def owner_id(self) -> int:
        if self.auth.user is None or self.auth.user.id is None:
            raise PermissionError("会话缺少有效用户")
        return int(self.auth.user.id)

    async def create(self, **values) -> AiAgentSessionModel:
        row = AiAgentSessionModel(owner_id=self.owner_id, last_active_time=utcnow(), **values)
        self.db.add(row)
        await self.db.flush()
        return row

    async def get(self, session_id: str) -> AiAgentSessionModel | None:
        return await self.db.scalar(
            select(AiAgentSessionModel).where(
                AiAgentSessionModel.session_id == session_id,
                AiAgentSessionModel.owner_id == self.owner_id,
                AiAgentSessionModel.is_deleted.is_(False),
            )
        )

    async def page(self, *, status: int | None, offset: int, limit: int) -> tuple[list[AiAgentSessionModel], int]:
        conditions = [AiAgentSessionModel.owner_id == self.owner_id, AiAgentSessionModel.is_deleted.is_(False)]
        if status is not None:
            conditions.append(AiAgentSessionModel.status == status)
        total = await self.db.scalar(select(func.count(AiAgentSessionModel.id)).where(*conditions)) or 0
        rows = (
            await self.db.scalars(
                select(AiAgentSessionModel)
                .where(*conditions)
                .order_by(AiAgentSessionModel.last_active_time.desc(), AiAgentSessionModel.id.desc())
                .offset(offset)
                .limit(limit)
            )
        ).all()
        return list(rows), total

    async def update(self, row: AiAgentSessionModel, **values) -> AiAgentSessionModel:
        for key, value in values.items():
            setattr(row, key, value)
        row.updated_time = utcnow()
        await self.db.flush()
        return row

    async def delete(self, row: AiAgentSessionModel) -> None:
        row.is_deleted = True
        row.deleted_time = utcnow()
        await self.db.execute(
            delete(AiAgentMessageModel).where(
                AiAgentMessageModel.session_id == row.session_id,
                AiAgentMessageModel.owner_id == self.owner_id,
            )
        )
        await self.db.flush()

    async def message_count(self, session_id: str) -> int:
        return (
            await self.db.scalar(
                select(func.count(AiAgentMessageModel.id)).where(
                    AiAgentMessageModel.session_id == session_id,
                    AiAgentMessageModel.owner_id == self.owner_id,
                    AiAgentMessageModel.is_deleted.is_(False),
                )
            )
            or 0
        )


class AgentMessageCRUD:
    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @property
    def owner_id(self) -> int:
        if self.auth.user is None or self.auth.user.id is None:
            raise PermissionError("消息缺少有效用户")
        return int(self.auth.user.id)

    async def add(self, *, session_id: str, role: str, content: str, extra: dict | None = None) -> AiAgentMessageModel:
        row = AiAgentMessageModel(
            session_id=session_id,
            owner_id=self.owner_id,
            role=role,
            content=content,
            extra={**(extra or {}), "locale": locale.get()},
        )
        self.db.add(row)
        await self.db.flush()
        return row

    async def history(self, session_id: str, limit: int) -> list[AiAgentMessageModel]:
        rows = (
            await self.db.scalars(
                select(AiAgentMessageModel)
                .where(
                    AiAgentMessageModel.session_id == session_id,
                    AiAgentMessageModel.owner_id == self.owner_id,
                    AiAgentMessageModel.is_deleted.is_(False),
                )
                .order_by(AiAgentMessageModel.id.desc())
                .limit(max(0, limit))
            )
        ).all()
        return list(reversed(rows))

    async def list(self, session_id: str) -> list[AiAgentMessageModel]:
        rows = (
            await self.db.scalars(
                select(AiAgentMessageModel)
                .where(
                    AiAgentMessageModel.session_id == session_id,
                    AiAgentMessageModel.owner_id == self.owner_id,
                    AiAgentMessageModel.is_deleted.is_(False),
                )
                .order_by(AiAgentMessageModel.id)
            )
        ).all()
        return list(rows)
