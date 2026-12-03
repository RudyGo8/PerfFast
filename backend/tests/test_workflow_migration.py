"""P2.1 工作流协议迁移：新增表/列且保留既有审批数据。"""

import importlib

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

protocol_migration = importlib.import_module("app.alembic.versions.2026_12_05_workflow_protocol")
active_guard_migration = importlib.import_module("app.alembic.versions.2026_12_05_workflow_active_guard")
node_exec_migration = importlib.import_module("app.alembic.versions.2026_12_05_workflow_node_exec")
branch_slot_migration = importlib.import_module("app.alembic.versions.2026_12_05_workflow_branch_slot")
permission_migration = importlib.import_module("app.alembic.versions.2026_12_06_workflow_permissions")
runtime_instance_migration = importlib.import_module("app.alembic.versions.2026_12_07_workflow_runtime_instance")
runtime_log_node_migration = importlib.import_module("app.alembic.versions.2026_12_07_workflow_runtime_log_node")

MIXIN_COLUMNS = """
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid VARCHAR(64) NOT NULL,
    is_deleted BOOLEAN NOT NULL DEFAULT 0,
    created_time DATETIME NOT NULL,
    updated_time DATETIME NOT NULL,
    deleted_time DATETIME,
    created_id INTEGER,
    updated_id INTEGER,
    deleted_id INTEGER
"""


def create_legacy_schema(conn) -> None:
    conn.execute(sa.text("CREATE TABLE sys_user (id INTEGER PRIMARY KEY)"))
    conn.execute(sa.text("CREATE TABLE sys_dept (id INTEGER PRIMARY KEY)"))
    conn.execute(sa.text("CREATE TABLE biz_period (id INTEGER PRIMARY KEY)"))
    conn.execute(sa.text(f"""
        CREATE TABLE biz_approval_instance (
            biz_type VARCHAR(50) NOT NULL,
            biz_id INTEGER NOT NULL,
            biz_title VARCHAR(200),
            status VARCHAR(30) NOT NULL DEFAULT 'pending',
            current_seq INTEGER NOT NULL DEFAULT 1,
            total_nodes INTEGER NOT NULL DEFAULT 1,
            round INTEGER NOT NULL DEFAULT 1,
            submitter_id INTEGER,
            submitted_at DATETIME,
            completed_at DATETIME,
            payload_snapshot JSON,
            payload_patch JSON,
            resubmit_policy VARCHAR(20) NOT NULL DEFAULT 'allow',
            version INTEGER NOT NULL DEFAULT 0,
            {MIXIN_COLUMNS}
        )
    """))
    conn.execute(sa.text(f"""
        CREATE TABLE biz_approval_node (
            instance_id INTEGER NOT NULL,
            seq INTEGER NOT NULL,
            node_code VARCHAR(50) NOT NULL,
            node_name VARCHAR(100),
            approver_role VARCHAR(50),
            assignee_id INTEGER,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            acted_at DATETIME,
            comment TEXT,
            capabilities JSON,
            {MIXIN_COLUMNS}
        )
    """))
    conn.execute(sa.text(f"""
        CREATE TABLE biz_approval_log (
            instance_id INTEGER NOT NULL,
            node_code VARCHAR(50),
            action VARCHAR(30) NOT NULL,
            operator_id INTEGER,
            operator_name VARCHAR(100),
            comment TEXT,
            from_status VARCHAR(30),
            to_status VARCHAR(30),
            {MIXIN_COLUMNS}
        )
    """))
    conn.execute(sa.text("""
        CREATE TABLE sys_role (
            id INTEGER PRIMARY KEY,
            code VARCHAR(64),
            is_deleted BOOLEAN NOT NULL DEFAULT 0
        )
    """))
    conn.execute(sa.text("""
        CREATE TABLE sys_role_menus (
            role_id INTEGER NOT NULL,
            menu_id INTEGER NOT NULL,
            PRIMARY KEY (role_id, menu_id)
        )
    """))
    conn.execute(sa.text("""
        CREATE TABLE sys_menu (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(64) NOT NULL,
            type INTEGER NOT NULL,
            "order" INTEGER NOT NULL,
            permission VARCHAR(100),
            icon VARCHAR(50),
            route_name VARCHAR(100),
            route_path VARCHAR(200),
            component_path VARCHAR(200),
            status INTEGER NOT NULL DEFAULT 0,
            keep_alive BOOLEAN NOT NULL DEFAULT 1,
            hidden BOOLEAN NOT NULL DEFAULT 0,
            always_show BOOLEAN NOT NULL DEFAULT 0,
            title VARCHAR(50),
            params JSON,
            affix BOOLEAN NOT NULL DEFAULT 0,
            redirect VARCHAR(200),
            description TEXT,
            link VARCHAR(500),
            is_iframe BOOLEAN NOT NULL DEFAULT 0,
            is_hide_tab BOOLEAN NOT NULL DEFAULT 0,
            active_path VARCHAR(200),
            show_badge BOOLEAN NOT NULL DEFAULT 0,
            show_text_badge VARCHAR(20),
            scope VARCHAR(20) NOT NULL DEFAULT 'web',
            parent_id INTEGER,
            uuid VARCHAR(64) NOT NULL,
            is_deleted BOOLEAN NOT NULL DEFAULT 0,
            created_time DATETIME NOT NULL,
            updated_time DATETIME NOT NULL,
            UNIQUE (uuid)
        )
    """))


