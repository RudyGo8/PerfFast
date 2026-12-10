"""合约总表「发起考核」：记录发起时间，解锁 P7.1 完成情况录入。

Revision ID: afac8d3bd116
Revises: ea20f16c5493
Create Date: 2026-12-10 21:27

`biz_contract` 新增 `evaluation_launched_at`（空 = 未发起）。1209 评审要求签约归档后由
总裁办运营/管理员在合约总表发起考核，行内按钮据此显示 `发起考核` / `已发起考核`，
并发系统消息提醒自评人录入；不改审批与签约状态。

存量已签约合约一律保持空（未发起），由运营在合约总表按周期发起，不对历史数据做回填：
回填会把从未发起过的部门标成「已发起」，与真实业务不符。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'afac8d3bd116'
down_revision: str | None = 'ea20f16c5493'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('biz_contract', schema=None) as batch_op:
        batch_op.add_column(sa.Column('evaluation_launched_at', sa.DateTime(timezone=True), nullable=True, comment='发起考核时间（空=未发起）'))


def downgrade() -> None:
    with op.batch_alter_table('biz_contract', schema=None) as batch_op:
        batch_op.drop_column('evaluation_launched_at')
