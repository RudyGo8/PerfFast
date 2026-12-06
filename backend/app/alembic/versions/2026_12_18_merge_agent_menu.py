"""本地合并：并行分支的 perf 菜单迁移与 AI Agent 运行时迁移。

本文件不属于 P2 提交：P2 的运行时迁移已独立挂在 `20261218_drop_agno` 之后，
不依赖任何并行工作区的绩效迁移。此合并节点仅用于当前共享工作区，
让两个分支同时存在时 Alembic 仍保持单一 head。并行绩效迁移进入仓库后，
应由该分支提供正式合并节点，届时删除本文件。
"""

from collections.abc import Sequence

revision: str = "20261218_merge_agent_menu"
down_revision: tuple[str, str] | None = ("20261218_perf_menu_icons", "fa5bf4821099")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """仅线性化分支，不修改任何结构。"""


def downgrade() -> None:
    """仅解除合并，不修改任何结构。"""