def test_migration_creates_workflow_tables_and_keeps_history() -> None:
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            create_legacy_schema(conn)
            conn.execute(sa.text("""
                INSERT INTO biz_approval_instance
                    (biz_type, biz_id, biz_title, status, current_seq, total_nodes, round, resubmit_policy, version,
                     uuid, is_deleted, created_time, updated_time)
                VALUES ('contract', 7, '历史合约', 'approved', 2, 2, 1, 'allow', 0,
                        'legacy-instance', 0, '2026-12-01 00:00:00', '2026-12-01 00:00:00')
            """))
            conn.execute(sa.text("""
                INSERT INTO biz_approval_node
                    (instance_id, seq, node_code, status, uuid, is_deleted, created_time, updated_time)
                VALUES (1, 1, 'review', 'approved', 'legacy-node', 0, '2026-12-01 00:00:00', '2026-12-01 00:00:00')
            """))
            conn.execute(sa.text("""
                INSERT INTO biz_approval_instance
                    (biz_type, biz_id, biz_title, status, current_seq, total_nodes, round, resubmit_policy, version,
                     uuid, is_deleted, created_time, updated_time)
                VALUES ('contract', 8, '进行中合约', 'pending', 1, 2, 1, 'allow', 0,
                        'legacy-pending', 0, '2026-12-01 00:00:00', '2026-12-01 00:00:00')
            """))
            conn.execute(sa.text("""
                INSERT INTO biz_approval_log
                    (instance_id, node_code, action, operator_name, uuid, is_deleted, created_time, updated_time)
                VALUES (1, 'review', 'approve', '张三', 'legacy-log', 0, '2026-12-01 00:00:00', '2026-12-01 00:00:00')
            """))
            conn.execute(sa.text("INSERT INTO sys_role VALUES (5, 'president_office_ops', 0)"))

            for step in (
                protocol_migration,
                active_guard_migration,
                node_exec_migration,
                branch_slot_migration,
                permission_migration,
                runtime_instance_migration,
                runtime_log_node_migration,
            ):
                with Operations.context(MigrationContext.configure(conn)):
                    step.upgrade()

            tables = {
                row[0]
                for row in conn.execute(
                    sa.text("SELECT name FROM sqlite_master WHERE type = 'table'")
                ).all()
            }
            assert {
                "biz_workflow_definition",
                "biz_workflow_version",
                "biz_workflow_task",
                "biz_workflow_outbox",
            } <= tables

            instance_columns = {
                row[1] for row in conn.execute(sa.text("PRAGMA table_info(biz_approval_instance)")).all()
            }
            assert {
                "definition_id",
                "definition_version_id",
                "period_id",
                "dept_id",
                "current_node_key",
                "definition_snapshot",
                "active_key",
                "active_node_keys",
            } <= instance_columns
            node_columns = {
                row[1] for row in conn.execute(sa.text("PRAGMA table_info(biz_approval_node)")).all()
            }
            assert {"node_key", "node_type", "approve_mode", "round", "handler_snapshot"} <= node_columns
            log_columns = {
                row[1] for row in conn.execute(sa.text("PRAGMA table_info(biz_approval_log)")).all()
            }
            assert {"node_id", "task_id", "round", "detail"} <= log_columns

            legacy = conn.execute(sa.text("""
                SELECT biz_type, biz_id, status, round FROM biz_approval_instance WHERE uuid = 'legacy-instance'
            """)).one()
            assert tuple(legacy) == ("contract", 7, "approved", 1)
            assert conn.execute(sa.text("SELECT COUNT(*) FROM biz_approval_node")).scalar() == 1
            assert conn.execute(sa.text("SELECT COUNT(*) FROM biz_approval_log")).scalar() == 1
            assert conn.execute(sa.text("""
                SELECT round FROM biz_approval_node WHERE uuid = 'legacy-node'
            """)).scalar() == 1
            assert conn.execute(sa.text("""
                SELECT active_key FROM biz_approval_instance WHERE uuid = 'legacy-pending'
            """)).scalar() == "contract:8"
            assert conn.execute(sa.text("""
                SELECT branch_key FROM biz_approval_node WHERE uuid = 'legacy-node'
            """)).scalar() == ""
            assert "version_slot" in {
                row[1] for row in conn.execute(sa.text("PRAGMA table_info(biz_workflow_version)")).all()
            }
            assert "parent_node_id" in {
                row[1] for row in conn.execute(sa.text("PRAGMA table_info(biz_approval_node)")).all()
            }

            permissions = {
                row[0]
                for row in conn.execute(
                    sa.text("SELECT permission FROM sys_menu WHERE permission LIKE 'module_perf:workflow:%'")
                ).all()
            }
            assert permissions == {
                "module_perf:workflow:query",
                "module_perf:workflow:edit",
                "module_perf:workflow:publish",
                "module_perf:workflow:manage",
            }
            assert conn.execute(sa.text("SELECT COUNT(*) FROM sys_role_menus WHERE role_id = 5")).scalar() == 5

            def unique_columns(table: str) -> set[tuple[str, ...]]:
                result = set()
                for index in conn.execute(sa.text(f"PRAGMA index_list({table})")).all():
                    if not index[2]:
                        continue
                    result.add(tuple(row[2] for row in conn.execute(sa.text(f"PRAGMA index_info({index[1]})")).all()))
                return result

            assert ("active_key",) in unique_columns("biz_approval_instance")
            assert ("instance_id", "node_key", "round", "branch_key") in unique_columns("biz_approval_node")
            assert ("definition_id", "version_slot") in unique_columns("biz_workflow_version")
            assert ("idempotency_key",) in unique_columns("biz_approval_log")
            assert {
                "reject_target",
                "archived_at",
                "archived_id",
            } <= {row[1] for row in conn.execute(sa.text("PRAGMA table_info(biz_approval_instance)")).all()}
            assert "reject_to" in {
                row[1] for row in conn.execute(sa.text("PRAGMA table_info(biz_approval_node)")).all()
            }
            assert "idempotency_key" in {
                row[1] for row in conn.execute(sa.text("PRAGMA table_info(biz_approval_log)")).all()
            }
    finally:
        engine.dispose()
