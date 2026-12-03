"""P2.2 可靠 Outbox 投递器。

引擎在业务事务内写 `biz_workflow_outbox`；本投递器负责领取 pending 事件、调用处理器、
标记 published 或按退避重试。PostgreSQL 下用 `FOR UPDATE SKIP LOCKED` 支持并发 worker。

投递语义为**至少一次**：单个事件在独立 SAVEPOINT 中执行，失败只回滚该事件的写入，
不影响同批其他事件；处理器必须用稳定的 `OutboxEvent.event_id`（事件 uuid）或
`dedup_key` 自行去重，不能假设外部副作用天然只执行一次。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import logger

from .model import WorkflowOutboxModel
from .workflow_constants import OUTBOX_FAILED, OUTBOX_PENDING, OUTBOX_PUBLISHED


@dataclass(frozen=True, slots=True)
class OutboxEvent:
    """投递器交给处理器的事件视图；`event_id` 跨重试保持稳定。"""

    id: int
    event_id: str
    event_type: str
    payload: Mapping[str, Any]
    dedup_key: str
    attempt: int
    submitter_id: int | None = None


OutboxHandler = Callable[[AsyncSession, OutboxEvent], Awaitable[None]]

_EVENT_COLUMNS = (
    WorkflowOutboxModel.id,
    WorkflowOutboxModel.uuid,
    WorkflowOutboxModel.event_type,
    WorkflowOutboxModel.payload,
    WorkflowOutboxModel.dedup_key,
    WorkflowOutboxModel.attempts,
    WorkflowOutboxModel.version,
    WorkflowOutboxModel.created_id,
)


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
        stmt = (
            select(*_EVENT_COLUMNS)
            .where(
                WorkflowOutboxModel.status == OUTBOX_PENDING,
                WorkflowOutboxModel.available_at <= datetime.now(UTC),
                WorkflowOutboxModel.is_deleted.is_(False),
            )
            .order_by(WorkflowOutboxModel.id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        rows = (await db.execute(stmt)).all()
        published = 0
        for row in rows:
            handler = self.handlers.get(row.event_type)
            if handler is None:
                await self._fail(db, row, f"未注册事件处理器：{row.event_type}")
                continue
            event = OutboxEvent(
                id=row.id,
                event_id=row.uuid,
                event_type=row.event_type,
                payload=dict(row.payload or {}),
                dedup_key=row.dedup_key,
                attempt=row.attempts + 1,
                submitter_id=row.created_id,
            )
            try:
                async with db.begin_nested():
                    await handler(db, event)
            except Exception as exc:  # noqa: BLE001 - 单个事件失败必须转成可重试状态
                logger.warning("工作流 Outbox 投递失败 event={} attempts={}: {}", event.id, event.attempt, exc)
                await self._fail(db, row, str(exc))
            else:
                await db.execute(
                    update(WorkflowOutboxModel)
                    .where(WorkflowOutboxModel.id == row.id)
                    .values(
                        status=OUTBOX_PUBLISHED,
                        published_at=datetime.now(UTC),
                        last_error=None,
                        version=row.version + 1,
                    )
                    .execution_options(synchronize_session=False)
                )
                published += 1
        await db.flush()
        return published

    async def _fail(self, db: AsyncSession, row: Any, error: str) -> None:
        attempts = row.attempts + 1
        values: dict[str, Any] = {
            "attempts": attempts,
            "last_error": error[:2000],
            "version": row.version + 1,
        }
        if attempts >= self.max_attempts:
            values["status"] = OUTBOX_FAILED
        else:
            delay = min(300, self.base_delay_seconds * (2 ** max(0, attempts - 1)))
            values["available_at"] = datetime.now(UTC) + timedelta(seconds=delay)
        await db.execute(
            update(WorkflowOutboxModel)
            .where(WorkflowOutboxModel.id == row.id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )


__all__ = ["OutboxEvent", "WorkflowOutboxPublisher"]
