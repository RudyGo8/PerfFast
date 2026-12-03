"""P2.5 统一审批与待办中心：菜单、权限与查询索引。

- 把 P2.1 的隐藏「流程管理」目录改为可见（首个可用页面为待办中心）；
- 新增「审批待办中心」页面菜单与 `module_perf:inbox:query`，授予全部业务角色；
- 为待办查询补组合索引（业务状态 + 周期/部门），引擎侧沿用既有任务/节点索引。

新建库由 `sys_menu.json` / `sys_role_menus_perf.json` 种子提供同样内容。
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "20261208_workflow_inbox"
down_revision = "f15d121c9799"
branch_labels = None
depends_on = None

PERMISSION = "module_perf:inbox:query"
ROOT_ROUTE_NAME = "ModulePerfWorkflow"
PAGE_ROUTE_NAME = "ModulePerfWorkflowInbox"
PAGE_UUID = "p2-inbox-page"
ROOT_UUID = "p2-workflow-root"

BUSINESS_ROLES = (
    "dept_head",
    "editor",
    "emt",
    "coo",
    "ceo",
    "president_office_ops",
    "data_provider",
    "hrbp",
    "contract_party_a",
    "index_collab",
    "finance",
    "strategy_admin",
)

INDEXES = (
    ("ix_biz_contract_todo", "biz_contract", ("approval_status", "period_id", "dept_id")),
    ("ix_biz_contract_sign_todo", "biz_contract", ("sign_status", "party_b_id", "party_a_id")),
    ("ix_biz_index_change_todo", "biz_index_change", ("status", "current_round")),
    ("ix_biz_score_review_todo", "biz_score_review", ("status", "period_id", "dept_id")),
)


def _menu_id(bind, *, route_name: str | None = None, permission: str | None = None) -> int | None:
    if route_name is not None:
        row = bind.execute(
            sa.text("SELECT id FROM sys_menu WHERE route_name = :route_name AND NOT is_deleted LIMIT 1"),
            {"route_name": route_name},
        ).first()
    else:
        row = bind.execute(
            sa.text("SELECT id FROM sys_menu WHERE permission = :permission AND NOT is_deleted LIMIT 1"),
            {"permission": permission},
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
                (:name, :type, :order, :permission, :icon, :route_name, :route_path, :component_path,
                 0, true, :hidden, false, :title, NULL, false, :redirect, :description,
                 NULL, false, false, NULL, false, NULL, 'web',
                 :parent_id, :uuid, false, :now, :now)
        """),
        values,
    )
    row = bind.execute(sa.text("SELECT id FROM sys_menu WHERE uuid = :uuid"), {"uuid": values["uuid"]}).first()
    if row is None:
        raise RuntimeError(f"菜单插入失败：{values['uuid']}")
    return int(row[0])


def _ensure_index(bind, name: str, table: str, columns: tuple[str, ...]) -> None:
    tables = set(sa.inspect(bind).get_table_names())
    if table not in tables:
        return
    existing = {index["name"] for index in sa.inspect(bind).get_indexes(table)}
    if name not in existing:
        op.create_index(name, table, list(columns))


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
                "icon": None,
                "route_name": ROOT_ROUTE_NAME,
                "route_path": "/workflow",
                "component_path": None,
                "hidden": False,
                "redirect": "/workflow/inbox",
                "title": "流程管理",
                "description": "流程定义与统一审批待办",
                "parent_id": None,
                "uuid": ROOT_UUID,
                "now": now,
            },
        )
    else:
        bind.execute(
            sa.text("""
                UPDATE sys_menu
                   SET hidden = false,
                       redirect = '/workflow/inbox',
                       description = '流程定义与统一审批待办',
                       updated_time = :now
                 WHERE id = :id
            """),
            {"id": root_id, "now": now},
        )

    page_id = _menu_id(bind, route_name=PAGE_ROUTE_NAME) or _menu_id(bind, permission=PERMISSION)
    if page_id is None:
        page_id = _insert_menu(
            bind,
            {
                "name": "审批待办中心",
                "type": 2,
                "order": 0,
                "permission": PERMISSION,
                "icon": "ri:inbox-archive-line",
                "route_name": PAGE_ROUTE_NAME,
                "route_path": "inbox",
                "component_path": "module_perf/workflow/inbox/index",
                "hidden": False,
                "redirect": None,
                "title": "审批待办中心",
                "description": "我的待办、已办、我发起的与抄送我的",
                "parent_id": root_id,
                "uuid": PAGE_UUID,
                "now": now,
            },
        )

    for role_code in BUSINESS_ROLES:
        role = bind.execute(
            sa.text("SELECT id FROM sys_role WHERE code = :code AND NOT is_deleted"),
            {"code": role_code},
        ).first()
        if role is None:
            continue
        exists = bind.execute(
            sa.text("SELECT 1 FROM sys_role_menus WHERE role_id = :role_id AND menu_id = :menu_id"),
            {"role_id": int(role[0]), "menu_id": page_id},
        ).first()
        if not exists:
            bind.execute(
                sa.text("INSERT INTO sys_role_menus (role_id, menu_id) VALUES (:role_id, :menu_id)"),
                {"role_id": int(role[0]), "menu_id": page_id},
            )

    for name, table, columns in INDEXES:
        _ensure_index(bind, name, table, columns)


def downgrade() -> None:
    bind = op.get_bind()
    for name, table, _columns in INDEXES:
        tables = set(sa.inspect(bind).get_table_names())
        if table not in tables:
            continue
        existing = {index["name"] for index in sa.inspect(bind).get_indexes(table)}
        if name in existing:
            op.drop_index(name, table_name=table)

    page_id = _menu_id(bind, route_name=PAGE_ROUTE_NAME)
    if page_id is not None:
        bind.execute(sa.text("DELETE FROM sys_role_menus WHERE menu_id = :menu_id"), {"menu_id": page_id})
        bind.execute(sa.text("DELETE FROM sys_menu WHERE id = :menu_id"), {"menu_id": page_id})
    root_id = _menu_id(bind, route_name=ROOT_ROUTE_NAME)
    if root_id is not None:
        bind.execute(
            sa.text("UPDATE sys_menu SET hidden = true, redirect = NULL WHERE id = :id"),
            {"id": root_id},
        )
