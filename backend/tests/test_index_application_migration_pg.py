"""P3.3 PostgreSQL 迁移兼容：存量 P3.2 数据回填与重复 change_id 清理。

与 SQLite 迁移用例相同的场景，额外验证 PostgreSQL 方言下的 JSONB 回填、
唯一约束与批量重建。需要独立 PostgreSQL 库（勿指向开发库）：

    AI_INTEGRATION_PG=1 DATABASE_NAME=perf_fast_p33_it \
    DATABASE_HOST=127.0.0.1 DATABASE_PORT=5436 DATABASE_USER=postgres DATABASE_PASSWORD=123456 \
    uv run pytest tests/test_index_application_migration_pg.py -q
"""

from __future__ import annotations

import json
import os
from importlib import import_module

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config.setting import settings

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1",
    reason="需要独立 PostgreSQL：设置 AI_INTEGRATION_PG=1 并指向一次性测试库",
)

SCHEMA = "p33_migration"


@pytest.fixture
async def conn():
    engine = create_async_engine(settings.ASYNC_DB_URI)
    async with engine.begin() as connection:
        await connection.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        await connection.execute(text(f"CREATE SCHEMA {SCHEMA}"))
        await connection.execute(text(f"SET search_path TO {SCHEMA}"))
        await connection.execute(text("CREATE TABLE sys_user (id INTEGER PRIMARY KEY, dept_id INTEGER)"))
        await connection.execute(text("CREATE TABLE sys_dept (id INTEGER PRIMARY KEY, name VARCHAR(200))"))
        await connection.execute(
            text(
                """
                CREATE TABLE biz_index_code_seq (
                    id SERIAL PRIMARY KEY, uuid VARCHAR(64) NOT NULL, is_deleted BOOLEAN NOT NULL DEFAULT false,
                    created_time TIMESTAMPTZ NOT NULL, updated_time TIMESTAMPTZ NOT NULL, deleted_time TIMESTAMPTZ,
                    prefix VARCHAR(2) NOT NULL, current_value INTEGER NOT NULL
                )
                """
            )
        )
        await connection.execute(
            text(
                """
                CREATE TABLE biz_index_library (
                    id INTEGER PRIMARY KEY, uuid VARCHAR(64), version INTEGER, name VARCHAR(500), code VARCHAR(50),
                    index_type VARCHAR(50), attribute VARCHAR(20), category VARCHAR(100), depts TEXT,
                    depts_truncated BOOLEAN NOT NULL DEFAULT false, source_dept_id INTEGER, definition TEXT,
                    target_ref TEXT, history TEXT, status INTEGER, effective_at TIMESTAMPTZ, expired_at TIMESTAMPTZ,
                    creator_id INTEGER, creator_name VARCHAR(100), sort_order INTEGER NOT NULL DEFAULT 0,
                    created_time TIMESTAMPTZ, is_deleted BOOLEAN NOT NULL DEFAULT false
                )
                """
            )
        )
        await connection.execute(
            text(
                """
                CREATE TABLE biz_index_library_version (
                    id INTEGER PRIMARY KEY, uuid VARCHAR(64) NOT NULL, is_deleted BOOLEAN NOT NULL DEFAULT false,
                    created_time TIMESTAMPTZ NOT NULL, updated_time TIMESTAMPTZ NOT NULL, deleted_time TIMESTAMPTZ,
                    index_id INTEGER NOT NULL, version INTEGER NOT NULL, change_id INTEGER,
                    change_type VARCHAR(20) NOT NULL, snapshot JSONB NOT NULL, before_snapshot JSONB, diff JSONB,
                    change_reason TEXT, operator_id INTEGER, operator_name VARCHAR(100), effective_from TIMESTAMPTZ
                )
                """
            )
        )
        await connection.execute(
            text(
                """
                CREATE TABLE biz_index_change (
                    id INTEGER PRIMARY KEY, uuid VARCHAR(64) NOT NULL, is_deleted BOOLEAN NOT NULL DEFAULT false,
                    created_time TIMESTAMPTZ NOT NULL, updated_time TIMESTAMPTZ NOT NULL, deleted_time TIMESTAMPTZ,
                    change_type VARCHAR(20) NOT NULL, index_id INTEGER, index_name VARCHAR(500),
                    before_data JSONB, after_data JSONB, status VARCHAR(30) NOT NULL, base_version INTEGER,
                    current_round INTEGER NOT NULL DEFAULT 1, total_rounds INTEGER NOT NULL DEFAULT 3,
                    is_pending_inclusion BOOLEAN NOT NULL DEFAULT false,
                    ops_approver_id INTEGER, ops_approver_name VARCHAR(100), ops_approved_at TIMESTAMPTZ,
                    ops_reject_reason TEXT, emt_approver_id INTEGER, emt_approver_name VARCHAR(100),
                    emt_approved_at TIMESTAMPTZ, emt_reject_reason TEXT, coo_approver_id INTEGER,
                    coo_approver_name VARCHAR(100), coo_approved_at TIMESTAMPTZ, coo_reject_reason TEXT,
                    applied_at TIMESTAMPTZ, applicant_id INTEGER, applicant_name VARCHAR(100)
                )
                """
            )
        )
        await connection.execute(text("INSERT INTO sys_dept (id, name) VALUES (10, '一级部门')"))
        await connection.execute(text("INSERT INTO sys_user (id, dept_id) VALUES (1, 10)"))
        await connection.execute(
            text(
                """
                INSERT INTO biz_index_change
                    (id, uuid, created_time, updated_time, change_type, index_name, after_data, status,
                     current_round, total_rounds, is_pending_inclusion, applied_at, applicant_id, applicant_name,
                     ops_approver_id, ops_approver_name, ops_approved_at,
                     emt_approver_id, emt_approver_name, emt_approved_at,
                     coo_approver_id, coo_approver_name, coo_approved_at)
                VALUES
                    (1, 'c1', '2026-01-01', '2026-01-01', 'create', '  营 收  增长率 ',
                     '{"name": "  营 收  增长率 "}', 'approved', 3, 3, false, '2026-01-01', 1, '申请人',
                     2, '运营', '2026-01-02', 3, 'EMT', '2026-01-03', 4, 'COO', '2026-01-04'),
                    (2, 'c2', '2026-01-05', '2026-01-05', 'create', '候选指标',
                     '{"name": "候选指标"}', 'pending', 1, 1, true, NULL, 1, '申请人',
                     NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL)
                """
            )
        )
        await connection.execute(
            text(
                """
                INSERT INTO biz_index_library
                    (id, uuid, version, name, code, index_type, category, status, created_time, is_deleted, sort_order)
                VALUES (1, 'i1', 2, '  营 收  增长率 ', 'B001', '业务指标', '通用业务', 0, '2026-01-01', false, 1)
                """
            )
        )
        await connection.execute(
            text(
                """
                INSERT INTO biz_index_library_version
                    (id, uuid, created_time, updated_time, index_id, version, change_id, change_type, snapshot)
                VALUES
                    (1, 'v1', '2026-01-01', '2026-01-01', 1, 1, 1, 'create', '{}'),
                    (2, 'v2', '2026-01-02', '2026-01-02', 1, 2, 1, 'update', '{}')
                """
            )
        )

        migration = import_module("app.alembic.versions.2026_12_09_index_application_governance")

        def run_upgrade(sync_conn) -> None:
            with Operations.context(MigrationContext.configure(sync_conn)):
                migration.upgrade()

        await connection.run_sync(run_upgrade)
        try:
            yield connection
        finally:
            await connection.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
    await engine.dispose()


