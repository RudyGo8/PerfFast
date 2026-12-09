"""按评审编号排列指标中心的二级菜单。"""

import sqlalchemy as sa
from alembic import op

revision = "20261209_index_menu_order"
down_revision = "20261209_index_menu_titles"
branch_labels = None
depends_on = None

MENU_ORDER = (
    ("ModulePerfIndexLibrary", 2, 1),
    ("ModulePerfPendingIndexLibrary", 4, 2),
    ("ModulePerfIndexManagement", 1, 3),
    ("ModulePerfIndexChangeApproval", 3, 4),
)


def _update_order(*, reverse: bool = False) -> None:
    menu = sa.table(
        "sys_menu",
        sa.column("route_name", sa.String()),
        sa.column("order", sa.Integer()),
        sa.column("is_deleted", sa.Boolean()),
    )
    for route_name, old_order, new_order in MENU_ORDER:
        op.execute(
            menu.update()
            .where(menu.c.route_name == route_name, menu.c.is_deleted.is_(False))
            .values(order=old_order if reverse else new_order)
        )


def upgrade() -> None:
    _update_order()


def downgrade() -> None:
    _update_order(reverse=True)
