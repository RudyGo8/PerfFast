"""P2.2 可靠 Outbox 投递器。

引擎在业务事务内写 `biz_workflow_outbox`；本投递器负责领取 pending 事件、调用处理器、
标记 published 或按退避重试。PostgreSQL 下用 `FOR UPDATE SKIP LOCKED` 支持并发 worker。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import logger

from .model import WorkflowOutboxModel
from .workflow_constants import OUTBOX_FAILED, OUTBOX_PENDING, OUTBOX_PUBLISHED

OutboxHandler = Callable[[AsyncSession, WorkflowOutboxModel], Awaitable[None]]


class WorkflowOutboxPublisher:
    """按事件类型注册处理器并投递；失败按指数退避重试，超过上限置 failed。"""

    def __init__(
        self,
        handlers: Mapping[str, OutboxHandler] | None = None,
        *,
        max_attempts: int = 5,
        base_delay_seconds: int = 5,
    ) -> None:
        self.handlers = dict(handlers or {})
        self.max_attempts = max_attempts
        self.base_delay_seconds = base_delay_seconds

    def register(self, event_type: str, handler: OutboxHandler) -> None:
        self.handlers[event_type] = handler

    async def publish_pending(self, db: AsyncSession, *, limit: int = 50) -> int:
        """投递当前可用事件，返回本轮成功投递数量。"""
        now = datetime.now(UTC)
        stmt = (
            select(WorkflowOutboxModel)
            .where(
                WorkflowOutboxModel.status == OUTBOX_PENDING,
                WorkflowOutboxModel.available_at <= now,
                WorkflowOutboxModel.is_deleted.is_(False),
            )
            .order_by(WorkflowOutboxModel.id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        events = (await db.execute(stmt)).scalars().all()
        published = 0
        for event in events:
            handler = self.handlers.get(event.event_type)
            if handler is None:
                self._fail(event, f"未注册事件处理器：{event.event_type}")
                continue
            try:
                await handler(db, event)
            except Exception as exc:  # noqa: BLE001 - 事件处理器失败必须转成可重试状态
                logger.warning("工作流 Outbox 投递失败 event={} attempts={}: {}", event.id, event.attempts + 1, exc)
                self._fail(event, str(exc))
            else:
                event.status = OUTBOX_PUBLISHED
                event.published_at = datetime.now(UTC)
                event.last_error = None
                event.version += 1
                published += 1
        await db.flush()
        return published

    def _fail(self, event: WorkflowOutboxModel, error: str) -> None:
        event.attempts += 1
        event.last_error = error[:2000]
        event.version += 1
        if event.attempts >= self.max_attempts:
            event.status = OUTBOX_FAILED
            return
        delay = min(300, self.base_delay_seconds * (2 ** max(0, event.attempts - 1)))
        event.available_at = datetime.now(UTC) + timedelta(seconds=delay)


__all__ = ["WorkflowOutboxPublisher"]
