"""数据合集「涉及应用部门」：多值部门快照落库与更新。"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.demand.demand_schema import DataDemandCreateSchema, DataDemandUpdateSchema
from app.modules.perf.demand.demand_service import DataDemandService
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
def super_auth():
    return AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))


async def test_applied_depts_snapshot_and_update(db, super_auth):
    db.add(PeriodModel(id=1, period_code="TEST-H2", name="2026年下半年", is_current=True))
    db.add_all(
        [
            DeptModel(id=11, name="室外BU", code="D001", status=0),
            DeptModel(id=12, name="室内BU", code="D002", status=0),
        ]
    )
    await db.flush()
    service = DataDemandService(super_auth, db)

    created = await service.create(
        DataDemandCreateSchema(
            period_id=1,
            demand_content="项目综合评价",
            applied_dept_ids=[11, 12],
        )
    )
    assert created.applied_depts == [
        {"dept_id": 11, "dept_name": "室外BU"},
        {"dept_id": 12, "dept_name": "室内BU"},
    ]

    updated = await service.update(created.id, DataDemandUpdateSchema(applied_dept_ids=[12]))
    assert updated.applied_depts == [{"dept_id": 12, "dept_name": "室内BU"}]

    with pytest.raises(CustomException):
        await service.update(created.id, DataDemandUpdateSchema(applied_dept_ids=[999]))
