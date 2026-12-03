"""P2.5 待办中心迁移：菜单/权限种子与查询索引。"""

import importlib

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

inbox_migration = importlib.import_module("app.alembic.versions.2026_12_08_workflow_inbox")


def _create_schema(conn) -> None:
    conn.execute(sa.text("""
        CREATE TABLE sys_menu (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(100) NOT NULL,
            type INTEGER NOT NULL,
            "order" INTEGER NOT NULL,
            permission VARCHAR(200),
            icon VARCHAR(100),
            route_name VARCHAR(100),
            route_path VARCHAR(200),
            component_path VARCHAR(200),
            status INTEGER NOT NULL DEFAULT 0,
            keep_alive BOOLEAN NOT NULL DEFAULT 1,
            hidden BOOLEAN NOT NULL DEFAULT 0,
            always_show BOOLEAN NOT NULL DEFAULT 0,
            title VARCHAR(100),
            params TEXT,
            affix BOOLEAN NOT NULL DEFAULT 0,
            redirect VARCHAR(200),
            description TEXT,
            link VARCHAR(500),
            is_iframe BOOLEAN NOT NULL DEFAULT 0,
            is_hide_tab BOOLEAN NOT NULL DEFAULT 0,
            active_path VARCHAR(200),
            show_badge BOOLEAN NOT NULL DEFAULT 0,
            show_text_badge VARCHAR(50),
            scope VARCHAR(20),
            parent_id INTEGER,
            uuid VARCHAR(64) NOT NULL,
            is_deleted BOOLEAN NOT NULL DEFAULT 0,
            created_time DATETIME NOT NULL,
            updated_time DATETIME NOT NULL
        )
    """))
    conn.execute(sa.text("CREATE TABLE sys_role (id INTEGER PRIMARY KEY, code VARCHAR(50), is_deleted BOOLEAN DEFAULT 0)"))
    conn.execute(sa.text("CREATE TABLE sys_role_menus (role_id INTEGER, menu_id INTEGER)"))
    conn.execute(sa.text("""
        INSERT INTO sys_menu (id, name, type, "order", route_name, route_path, hidden, redirect, description, uuid,
                              is_deleted, created_time, updated_time)
        VALUES (1, '流程管理', 1, 8, 'ModulePerfWorkflow', '/workflow', 1, NULL, '流程定义管理', 'p2-workflow-root',
                0, '2026-12-01 00:00:00', '2026-12-01 00:00:00')
    """))
    conn.execute(sa.text("INSERT INTO sys_role VALUES (1, 'emt', 0), (2, 'president_office_ops', 0)"))
    conn.execute(sa.text("CREATE TABLE biz_contract (approval_status VARCHAR(30), period_id INTEGER, dept_id INTEGER, sign_status VARCHAR(30), party_b_id INTEGER, party_a_id INTEGER)"))
    conn.execute(sa.text("CREATE TABLE biz_index_change (status VARCHAR(30), current_round INTEGER)"))
    conn.execute(sa.text("CREATE TABLE biz_score_review (status VARCHAR(30), period_id INTEGER, dept_id INTEGER)"))


def test_inbox_migration_seeds_menu_permissions_and_indexes() -> None:
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _create_schema(conn)
            with Operations.context(MigrationContext.configure(conn)):
                inbox_migration.upgrade()
            with Operations.context(MigrationContext.configure(conn)):
                inbox_migration.upgrade()  # 幂等：重复执行不重复插入

            root = conn.execute(
                sa.text("SELECT hidden, redirect FROM sys_menu WHERE route_name = 'ModulePerfWorkflow'")
            ).one()
            assert tuple(root) == (0, "/workflow/inbox")

            page = conn.execute(
                sa.text("""
                    SELECT type, permission, component_path, parent_id, hidden
                      FROM sys_menu WHERE route_name = 'ModulePerfWorkflowInbox'
                """)
            ).one()
            assert tuple(page) == (2, "module_perf:inbox:query", "module_perf/workflow/inbox/index", 1, 0)
            assert conn.execute(sa.text("SELECT COUNT(*) FROM sys_menu WHERE route_name = 'ModulePerfWorkflowInbox'")).scalar() == 1

            menu_id = conn.execute(
                sa.text("SELECT id FROM sys_menu WHERE route_name = 'ModulePerfWorkflowInbox'")
            ).scalar()
            granted = {
                row[0]
                for row in conn.execute(
                    sa.text("SELECT role_id FROM sys_role_menus WHERE menu_id = :id"), {"id": menu_id}
                ).all()
            }
            assert granted == {1, 2}

            inspector = sa.inspect(conn)
            for table, expected in (
                ("biz_contract", {"ix_biz_contract_todo", "ix_biz_contract_sign_todo"}),
                ("biz_index_change", {"ix_biz_index_change_todo"}),
                ("biz_score_review", {"ix_biz_score_review_todo"}),
            ):
                names = {index["name"] for index in inspector.get_indexes(table)}
                assert expected <= names
    finally:
        engine.dispose()


def test_integration_mounts_designer_with_same_permission_and_existing_grants() -> None:
    integration = importlib.import_module("app.alembic.versions.2026_12_09_workflow_integration")
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            _create_schema(conn)
            permissions = ("query", "edit", "publish", "manage")
            for menu_id, permission in enumerate(permissions, start=10):
                conn.execute(
                    sa.text("""
                        INSERT INTO sys_menu
                            (id, name, type, "order", permission, parent_id, uuid, created_time, updated_time)
                        VALUES (:id, :perm, 3, 1, :perm, 1, :perm, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                    """),
                    {"id": menu_id, "perm": f"module_perf:workflow:{permission}"},
                )
            with Operations.context(MigrationContext.configure(conn)):
                inbox_migration.upgrade()
            conn.execute(sa.text("INSERT INTO sys_role_menus (role_id, menu_id) VALUES (2, 10), (2, 11)"))
            integration._configure_designer(conn, mounted=True)
            designer = conn.execute(sa.text(
                "SELECT id, type, component_path, parent_id FROM sys_menu WHERE route_name = 'ModulePerfWorkflowDesigner'"
            )).one()
            assert tuple(designer) == (10, 2, "module_perf/workflow/index", 1)
            assert conn.scalars(sa.text("SELECT parent_id FROM sys_menu WHERE id IN (11, 12, 13)")).all() == [10, 10, 10]
            assert conn.scalars(sa.text(
                "SELECT menu_id FROM sys_role_menus WHERE role_id = 2 AND menu_id IN (1, 10, 11) ORDER BY menu_id"
            )).all() == [1, 10, 11]
            assert conn.scalar(sa.text("SELECT COUNT(*) FROM sys_role_menus WHERE role_id = 1 AND menu_id = 1")) == 1
            integration._configure_designer(conn, mounted=False)
            assert conn.scalars(sa.text("SELECT parent_id FROM sys_menu WHERE id IN (11, 12, 13)")).all() == [1, 1, 1]
    finally:
        engine.dispose()
