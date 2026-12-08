"""下线绩效「用户管理」菜单 `ModulePerfUser`，统一走系统管理「用户管理」。

存量库里侧栏显示的是精简版 `ModulePerfUser`，功能完整的 `User` 被隐藏。这里把两者对调：
显示 `User`、隐藏 `ModulePerfUser`。`ModulePerfUser` 的路由与 `module_perf:user:*` 按钮权限
保持不动——系统管理「用户管理」的业务角色页签仍依赖这些权限。

种子 `backend/sql/sys_menu.json` 已同步。幂等：按 `route_name` 定位，重复执行结果一致。

Revision ID: 20261220_retire_perf_user_menu
Revises: 20261220_role_descriptions
"""

import sqlalchemy as sa
from alembic import op

revision = "20261220_retire_perf_user_menu"
down_revision = "20261220_role_descriptions"
branch_labels = None
depends_on = None

MENU = sa.table(
    "sys_menu",
    sa.column("route_name", sa.String),
    sa.column("hidden", sa.Boolean),
    sa.column("order", sa.Integer),
    sa.column("description", sa.Text),
    sa.column("is_deleted", sa.Boolean),
)

RETIRED_DESCRIPTION = "已下线，仅保留原路径兼容；用户管理统一走系统管理入口"
UPGRADE_VALUES = {
    "User": {"hidden": False, "order": 1},
    "ModulePerfUser": {"hidden": True, "description": RETIRED_DESCRIPTION},
}
DOWNGRADE_VALUES = {
    "User": {"hidden": True, "order": 12},
    "ModulePerfUser": {"hidden": False, "description": "业务管理入口，原路径保持兼容"},
}


def _apply(values: dict[str, dict]) -> None:
    db = op.get_bind()
    for route_name, fields in values.items():
        db.execute(
            sa.update(MENU)
            .where(MENU.c.route_name == route_name, MENU.c.is_deleted.is_(False))
            .values(**fields)
        )


def upgrade() -> None:
    _apply(UPGRADE_VALUES)


def downgrade() -> None:
    _apply(DOWNGRADE_VALUES)
