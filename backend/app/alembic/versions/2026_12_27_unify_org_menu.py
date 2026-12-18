"""合并考核组织入口。复用原菜单和按钮 ID，业务授权不变。"""

import sqlalchemy as sa
from alembic import op

revision = "20261227_unify_org_menu"
down_revision = "20261226_p4_tracking_risk5"
branch_labels = None
depends_on = None

BASE_QUERY = "module_system:dept:query"
PERF_QUERY = "module_perf:dept:query"
ACTIONS = {"query": "查询", "add": "新增", "edit": "修改", "delete": "删除"}
LINK = sa.table("sys_role_menus", sa.column("role_id", sa.Integer), sa.column("menu_id", sa.Integer))


def _copy_grants(db, source: int, target: int) -> None:
    """只补缺少的关联，不覆盖角色已有的自定义授权。"""
    roles = set(db.scalars(sa.select(LINK.c.role_id).where(LINK.c.menu_id == source)))
    roles.difference_update(db.scalars(sa.select(LINK.c.role_id).where(LINK.c.menu_id == target)))
    if roles:
        db.execute(LINK.insert(), [{"role_id": role_id, "menu_id": target} for role_id in sorted(roles)])


def upgrade() -> None:
    db = op.get_bind()
    menu = sa.Table("sys_menu", sa.MetaData(), autoload_with=db, resolve_fks=False)
    active = sa.select(menu).where(menu.c.is_deleted.is_(False))
    old = db.execute(active.where(menu.c.route_name == "ModulePerfOrg")).one_or_none()
    if old is None:
        return
    dept = db.execute(active.where(menu.c.route_name == "Dept")).one()
    ops = db.execute(active.where(menu.c.route_name == "ModulePerfOps")).one()
    if dept.parent_id != ops.id or ops.permission or old.permission != PERF_QUERY or dept.permission not in (None, BASE_QUERY):
        raise RuntimeError("考核组织菜单结构或权限已自定义，不能自动合并")

    # 共享页面不携带基础部门读权限，否则原来只读绩效部门的角色会被提权。
    if dept.permission == BASE_QUERY:
        base = db.execute(active.where(menu.c.parent_id == dept.id, menu.c.permission == BASE_QUERY, menu.c.type == 3)).one()
        if base.status != dept.status:
            raise RuntimeError("基础部门查询按钮与页面状态不一致，不能自动迁移授权")
        _copy_grants(db, dept.id, base.id)
        db.execute(menu.update().where(menu.c.id == dept.id).values(permission=None))

    for order, (action, label) in enumerate(ACTIONS.items(), 7):
        permission = f"module_perf:dept:{action}"
        row = old if action == "query" else db.execute(
            active.where(menu.c.parent_id == old.id, menu.c.permission == permission, menu.c.type == 3)
        ).one_or_none()
        if row is None:
            continue
        name = f"绩效部门{label}"
        # 部分开发库在升级前已由种子补齐按钮。合并同名同权限记录，保留原授权 ID。
        duplicate = db.execute(active.where(
            menu.c.parent_id == dept.id, menu.c.permission == permission, menu.c.type == 3, menu.c.name == name,
        )).one_or_none()
        if duplicate is not None:
            if duplicate.status != row.status and db.scalar(sa.select(LINK.c.role_id).where(LINK.c.menu_id == duplicate.id)):
                raise RuntimeError("同一部门权限存在不同启用状态，不能合并已授权的按钮")
            _copy_grants(db, duplicate.id, row.id)
            db.execute(LINK.delete().where(LINK.c.menu_id == duplicate.id))
            db.execute(menu.update().where(menu.c.id == duplicate.id).values(is_deleted=True))
        db.execute(menu.update().where(menu.c.id == row.id).values(
            parent_id=dept.id, type=3, name=name, title=name, order=order, icon=None, hidden=False,
            route_name=None, route_path=None, component_path=None, redirect=None, description="绩效部门与责任人维护",
        ))
    # 同时保留旧入口下自定义的按钮。
    db.execute(menu.update().where(menu.c.parent_id == old.id).values(parent_id=dept.id))
    _copy_grants(db, old.id, dept.id)
    _copy_grants(db, dept.id, ops.id)


def downgrade() -> None:
    """恢复旧页面和按钮位置。共享入口保留独立查询按钮，避免对仅绩效角色补授基础权限。"""
    db = op.get_bind()
    menu = sa.Table("sys_menu", sa.MetaData(), autoload_with=db, resolve_fks=False)
    active = sa.select(menu).where(menu.c.is_deleted.is_(False))
    dept = db.execute(active.where(menu.c.route_name == "Dept")).one_or_none()
    if dept is None:
        return
    old = db.execute(active.where(menu.c.parent_id == dept.id, menu.c.permission == PERF_QUERY, menu.c.type == 3)).one_or_none()
    if old is None:
        return
    system = db.execute(active.where(menu.c.route_name == "System")).one()
    db.execute(menu.update().where(menu.c.id == old.id).values(
        parent_id=system.id, type=2, name="组织架构", title="组织架构", order=13, icon="ri:organization-chart",
        hidden=True, route_name="ModulePerfOrg", route_path="/ops/org", component_path="module_perf/org/dept/index",
    ))
    for order, (action, label) in enumerate(list(ACTIONS.items())[1:], 1):
        db.execute(menu.update().where(
            menu.c.parent_id == dept.id, menu.c.permission == f"module_perf:dept:{action}", menu.c.type == 3,
        ).values(parent_id=old.id, name=label, title=label, order=order))
