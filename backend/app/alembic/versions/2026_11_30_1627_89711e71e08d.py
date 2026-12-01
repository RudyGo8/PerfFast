"""contract target four node opinions

Revision ID: 89711e71e08d
Revises: aba588067bf6
Create Date: 2026-11-30 16:27:27.729640

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "89711e71e08d"
down_revision: str | None = "aba588067bf6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1) 四列审批意见：每个节点对「这一条」指标的评审意见
    with op.batch_alter_table('biz_contract_target', schema=None) as batch_op:
        batch_op.add_column(sa.Column('review_opinion', sa.Text(), nullable=True, comment='初审意见'))
        batch_op.add_column(sa.Column('emt_opinion', sa.Text(), nullable=True, comment='分管EMT意见'))
        batch_op.add_column(sa.Column('coo_opinion', sa.Text(), nullable=True, comment='COO意见'))
        batch_op.add_column(sa.Column('ceo_opinion', sa.Text(), nullable=True, comment='CEO意见'))

    # 2) 原 improvement_note 只承载初审意见，先搬进 review_opinion 再删列，避免两套并存
    op.execute(
        "UPDATE biz_contract_target SET review_opinion = improvement_note "
        "WHERE improvement_note IS NOT NULL AND review_opinion IS NULL"
    )

    # 3) 废弃 improvement_note（列级 DROP 刻意与新增拆开，SQLite/PG/MySQL 均安全）
    with op.batch_alter_table('biz_contract_target', schema=None) as batch_op:
        batch_op.drop_column('improvement_note')


def downgrade() -> None:
    # 回滚：先恢复 improvement_note 并搬回初审意见，再删四列
    with op.batch_alter_table('biz_contract_target', schema=None) as batch_op:
        batch_op.add_column(sa.Column('improvement_note', sa.Text(), nullable=True, comment='初审改进说明'))

    op.execute(
        "UPDATE biz_contract_target SET improvement_note = review_opinion "
        "WHERE review_opinion IS NOT NULL AND improvement_note IS NULL"
    )

    with op.batch_alter_table('biz_contract_target', schema=None) as batch_op:
        batch_op.drop_column('ceo_opinion')
        batch_op.drop_column('coo_opinion')
        batch_op.drop_column('emt_opinion')
        batch_op.drop_column('review_opinion')
