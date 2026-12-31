"""战略地图升为一级菜单，战略指标库与策略管理在指标中心相邻显示。"""

import sqlalchemy as sa
from alembic import op

revision = "20261231_strategy_map_root"
down_revision = "20261231_work_schedule"
branch_labels = None
depends_on = None

menu = sa.table(
    "sys_menu",
    *(
        sa.column(key)
        for key in (
            "id",
            "parent_id",
            "route_name",
            "route_path",
            "order",
            "name",
            "title",
            "is_deleted",
            "deleted_time",
        )
    ),
)
strategy_pages = {
    "ModulePerfStrategyMap": "map",
    "ModulePerfStrategyDashboard": "dashboard",
    "ModulePerfQuarterlyTracking": "tracking",
}
index_order = {
    "ModulePerfStrategyManagement": (5, 2),
    "ModulePerfPendingIndexLibrary": (2, 3),
    "ModulePerfIndexManagement": (3, 4),
    "ModulePerfIndexChangeApproval": (4, 5),
}


def _update(forward: bool) -> None:
    db = op.get_bind()
    group = menu.c.route_name == "ModulePerfStrategy"
    parent = db.scalar(sa.select(menu.c.id).where(group, menu.c.is_deleted.is_(not forward)))
    if parent is not None:
        for route, path in strategy_pages.items():
            db.execute(
                menu.update()
                .where(
                    menu.c.route_name == route,
                    menu.c.parent_id == parent if forward else menu.c.parent_id.is_(None),
                )
                .values(parent_id=None if forward else parent, route_path=f"/strategy/{path}" if forward else path)
            )
        # 保留旧目录 ID，回滚时可恢复原角色关联。
        db.execute(menu.update().where(menu.c.id == parent).values(is_deleted=forward, deleted_time=sa.func.now() if forward else None))

    library = "战略指标库" if forward else "指标库"
    db.execute(menu.update().where(menu.c.route_name == "ModulePerfIndexLibrary").values(name=library, title=library))
    for route, (old, new) in index_order.items():
        db.execute(menu.update().where(menu.c.route_name == route).values(order=new if forward else old))


def upgrade() -> None:
    _update(True)


def downgrade() -> None:
    _update(False)
