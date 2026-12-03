"""P3.2 迁移：版本表补字段与存量指标 V1 回填。"""

import json
from importlib import import_module

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def test_migration_backfills_versions_for_legacy_indexes() -> None:
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE sys_user (id INTEGER PRIMARY KEY)"))
            connection.execute(text("CREATE TABLE sys_dept (id INTEGER PRIMARY KEY, name VARCHAR(200))"))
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
            connection.execute(text("CREATE TABLE biz_index_library_dept (index_id INTEGER, dept_id INTEGER)"))
            connection.execute(
                text(
                    """
                    CREATE TABLE biz_index_library_version (
                        id INTEGER PRIMARY KEY, uuid VARCHAR(64) NOT NULL, is_deleted BOOLEAN NOT NULL DEFAULT 0,
                        created_time DATETIME NOT NULL, updated_time DATETIME NOT NULL, deleted_time DATETIME,
                        index_id INTEGER NOT NULL, version INTEGER NOT NULL, change_id INTEGER,
                        change_type VARCHAR(20) NOT NULL, snapshot JSON NOT NULL, effective_from DATETIME
                    )
                    """
                )
            )
            connection.execute(text("CREATE TABLE biz_index_change (id INTEGER PRIMARY KEY)"))

            connection.execute(
                text(
                    """
                    INSERT INTO biz_index_library
                        (id, uuid, version, name, code, index_type, category, depts, source_dept_id, definition,
                         status, effective_at, creator_id, creator_name, sort_order, created_time, is_deleted)
                    VALUES
                        (1, 'legacy-index-1', 1, '存量指标', 'T001', '团队管理与个人成长指标', '团队建设', '一级部门、二级部门', 10,
                         '存量定义', 0, '2026-01-02 00:00:00', 7, '存量创建人', 1, '2026-01-01 00:00:00', 0),
                        (2, 'legacy-index-2', 1, '已有版本指标', 'B001', '业务指标', '通用业务', NULL, NULL, '已有定义',
                         0, NULL, NULL, NULL, 2, '2026-01-01 00:00:00', 0)
                    """
                )
            )
            connection.execute(text("INSERT INTO sys_dept (id, name) VALUES (10, '一级部门'), (11, '二级部门')"))
            connection.execute(text("INSERT INTO biz_index_library_dept (index_id, dept_id) VALUES (1, 10), (1, 11)"))
            connection.execute(
                text(
                    """
                    INSERT INTO biz_index_library_version
                        (id, uuid, is_deleted, created_time, updated_time, index_id, version, change_type, snapshot)
                    VALUES (1, 'existing-version', 0, '2026-01-01 00:00:00', '2026-01-01 00:00:00', 2, 1, 'create', '{}')
                    """
                )
            )

            migration = import_module("app.alembic.versions.2026_12_08_index_version_lifecycle")
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()

            rows = connection.execute(
                text(
                    "SELECT index_id, version, change_type, snapshot, before_snapshot, diff, change_reason, "
                    "operator_id, operator_name, effective_from FROM biz_index_library_version ORDER BY index_id"
                )
            ).mappings().all()
            assert len(rows) == 2

            backfilled = rows[0]
            assert backfilled["index_id"] == 1 and backfilled["version"] == 1
            assert backfilled["change_type"] == "create"
            assert backfilled["change_reason"] == "存量指标版本回填"
            assert (backfilled["operator_id"], backfilled["operator_name"]) == (7, "存量创建人")
            assert _json(backfilled["before_snapshot"]) is None and _json(backfilled["diff"]) is None
            assert backfilled["effective_from"] is not None
            snapshot = _json(backfilled["snapshot"])
            assert isinstance(snapshot, dict)
            assert snapshot["uuid"] == "legacy-index-1"
            assert snapshot["indexType"] == "团队管理指标"
            assert snapshot["deptIds"] == [10, 11]
            assert snapshot["deptNames"] == ["一级部门", "二级部门"]
            assert snapshot["dataSourceId"] == 10
            assert snapshot["dataSourceName"] == "一级部门"
            assert snapshot["creatorId"] == 7 and snapshot["creatorName"] == "存量创建人"

            # 已有版本记录的指标不重复回填
            assert rows[1]["index_id"] == 2 and rows[1]["change_reason"] is None

            columns = {row[1] for row in connection.execute(text("PRAGMA table_info(biz_index_change)")).all()}
            assert "base_version" in columns
    finally:
        engine.dispose()
