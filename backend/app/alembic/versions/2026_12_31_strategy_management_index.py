"""将策略管理移到指标中心，使用绝对路径保留原链接。"""

import sqlalchemy as sa
from alembic import op

revision = "20261231_strategy_mgmt_index"
down_revision = "20261231_strategy_map_menu"
branch_labels = None
depends_on = None


def _move(parent: str, path: str, order: int, hidden: bool) -> None:
    db = op.get_bind()
    parent_id = db.execute(
        sa.text("SELECT id FROM sys_menu WHERE route_name = :parent AND is_deleted = false"),
        {"parent": parent},
    ).scalar_one_or_none()
    if parent_id is None:
        return

    menu = sa.table("sys_menu", *(sa.column(name) for name in ("route_name", "parent_id", "route_path", "order", "hidden", "is_deleted")))
    db.execute(menu.update().where(menu.c.route_name == "ModulePerfStrategyManagement", menu.c.is_deleted.is_(False)).values(parent_id=parent_id, route_path=path, order=order, hidden=hidden))


def upgrade() -> None:
    _move("ModulePerfIndex", "/strategy/management", 5, False)


def downgrade() -> None:
    _move("ModulePerfStrategy", "management", 4, True)
