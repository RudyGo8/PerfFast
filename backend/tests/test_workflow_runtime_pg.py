"""P2.2 PostgreSQL 集成：并发幂等与并行汇聚合流。

运行方式：
    AI_INTEGRATION_PG=1 DATABASE_NAME=perf_fast_p2_test \
        uv run python -m pytest tests/test_workflow_runtime_pg.py -q
"""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from sqlalchemy import delete, select

from app.common.enums import RET
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowDefinitionModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
    WorkflowVersionModel,
)
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionCreateSchema, WorkflowVersionCreateSchema
from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
from app.modules.system.user.model import UserModel
from tests.test_workflow_runtime import FakeAdapter, FakeChecker, FakeResolver, contract_assessment_flow, serial_flow

pytestmark = [
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要真实 PostgreSQL：设置 AI_INTEGRATION_PG=1 后运行",
    ),
]


def auth() -> AuthSchema:
    return AuthSchema(user=CoreUserSchema(id=9001, name="PG测试"), identity={"kind": "role"})


def people() -> dict[str, list[PersonRef]]:
    return {
        "president_office_ops": [PersonRef(user_id=9001, name="PG测试", role_code="president_office_ops")],
        "finance": [PersonRef(user_id=9002, name="财务", role_code="finance")],
        "hrbp": [PersonRef(user_id=9002, name="财务", role_code="hrbp")],
        "dept_head": [PersonRef(user_id=9003, name="乙方", role_code="dept_head")],
        "emt": [PersonRef(user_id=9001, name="PG测试", role_code="emt")],
        "coo": [PersonRef(user_id=9001, name="PG测试", role_code="coo")],
        "ceo": [PersonRef(user_id=9001, name="PG测试", role_code="ceo")],
    }


async def ensure_users() -> None:
    async with async_db_session() as db, db.begin():
        existing = set((await db.execute(select(UserModel.id).where(UserModel.id.in_((9001, 9002, 9003))))).scalars())
        for user_id, name in ((9001, "PG测试"), (9002, "财务"), (9003, "乙方")):
            if user_id not in existing:
                db.add(UserModel(id=user_id, name=name, username=f"pg_{user_id}", password="unused"))


async def prepare_flow(document, *, code: str) -> None:
    async with async_db_session() as db, db.begin():
        service = WorkflowDefinitionService(auth(), db)
        detail = await service.create(
            WorkflowDefinitionCreateSchema(code=code, name="PG集成流程", biz_type="demo", definition_json=document)
        )
        await service.publish(detail.versions[0].id)


def engine() -> WorkflowRuntimeEngine:
    return WorkflowRuntimeEngine(
        resolver=FakeResolver(people()),
        checker=FakeChecker(),
        adapters={"demo": FakeAdapter(PersonRef(user_id=9001, name="PG测试", role_code="president_office_ops"))},
    )


async def cleanup(code: str, biz_id: int) -> None:
    async with async_db_session() as db, db.begin():
        instance_ids = (
            await db.execute(select(ApprovalInstanceModel.id).where(ApprovalInstanceModel.biz_id == biz_id))
        ).scalars().all()
        if instance_ids:
            await db.execute(delete(WorkflowOutboxModel).where(WorkflowOutboxModel.aggregate_id.in_([str(i) for i in instance_ids])))
            await db.execute(delete(ApprovalLogModel).where(ApprovalLogModel.instance_id.in_(instance_ids)))
            await db.execute(delete(WorkflowTaskModel).where(WorkflowTaskModel.instance_id.in_(instance_ids)))
            await db.execute(delete(ApprovalNodeModel).where(ApprovalNodeModel.instance_id.in_(instance_ids)))
            await db.execute(delete(ApprovalInstanceModel).where(ApprovalInstanceModel.id.in_(instance_ids)))
        definition_ids = (
            await db.execute(select(WorkflowDefinitionModel.id).where(WorkflowDefinitionModel.code == code))
        ).scalars().all()
        if definition_ids:
            await db.execute(delete(WorkflowVersionModel).where(WorkflowVersionModel.definition_id.in_(definition_ids)))
            await db.execute(delete(WorkflowDefinitionModel).where(WorkflowDefinitionModel.id.in_(definition_ids)))


