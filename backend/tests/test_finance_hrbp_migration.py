"""财务/人力BP 受限写权限迁移：字段权限与菜单授权。"""

import importlib

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

migration = importlib.import_module("app.alembic.versions.2026_12_04_finance_hrbp_write_permissions")


def test_migration_grants_only_value_fields_and_pages() -> None:
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            conn.execute(sa.text("""
                CREATE TABLE biz_field_permission (
                    object_code VARCHAR(64) NOT NULL,
                    field_code VARCHAR(64) NOT NULL,
                    target_type VARCHAR(16) NOT NULL,
                    target_value VARCHAR(64) NOT NULL,
                    permission_level VARCHAR(16) NOT NULL,
                    is_deleted BOOLEAN NOT NULL,
                    updated_time DATETIME
                )
            """))
            conn.execute(sa.text("CREATE TABLE sys_role (id INTEGER PRIMARY KEY, code VARCHAR(64), status INTEGER, is_deleted BOOLEAN)"))
            conn.execute(sa.text("CREATE TABLE sys_menu (id INTEGER PRIMARY KEY, parent_id INTEGER, permission VARCHAR(191), status INTEGER, is_deleted BOOLEAN)"))
            conn.execute(sa.text("CREATE TABLE sys_role_menus (role_id INTEGER, menu_id INTEGER, PRIMARY KEY (role_id, menu_id))"))

            conn.execute(sa.text("INSERT INTO sys_role VALUES (1, 'finance', 0, false), (2, 'hrbp', 0, false)"))
            conn.execute(sa.text("""
                INSERT INTO sys_menu VALUES
                    (1, NULL, NULL, 0, false),
                    (2, 1, 'module_perf:contract:query', 0, false),
                    (3, 2, 'module_perf:contract:edit', 0, false),
                    (4, 1, 'module_perf:review:query', 0, false),
                    (5, 4, 'module_perf:review:save', 0, false)
            """))
            for role in ("finance", "hrbp"):
                for object_code, field_code in (
                    ("contract_target", "yearTarget"),
                    ("contract_target", "weight"),
                    ("contract_target", "indexName"),
                    ("self_evaluation", "itemScore"),
                    ("self_evaluation", "selfEvalDesc"),
                    ("self_evaluation", "indexName"),
                ):
                    conn.execute(
                        sa.text("""
                            INSERT INTO biz_field_permission
                                (object_code, field_code, target_type, target_value, permission_level, is_deleted)
                            VALUES (:object_code, :field_code, 'role', :role, 'read', false)
                        """),
                        {"object_code": object_code, "field_code": field_code, "role": role},
                    )

            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()

            levels = dict(
                conn.execute(sa.text("""
                    SELECT object_code || ':' || field_code, permission_level
                    FROM biz_field_permission WHERE target_value = 'finance'
                """)).all()
            )
            assert levels["contract_target:yearTarget"] == "edit"
            assert levels["contract_target:weight"] == "edit"
            assert levels["contract_target:indexName"] == "read"
            assert levels["self_evaluation:itemScore"] == "edit"
            assert levels["self_evaluation:selfEvalDesc"] == "edit"
            assert levels["self_evaluation:indexName"] == "read"

            pairs = set(conn.execute(sa.text("SELECT role_id, menu_id FROM sys_role_menus")).all())
            assert pairs == {(role_id, menu_id) for role_id in (1, 2) for menu_id in (1, 2, 3, 4, 5)}
    finally:
        engine.dispose()
