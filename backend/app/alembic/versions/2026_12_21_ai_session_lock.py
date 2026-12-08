"""AI 会话执行锁：新增 lock_token 与 lock_expires_at。

数据库级会话互斥，避免多 Worker 部署时同一会话被并发执行，
导致助手消息与澄清上下文互相覆盖。

Revision ID: 20261221_ai_session_lock
Revises: 20261220_retire_perf_user_menu
"""

import sqlalchemy as sa
from alembic import op

revision = "20261221_ai_session_lock"
down_revision = "20261220_retire_perf_user_menu"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("ai_agent_session", schema=None) as batch_op:
        batch_op.add_column(sa.Column("lock_token", sa.String(length=64), nullable=True, comment="执行中的会话锁令牌"))
        batch_op.add_column(sa.Column("lock_expires_at", sa.DateTime(), nullable=True, comment="会话锁过期时间（UTC，进程崩溃自动释放）"))


def downgrade() -> None:
    with op.batch_alter_table("ai_agent_session", schema=None) as batch_op:
        batch_op.drop_column("lock_expires_at")
        batch_op.drop_column("lock_token")
