"""识别 P2.2 分支默认值的存量自动迁移记录。

父迁移已为 branch_key 设置空字符串默认值，此版本保留历史 revision。
"""

revision = "8ad7a21d677b"
down_revision = "f15d121c9799"
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
