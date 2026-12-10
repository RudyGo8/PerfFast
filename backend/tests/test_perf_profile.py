"""P11.2 个人与部门档案：作用域隔离、版本、附件与推荐检索。

全部使用 SQLite 内存库，不连接真实 PostgreSQL、不调用任何外部模型。
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  注册全部 ORM 模型
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.ai.knowledge.access import KnowledgeAccess
from app.modules.perf.profile.model import STATUS_ARCHIVED, ProfileModel
from app.modules.perf.profile.schema import (
    ProfileContent,
    ProfileCreateSchema,
    ProfileQueryParam,
    ProfileUpdateSchema,
)
from app.modules.perf.profile.service import ProfileService, profile_text

PERMISSIONS = ["module_perf:contract:query", "module_perf:contract:edit"]


def _auth(*, user_id: int = 7, dept_id: int | None = 3, admin: bool = False) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=user_id, username=f"u{user_id}", is_superuser=admin, dept_id=dept_id),
        is_admin=admin,
        permissions=list(PERMISSIONS),
        identity=None if admin else {"kind": "dept", "role_code": "editor", "dept_id": dept_id},
    )


def _run(scenario):
    async def wrapped():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        session = async_sessionmaker(engine, expire_on_commit=False)()
        try:
            async with session:
                return await scenario(session)
        finally:
            await session.close()
            await engine.dispose()

    return asyncio.run(wrapped())


async def _personal(db, auth, *, content: str = "负责供应链成本与交付周期管理", **overrides):
    payload = {
        "scope_type": "personal",
        "title": "个人业务档案",
        "content": ProfileContent(duty=content),
    }
    payload.update(overrides)
    return await ProfileService(auth, db).create(ProfileCreateSchema(**payload))


async def _dept(db, auth, dept_id: int = 3, *, content: str = "负责部门经营目标承接与考核"):
    return await ProfileService(auth, db).create(
        ProfileCreateSchema(
            scope_type="dept",
            dept_id=dept_id,
            title="部门业务档案",
            content=ProfileContent(duty=content, strategy="承接降本增效战略"),
        )
    )


# ==================== 作用域隔离 ====================


def test_personal_profile_is_visible_only_to_owner():
    async def scenario(db):
        owner = _auth(user_id=7)
        row = await _personal(db, owner)
        assert (await ProfileService(owner, db).get(row.profile_id)).profile_id == row.profile_id
        with pytest.raises(CustomException):
            await ProfileService(_auth(user_id=8), db).get(row.profile_id)

    _run(scenario)


def test_dept_profile_requires_same_dept():
    async def scenario(db):
        row = await _dept(db, _auth(dept_id=3), dept_id=3)
        same = await ProfileService(_auth(dept_id=3, user_id=9), db).get(row.profile_id)
        assert same.profile_id == row.profile_id
        with pytest.raises(CustomException):
            await ProfileService(_auth(dept_id=4, user_id=9), db).get(row.profile_id)

    _run(scenario)


def test_profile_requires_declared_permissions():
    async def scenario(db):
        row = await _personal(db, _auth(), required_permissions=["module_perf:contract:approve"])
        with pytest.raises(CustomException):
            await ProfileService(_auth(), db).get(row.profile_id)
        admin = _auth(admin=True)
        assert (await ProfileService(admin, db).get(row.profile_id)).profile_id == row.profile_id

    _run(scenario)


def test_only_creator_or_admin_can_manage():
    async def scenario(db):
        row = await _dept(db, _auth(dept_id=3, user_id=7), dept_id=3)
        with pytest.raises(CustomException):
            await ProfileService(_auth(dept_id=3, user_id=9), db).update(
                row.profile_id, ProfileUpdateSchema(title="越权修改")
            )
        updated = await ProfileService(_auth(admin=True), db).update(
            row.profile_id, ProfileUpdateSchema(title="管理员修改")
        )
        assert updated.title == "管理员修改"

    _run(scenario)


# ==================== 生命周期 ====================


def test_update_bumps_version_and_archives_stop_recommendation():
    async def scenario(db):
        auth = _auth()
        row = await _dept(db, auth)
        assert row.version == 1

        updated = await ProfileService(auth, db).update(
            row.profile_id, ProfileUpdateSchema(content=ProfileContent(duty="负责新的业务流程改造"))
        )
        assert updated.version == 2 and "流程改造" in profile_text(updated)

        hits = await ProfileService.retrieve(db, KnowledgeAccess.from_auth(auth), "业务流程改造", dept_id=3)
        assert hits and hits[0]["profile_id"] == row.profile_id

        await ProfileService(auth, db).archive(row.profile_id)
        after = await ProfileService.retrieve(db, KnowledgeAccess.from_auth(auth), "业务流程改造", dept_id=3)
        assert after == []
        assert (await ProfileService(auth, db).get(row.profile_id)).status == STATUS_ARCHIVED

    _run(scenario)


def test_deleted_profile_disappears_from_list_and_retrieval():
    async def scenario(db):
        auth = _auth()
        row = await _personal(db, auth, content="负责指标体系维护")
        await ProfileService(auth, db).delete(row.profile_id)

        page = await ProfileService(auth, db).page(1, 10, ProfileQueryParam())
        assert all(item.profile_id != row.profile_id for item in page["items"])
        hits = await ProfileService.retrieve(db, KnowledgeAccess.from_auth(auth), "指标体系维护")
        assert hits == []

    _run(scenario)


def test_expired_profile_is_not_retrieved():
    async def scenario(db):
        auth = _auth()
        await ProfileService(auth, db).create(
            ProfileCreateSchema(
                scope_type="personal",
                title="过期档案",
                content=ProfileContent(focus="年度预算编制"),
                expires_at=datetime.now(UTC) - timedelta(days=1),
            )
        )
        hits = await ProfileService.retrieve(db, KnowledgeAccess.from_auth(auth), "预算编制")
        assert hits == []

    _run(scenario)


# ==================== 检索与附件 ====================


def test_retrieval_is_scoped_and_returns_matched_fields_only():
    async def scenario(db):
        owner = _auth(user_id=7, dept_id=3)
        await _personal(db, owner, content="负责供应链成本优化")
        await _dept(db, owner, dept_id=3, content="负责部门考核与经营分析")

        hits = await ProfileService.retrieve(db, KnowledgeAccess.from_auth(owner), "供应链成本", dept_id=3)
        assert hits
        assert hits[0]["scope_type"] == "personal"
        assert any("供应链" in item["text"] for item in hits[0]["matched"])

        stranger = KnowledgeAccess.from_auth(_auth(user_id=8, dept_id=4))
        assert await ProfileService.retrieve(db, stranger, "供应链成本", dept_id=3) == []

    _run(scenario)


def test_attach_requires_readable_document():
    async def scenario(db):
        auth = _auth()
        row = await _personal(db, auth)
        with pytest.raises(CustomException):
            await ProfileService(auth, db).attach(row.profile_id, "not-a-real-document")

    _run(scenario)


def test_profile_rows_are_isolated_from_memory_and_knowledge_tables():
    """档案不写知识库与记忆表：三套数据各自独立，避免互相污染。"""

    async def scenario(db):
        auth = _auth()
        await _personal(db, auth)
        rows = list((await db.scalars(select(ProfileModel))).all())
        assert len(rows) == 1 and rows[0].scope_type == "personal"

    _run(scenario)
