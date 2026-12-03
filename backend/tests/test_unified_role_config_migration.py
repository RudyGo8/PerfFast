"""统一角色的旧授权回填与回退保护。"""

import importlib

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

migration = importlib.import_module("app.alembic.versions.2026_12_03_unified_role_config")


def test_role_migration_preserves_legacy_duties_and_scope() -> None:
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            conn.execute(sa.text("CREATE TABLE sys_role (id INTEGER PRIMARY KEY, code VARCHAR(64) NOT NULL)"))
            conn.execute(sa.text("INSERT INTO sys_role VALUES (1, 'editor'), (2, 'FZBJZ'), (3, 'ADMIN')"))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                assert conn.execute(
                    sa.text("SELECT id, code, duty_code, system_scope_enabled FROM sys_role ORDER BY id")
                ).all() == [(1, "editor", "editor", 0), (2, "FZBJZ", None, 1), (3, "ADMIN", None, 1)]
                conn.execute(sa.text("UPDATE sys_role SET duty_code = 'editor' WHERE id = 2"))
                with pytest.raises(RuntimeError, match="无法安全回退"):
                    migration.downgrade()
                conn.execute(sa.text("UPDATE sys_role SET duty_code = NULL WHERE id = 2"))
                migration.downgrade()
                assert [column["name"] for column in sa.inspect(conn).get_columns("sys_role")] == ["id", "code"]
    finally:
        engine.dispose()
