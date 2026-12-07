from importlib import import_module

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, insert, select

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel


def test_reconciles_seeded_menu_icons_only():
    expected = {
        "System": "ri:settings-2-line",
        "ModulePerfFieldPerm": "ri:file-shield-2-line",
        "ModulePerfFeishu": "ri:organization-chart",
        "ModulePerfAudit": "ri:file-search-line",
        "ModulePerfWorkflow": "ri:flow-chart",
    }

    menu_table = MenuModel.__table__
    grant_table = RoleMenusModel.__table__
    user_roles = UserRolesModel.__table__
    engine = create_engine("sqlite://")
    try:
        MappedBase.metadata.create_all(engine)
        with engine.begin() as db:
            route_ids = {route: number for number, route in enumerate(expected, start=1)}
            parent_id = route_ids["System"]
            field_id = route_ids["ModulePerfFieldPerm"]
            for route, menu_id in route_ids.items():
                db.execute(
                    insert(menu_table).values(
                        id=menu_id,
                        name=f"原有名称 {route}",
                        route_name=route,
                        parent_id=parent_id if menu_id == field_id else None,
                        route_path="/existing",
                        component_path="existing/component",
                        permission="module_perf:field_permission:query",
                        order=77,
                        icon=None if menu_id % 2 else "ri:wrong-icon",
                        status=1,
                        type=1 if route in {"System", "ModulePerfWorkflow"} else 2,
                    )
                )
            custom_id = len(expected) + 1
            deleted_id = custom_id + 1
            db.execute(insert(menu_table).values(id=custom_id, name="自定义", route_name="Custom", icon="ri:star-line"))
            db.execute(
                insert(menu_table).values(
                    id=deleted_id,
                    name="已删除",
                    route_name="ModulePerfFieldPerm",
                    icon="ri:archive-line",
                    is_deleted=True,
                )
            )
            db.execute(insert(RoleModel.__table__).values(id=1, name="原有角色", code="EXISTING"))
            db.execute(insert(UserModel.__table__).values(id=1, username="existing", name="原有用户", password="unused"))
            db.execute(insert(user_roles).values(user_id=1, role_id=1))
            db.execute(insert(grant_table).values(role_id=1, menu_id=field_id))

            def rows():
                return [dict(row) for row in db.execute(select(menu_table).order_by(menu_table.c.id)).mappings()]

            before = rows()
            grants_before = db.execute(select(grant_table)).all()
            roles_before = db.execute(select(RoleModel.__table__)).all()
            users_before = db.execute(select(UserModel.__table__)).all()
            user_roles_before = db.execute(select(user_roles)).all()
            migration = import_module("app.alembic.versions.2026_12_06_menu_icon_reconciliation")
            with Operations.context(MigrationContext.configure(db)):
                migration.upgrade()
                expected_rows = [{**row, "icon": expected[row["route_name"]]} if row["id"] in route_ids.values() else row for row in before]
                assert rows() == expected_rows

                changed = []

                def record_update(_conn, cursor, statement, _parameters, _context, _many):
                    if statement.upper().startswith("UPDATE SYS_MENU"):
                        changed.append(cursor.rowcount)

                event.listen(db, "after_cursor_execute", record_update)
                migration.upgrade()
                assert sum(changed) == 0
                migration.downgrade()
                assert rows() == expected_rows

            assert db.execute(select(grant_table)).all() == grants_before
            assert db.execute(select(RoleModel.__table__)).all() == roles_before
            assert db.execute(select(UserModel.__table__)).all() == users_before
            assert db.execute(select(user_roles)).all() == user_roles_before
    finally:
        engine.dispose()
