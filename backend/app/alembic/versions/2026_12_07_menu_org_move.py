"""把「考核组织」「飞书组织树」迁到当前菜单种子位置（存量库数据迁移）。

12/6 的菜单信息架构调整只改了 `backend/sql/sys_menu.json` 和前端旧书签重定向：
考核组织迁入运营管理（`/ops/dept`），飞书组织树迁入数据中心。`initialize` 对已存在的
路由菜单只按 `route_name` 跳过，不会同步父级，因此已建库一直停在系统管理下；前端
`/system/dept → /ops/dept` 重定向指向不存在的路由，页面直接 404。

这里只移动这两个已确认的功能入口，并给持有子菜单的角色补齐新父级授权；不重排菜单顺序、
不改显隐，也不覆盖管理员改过的名称（仅把仍是旧种子名的「组织架构」改为「考核组织」）。

幂等：菜单已在新位置时为空操作。

Revision ID: 20261207_menu_org_move
Revises: 20261206_menu_icon_reconcile
"""

import sqlalchemy as sa
from alembic import op

revision = "20261207_menu_org_move"
down_revision = "20261206_menu_icon_reconcile"
branch_labels = None
depends_on = None

MENU = sa.table(
    "sys_menu",
    sa.column("id", sa.Integer),
    sa.column("parent_id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("title", sa.String),
    sa.column("route_name", sa.String),
    sa.column("is_deleted", sa.Boolean),
)

# asyncpg 在 SELECT 投影和整数列比较之间复用参数时需要明确类型。
GRANT_PARENT = sa.text(
    """
    INSERT INTO sys_role_menus (role_id, menu_id)
    SELECT DISTINCT rm.role_id, :parent_id
    FROM sys_role_menus rm
    WHERE rm.menu_id = :child_id
      AND NOT EXISTS (
          SELECT 1 FROM sys_role_menus owned
          WHERE owned.role_id = rm.role_id AND owned.menu_id = :parent_id
      )
    """
).bindparams(
    sa.bindparam("parent_id", type_=sa.Integer()),
    sa.bindparam("child_id", type_=sa.Integer()),
)

# (子菜单 route_name, 目标父级 route_name)
MOVES = (
    ("Dept", "ModulePerfOps"),
    ("ModulePerfFeishu", "ModulePerfDataCenter"),
)


def _menu_id(db, route_name: str) -> int | None:
    return db.execute(
        sa.select(MENU.c.id).where(MENU.c.route_name == route_name, MENU.c.is_deleted.is_(False))
    ).scalar()


def _move(db, child_route: str, parent_route: str, *, restore_legacy: bool = False) -> None:
    child_id = _menu_id(db, child_route)
    parent_id = _menu_id(db, parent_route)
    if child_id is None or parent_id is None:
        return
    row = db.execute(sa.select(MENU.c.parent_id, MENU.c.name, MENU.c.title).where(MENU.c.id == child_id)).one()
    updates: dict = {}
    if row.parent_id != parent_id:
        updates["parent_id"] = parent_id

    # 只纠正仍是旧种子名称的记录，保留管理员自定义名称。
    old_name, new_name = ("考核组织", "组织架构") if restore_legacy else ("组织架构", "考核组织")
    if child_route == "Dept":
        if row.name == old_name:
            updates["name"] = new_name
        if row.title == old_name:
            updates["title"] = new_name

    if updates:
        db.execute(sa.update(MENU).where(MENU.c.id == child_id).values(**updates))
    db.execute(GRANT_PARENT, {"parent_id": parent_id, "child_id": child_id})


def upgrade() -> None:
    db = op.get_bind()
    for child_route, parent_route in MOVES:
        _move(db, child_route, parent_route)


def downgrade() -> None:
    """恢复旧布局：两个入口挂回「系统管理」，考核组织名称还原为旧种子值。"""
    db = op.get_bind()
    for child_route, _ in MOVES:
        _move(db, child_route, "System", restore_legacy=True)
