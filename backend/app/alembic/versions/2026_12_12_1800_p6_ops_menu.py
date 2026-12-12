"""运营管理：考核排期菜单权限、编辑者授权「修改」按钮与数据合集「删除」按钮。

- 考核排期菜单权限从 `module_perf:period:query` 改为 `module_perf:schedule:query`
  （角色授权的同步见后续迁移 `20261212_p6_ops_menu_grants`）；
- 编辑者授权「删除」按钮改为「修改」`module_perf:editor_auth:edit`：行 ID 不变，角色授权随之保留；
- 数据合集新增「删除」按钮 `module_perf:demand:delete`，授予总裁办运营与系统管理员。

本迁移只改菜单与授权数据，从已提交的链尾 `45ff0dc89cdb` 分出，不依赖其它尚未提交的迁移；
表结构（阶段排期、授权方式、数据来源等）由同期的自动迁移创建。
"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "20261212_p6_ops_menu"
down_revision = "45ff0dc89cdb"
branch_labels = None
depends_on = None

SCHEDULE_ROUTE = "ModulePerfAssessmentSchedule"
DEMAND_ROUTE = "ModulePerfDataCollection"
DEMAND_DELETE_PERMISSION = "module_perf:demand:delete"
DELETE_ROLES = ("president_office_ops", "SUPER_ADMIN")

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


def _demand_delete_button_id(bind) -> int | None:
    """数据合集「删除」按钮的菜单 ID（父菜单不存在时返回 None）。"""
    parent_id = bind.execute(sa.select(menu.c.id).where(menu.c.route_name == DEMAND_ROUTE)).scalar()
    if parent_id is None:
        return None
    return bind.execute(
        sa.select(menu.c.id).where(menu.c.parent_id == parent_id, menu.c.permission == DEMAND_DELETE_PERMISSION)
    ).scalar()


def upgrade() -> None:
    bind = op.get_bind()
    op.execute(
        menu.update()
        .where(menu.c.route_name == SCHEDULE_ROUTE, menu.c.permission == "module_perf:period:query")
        .values(permission="module_perf:schedule:query")
    )
    op.execute(
        menu.update()
        .where(menu.c.permission == "module_perf:editor_auth:delete")
        .values(permission="module_perf:editor_auth:edit", name="修改", title="修改")
    )

    parent_id = bind.execute(sa.select(menu.c.id).where(menu.c.route_name == DEMAND_ROUTE)).scalar()
    if parent_id is None:
        return
    if _demand_delete_button_id(bind) is None:
        now = datetime.now(UTC)
        bind.execute(
            menu.insert().values(
                uuid=uuid4().hex,
                name="删除",
                title="删除",
                type=3,
                order=4,
                permission=DEMAND_DELETE_PERMISSION,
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
    button_id = _demand_delete_button_id(bind)
    for role_id in bind.execute(sa.select(role.c.id).where(role.c.code.in_(DELETE_ROLES))).scalars():
        granted = bind.execute(
            sa.select(role_menu.c.menu_id).where(role_menu.c.role_id == role_id, role_menu.c.menu_id == button_id)
        ).first()
        if granted is None:
            bind.execute(role_menu.insert().values(role_id=role_id, menu_id=button_id))


def downgrade() -> None:
    bind = op.get_bind()
    button_id = _demand_delete_button_id(bind)
    if button_id is not None:
        op.execute(role_menu.delete().where(role_menu.c.menu_id == button_id))
        op.execute(menu.delete().where(menu.c.id == button_id))
    op.execute(
        menu.update()
        .where(menu.c.permission == "module_perf:editor_auth:edit")
        .values(permission="module_perf:editor_auth:delete", name="删除", title="删除")
    )
    op.execute(
        menu.update()
        .where(menu.c.route_name == SCHEDULE_ROUTE, menu.c.permission == "module_perf:schedule:query")
        .values(permission="module_perf:period:query")
    )
