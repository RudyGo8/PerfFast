"""战略编号迁移应按年度和排序回填三层数据。"""

from importlib import import_module

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text

migration = import_module("app.alembic.versions.2026_12_25_1000_p4_strategy_code_backfill")


def test_strategy_revision_fits_alembic_version() -> None:
    assert len(migration.revision) <= 32


def test_strategy_code_backfill() -> None:
    with create_engine("sqlite://").begin() as conn:
        for table, field in (("biz_strategy", "year"), ("biz_strategy_l1", "strategy_id"), ("biz_strategy_l2", "level1_id")):
            conn.execute(text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, {field} INTEGER, sort_order INTEGER, code TEXT UNIQUE, is_deleted BOOLEAN)"))
        conn.execute(
            text("""INSERT INTO biz_strategy VALUES
            (1, 2026, 2, NULL, 0), (2, 2026, 1, NULL, 0), (3, 2027, 1, NULL, 0),
            (4, 2026, 0, 'custom', 0), (5, NULL, 0, NULL, 0), (6, 2026, 0, NULL, 1)""")
        )
        conn.execute(text("INSERT INTO biz_strategy_l1 VALUES (7, 1, 1, NULL, 0)"))
        conn.execute(text("INSERT INTO biz_strategy_l2 VALUES (8, 7, 1, NULL, 0)"))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        assert conn.scalars(text("SELECT code FROM biz_strategy ORDER BY id")).all() == ["S-26-02", "S-26-01", "S-27-01", "custom", None, None]
        assert conn.scalar(text("SELECT code FROM biz_strategy_l1")) == "L1-26-01"
        assert conn.scalar(text("SELECT code FROM biz_strategy_l2")) == "L2-26-01"
