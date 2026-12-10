"""linearize contract approval target diffs

Revision ID: 20261209_contract_approval_diffs
Revises: 9d63de74a5a2
Create Date: 2026-12-09 21:00:00

target_diffs 列已由自动迁移 9d63de74a5a2 添加；本迁移仅把分叉的 head 线性化，
避免启动时出现 Multiple head revisions。
"""

from __future__ import annotations

# revision identifiers, used by Alembic.
revision: str = "20261209_contract_approval_diffs"
down_revision: str | None = "9d63de74a5a2"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
