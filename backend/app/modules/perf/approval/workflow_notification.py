"""将工作流事件投递为私有站内通知。"""

from datetime import UTC, datetime

from sqlalchemy import func, insert, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_db_session
from app.modules.system.user.model import UserModel

from .model import WorkflowNotificationModel
from .workflow_constants import (
    EVENT_CC_SENT,
    EVENT_CONTRACT_EVALUATION_LAUNCHED,
    EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED,
    EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED,
    EVENT_CONTRACT_SECTION_SUBMITTED,
    EVENT_INSTANCE_FINISHED,
    EVENT_INSTANCE_STARTED,
    EVENT_INSTANCE_TERMINATED,
    EVENT_NODE_COMPLETED,
    EVENT_NODE_ENTERED,
    EVENT_SERVICE_COMPLETED,
    EVENT_TASK_COMPLETED,
    EVENT_TASK_CREATED,
)
from .workflow_outbox import OutboxEvent, WorkflowOutboxPublisher


async def _deliver_notification(db: AsyncSession, event: OutboxEvent) -> None:
    if event.event_type == EVENT_CC_SENT:
        recipients = [item.get("user_id") for item in event.payload.get("recipients", []) if isinstance(item, dict)]
    elif event.event_type in (
        EVENT_TASK_CREATED,
        EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED,
        EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED,
        EVENT_CONTRACT_SECTION_SUBMITTED,
        EVENT_CONTRACT_EVALUATION_LAUNCHED,
    ):
        recipients = [event.payload.get("recipient_id")]
    else:
        recipients = [event.submitter_id]
    recipient_ids = {int(item) for item in recipients if (type(item) is int or (isinstance(item, str) and item.isascii() and item.isdecimal() and len(item) <= 10)) and 0 < int(item) <= 2_147_483_647}
    if not recipient_ids:
        return

    notification = WorkflowNotificationModel
    already_delivered = select(notification.recipient_id).where(notification.outbox_id == event.id)
    eligible = select(literal(event.id), UserModel.id, literal(datetime.now(UTC))).where(
        UserModel.id.in_(recipient_ids),
        UserModel.is_deleted.is_(False),
        UserModel.status == 0,
        UserModel.id.not_in(already_delivered),
    )
    # 投递器锁定关联的 Outbox 行。通知写入和完成状态一起提交，重试按组合键去重。
    await db.execute(insert(notification).from_select(["outbox_id", "recipient_id", "created_at"], eligible))


async def _consume_audit_event(_db: AsyncSession, _event: OutboxEvent) -> None:
    """生命周期的审计事件由 Outbox 自身保留，没有通知收件人。"""


_publisher = WorkflowOutboxPublisher(
    {
        EVENT_CC_SENT: _deliver_notification,
        EVENT_TASK_CREATED: _deliver_notification,
        EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED: _deliver_notification,
        EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED: _deliver_notification,
        EVENT_CONTRACT_SECTION_SUBMITTED: _deliver_notification,
        EVENT_CONTRACT_EVALUATION_LAUNCHED: _deliver_notification,
        EVENT_INSTANCE_FINISHED: _deliver_notification,
        EVENT_INSTANCE_TERMINATED: _deliver_notification,
        EVENT_INSTANCE_STARTED: _consume_audit_event,
        EVENT_NODE_ENTERED: _consume_audit_event,
        EVENT_NODE_COMPLETED: _consume_audit_event,
        EVENT_TASK_COMPLETED: _consume_audit_event,
        EVENT_SERVICE_COMPLETED: _consume_audit_event,
    }
)


async def deliver_workflow_outbox() -> int:
    async with async_db_session() as db, db.begin():
        return await _publisher.publish_pending(db)


async def workflow_notification_revision(db: AsyncSession, recipient_id: int) -> int:
    """收件人的投递计数。重试或同一事件回放不会改变刷新标记。"""
    return await db.scalar(select(func.count()).select_from(WorkflowNotificationModel).where(WorkflowNotificationModel.recipient_id == recipient_id)) or 0
