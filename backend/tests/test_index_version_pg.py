"""P3.2 PostgreSQL 集成：并发基准版本、重复落地与唯一约束。

需要独立 PostgreSQL 库（勿指向开发库）：

    AI_INTEGRATION_PG=1 DATABASE_NAME=perf_fast_p32_it \
    DATABASE_HOST=127.0.0.1 DATABASE_PORT=5436 DATABASE_USER=postgres DATABASE_PASSWORD=123456 \
    uv run pytest tests/test_index_version_pg.py -q
"""

from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.exceptions import CustomException
from app.modules.perf.index.change_service import IndexChangeService
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryModel, IndexLibraryVersionModel
from app.modules.perf.index.schema import IndexCreateSchema, IndexUpdateSchema
from app.modules.perf.org.model import DeptProfileModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.index_workflow_support import business_auth, install_index_workflows

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1",
    reason="需要独立 PostgreSQL：设置 AI_INTEGRATION_PG=1 并指向一次性测试库",
)

AUTH = business_auth(1, "PG指标管理员", dept_id=1)


@pytest.fixture
async def engine():
    eng = create_async_engine(settings.ASYNC_DB_URI)
    async with eng.begin() as conn:
        # 测试库可能未启用 pgvector；元数据含向量表，先补扩展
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
                db.add(DeptModel(id=dept_id, name=name, code=f"PG-D{dept_id}", status=0, order=0, parent_id=parent_id))
            if await db.scalar(select(DeptProfileModel.id).where(DeptProfileModel.dept_id == dept_id)) is None:
                db.add(DeptProfileModel(dept_id=dept_id, dept_type="经营体"))
        await db.flush()
        user = await db.get(UserModel, 1)
        if user is None:
            db.add(UserModel(id=1, username="pg_index_admin", name="PG指标管理员", password="unused", dept_id=1))
        elif user.dept_id is None:
            user.dept_id = 1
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


async def _approve(maker: async_sessionmaker[AsyncSession], change_id: int, rounds: int) -> None:
    async with maker() as db, db.begin():
        service = IndexChangeService(AUTH, db)
        for _ in range(rounds):
            await service.approve(change_id, None)


async def _create_index(maker: async_sessionmaker[AsyncSession], name: str) -> IndexLibraryModel:
    async with maker() as db, db.begin():
        change = await IndexLibraryService(AUTH, db).create_application(
            IndexCreateSchema(name=name, index_type="业务指标", definition="PG 定义", source_dept_id=3)
        )
        change_id = int(change.id)
    await _approve(maker, change_id, 3)
    async with maker() as db:
        row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == change_id))
        assert row is not None and row.index_id is not None
        index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.id == row.index_id))
        assert index is not None
        return index


async def test_concurrent_updates_one_wins_and_the_other_conflicts(maker) -> None:
    await _ensure_seed(maker)
    index = await _create_index(maker, "PG并发指标")

    # 两份变更都基于 V1，并推进到 COO 轮，最后一步并发落地
    async with maker() as db, db.begin():
        stale = await IndexLibraryService(AUTH, db).update_application(
            int(index.id), IndexUpdateSchema( definition="旧申请定义", change_reason="旧申请")
        )
        winner = await IndexLibraryService(AUTH, db).update_application(
            int(index.id), IndexUpdateSchema(definition="新申请定义", change_reason="新申请")
        )
        stale_id, winner_id = int(stale.id), int(winner.id)
    await _approve(maker, stale_id, 2)
    await _approve(maker, winner_id, 2)

    barrier = asyncio.Barrier(2)

    async def land(change_id: int):
        try:
            async with maker() as db, db.begin():
                await barrier.wait()
                await IndexChangeService(AUTH, db).approve(change_id, None)
            return "ok"
        except CustomException as exc:
            # 异常必须穿过事务上下文，模拟真实请求的回滚
            assert exc.code == 409
            return "conflict"

    results = sorted(await asyncio.gather(land(stale_id), land(winner_id)))
    assert results == ["conflict", "ok"]

    async with maker() as db:
        current = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.id == index.id))
        assert current is not None and current.version == 2
        winner_row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == winner_id))
        stale_row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == stale_id))
        assert {winner_row.status, stale_row.status} == {"approved", "pending_workflow"}
        # 落地的定义必须来自胜出的申请
        winner_text = "新申请定义" if winner_row.status == "approved" else "旧申请定义"
        assert current.definition == winner_text
        version_count = await db.scalar(
            select(func.count()).select_from(IndexLibraryVersionModel).where(IndexLibraryVersionModel.index_id == index.id)
        )
        assert version_count == 2


async def test_repeated_landing_is_idempotent_and_version_is_unique(maker) -> None:
    await _ensure_seed(maker)
    index = await _create_index(maker, "PG幂等指标")
    async with maker() as db:
        change_id = await db.scalar(
            select(IndexLibraryVersionModel.change_id).where(IndexLibraryVersionModel.index_id == index.id)
        )
        assert change_id is not None

    async with maker() as db, db.begin():
        again = await IndexChangeService(AUTH, db).approve(int(change_id), None)
        assert again.status == "approved"

    async with maker() as db:
        count = await db.scalar(
            select(func.count()).select_from(IndexLibraryVersionModel).where(IndexLibraryVersionModel.index_id == index.id)
        )
        assert count == 1

    # (index_id, version) 唯一约束兜底：绕过服务重复插入同一版本必须失败
    with pytest.raises(IntegrityError):
        async with maker() as db, db.begin():
            db.add(IndexLibraryVersionModel(index_id=index.id, version=1, change_type="create", snapshot={"name": "重复"}))
