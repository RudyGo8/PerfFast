"""P4.3 一级策略季度监控：风险状态由旧 6 态迁移为 1215 评审 5 态。

Revision ID: 20261226_p4_tracking_risk5
Revises: 20261212_p6_ops_menu_restore
Create Date: 2026-12-26

映射口径与 `strategy_service.normalize_tracking_risk` 一致：
attention/warning → risk，severe → severe_delay，closed → normal；
ahead / normal / risk / severe_delay / paused 原样保留。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_p4_tracking_risk5"
down_revision: str | None = "20261212_p6_ops_menu_restore"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

tracking = sa.table(
    "biz_strategy_l1_tracking",
    sa.column("risk_status", sa.String),
)

UPGRADE_MAP = (
    ("attention", "risk"),
    ("warning", "risk"),
    ("severe", "severe_delay"),
    ("closed", "normal"),
)
DOWNGRADE_MAP = (
    ("severe_delay", "severe"),
    ("paused", "severe"),
    ("ahead", "normal"),
)


def upgrade() -> None:
    bind = op.get_bind()
    for old, new in UPGRADE_MAP:
        bind.execute(tracking.update().where(tracking.c.risk_status == old).values(risk_status=new))


def downgrade() -> None:
    bind = op.get_bind()
    for old, new in DOWNGRADE_MAP:
        bind.execute(tracking.update().where(tracking.c.risk_status == old).values(risk_status=new))
