"""将数据中心一级菜单更名为审计中心。"""

import sqlalchemy as sa
from alembic import op

revision = "20261231_audit_center_menu"
down_revision = "20261231_strategy_map_root"
branch_labels = None
depends_on = None


def _rename(old: str, new: str) -> None:
    menu = sa.table("sys_menu", *(sa.column(key) for key in ("route_name", "parent_id", "name", "title", "description")))
    root = menu.update().where(menu.c.route_name == "ModulePerfDataCenter", menu.c.parent_id.is_(None))
    for field in (menu.c.name, menu.c.title):
        op.execute(root.where(field == old).values({field: new}))
    op.execute(root.where(menu.c.description == f"PerfFast {old}").values(description=f"PerfFast {new}"))


def upgrade() -> None:
    _rename("数据中心", "审计中心")


def downgrade() -> None:
    _rename("审计中心", "数据中心")
