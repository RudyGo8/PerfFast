"""P3.3 PostgreSQL 集成：查重并发、待收录并发、request_id 幂等与重复落地。

需要独立 PostgreSQL 库（勿指向开发库）：

    AI_INTEGRATION_PG=1 DATABASE_NAME=perf_fast_p33_it \
    DATABASE_HOST=127.0.0.1 DATABASE_PORT=5436 DATABASE_USER=postgres DATABASE_PASSWORD=123456 \
    uv run pytest tests/test_index_application_pg.py -q
"""

from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.exceptions import CustomException
from app.modules.perf.index.change_service import IndexChangeService
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryModel, IndexLibraryVersionModel
from app.modules.perf.index.pending_service import PendingIndexService
from app.modules.perf.index.schema import IndexCreateSchema, PendingIndexCreateSchema, PendingIndexSubmitSchema
from app.modules.perf.org.model import DeptProfileModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.index_workflow_support import business_auth, install_index_workflows

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1",
    reason="需要独立 PostgreSQL：设置 AI_INTEGRATION_PG=1 并指向一次性测试库",
)

AUTH = business_auth(1, "PG申请管理员", dept_id=3)


@pytest.fixture
async def engine():
    eng = create_async_engine(settings.ASYNC_DB_URI)
    async with eng.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(MappedBase.metadata.create_all)
    try:
        yield eng
    finally:
        await eng.dispose()


@pytest.fixture
async def maker(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


async def _ensure_seed(maker: async_sessionmaker[AsyncSession]) -> None:
    async with maker() as db, db.begin():
        for dept_id, name, parent_id in ((1, "PG一级部门", None), (3, "PG取数源部门", None)):
            if await db.get(DeptModel, dept_id) is None:
                db.add(DeptModel(id=dept_id, name=name, code=f"P33-D{dept_id}", status=0, order=0, parent_id=parent_id))
            if await db.scalar(select(DeptProfileModel.id).where(DeptProfileModel.dept_id == dept_id)) is None:
                db.add(DeptProfileModel(dept_id=dept_id, dept_type="经营体"))
        await db.flush()
        if await db.get(UserModel, 1) is None:
            db.add(UserModel(id=1, username="pg_index_app_admin", name="PG申请管理员", password="unused", dept_id=3))
            await db.flush()
        for code, name in (("president_office_ops", "总裁办运营"), ("emt", "分管EMT"), ("coo", "COO")):
            role = await db.scalar(select(RoleModel).where(RoleModel.code == code))
            if role is None:
                role = RoleModel(name=name, code=code, duty_code=code)
                db.add(role)
                await db.flush()
            if await db.scalar(
                select(UserRolesModel.user_id).where(UserRolesModel.user_id == 1, UserRolesModel.role_id == role.id)
            ) is None:
                db.add(UserRolesModel(user_id=1, role_id=role.id))
        await db.flush()
        await install_index_workflows(db)


def _payload(name: str, **overrides) -> IndexCreateSchema:
    payload = {"name": name, "index_type": "业务指标", "definition": "PG 定义", "source_dept_id": 3}
    payload.update(overrides)
    return IndexCreateSchema(**payload)


async def _approve(maker: async_sessionmaker[AsyncSession], change_id: int, rounds: int = 3) -> None:
    async with maker() as db, db.begin():
        service = IndexChangeService(AUTH, db)
        for _ in range(rounds):
            await service.approve(change_id, None)


async def test_concurrent_same_name_create_serializes_by_name_lock(maker) -> None:
    await _ensure_seed(maker)
    barrier = asyncio.Barrier(2)

    async def create():
        try:
            async with maker() as db, db.begin():
                await barrier.wait()
                result = await IndexLibraryService(AUTH, db).create_application(_payload("PG并发同名指标"))
            return "ok", int(result.id)
        except CustomException as exc:
            assert exc.code == 409
            return "conflict", None

    outcomes = sorted(await asyncio.gather(create(), create()))
    assert [item[0] for item in outcomes] == ["conflict", "ok"]
    winner_id = next(item[1] for item in outcomes if item[0] == "ok")
    assert winner_id is not None

    async with maker() as db:
        assert await db.scalar(
            select(func.count()).select_from(IndexChangeModel).where(IndexChangeModel.index_name == "PG并发同名指标")
        ) == 1
    await _approve(maker, winner_id)
    async with maker() as db:
        assert await db.scalar(
            select(func.count()).select_from(IndexLibraryModel).where(IndexLibraryModel.name == "PG并发同名指标")
        ) == 1


async def test_concurrent_pending_submit_one_wins(maker) -> None:
    await _ensure_seed(maker)
    async with maker() as db, db.begin():
        candidate = await PendingIndexService(AUTH, db).create(
            PendingIndexCreateSchema(index_name="PG并发收录候选", index_type="业务指标")
        )
    candidate_id = int(candidate.id)
    barrier = asyncio.Barrier(2)

    async def submit():
        try:
            async with maker() as db, db.begin():
                await barrier.wait()
                await PendingIndexService(AUTH, db).submit(
                    PendingIndexSubmitSchema(id=candidate_id, definition="定义", source_dept_id=3)
                )
            return "ok"
        except CustomException as exc:
            assert exc.code == 409
            return "conflict"

    assert sorted(await asyncio.gather(submit(), submit())) == ["conflict", "ok"]
    async with maker() as db:
        row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == candidate_id))
        assert row is not None and row.status == "pending_workflow"
        assert row.submit_count == 1  # 候选创建不算提交
        assert row.after_data["code"]


async def test_same_request_id_concurrent_submit_returns_same_application(maker) -> None:
    await _ensure_seed(maker)
    barrier = asyncio.Barrier(2)

    async def create():
        async with maker() as db, db.begin():
            await barrier.wait()
            result = await IndexLibraryService(AUTH, db).create_application(
                _payload("PG幂等申请", request_id="pg-request-1")
            )
        return int(result.id)

    ids = await asyncio.gather(create(), create())
    assert ids[0] == ids[1]
    async with maker() as db:
        assert await db.scalar(
            select(func.count()).select_from(IndexChangeModel).where(IndexChangeModel.request_id == "pg-request-1")
        ) == 1


async def test_concurrent_approve_lands_once_by_application_id(maker) -> None:
    await _ensure_seed(maker)
    async with maker() as db, db.begin():
        change = await IndexLibraryService(AUTH, db).create_application(_payload("PG并发落地指标"))
    change_id = int(change.id)
    await _approve(maker, change_id, rounds=2)

    barrier = asyncio.Barrier(4)

    async def land():
        async with maker() as db, db.begin():
            await barrier.wait()
            result = await IndexChangeService(AUTH, db).approve(change_id, None)
        return result.status

    assert await asyncio.gather(*(land() for _ in range(4))) == ["approved"] * 4
    async with maker() as db:
        row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == change_id))
        assert row is not None and row.index_id is not None
        assert await db.scalar(
            select(func.count()).select_from(IndexLibraryModel).where(IndexLibraryModel.source_change_id == change_id)
        ) == 1
        assert await db.scalar(
            select(func.count()).select_from(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id == change_id)
        ) == 1
