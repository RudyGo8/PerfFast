"""战略管理只展示战略地图，保留其他页面的路由和授权。"""

import sqlalchemy as sa
from alembic import op

revision = "20261231_strategy_map_menu"
down_revision = "20261230_ops_user_query"
branch_labels = None
depends_on = None


def _update_menu(hidden: bool, redirect: str) -> None:
    menu = sa.table("sys_menu", sa.column("route_name"), sa.column("hidden"), sa.column("redirect"))
    op.execute(menu.update().where(menu.c.route_name == "ModulePerfStrategy").values(redirect=redirect))
    routes = ["ModulePerfStrategyDashboard", "ModulePerfQuarterlyTracking", "ModulePerfStrategyManagement"]
    op.execute(menu.update().where(menu.c.route_name.in_(routes)).values(hidden=hidden))


def upgrade() -> None:
    _update_menu(True, "/strategy/map")


def downgrade() -> None:
    _update_menu(False, "/strategy/dashboard")
