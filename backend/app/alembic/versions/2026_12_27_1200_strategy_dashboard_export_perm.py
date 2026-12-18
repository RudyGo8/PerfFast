"""战略仪表盘新增导出按钮权限 module_perf:strategy:export，授予总裁办运营 / CEO / COO / 分管EMT。

种子（sys_menu.json / sys_role_menus_perf.json）供新建库使用；本迁移给存量库补齐按钮与角色授权。
管理员走 admin_privilege 天然可用，无需授权记录。
"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "20261227_strategy_export_perm"
down_revision = "20261227_unify_org_menu"
branch_labels = None
depends_on = None

DASHBOARD_ROUTE = "ModulePerfStrategyDashboard"
EXPORT_PERMISSION = "module_perf:strategy:export"
EXPORT_ROLES = ("ceo", "coo", "emt", "president_office_ops")

menu = sa.table(
    "sys_menu",
    sa.column("id", sa.Integer),
    sa.column("parent_id", sa.Integer),
    sa.column("route_name", sa.String()),
    sa.column("permission", sa.String()),
    sa.column("name", sa.String()),
    sa.column("title", sa.String()),
    sa.column("uuid", sa.String()),
    sa.column("type", sa.Integer),
    sa.column("order", sa.Integer),
    sa.column("status", sa.Integer),
    sa.column("keep_alive", sa.Boolean),
    sa.column("hidden", sa.Boolean),
    sa.column("always_show", sa.Boolean),
    sa.column("affix", sa.Boolean),
    sa.column("is_iframe", sa.Boolean),
    sa.column("is_hide_tab", sa.Boolean),
    sa.column("show_badge", sa.Boolean),
    sa.column("scope", sa.String()),
    sa.column("description", sa.String()),
    sa.column("is_deleted", sa.Boolean),
    sa.column("created_time", sa.DateTime(timezone=True)),
    sa.column("updated_time", sa.DateTime(timezone=True)),
)
role = sa.table("sys_role", sa.column("id", sa.Integer), sa.column("code", sa.String()))
role_menu = sa.table("sys_role_menus", sa.column("role_id", sa.Integer), sa.column("menu_id", sa.Integer))


def _export_button_id(bind) -> int | None:
    parent_id = bind.execute(sa.select(menu.c.id).where(menu.c.route_name == DASHBOARD_ROUTE, menu.c.is_deleted.is_(False))).scalar()
    if parent_id is None:
        return None
    return bind.execute(
        sa.select(menu.c.id).where(
            menu.c.parent_id == parent_id,
            menu.c.permission == EXPORT_PERMISSION,
            menu.c.type == 3,
            menu.c.is_deleted.is_(False),
        )
    ).scalar()


def upgrade() -> None:
    bind = op.get_bind()
    parent_id = bind.execute(sa.select(menu.c.id).where(menu.c.route_name == DASHBOARD_ROUTE, menu.c.is_deleted.is_(False))).scalar()
    if parent_id is None:
        return
    button_id = _export_button_id(bind)
    if button_id is None:
        now = datetime.now(UTC)
        bind.execute(
            menu.insert().values(
                uuid=uuid4().hex,
                name="导出",
                title="导出",
                type=3,
                order=2,
                permission=EXPORT_PERMISSION,
                status=0,
                keep_alive=True,
                hidden=False,
                always_show=False,
                affix=False,
                is_iframe=False,
                is_hide_tab=False,
                show_badge=False,
                scope="web",
                description="组织绩效业务菜单",
                parent_id=parent_id,
                is_deleted=False,
                created_time=now,
                updated_time=now,
            )
        )
        button_id = _export_button_id(bind)
    for role_id in bind.execute(sa.select(role.c.id).where(role.c.code.in_(EXPORT_ROLES))).scalars():
        granted = bind.execute(sa.select(role_menu.c.menu_id).where(role_menu.c.role_id == role_id, role_menu.c.menu_id == button_id)).first()
        if granted is None:
            bind.execute(role_menu.insert().values(role_id=role_id, menu_id=button_id))


def downgrade() -> None:
    bind = op.get_bind()
    button_id = _export_button_id(bind)
    if button_id is None:
        return
    bind.execute(role_menu.delete().where(role_menu.c.menu_id == button_id))
    bind.execute(menu.delete().where(menu.c.id == button_id))
