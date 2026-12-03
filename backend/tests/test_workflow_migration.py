"""P2.1 工作流协议迁移：新增表/列且保留既有审批数据。"""

import importlib

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

migration = importlib.import_module("app.alembic.versions.2026_12_05_workflow_protocol")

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
                INSERT INTO biz_approval_log
                    (instance_id, node_code, action, operator_name, uuid, is_deleted, created_time, updated_time)
                VALUES (1, 'review', 'approve', '张三', 'legacy-log', 0, '2026-12-01 00:00:00', '2026-12-01 00:00:00')
            """))

            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()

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
    finally:
        engine.dispose()
