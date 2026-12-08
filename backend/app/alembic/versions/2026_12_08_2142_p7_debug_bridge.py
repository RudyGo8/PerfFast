"""空迁移：保留调试期间的 revision 标识，避免并发迁移链断裂。

背景：本会话为核对 `test_migrations.py` 的零漂移守卫，临时执行过一次 autogenerate，
产生了 revision `2832585c34b3` 的调试文件（已删除）。随后并发会话生成了
`2026_12_08_2200_revoke_editor_index_review.py`，其 `down_revision` 指向该调试 revision。
这里用同 ID 的空迁移接回真实 head `7594eb3e2f6b`，不产生任何 DDL。

后续整理迁移时可安全删除本文件，并把 `20261208_revoke_editor_index_review` 的
`down_revision` 直接改为 `7594eb3e2f6b`。
"""

revision = "2832585c34b3"
down_revision = "7594eb3e2f6b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
