"""清理遗留的绩效管理空目录 `/perf-system`（存量库数据迁移）。

`/perf-system`（`ModulePerfSystem`）原是绩效自己的管理目录，子菜单已由迁移
`20261202_mgmt_menu_tree` 全部挪到「系统管理」，目录本身只剩一个隐藏的空壳。菜单树不过滤
隐藏菜单，授权弹窗里它与真正的「系统管理」同名并列，勾选它既不会出现在侧栏，也没有任何
接口权限。种子 `backend/sql/sys_menu.json` 已同步移除该目录，这里把存量库里的空壳软删除，
新库与存量库得到同一棵菜单树。

只清理没有任何子菜单的该路由记录：仍有子菜单说明库内菜单树不是预期状态，交给人工核对，
不做猜测性删除。角色授权行保持不动，与菜单管理里的删除行为一致（各消费方都按
`is_deleted` 过滤），回滚时目录原样恢复。

幂等：目录不存在或已软删除时为空操作。

Revision ID: 20261219_menu_legacy_cleanup
Revises: 20261207_menu_org_move
"""

import sqlalchemy as sa
from alembic import op

revision = "20261219_menu_legacy_cleanup"
down_revision = "20261207_menu_org_move"
branch_labels = None
depends_on = None

LEGACY_ROUTE = "ModulePerfSystem"

MENU = sa.table(
    "sys_menu",
    sa.column("id", sa.Integer),
    sa.column("parent_id", sa.Integer),
    sa.column("route_name", sa.String),
    sa.column("is_deleted", sa.Boolean),
    sa.column("deleted_time", sa.DateTime),
)


def upgrade() -> None:
    db = op.get_bind()
    legacy_ids = db.scalars(
        sa.select(MENU.c.id).where(MENU.c.route_name == LEGACY_ROUTE, MENU.c.is_deleted.is_(False))
    ).all()
    if not legacy_ids:
        return
    parents_with_children = set(
        db.scalars(
            sa.select(MENU.c.parent_id)
            .where(MENU.c.parent_id.in_(legacy_ids), MENU.c.is_deleted.is_(False))
            .distinct()
        ).all()
    )
    empty_ids = [menu_id for menu_id in legacy_ids if menu_id not in parents_with_children]
    if empty_ids:
        db.execute(
            sa.update(MENU)
            .where(MENU.c.id.in_(empty_ids), MENU.c.is_deleted.is_(False))
            .values(is_deleted=True, deleted_time=sa.func.now())
        )


def downgrade() -> None:
    """恢复目录行；角色授权未改动，无需还原。

    按 `route_name` 恢复，会连同迁移前已由管理员手工删除的同名记录一起恢复；该目录是
    无子菜单的遗留空壳，恢复后不影响侧栏与接口。
    """
    db = op.get_bind()
    db.execute(
        sa.update(MENU)
        .where(MENU.c.route_name == LEGACY_ROUTE, MENU.c.is_deleted.is_(True))
        .values(is_deleted=False, deleted_time=None)
    )
