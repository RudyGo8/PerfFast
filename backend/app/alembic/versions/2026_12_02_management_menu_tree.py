"""把绩效管理菜单整理进系统管理（存量库数据迁移）。

背景：菜单树整理此前只存在于 `scripts/sync_management_menus.py`，而该脚本没有被启动、
run.sh、deploy.sh 或 main.py 引用，默认只读，且生产环境硬禁写；`initialize.__init_data`
对 `sys_menu` 又是「表非空就整表跳过」。三者叠加的结果是：新库能拿到新种子，任何已建库
（尤其生产）永远停留在旧菜单树，发版也修不好。这里用数据迁移补上这条路径。

复用脚本里的 `menu_specs` / `build_plan` / `snapshot` / `apply_plan`，不另写一套整理逻辑。

幂等：`build_plan` 只输出与目标态有差异的行，已整理过的库得到空计划，重复执行无副作用。
失败即中止：受管菜单缺失或重复时 `build_plan` 抛错，宁可让迁移显式失败，也不落半成品状态。

Revision ID: 20261202_mgmt_menu_tree
Revises: 20261202_period_org_mapping
"""

from alembic import op

from scripts.sync_management_menus import (
    MOVED,
    USER_REVOKE,
    MenuSpec,
    apply_plan,
    build_plan,
    menu_specs,
    snapshot,
)

revision = "20261202_mgmt_menu_tree"
down_revision = "20261202_period_org_mapping"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    rows, roles, grants = snapshot(db)
    if not rows:
        # 空库由 initialize 先建表再 stamp head，种子随后导入；此处无菜单可整理。
        return
    apply_plan(db, build_plan(rows, roles, grants, menu_specs()))


def downgrade() -> None:
    """把被移动的菜单挂回原父级，并反转本次授权增删。

    只反转**结构**（parent_id）与授权增删；菜单字段值保持种子规范值，不还原迁移前可能
    存在的手工漂移——那需要逐库 journal，脚本的 `--journal/--rollback` 仍是那种场景的工具。
    """
    db = op.get_bind()
    rows, roles, grants = snapshot(db)
    if not rows:
        return

    reverse = [MenuSpec(spec.key, spec.source_parent, spec.source_parent, spec.values) for spec in menu_specs(include_legacy_root=True)]
    plan = build_plan(rows, roles, grants, reverse)

    live = [row for row in rows if not row["is_deleted"]]
    by_route = {row["route_name"]: row["id"] for row in live if row["route_name"]}
    # 被收回的是按钮行：没有 route_name，只能按 (父级, permission) 定位。
    buttons = {(row["parent_id"], row["permission"]): row["id"] for row in live if row["type"] == 3 and row["permission"]}
    moved_ids = {by_route[route] for route in MOVED if route in by_route}
    system_id = by_route.get("System")
    user_id = roles.get("USER")

    # upgrade 给持有被移动菜单的角色补了 System 授权 → 回滚时撤销。
    revoke = {(role_id, system_id) for role_id, menu_id in grants if menu_id in moved_ids} & grants if system_id is not None else set()
    # upgrade 收回了 USER 的系统管理按钮授权 → 回滚时补回。
    restore = set()
    if user_id is not None:
        for route, actions in USER_REVOKE.items():
            parent_id = by_route.get(route)
            for action in actions:
                menu_id = buttons.get((parent_id, f"module_system:{route.lower()}:{action}"))
                if menu_id is not None:
                    restore.add((user_id, menu_id))
        restore -= grants

    apply_plan(db, {"menus": plan["menus"], "add": sorted(restore), "remove": sorted(revoke)})
