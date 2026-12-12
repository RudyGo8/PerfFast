import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401 - ORM mappings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.editor_auth_schema import (
    EditorAuthCreateSchema,
    EditorAuthStatusSchema,
    EditorAuthUpdateSchema,
)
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


async def test_global_and_period_grants_coexist_and_toggle_independently(session):
    service = EditorAuthService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), session)
    args = {"dept_id": 1, "user_ids": [2], "modules": ["contract"]}
    assert (await service.create(EditorAuthCreateSchema(**args))).created == 1
    assert (await service.create(EditorAuthCreateSchema(**args, period_id=1))).created == 1
    assert (await service.create(EditorAuthCreateSchema(**args, period_id=2))).created == 1
    assert (await service.create(EditorAuthCreateSchema(**args, period_id=2))).skipped == 1
    assert (await service.create(EditorAuthCreateSchema(**args))).skipped == 1

    page = await service.get_grants()
    assert page.total == 3
    assert {grant.period_id for grant in page.items} == {None, 1, 2}
    assert all(grant.modules == ["contract"] and grant.mode == "inherit" for grant in page.items)

    grant = next(item for item in page.items if item.period_id == 2)
    assert await service.set_status(EditorAuthStatusSchema(ids=grant.ids, status=1, reason="编制期结束")) == 1
    assert dict((await session.execute(select(EditorAuthModel.period_id, EditorAuthModel.status))).all()) == {
        None: 0,
        1: 0,
        2: 1,
    }
    stats = await service.stats()
    assert (stats.active, stats.assistants, stats.disabled, stats.revoked) == (2, 1, 1, 0)
    history = await service.history(dept_id=1, user_id=2, period_id=2)
    assert history[0].summary == "授权状态：生效 → 停用（编制期结束）"


async def test_update_replaces_modules_and_keeps_custom_perms(session):
    service = EditorAuthService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), session)
    await service.create(EditorAuthCreateSchema(dept_id=1, user_ids=[2], modules=["contract", "self_evaluation"]))

    grant = await service.update(
        EditorAuthUpdateSchema(
            dept_id=1,
            user_id=2,
            modules=["self_evaluation", "data_collection"],
            mode="custom",
            custom_perms=["财务指标", "财务指标", "业务指标"],
        )
    )
    assert sorted(grant.modules) == ["data_collection", "self_evaluation"]
    assert grant.mode == "custom"
    assert grant.custom_perms == ["财务指标", "业务指标"]
    statuses = dict(
        (await session.execute(select(EditorAuthModel.module, EditorAuthModel.status))).all()
    )
    assert statuses == {"contract": 1, "self_evaluation": 0, "data_collection": 0}

    with pytest.raises(CustomException, match="请至少勾选 1 项"):
        await service.update(
            EditorAuthUpdateSchema(dept_id=1, user_id=2, modules=["contract"], mode="custom", custom_perms=[])
        )


async def test_disabled_assistant_is_auto_revoked(session):
    service = EditorAuthService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), session)
    await service.create(EditorAuthCreateSchema(dept_id=1, user_ids=[2], modules=["contract"]))
    user = await session.get(UserModel, 2)
    user.status = 1
    await session.flush()

    assert (await service.check_invalid()).revoked == 1
    assert (await service.check_invalid()).revoked == 0
    stats = await service.stats()
    assert (stats.active, stats.revoked) == (0, 1)
    history = await service.history(dept_id=1, user_id=2, period_id=None)
    assert history[0].operator_name == "系统组织同步"


async def test_editor_grant_refuses_disabled_period(session):
    service = EditorAuthService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), session)
    with pytest.raises(CustomException, match="考核周期不存在或已停用"):
        await service.create(EditorAuthCreateSchema(dept_id=1, user_ids=[2], modules=["contract"], period_id=3))
