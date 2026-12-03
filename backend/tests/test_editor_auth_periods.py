import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401 - ORM mappings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.editor_auth_schema import EditorAuthCreateSchema, EditorAuthDeleteSchema
from app.modules.perf.org.editor_auth_service import EditorAuthService
from app.modules.perf.org.model import EditorAuthModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel


@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine)() as db, db.begin():
            db.add_all([
                UserModel(id=1, username="admin", name="管理员", password="unused", is_superuser=True),
                UserModel(id=2, username="editor", name="编制人", password="unused"),
                DeptModel(id=1, name="业务部", code="D01"),
                PeriodModel(id=1, period_code="26H1", name="上半年"),
                PeriodModel(id=2, period_code="TEST-H2", name="下半年"),
                PeriodModel(id=3, period_code="27H1", name="已停用周期", status=1),
            ])
            await db.flush()
            yield db
    finally:
        await engine.dispose()


async def test_global_and_period_grants_coexist_and_revoke_independently(session):
    service = EditorAuthService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), session)
    args = {"dept_id": 1, "user_ids": [2], "modules": ["contract"]}
    assert (await service.create(EditorAuthCreateSchema(**args))).created == 1
    assert (await service.create(EditorAuthCreateSchema(**args, period_id=1))).created == 1
    assert (await service.create(EditorAuthCreateSchema(**args, period_id=2))).created == 1
    assert (await service.create(EditorAuthCreateSchema(**args, period_id=2))).skipped == 1
    assert (await service.create(EditorAuthCreateSchema(**args))).skipped == 1

    rows = (await service.get_rows()).items
    assert {row.period_id for row in rows} == {None, 1, 2}
    assert len(rows) == 3
    assert len((await service.get_list()).items[0].modules["contract"]) == 1

    await service.delete(EditorAuthDeleteSchema(dept_id=1, user_id=2, module="contract", period_id=2))
    assert dict((await session.execute(select(EditorAuthModel.period_id, EditorAuthModel.status))).all()) == {
        None: 0,
        1: 0,
        2: 1,
    }
    await service.delete(EditorAuthDeleteSchema(ids=[row.id for row in rows if row.period_id != 2]))
    assert (await service.get_rows()).total == 0


async def test_editor_grant_refuses_disabled_period(session):
    service = EditorAuthService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), session)
    with pytest.raises(CustomException, match="考核周期不存在或已停用"):
        await service.create(EditorAuthCreateSchema(dept_id=1, user_ids=[2], modules=["contract"], period_id=3))
