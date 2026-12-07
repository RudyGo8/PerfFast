"""角色迁移：补齐 13 个标准角色的职责描述，且不覆盖管理员自定义描述。"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "app" / "alembic" / "versions" / "2026_12_20_role_descriptions.py"
SEED = ROOT / "sql" / "sys_role.json"


def _load():
    spec = importlib.util.spec_from_file_location("role_descriptions", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def db():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table(
        "sys_role",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("description", sa.String(255)),
        sa.Column("is_deleted", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("updated_time", sa.DateTime),
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO sys_role (id, code, description, is_deleted) VALUES "
                "(1, 'SUPER_ADMIN', '平台唯一管理角色，拥有系统管理权限', 0),"
                "(2, 'emt', '绩效责任角色，菜单和业务操作权限须独立授权', 0),"
                "(3, 'index_collab', NULL, 0),"
                "(4, 'finance', '   ', 0),"
                "(5, 'dept_head', '经营合约目标制定、自评结果填写、经营合约签署', 0),"
                "(6, 'ceo', NULL, 1)"
            )
        )
    try:
        yield engine
    finally:
        engine.dispose()


def _run(module, engine, action: str) -> dict[int, str | None]:
    with engine.begin() as connection:
        module.op = SimpleNamespace(get_bind=lambda: connection)
        getattr(module, action)()
    with engine.connect() as connection:
        return {
            row.id: row.description
            for row in connection.execute(sa.text("SELECT id, description FROM sys_role"))
        }


def test_seed_matches_migration_descriptions():
    module = _load()
    seed_rows = {row["code"]: row["description"] for row in json.loads(SEED.read_text(encoding="utf-8"))}
    assert seed_rows == module.ROLE_DESCRIPTIONS
    assert all(desc and desc != module.LEGACY_PLACEHOLDER for desc in seed_rows.values())


def test_fills_blank_and_placeholder_while_preserving_custom_and_deleted(db):
    module = _load()

    rows = _run(module, db, "upgrade")

    assert rows[1] == module.ROLE_DESCRIPTIONS["SUPER_ADMIN"]
    assert rows[2] == module.ROLE_DESCRIPTIONS["emt"]
    assert rows[3] == module.ROLE_DESCRIPTIONS["index_collab"]
    assert rows[4] == module.ROLE_DESCRIPTIONS["finance"]
    assert rows[5] == "经营合约目标制定、自评结果填写、经营合约签署"
    assert rows[6] is None


def test_upgrade_and_downgrade_preserve_custom_descriptions(db):
    module = _load()
    _run(module, db, "upgrade")

    rows = _run(module, db, "downgrade")

    assert rows[1] == module.ROLE_DESCRIPTIONS["SUPER_ADMIN"]
    assert rows[2] == module.LEGACY_PLACEHOLDER
    assert rows[3] == module.LEGACY_PLACEHOLDER
    assert rows[5] == "经营合约目标制定、自评结果填写、经营合约签署"
    assert rows[6] is None