async def test_postgres_migration_backfills_and_deduplicates(conn) -> None:
    changes = (
        await conn.execute(
            text(
                "SELECT id, change_no, name_norm, submit_count, applicant_dept_name, approval_history "
                "FROM biz_index_change ORDER BY id"
            )
        )
    ).mappings().all()
    assert [row["change_no"] for row in changes] == ["IC000001", "IC000002"]
    assert changes[0]["name_norm"] == "营收增长率"
    assert changes[0]["submit_count"] == 1
    assert changes[1]["submit_count"] == 0
    assert changes[0]["applicant_dept_name"] == "一级部门"
    history = changes[0]["approval_history"]
    if isinstance(history, str):
        history = json.loads(history)
    assert [entry["action"] for entry in history] == ["submit", "approve", "approve", "approve"]

    library = (
        await conn.execute(text("SELECT name_norm, source_change_id FROM biz_index_library WHERE id = 1"))
    ).mappings().one()
    assert library["name_norm"] == "营收增长率"
    assert library["source_change_id"] == 1

    versions = (
        await conn.execute(text("SELECT id, change_id FROM biz_index_library_version ORDER BY id"))
    ).all()
    assert [(row[0], row[1]) for row in versions] == [(1, 1), (2, None)]

    sequence = await conn.scalar(text("SELECT current_value FROM biz_index_code_seq WHERE prefix = 'IC'"))
    assert sequence == 2
