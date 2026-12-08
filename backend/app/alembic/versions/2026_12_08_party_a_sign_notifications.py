"""补投乙方已签署、甲方尚未签署的合约提醒。

Revision ID: 20261208_party_a_sign_notice
Revises: 719055cc4c71
"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "20261208_party_a_sign_notice"
down_revision = "719055cc4c71"
branch_labels = None
depends_on = None

EVENT_TYPE = "contract.party_a.sign_requested"


def upgrade() -> None:
    connection = op.get_bind()
    metadata = sa.MetaData()
    contracts = sa.Table("biz_contract", metadata, autoload_with=connection, resolve_fks=False)
    outbox = sa.Table("biz_workflow_outbox", metadata, autoload_with=connection, resolve_fks=False)
    pending = connection.execute(
        sa.select(contracts.c.id, contracts.c.party_a_id, contracts.c.party_b_id).where(
            contracts.c.sign_status == "party_b_signed",
            contracts.c.party_a_id.is_not(None),
            contracts.c.is_deleted.is_(False),
            contracts.c.archived_at.is_(None),
            ~sa.select(outbox.c.id).where(
                outbox.c.event_type == EVENT_TYPE,
                outbox.c.aggregate_id == sa.cast(contracts.c.id, sa.String()),
            ).exists(),
        )
    ).all()
    now = datetime.now(UTC)
    if pending:
        connection.execute(sa.insert(outbox), [
            {
                "uuid": str(uuid4()),
                "aggregate_type": "contract",
                "aggregate_id": str(contract_id),
                "event_type": EVENT_TYPE,
                "payload": {"contract_id": contract_id, "recipient_id": party_a_id},
                "dedup_key": f"contract:{contract_id}:party-a-sign",
                "status": "pending",
                "attempts": 0,
                "version": 0,
                "is_deleted": False,
                "available_at": now,
                "created_time": now,
                "updated_time": now,
                "created_id": party_b_id,
                "updated_id": party_b_id,
            }
            for contract_id, party_a_id, party_b_id in pending
        ])


def downgrade() -> None:
    outbox = sa.table("biz_workflow_outbox", sa.column("event_type"), sa.column("status"))
    op.execute(sa.delete(outbox).where(outbox.c.event_type == EVENT_TYPE, outbox.c.status == "pending"))
