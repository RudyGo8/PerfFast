"""P3.3 迁移：申请编号/名称归一/操作历史回填与重复落地清理。"""

import json
from importlib import import_module

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def test_migration_backfills_application_governance_fields() -> None:
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE sys_user (id INTEGER PRIMARY KEY, dept_id INTEGER)"))
            connection.execute(text("CREATE TABLE sys_dept (id INTEGER PRIMARY KEY, name VARCHAR(200))"))
            connection.execute(
                text(
                    """
                    CREATE TABLE biz_index_code_seq (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, uuid VARCHAR(64) NOT NULL,
                        is_deleted BOOLEAN NOT NULL DEFAULT 0, created_time DATETIME NOT NULL,
                        updated_time DATETIME NOT NULL, deleted_time DATETIME,
                        prefix VARCHAR(2) NOT NULL, current_value INTEGER NOT NULL
                    )
                    """
                )
            )
            connection.execute(
                text(
                    """
                    CREATE TABLE biz_index_library (
                        id INTEGER PRIMARY KEY, uuid VARCHAR(64), version INTEGER, name VARCHAR(500), code VARCHAR(50),
                        index_type VARCHAR(50), attribute VARCHAR(20), category VARCHAR(100), depts TEXT,
                        depts_truncated BOOLEAN NOT NULL DEFAULT 0, source_dept_id INTEGER, definition TEXT,
                        target_ref TEXT, history TEXT, status INTEGER, effective_at DATETIME, expired_at DATETIME,
                        creator_id INTEGER, creator_name VARCHAR(100), sort_order INTEGER, created_time DATETIME,
                        is_deleted BOOLEAN NOT NULL DEFAULT 0
                    )
                    """
                )
            )
            connection.execute(
                text(
                    """
                    CREATE TABLE biz_index_library_version (
                        id INTEGER PRIMARY KEY, uuid VARCHAR(64) NOT NULL, is_deleted BOOLEAN NOT NULL DEFAULT 0,
                        created_time DATETIME NOT NULL, updated_time DATETIME NOT NULL, deleted_time DATETIME,
                        index_id INTEGER NOT NULL, version INTEGER NOT NULL, change_id INTEGER,
                        change_type VARCHAR(20) NOT NULL, snapshot JSON NOT NULL, before_snapshot JSON, diff JSON,
                        change_reason TEXT, operator_id INTEGER, operator_name VARCHAR(100), effective_from DATETIME
                    )
                    """
                )
            )
            connection.execute(
                text(
                    """
                    CREATE TABLE biz_index_change (
                        id INTEGER PRIMARY KEY, uuid VARCHAR(64) NOT NULL, is_deleted BOOLEAN NOT NULL DEFAULT 0,
                        created_time DATETIME NOT NULL, updated_time DATETIME NOT NULL, deleted_time DATETIME,
                        change_type VARCHAR(20) NOT NULL, index_id INTEGER, index_name VARCHAR(500),
                        before_data JSON, after_data JSON, status VARCHAR(30) NOT NULL, base_version INTEGER,
                        current_round INTEGER NOT NULL DEFAULT 1, total_rounds INTEGER NOT NULL DEFAULT 3,
                        is_pending_inclusion BOOLEAN NOT NULL DEFAULT 0,
                        ops_approver_id INTEGER, ops_approver_name VARCHAR(100), ops_approved_at DATETIME,
                        ops_reject_reason TEXT, emt_approver_id INTEGER, emt_approver_name VARCHAR(100),
                        emt_approved_at DATETIME, emt_reject_reason TEXT, coo_approver_id INTEGER,
                        coo_approver_name VARCHAR(100), coo_approved_at DATETIME, coo_reject_reason TEXT,
                        applied_at DATETIME, applicant_id INTEGER, applicant_name VARCHAR(100)
                    )
                    """
                )
            )

            connection.execute(text("INSERT INTO sys_dept (id, name) VALUES (10, '一级部门')"))
            connection.execute(text("INSERT INTO sys_user (id, dept_id) VALUES (1, 10)"))
            connection.execute(
                text(
                    """
                    INSERT INTO biz_index_change
                        (id, uuid, created_time, updated_time, change_type, index_name, after_data, status,
                         current_round, total_rounds, is_pending_inclusion, applied_at, applicant_id, applicant_name,
                         ops_approver_id, ops_approver_name, ops_approved_at,
                         emt_approver_id, emt_approver_name, emt_approved_at,
                         coo_approver_id, coo_approver_name, coo_approved_at)
                    VALUES
                        (1, 'change-1', '2026-01-01 00:00:00', '2026-01-01 00:00:00', 'create',
                         '  营 收  增长率 ', '{"name": "  营 收  增长率 "}', 'approved', 3, 3, 0,
                         '2026-01-01 00:00:00', 1, '申请人',
                         2, '运营', '2026-01-02 00:00:00', 3, 'EMT', '2026-01-03 00:00:00',
                         4, 'COO', '2026-01-04 00:00:00'),
                        (2, 'change-2', '2026-01-05 00:00:00', '2026-01-05 00:00:00', 'create',
                         '候选指标', '{"name": "候选指标"}', 'pending', 1, 1, 1,
                         NULL, 1, '申请人', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL)
                    """
                )
            )
            connection.execute(
                text(
                    """
                    INSERT INTO biz_index_library
                        (id, uuid, version, name, code, index_type, category, status, created_time, is_deleted)
                    VALUES (1, 'idx-1', 2, '  营 收  增长率 ', 'B001', '业务指标', '通用业务', 0, '2026-01-01', 0)
                    """
                )
            )
            connection.execute(
                text(
                    """
                    INSERT INTO biz_index_library_version
                        (id, uuid, created_time, updated_time, index_id, version, change_id, change_type, snapshot)
                    VALUES
                        (1, 'v-1', '2026-01-01', '2026-01-01', 1, 1, 1, 'create', '{}'),
                        (2, 'v-2', '2026-01-02', '2026-01-02', 1, 2, 1, 'update', '{}')
                    """
                )
            )

            migration = import_module("app.alembic.versions.2026_12_09_index_application_governance")
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()

            changes = connection.execute(
                text(
                    "SELECT id, change_no, name_norm, submit_count, approval_history, applicant_dept_name, "
                    "duplicate_confirmed, request_id FROM biz_index_change ORDER BY id"
                )
            ).mappings().all()
            assert changes[0]["change_no"] == "IC000001"
            assert changes[1]["change_no"] == "IC000002"
            assert changes[0]["name_norm"] == "营收增长率"
            assert changes[0]["submit_count"] == 1
            assert changes[1]["submit_count"] == 0
            assert changes[0]["applicant_dept_name"] == "一级部门"
            assert changes[0]["duplicate_confirmed"] == 0
            assert changes[0]["request_id"] is None

            history = _json(changes[0]["approval_history"])
            assert [entry["action"] for entry in history] == ["submit", "approve", "approve", "approve"]
            assert history[-1]["status"] == "approved"
            assert _json(changes[1]["approval_history"])[0]["action"] == "create"

            sequence = connection.execute(
                text("SELECT current_value FROM biz_index_code_seq WHERE prefix = 'IC'")
            ).scalar()
            assert sequence == 2

            library = connection.execute(
                text("SELECT name_norm, source_change_id FROM biz_index_library WHERE id = 1")
            ).mappings().one()
            assert library["name_norm"] == "营收增长率"
            assert library["source_change_id"] == 1

            # 历史重复 change_id 保留最早一行，其余置空；唯一约束可继续拦截重复
            version_rows = connection.execute(
                text("SELECT id, change_id FROM biz_index_library_version ORDER BY id")
            ).all()
            assert [(row[0], row[1]) for row in version_rows] == [(1, 1), (2, None)]
            with pytest.raises(IntegrityError):
                connection.execute(
                    text(
                        """
                        INSERT INTO biz_index_library_version
                            (id, uuid, created_time, updated_time, index_id, version, change_id, change_type, snapshot)
                        VALUES (3, 'v-3', '2026-01-03', '2026-01-03', 1, 3, 1, 'update', '{}')
                        """
                    )
                )
    finally:
        engine.dispose()
