"""验证 V5 数据迁移与空指标库初始化。"""

from importlib import import_module

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.base_model import MappedBase
from app.modules.perf.index.model import IndexLibraryDeptModel, IndexLibraryModel
from app.modules.system.dept.model import DeptModel
from app.scripts.initialize import InitializeData  # noqa: F401  注册全部 ORM 模型
from scripts import import_index_v5


@pytest.fixture
def published_v5(monkeypatch):
    rows = [
        import_index_v5.V5Row("B001", "保留指标", "V5 定义", "业务指标", None, "业务部", "业务部", 0),
        import_index_v5.V5Row("B002", "新增指标", "V5 定义", "业务指标", None, "通用", "业务部", 0),
    ]
    monkeypatch.setattr(import_index_v5, "load_published_rows", lambda: rows)
    engine = create_engine("sqlite://")
    try:
        MappedBase.metadata.create_all(engine)
        with engine.begin() as connection, Session(connection) as db:
            yield connection, db
    finally:
        engine.dispose()


def test_revision_reuses_metric_identity_and_replaces_scope(published_v5):
    connection, db = published_v5
    old = IndexLibraryModel(name="保留指标", index_type="业务指标", category="通用业务")
    removed = IndexLibraryModel(name="淘汰指标", index_type="业务指标", category="通用业务")
    db.add_all([old, removed])
    db.flush()
    old_id, old_uuid = old.id, old.uuid

    migration = import_module("app.alembic.versions.2026_12_03_index_v5")

    with Operations.context(MigrationContext.configure(connection)):
        migration.upgrade()
    db.expire_all()

    active = db.scalars(select(IndexLibraryModel).where(IndexLibraryModel.is_deleted.is_(False)).order_by(IndexLibraryModel.code)).all()
    assert [(row.code, row.name) for row in active] == [("B001", "保留指标"), ("B002", "新增指标")]
    assert (active[0].id, active[0].uuid) == (old_id, old_uuid)
    assert removed.is_deleted and removed.deleted_time is not None
    dept_id = db.scalar(select(DeptModel.id).where(DeptModel.name == "业务部"))
    assert dept_id is not None and {row.source_dept_id for row in active} == {dept_id}
    assert db.execute(select(IndexLibraryDeptModel.index_id, IndexLibraryDeptModel.dept_id)).all() == [(old_id, dept_id)]


def test_empty_catalog_seed_preserves_existing_data(published_v5):
    _, db = published_v5

    import_index_v5.seed_published_v5(db)
    row = db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.code == "B001"))
    assert row is not None
    row.definition = "管理员调整"
    db.flush()

    import_index_v5.seed_published_v5(db)
    assert row.definition == "管理员调整"
