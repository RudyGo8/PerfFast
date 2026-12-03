"""Outbox 站内投递的收件人与回放语义。"""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.perf.approval.model import WorkflowNotificationModel, WorkflowOutboxModel
from app.modules.perf.approval.workflow_constants import EVENT_CC_SENT, EVENT_TASK_CREATED, OUTBOX_PENDING, OUTBOX_PUBLISHED
from app.modules.perf.approval.workflow_notification import _publisher, workflow_notification_revision
from app.modules.system.user.model import UserModel


@pytest.mark.asyncio
async def test_notification_delivery_is_private_and_replaying_an_event_is_idempotent() -> None:
    engine = create_async_engine("sqlite+aiosqlite://")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(MappedBase.metadata.create_all)
        async with sessions() as db, db.begin():
            db.add_all(
                [
                    UserModel(id=11, username="recipient", name="收件人", password="unused"),
                    UserModel(id=12, username="outsider", name="其他人", password="unused"),
                    UserModel(id=13, username="disabled", name="停用", password="unused", status=1),
                ]
            )
            cc = WorkflowOutboxModel(
                aggregate_type="instance",
                aggregate_id="1",
                event_type=EVENT_CC_SENT,
                dedup_key="cc:1",
                payload={"recipients": [{"user_id": "11"}, {"user_id": 11}, {"user_id": 13}]},
            )
            assignment = WorkflowOutboxModel(
                aggregate_type="instance",
                aggregate_id="1",
                event_type=EVENT_TASK_CREATED,
                dedup_key="task:1:created",
                payload={"recipient_id": 12},
            )
            db.add_all([cc, assignment])

        async with sessions() as db, db.begin():
            assert await _publisher.publish_pending(db) == 2

        async with sessions() as db, db.begin():
            assert await _publisher.publish_pending(db) == 0
            row = await db.get(WorkflowOutboxModel, cc.id)
            assert row and row.status == OUTBOX_PUBLISHED
            row.status = OUTBOX_PENDING
            row.available_at = datetime.now(UTC)

        async with sessions() as db, db.begin():
            assert await _publisher.publish_pending(db) == 1
            delivered = (await db.execute(select(WorkflowNotificationModel.outbox_id, WorkflowNotificationModel.recipient_id))).all()
            assert set(delivered) == {(cc.id, 11), (assignment.id, 12)}
            assert await workflow_notification_revision(db, 11) == 1
            assert await workflow_notification_revision(db, 13) == 0
    finally:
        await engine.dispose()
