"""标准业务流程初始化：幂等、保留人工版本、按用户名解析人员。"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy 关系映射
from app.core.base_model import MappedBase
from app.core.database import create_async_engine_and_session
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from scripts import seed_workflows, verify_workflows
from scripts.workflow_templates import STANDARD_CODES

APPROVER_USERNAME = "1687"
APPROVER_NAME = "高莉雯"
CC_USERNAME = "959"
CC_NAME = "孔令琨"


@pytest.fixture
async def db_url(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'workflow.db'}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(MappedBase.metadata.create_all)
    await engine.dispose()
    return url


async def _write(url: str, rows: list) -> None:
    engine, maker = create_async_engine_and_session(url)
    try:
        async with maker() as db:
            db.add_all(rows)
            await db.commit()
    finally:
        await engine.dispose()


async def _read(url: str, statement):
    engine, maker = create_async_engine_and_session(url)
    try:
        async with maker() as db:
            return (await db.execute(statement)).all()
    finally:
        await engine.dispose()


def _person(username: str, name: str) -> UserModel:
    return UserModel(username=username, password="x", name=name, status=0)


async def _workflow_people(db_url, *, coo=True):
    await _write(
        db_url,
        [
            _person(APPROVER_USERNAME, APPROVER_NAME),
            _person(CC_USERNAME, CC_NAME),
            RoleModel(name="总裁办运营", code="president_office_ops", duty_code="president_office_ops", status=0),
            RoleModel(name="COO", code="coo", duty_code="coo", status=0),
            RoleModel(name="分管EMT", code="emt", duty_code="emt", status=0),
        ],
    )

    engine, maker = create_async_engine_and_session(db_url)
    try:
        async with maker() as db:
            roles = {role.code: role for role in (await db.execute(select(RoleModel))).scalars()}
            users = {user.username: user for user in (await db.execute(select(UserModel))).scalars()}
            dept = DeptModel(name="测试部门", code="D-TEST", status=0)
            db.add(dept)
            await db.flush()
            period = PeriodModel(period_code="2026H2", name="2026年下半年", status=0, is_current=True)
            db.add(period)
            await db.flush()
            db.add_all(
                [
                    UserRolesModel(user_id=users[APPROVER_USERNAME].id, role_id=roles["president_office_ops"].id),
                    PeriodRoleGrantModel(
                        period_id=period.id,
                        dept_id=dept.id,
                        role_id=roles["emt"].id,
                        user_id=users[APPROVER_USERNAME].id,
                    ),
                ]
            )
            if coo:
                db.add(UserRolesModel(user_id=users[CC_USERNAME].id, role_id=roles["coo"].id))
            await db.commit()
    finally:
        await engine.dispose()


async def test_seed_creates_all_definitions_and_resolves_people_by_username(db_url):
    await _workflow_people(db_url)

    assert await seed_workflows.run(apply=False, target_url=db_url) == 0
    assert await _read(db_url, select(WorkflowDefinitionModel.id)) == []
    assert await seed_workflows.run(apply=True, target_url=db_url) == 0

    definitions = await _read(db_url, select(WorkflowDefinitionModel.code, WorkflowDefinitionModel.status))
    assert sorted(definitions) == sorted([(code, "enabled") for code in STANDARD_CODES])
    versions = await _read(
        db_url,
        select(WorkflowVersionModel.definition_id, WorkflowVersionModel.version_no, WorkflowVersionModel.checksum),
    )
    assert len(versions) == len(STANDARD_CODES)
    assert all(version_no == 1 and checksum for _, version_no, checksum in versions)

    people = await _read(db_url, select(UserModel.username, UserModel.id))
    ids = dict(people)
    docs = await _read(
        db_url,
        select(WorkflowDefinitionModel.code, WorkflowVersionModel.definition_json).join(
            WorkflowVersionModel, WorkflowVersionModel.definition_id == WorkflowDefinitionModel.id
        ),
    )
    documents = dict(docs)
    create_nodes = {node["key"]: node for node in documents["index_create"]["nodes"]}
    assert create_nodes["designated_review"]["handler"]["user_ids"] == [ids[APPROVER_USERNAME]]
    assert create_nodes["cc_kong"]["handler"]["user_ids"] == [ids[CC_USERNAME]]
    assert create_nodes["designated_review"]["handler"]["user_ids"] != [75]  # 不复制开发环境用户 ID
    review_variables = {item["name"] for item in documents["review_initial"]["variables"]}
    assert review_variables == {"submit_count", "field_object", "item_count"}


async def test_seed_skips_existing_published_definition_without_overwriting(db_url):
    await _workflow_people(db_url)
    assert await seed_workflows.run(apply=True, target_url=db_url) == 0

    engine, maker = create_async_engine_and_session(db_url)
    try:
        async with maker() as db:
            definition = await db.scalar(select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.code == "index_create"))
            definition.name = "人工改名"
            version = await db.scalar(
                select(WorkflowVersionModel).where(WorkflowVersionModel.definition_id == definition.id)
            )
            version.definition_json = {**version.definition_json, "variables": [{"name": "manual", "type": "string"}]}
            await db.commit()
    finally:
        await engine.dispose()

    assert await seed_workflows.run(apply=True, target_url=db_url) == 0

    engine, maker = create_async_engine_and_session(db_url)
    try:
        async with maker() as db:
            definition = await db.scalar(select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.code == "index_create"))
            versions = (
                await db.execute(
                    select(WorkflowVersionModel).where(WorkflowVersionModel.definition_id == definition.id)
                )
            ).scalars().all()
            assert definition.name == "人工改名"
            assert len(versions) == 1
            assert versions[0].definition_json["variables"] == [{"name": "manual", "type": "string"}]
    finally:
        await engine.dispose()


async def test_seed_appends_published_version_but_keeps_existing_draft(db_url):
    await _workflow_people(db_url)
    await _write(
        db_url,
        [
            WorkflowDefinitionModel(code="index_inclusion", name="人工草稿", biz_type="index_change", status="enabled"),
        ],
    )
    engine, maker = create_async_engine_and_session(db_url)
    try:
        async with maker() as db:
            definition = await db.scalar(select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.code == "index_inclusion"))
            db.add(
                WorkflowVersionModel(
                    definition_id=definition.id,
                    version_no=1,
                    status="draft",
                    version_slot="draft",
                    schema_version="1.0",
                    definition_json={"nodes": [], "edges": [], "manual": True},
                )
            )
            await db.commit()
    finally:
        await engine.dispose()

    assert await seed_workflows.run(apply=True, target_url=db_url) == 0

    engine, maker = create_async_engine_and_session(db_url)
    try:
        async with maker() as db:
            definition = await db.scalar(select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.code == "index_inclusion"))
            versions = (
                await db.execute(
                    select(WorkflowVersionModel)
                    .where(WorkflowVersionModel.definition_id == definition.id)
                    .order_by(WorkflowVersionModel.version_no)
                )
            ).scalars().all()
            assert [(item.version_no, item.status) for item in versions] == [(1, "draft"), (2, "published")]
            assert versions[0].definition_json["manual"] is True
            assert definition.name == "人工草稿"
    finally:
        await engine.dispose()


async def test_seed_blocks_without_writing_when_designated_person_missing(db_url):
    await _write(db_url, [_person(CC_USERNAME, CC_NAME)])

    assert await seed_workflows.run(apply=True, target_url=db_url) == 1

    definitions = await _read(db_url, select(WorkflowDefinitionModel.id))
    versions = await _read(db_url, select(WorkflowVersionModel.id))
    assert definitions == [] and versions == []


async def test_preflight_and_apply_block_missing_coo_without_publishing(db_url, capsys):
    await _workflow_people(db_url, coo=False)

    for apply in (False, True):
        assert await seed_workflows.run(apply=apply, target_url=db_url) == 1
        assert "角色 coo 没有启用中的处理人" in capsys.readouterr().out
        assert await _read(db_url, select(WorkflowDefinitionModel.id)) == []
        assert await _read(db_url, select(WorkflowVersionModel.id)) == []


async def test_preflight_before_workflow_tables_exist_still_checks_handlers(db_url, capsys):
    await _workflow_people(db_url, coo=False)
    engine = create_async_engine(db_url)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(WorkflowVersionModel.__table__.drop)
            await conn.run_sync(WorkflowDefinitionModel.__table__.drop)
    finally:
        await engine.dispose()

    assert await seed_workflows.run(apply=False, target_url=db_url) == 1
    assert "角色 coo 没有启用中的处理人" in capsys.readouterr().out


async def test_verify_rejects_published_workflow_if_handler_is_later_disabled(db_url):
    await _workflow_people(db_url)
    assert await seed_workflows.run(apply=True, target_url=db_url) == 0
    assert await verify_workflows.run(target_url=db_url) == 0

    engine, maker = create_async_engine_and_session(db_url)
    try:
        async with maker() as db:
            coo = await db.scalar(select(RoleModel).where(RoleModel.code == "coo"))
            coo.status = 1
            await db.commit()
    finally:
        await engine.dispose()

    assert await verify_workflows.run(target_url=db_url) == 1
    assert await seed_workflows.run(apply=False, target_url=db_url) == 1
    assert await seed_workflows.run(apply=True, target_url=db_url) == 1
    assert len(await _read(db_url, select(WorkflowVersionModel.id))) == len(STANDARD_CODES)