async def test_concurrent_act_only_applies_once() -> None:
    await ensure_users()
    code = f"pg_concurrent_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 100000
    await prepare_flow(serial_flow(), code=code)
    try:
        runtime = engine()
        async with async_db_session() as db, db.begin():
            instance = await runtime.start(
                db,
                definition_code=code,
                biz_type="demo",
                biz_id=biz_id,
                submitter=PersonRef(user_id=9001, name="PG测试"),
            )
            task_id = instance.tasks[0].id

        async def attempt():
            async with async_db_session() as db, db.begin():
                try:
                    result = await runtime.act(
                        db, task_id=task_id, operator=PersonRef(user_id=9001), action="approve"
                    )
                    return ("ok", result.status)
                except CustomException as exc:
                    return ("conflict", exc.code)

        results = await asyncio.gather(attempt(), attempt())
        assert sorted(item[0] for item in results) == ["conflict", "ok"]
        assert next(item[1] for item in results if item[0] == "ok") == "approved"
        assert next(item[1] for item in results if item[0] == "conflict") == RET.CONFLICT.code

        async with async_db_session() as db:
            tasks = (
                await db.execute(select(WorkflowTaskModel).where(WorkflowTaskModel.instance_id == instance.id))
            ).scalars().all()
            assert len(tasks) == 1
            assert tasks[0].status == "approved"
    finally:
        await cleanup(code, biz_id)


async def test_parallel_join_completes_once_under_concurrency() -> None:
    await ensure_users()
    code = f"pg_join_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 200000
    await prepare_flow(contract_assessment_flow(), code=code)
    try:
        runtime = engine()
        async with async_db_session() as db, db.begin():
            instance = await runtime.start(
                db,
                definition_code=code,
                biz_type="demo",
                biz_id=biz_id,
                submitter=PersonRef(user_id=9001, name="PG测试"),
            )
            pending = [task for task in instance.tasks if task.status == "pending"]

        first, second = pending[0], pending[1]

        async def complete(task):
            async with async_db_session() as db, db.begin():
                return await runtime.act(
                    db,
                    task_id=task.id,
                    operator=PersonRef(user_id=task.assignee_id or 9001),
                    action="submit",
                )

        await asyncio.gather(complete(first), complete(second))
        async with async_db_session() as db:
            join_count = (
                await db.execute(
                    select(ApprovalNodeModel).where(
                        ApprovalNodeModel.instance_id == instance.id,
                        ApprovalNodeModel.node_key == "join",
                    )
                )
            ).scalars().all()
            assert len(join_count) == 2
            assert all(node.status in {"waiting", "approved"} for node in join_count)
            pending_after_two = (
                await db.execute(
                    select(WorkflowTaskModel).where(
                        WorkflowTaskModel.instance_id == instance.id,
                        WorkflowTaskModel.status == "pending",
                    )
                )
            ).scalars().all()
            assert len(pending_after_two) == 1

        third = pending[2]
        await complete(third)
        async with async_db_session() as db:
            confirm = (
                await db.execute(
                    select(WorkflowTaskModel).where(
                        WorkflowTaskModel.instance_id == instance.id,
                        WorkflowTaskModel.round == 1,
                        WorkflowTaskModel.status == "pending",
                    )
                )
            ).scalars().all()
            assert len(confirm) == 1
            assert confirm[0].snapshot["node_key"] == "confirm"
            join_count = (
                await db.execute(
                    select(ApprovalNodeModel).where(
                        ApprovalNodeModel.instance_id == instance.id,
                        ApprovalNodeModel.node_key == "join",
                    )
                )
            ).scalars().all()
            assert len(join_count) == 3
            assert all(node.status == "approved" for node in join_count)
    finally:
        await cleanup(code, biz_id)


async def test_concurrent_publish_keeps_single_published_slot() -> None:
    await ensure_users()
    code = f"pg_publish_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 300000
    try:
        async with async_db_session() as db, db.begin():
            service = WorkflowDefinitionService(auth(), db)
            detail = await service.create(
                WorkflowDefinitionCreateSchema(
                    code=code, name="PG发布并发", biz_type="demo", definition_json=serial_flow()
                )
            )
            await service.publish(detail.versions[0].id)
            draft = await service.create_version(detail.id, WorkflowVersionCreateSchema(remark="v2"))
        async with async_db_session() as db:
            definition_id = (await db.execute(
                select(WorkflowDefinitionModel.id).where(WorkflowDefinitionModel.code == code)
            )).scalar_one()
        v2_id = draft.id

        async def publish_once():
            async with async_db_session() as db, db.begin():
                try:
                    await WorkflowDefinitionService(auth(), db).publish(v2_id)
                    return "ok"
                except CustomException as exc:
                    return exc.code

        results = await asyncio.gather(publish_once(), publish_once())
        assert set(results) == {"ok", RET.CONFLICT.code}

        async with async_db_session() as db:
            versions = (
                await db.execute(
                    select(WorkflowVersionModel)
                    .where(WorkflowVersionModel.definition_id == definition_id)
                    .order_by(WorkflowVersionModel.version_no)
                )
            ).scalars().all()
            assert [row.status for row in versions] == ["archived", "published"]
            assert [row.version_slot for row in versions] == [None, "published"]
    finally:
        await cleanup(code, biz_id)
