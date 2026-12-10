"""目标制定：财务/人力BP/战略管理「提交给乙方部门负责人」的完成标记。

Revision ID: ea20f16c5493
Revises: 87af4bf04cd0
Create Date: 2026-12-10 19:20

`biz_contract` 新增三个布尔列，对应四方并行编制里各角色提交本人部分的完成标记：
战略管理核验战略指标、财务编制财务指标、人力BP 编制团队管理指标。标记只表示该段编制
完成、已交给乙方汇总，不推进审批状态；本人再次保存草稿即清空，重新变回「编制中」。

存量合约一律回填 false：升级前没有任何编制完成记录，乙方看到的进度就是当前真实状态。
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'ea20f16c5493'
down_revision: str | None = '87af4bf04cd0'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('biz_contract', schema=None) as batch_op:
        batch_op.add_column(sa.Column('strategy_ready', sa.Boolean(), server_default=sa.text('false'), nullable=False, comment='战略指标已核验提交'))
        batch_op.add_column(sa.Column('finance_ready', sa.Boolean(), server_default=sa.text('false'), nullable=False, comment='财务指标已编制提交'))
        batch_op.add_column(sa.Column('hrbp_ready', sa.Boolean(), server_default=sa.text('false'), nullable=False, comment='团队管理指标已编制提交'))


def downgrade() -> None:
    with op.batch_alter_table('biz_contract', schema=None) as batch_op:
        batch_op.drop_column('hrbp_ready')
        batch_op.drop_column('finance_ready')
        batch_op.drop_column('strategy_ready')
