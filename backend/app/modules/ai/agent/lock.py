"""会话执行锁：数据库级互斥，避免多 Worker 并发覆盖同一会话的消息与上下文。

锁落在 ``ai_agent_session`` 的两个字段上，每次操作独立短事务：
不持有长连接、不依赖进程内状态。进程崩溃后锁由 ``lock_expires_at`` 自动过期，
不会永久占死会话。
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.database import async_db_session
from app.modules.ai.agent.model import AiAgentSessionModel


def _utcnow() -> datetime:
    """与任务队列保持一致：数据库内统一存 UTC naive 时间。"""
    return datetime.now(UTC).replace(tzinfo=None)


class AgentSessionLock:
    def __init__(self, ttl_seconds: int | None = None) -> None:
        self.ttl_seconds = max(1, int(ttl_seconds or settings.AI_AGENT_SESSION_LOCK_SECONDS))

    async def acquire(self, session_id: str, owner_id: int, *, db: AsyncSession | None = None) -> str | None:
        """尝试加锁；成功返回令牌，已被其他执行占用返回 ``None``。

        ``db`` 用于调用方已持有事务的场景（如非流式对话）：复用同一连接，
        避免在持有写事务时另开连接造成锁等待。
        """
        token = str(uuid4())
        now = _utcnow()
        statement = (
            update(AiAgentSessionModel)
            .where(
                AiAgentSessionModel.session_id == session_id,
                AiAgentSessionModel.owner_id == owner_id,
                AiAgentSessionModel.is_deleted.is_(False),
                or_(
                    AiAgentSessionModel.lock_token.is_(None),
                    AiAgentSessionModel.lock_expires_at.is_(None),
                    AiAgentSessionModel.lock_expires_at <= now,
                ),
            )
            .values(lock_token=token, lock_expires_at=now + timedelta(seconds=self.ttl_seconds))
        )
        if db is not None:
            result = await db.execute(statement)
            return token if result.rowcount == 1 else None
        async with async_db_session() as own:
            result = await own.execute(statement)
            await own.commit()
            return token if result.rowcount == 1 else None

    async def release(self, session_id: str, token: str, *, db: AsyncSession | None = None) -> None:
        """只释放自己持有的锁；令牌不匹配时不做任何修改。"""
        if not token:
            return
        statement = (
            update(AiAgentSessionModel)
            .where(AiAgentSessionModel.session_id == session_id, AiAgentSessionModel.lock_token == token)
            .values(lock_token=None, lock_expires_at=None)
        )
        if db is not None:
            await db.execute(statement)
            return
        async with async_db_session() as own:
            await own.execute(statement)
            await own.commit()


async def release_safely(session_id: str, token: str | None, *, db: AsyncSession | None = None) -> None:
    """取消/异常路径的释放：不因二次取消而抛出，锁最终也会按 TTL 过期。"""
    if not token:
        return
    try:
        await AgentSessionLock().release(session_id, token, db=db)
    except Exception:  # noqa: BLE001 - 释放失败不能覆盖原始异常
        from app.core.logger import logger

        logger.warning(f"会话锁释放失败 session={session_id}")
