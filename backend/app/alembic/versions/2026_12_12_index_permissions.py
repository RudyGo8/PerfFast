"""Reconcile index navigation and action grants with the requirements matrix."""

import sqlalchemy as sa
from alembic import op

revision = "20261212_index_permissions"
down_revision = "20261211_index_workflow_full"
branch_labels = None
depends_on = None

PAGE_PERMISSIONS = {
    "ModulePerfIndexManagement": "module_perf:index:manage",
    "ModulePerfIndexLibrary": "module_perf:index:query",
    "ModulePerfIndexChangeApproval": "module_perf:index:review",
    "ModulePerfPendingIndexLibrary": "module_perf:index:pending",
}
ALL_PAGES = tuple(PAGE_PERMISSIONS)
PAGE_GRANTS = {
    "SUPER_ADMIN": ALL_PAGES,
    "president_office_ops": ALL_PAGES,
    "coo": ALL_PAGES,
    "ceo": ALL_PAGES,
    "emt": ALL_PAGES,
    "dept_head": (ALL_PAGES[0], ALL_PAGES[1], ALL_PAGES[3]),
    "editor": ALL_PAGES,
    "contract_party_a": (ALL_PAGES[1], ALL_PAGES[3]),
    "index_collab": ALL_PAGES,
    "data_provider": (ALL_PAGES[1],),
    "finance": (ALL_PAGES[1],),
    "hrbp": (ALL_PAGES[1],),
    "strategy_admin": (ALL_PAGES[1],),
}
MANAGEMENT_ACTIONS = ("manage", "add", "edit", "delete")
PENDING_ACTIONS = ("pending_add", "pending_edit", "pending_delete", "submit")
ACTION_GRANTS = {
    "SUPER_ADMIN": MANAGEMENT_ACTIONS + PENDING_ACTIONS,
    "president_office_ops": MANAGEMENT_ACTIONS + PENDING_ACTIONS + ("approve",),
    "emt": ("manage", "approve"),
    "coo": ("manage",),
    "ceo": ("manage",),
    "dept_head": ("manage",),
    "editor": ("manage",),
    "index_collab": MANAGEMENT_ACTIONS,
}


def upgrade() -> None:
    connection = op.get_bind()
    menus = connection.execute(sa.text("""
        SELECT id, parent_id, route_name, permission FROM sys_menu WHERE NOT is_deleted
    """)).mappings().all()
    by_route = {row["route_name"]: row for row in menus if row["route_name"]}
    # Initialize() loads menu seeds on databases that migrated before menus were imported.
    if "ModulePerfIndex" not in by_route:
        return

    pages = {route: by_route[route] for route in PAGE_PERMISSIONS}
    index_menu = by_route["ModulePerfIndex"]["id"]
    page_ids = {row["id"] for row in pages.values()}
    buttons = [row for row in menus if row["parent_id"] in page_ids and not row["route_name"]]
    pending_id = pages["ModulePerfPendingIndexLibrary"]["id"]
    management_id = pages["ModulePerfIndexManagement"]["id"]

    set_permission = sa.text("UPDATE sys_menu SET permission = :permission WHERE id = :id")
    for route, permission in PAGE_PERMISSIONS.items():
        connection.execute(set_permission, {"permission": permission, "id": pages[route]["id"]})
    button_grants: list[tuple[int, int, str]] = []
    for row in buttons:
        permission = row["permission"] or ""
        if not permission.startswith("module_perf:index:"):
            continue
        action = permission.rsplit(":", 1)[1]
        if row["parent_id"] == pending_id and action in {"add", "edit", "delete"}:
            action = f"pending_{action}"
        if row["parent_id"] == management_id and action == "query":
            action = "manage"
        connection.execute(set_permission, {"permission": f"module_perf:index:{action}", "id": row["id"]})
        button_grants.append((row["id"], row["parent_id"], action))

    role_ids = dict(connection.execute(sa.text(
        "SELECT code, id FROM sys_role WHERE NOT is_deleted"
    )).all())
    reset = sa.text("""
        DELETE FROM sys_role_menus WHERE role_id IN :role_ids AND menu_id IN :menu_ids
    """).bindparams(sa.bindparam("role_ids", expanding=True), sa.bindparam("menu_ids", expanding=True))
    matrix_ids = [role_ids[code] for code in PAGE_GRANTS if code in role_ids]
    if not matrix_ids:
        return
    connection.execute(reset, {
        "role_ids": matrix_ids,
        "menu_ids": [index_menu, *page_ids, *(button[0] for button in button_grants)],
    })
    grant = sa.text("INSERT INTO sys_role_menus (role_id, menu_id) VALUES (:role_id, :menu_id)")
    grants = []
    for code, routes in PAGE_GRANTS.items():
        if code not in role_ids:
            continue
        routes_ids = {pages[route]["id"] for route in routes}
        actions = (*ACTION_GRANTS.get(code, ()), "query")
        menu_ids = {index_menu, *routes_ids}
        menu_ids.update(menu for menu, parent, action in button_grants if parent in routes_ids and action in actions)
        grants.extend({"role_id": role_ids[code], "menu_id": menu_id} for menu_id in sorted(menu_ids))
    connection.execute(grant, grants)


def downgrade() -> None:
    raise RuntimeError("Restore the pre-upgrade grants from backup to preserve local role customizations.")
