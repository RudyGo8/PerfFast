"""P2.1 Fix：流程管理独立权限。

流程查询/编辑/发布/启停与业务审批权限完全分离。存量库补一条隐藏的“流程管理”
目录及四个按钮权限，并授予总裁办运营；新建库由 `sys_menu.json` /
`sys_role_menus_perf.json` 种子提供同样内容。
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "20261206_workflow_permissions"
down_revision = "8f1a2a333894"
branch_labels = None
depends_on = None

PERMISSIONS = (
    ("module_perf:workflow:query", "查询流程定义", 1),
    ("module_perf:workflow:edit", "编辑流程定义", 2),
    ("module_perf:workflow:publish", "发布流程定义", 3),
    ("module_perf:workflow:manage", "启停流程定义", 4),
)

ROOT_ROUTE_NAME = "ModulePerfWorkflow"


def _menu_id(bind, *, permission: str | None = None, route_name: str | None = None) -> int | None:
    if permission is not None:
        row = bind.execute(
            sa.text("SELECT id FROM sys_menu WHERE permission = :permission AND NOT is_deleted LIMIT 1"),
            {"permission": permission},
        ).first()
    else:
        row = bind.execute(
            sa.text("SELECT id FROM sys_menu WHERE route_name = :route_name AND NOT is_deleted LIMIT 1"),
            {"route_name": route_name},
        ).first()
    return int(row[0]) if row else None


def _insert_menu(bind, values: dict) -> int:
    bind.execute(
        sa.text("""
            INSERT INTO sys_menu
                (name, type, "order", permission, icon, route_name, route_path, component_path,
                 status, keep_alive, hidden, always_show, title, params, affix, redirect, description,
                 link, is_iframe, is_hide_tab, active_path, show_badge, show_text_badge, scope,
                 parent_id, uuid, is_deleted, created_time, updated_time)
            VALUES
                (:name, :type, :order, :permission, NULL, :route_name, :route_path, :component_path,
                 0, true, :hidden, false, :title, NULL, false, NULL, :description,
                 NULL, false, false, NULL, false, NULL, 'web',
                 :parent_id, :uuid, false, :now, :now)
        """),
        values,
    )
    row = bind.execute(sa.text("SELECT id FROM sys_menu WHERE uuid = :uuid"), {"uuid": values["uuid"]}).first()
    if row is None:
        raise RuntimeError(f"菜单插入失败：{values['uuid']}")
    return int(row[0])


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC)
    root_id = _menu_id(bind, route_name=ROOT_ROUTE_NAME)
    if root_id is None:
        root_id = _insert_menu(
            bind,
            {
                "name": "流程管理",
                "type": 1,
                "order": 8,
                "permission": None,
                "route_name": ROOT_ROUTE_NAME,
                "route_path": "/workflow",
                "component_path": None,
                "hidden": True,
                "title": "流程管理",
                "description": "流程定义管理（P2.1，暂不提供设计器页面）",
                "parent_id": None,
                "uuid": "p2-workflow-root",
                "now": now,
            },
        )

    menu_ids = [root_id]
    for permission, title, order in PERMISSIONS:
        menu_id = _menu_id(bind, permission=permission)
        if menu_id is None:
            menu_id = _insert_menu(
                bind,
                {
                    "name": title,
                    "type": 3,
                    "order": order,
                    "permission": permission,
                    "route_name": None,
                    "route_path": None,
                    "component_path": None,
                    "hidden": False,
                    "title": title,
                    "description": title,
                    "parent_id": root_id,
                    "uuid": f"p2-workflow-{permission.rsplit(':', 1)[-1]}",
                    "now": now,
                },
            )
        menu_ids.append(menu_id)

    role = bind.execute(
        sa.text("SELECT id FROM sys_role WHERE code = 'president_office_ops' AND NOT is_deleted")
    ).first()
    if role is not None:
        role_id = int(role[0])
        for menu_id in menu_ids:
            exists = bind.execute(
                sa.text("SELECT 1 FROM sys_role_menus WHERE role_id = :role_id AND menu_id = :menu_id"),
                {"role_id": role_id, "menu_id": menu_id},
            ).first()
            if not exists:
                bind.execute(
                    sa.text("INSERT INTO sys_role_menus (role_id, menu_id) VALUES (:role_id, :menu_id)"),
                    {"role_id": role_id, "menu_id": menu_id},
                )


def downgrade() -> None:
    bind = op.get_bind()
    root = bind.execute(
        sa.text("SELECT id FROM sys_menu WHERE route_name = :route_name"),
        {"route_name": ROOT_ROUTE_NAME},
    ).first()
    if root is None:
        return
    root_id = int(root[0])
    menu_ids = [
        int(row[0])
        for row in bind.execute(
            sa.text("SELECT id FROM sys_menu WHERE parent_id = :parent_id"),
            {"parent_id": root_id},
        ).all()
    ]
    for menu_id in [*menu_ids, root_id]:
        bind.execute(sa.text("DELETE FROM sys_role_menus WHERE menu_id = :menu_id"), {"menu_id": menu_id})
        bind.execute(sa.text("DELETE FROM sys_menu WHERE id = :menu_id"), {"menu_id": menu_id})
