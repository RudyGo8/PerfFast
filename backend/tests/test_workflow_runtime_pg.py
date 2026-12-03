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
from app.modules.perf.approval.workflow_outbox import WorkflowOutboxPublisher
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.approval.workflow_schema import (
    WorkflowDefinitionCreateSchema,
    WorkflowDefinitionDocument,
    WorkflowVersionCreateSchema,
    WorkflowVersionDraftSchema,
)
from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel
from tests.test_workflow_protocol import approval, edge, flow, node
from tests.test_workflow_runtime import (
    FakeAdapter,
    FakeChecker,
    FakeResolver,
    contract_assessment_flow,
    contract_prepare_flow,
    serial_flow,
)

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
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
        if await db.get(DeptModel, 1) is None:
            db.add(DeptModel(id=1, name="PG测试部", code="pg_test_dept", status=0))
        if await db.get(PeriodModel, 1) is None:
            db.add(PeriodModel(id=1, period_code="PG26H2", name="PG测试周期"))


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


def any_flow() -> WorkflowDefinitionDocument:
    return flow(
        [
            node("start", "START", "开始"),
            approval("review", "或签", {"mode": "USER", "user_ids": [9001, 9002]}, approve_mode="ANY"),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )


def all_flow() -> WorkflowDefinitionDocument:
    return flow(
        [
            node("start", "START", "开始"),
            approval("review", "会签", {"mode": "USER", "user_ids": [9001, 9002]}, approve_mode="ALL"),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )


def multi_engine(adapter=None) -> WorkflowRuntimeEngine:
    return WorkflowRuntimeEngine(
        resolver=FakeResolver(
            {
                "users": [PersonRef(user_id=9001, name="PG测试"), PersonRef(user_id=9002, name="财务")],
                "finance": [PersonRef(user_id=9002, name="财务", role_code="finance")],
                "hrbp": [PersonRef(user_id=9002, name="财务", role_code="hrbp")],
                "dept_head": [PersonRef(user_id=9003, name="乙方", role_code="dept_head")],
                "emt": [PersonRef(user_id=9001, name="PG测试", role_code="emt")],
                "president_office_ops": [PersonRef(user_id=9001, name="PG测试", role_code="president_office_ops")],
            }
        ),
        checker=FakeChecker(),
        adapters={"demo": adapter or FakeAdapter(PersonRef(user_id=9001, name="PG测试"))},
    )


async def test_any_concurrent_candidates_approve_exactly_once() -> None:
    await ensure_users()
    code = f"pg_any_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 400000
    await prepare_flow(any_flow(), code=code)
    try:
        runtime = multi_engine()
        async with async_db_session() as db, db.begin():
            instance = await runtime.start(
                db,
                definition_code=code,
                biz_type="demo",
                biz_id=biz_id,
                submitter=PersonRef(user_id=9001, name="PG测试"),
            )
            tasks = [task for task in instance.tasks if task.status == "pending"]
        assert len(tasks) == 2

        async def approve(task):
            async with async_db_session() as db, db.begin():
                try:
                    result = await runtime.act(
                        db,
                        task_id=task.id,
                        operator=PersonRef(user_id=task.assignee_id),
                        action="approve",
                    )
                    return ("ok", result.status)
                except CustomException as exc:
                    return ("conflict", exc.code)

        results = await asyncio.gather(approve(tasks[0]), approve(tasks[1]))
        assert sorted(item[0] for item in results) == ["conflict", "ok"]
        assert next(item[1] for item in results if item[0] == "ok") == "approved"

        async with async_db_session() as db:
            stored = (
                await db.execute(select(WorkflowTaskModel).where(WorkflowTaskModel.instance_id == instance.id))
            ).scalars().all()
            assert sorted(task.status for task in stored) == ["approved", "skipped"]
            ends = (
                await db.execute(
                    select(ApprovalNodeModel).where(
                        ApprovalNodeModel.instance_id == instance.id, ApprovalNodeModel.node_type == "END"
                    )
                )
            ).scalars().all()
            assert len(ends) == 1 and ends[0].status == "approved"
    finally:
        await cleanup(code, biz_id)


async def test_all_concurrent_approvals_complete_node_once() -> None:
    await ensure_users()
    code = f"pg_all_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 500000
    await prepare_flow(all_flow(), code=code)
    try:
        runtime = multi_engine()
        async with async_db_session() as db, db.begin():
            instance = await runtime.start(
                db,
                definition_code=code,
                biz_type="demo",
                biz_id=biz_id,
                submitter=PersonRef(user_id=9001, name="PG测试"),
            )
            tasks = [task for task in instance.tasks if task.status == "pending"]

        async def approve(task):
            async with async_db_session() as db, db.begin():
                return await runtime.act(
                    db, task_id=task.id, operator=PersonRef(user_id=task.assignee_id), action="approve"
                )

        await asyncio.gather(approve(tasks[0]), approve(tasks[1]))
        async with async_db_session() as db:
            stored = (
                await db.execute(select(WorkflowTaskModel).where(WorkflowTaskModel.instance_id == instance.id))
            ).scalars().all()
            assert [task.status for task in stored] == ["approved", "approved"]
            nodes = (
                await db.execute(select(ApprovalNodeModel).where(ApprovalNodeModel.instance_id == instance.id))
            ).scalars().all()
            assert len([row for row in nodes if row.node_key == "review"]) == 1
            ends = [row for row in nodes if row.node_type == "END"]
            assert len(ends) == 1 and ends[0].status == "approved"
            current = await db.get(ApprovalInstanceModel, instance.id)
            assert current is not None and current.status == "approved"
    finally:
        await cleanup(code, biz_id)


async def test_withdraw_and_approve_concurrently_never_both_apply() -> None:
    await ensure_users()
    code = f"pg_wd_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 600000
    await prepare_flow(serial_flow(), code=code)
    try:
        runtime = multi_engine()
        async with async_db_session() as db, db.begin():
            instance = await runtime.start(
                db,
                definition_code=code,
                biz_type="demo",
                biz_id=biz_id,
                submitter=PersonRef(user_id=9001, name="PG测试"),
            )
            task_id = instance.tasks[0].id

        async def approve():
            async with async_db_session() as db, db.begin():
                try:
                    result = await runtime.act(
                        db, task_id=task_id, operator=PersonRef(user_id=9001), action="approve"
                    )
                    return ("ok", result.status)
                except CustomException as exc:
                    return ("conflict", exc.code)

        async def withdraw():
            async with async_db_session() as db, db.begin():
                try:
                    result = await runtime.withdraw(
                        db, instance_id=instance.id, operator=PersonRef(user_id=9001)
                    )
                    return ("ok", result.status)
                except CustomException as exc:
                    return ("conflict", exc.code)

        results = await asyncio.gather(approve(), withdraw())
        assert sorted(item[0] for item in results) == ["conflict", "ok"]
        async with async_db_session() as db:
            current = await db.get(ApprovalInstanceModel, instance.id)
            task = await db.get(WorkflowTaskModel, task_id)
            assert current is not None and task is not None
            assert current.status in {"approved", "withdrawn"}
            assert (task.status == "approved") == (current.status == "approved")
            assert current.active_key is None
    finally:
        await cleanup(code, biz_id)


async def test_idempotency_key_cross_user_and_cross_task() -> None:
    await ensure_users()
    code = f"pg_idem_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 700000
    await prepare_flow(any_flow(), code=code)
    try:
        runtime = multi_engine()
        async with async_db_session() as db, db.begin():
            instance = await runtime.start(
                db,
                definition_code=code,
                biz_type="demo",
                biz_id=biz_id,
                submitter=PersonRef(user_id=9001, name="PG测试"),
            )
            first = next(task for task in instance.tasks if task.assignee_id == 9001)
            second = next(task for task in instance.tasks if task.assignee_id == 9002)

        async with async_db_session() as db, db.begin():
            result = await runtime.act(
                db, task_id=first.id, operator=PersonRef(user_id=9001), action="approve", idempotency_key="pg-req"
            )
            assert result.status == "approved"
        async with async_db_session() as db, db.begin():
            replay = await runtime.act(
                db, task_id=first.id, operator=PersonRef(user_id=9001), action="approve", idempotency_key="pg-req"
            )
            assert replay.status == "approved"

        async def attempt(task, user_id):
            async with async_db_session() as db, db.begin():
                try:
                    await runtime.act(
                        db, task_id=task.id, operator=PersonRef(user_id=user_id), action="approve",
                        idempotency_key="pg-req",
                    )
                    return "ok"
                except CustomException as exc:
                    return exc.code

        assert await attempt(second, 9002) == RET.CONFLICT.code
        assert await attempt(second, 9001) == RET.CONFLICT.code

        async with async_db_session() as db:
            logs = (
                await db.execute(select(ApprovalLogModel).where(ApprovalLogModel.idempotency_key == "pg-req"))
            ).scalars().all()
            assert len(logs) == 1
    finally:
        await cleanup(code, biz_id)


async def test_parallel_branch_reject_resubmit_keeps_round_and_version_isolation() -> None:
    await ensure_users()
    code = f"pg_rj_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 800000
    await prepare_flow(contract_prepare_flow(), code=code)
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
            version_id = instance.definition_version_id
            pending = [task for task in instance.tasks if task.status == "pending"]

        for task in pending:
            async with async_db_session() as db, db.begin():
                await runtime.act(
                    db, task_id=task.id, operator=PersonRef(user_id=task.assignee_id or 9001), action="submit"
                )
        async with async_db_session() as db:
            confirm = (
                await db.execute(
                    select(WorkflowTaskModel).where(
                        WorkflowTaskModel.instance_id == instance.id,
                        WorkflowTaskModel.status == "pending",
                    )
                )
            ).scalars().one()
        async with async_db_session() as db, db.begin():
            rejected = await runtime.act(
                db, task_id=confirm.id, operator=PersonRef(user_id=9003), action="reject", comment="重填"
            )
            assert rejected.status == "rejected"
            assert rejected.reject_target == "party_b_fill"

        # 实例已绑定 v1；重提前发布 v2，重提仍必须沿用 v1 快照
        async with async_db_session() as db, db.begin():
            definition_id = (
                await db.execute(select(WorkflowDefinitionModel.id).where(WorkflowDefinitionModel.code == code))
            ).scalar_one()
            service = WorkflowDefinitionService(auth(), db)
            draft = await service.create_version(definition_id, WorkflowVersionCreateSchema(remark="v2"))
            await service.save_draft(draft.id, WorkflowVersionDraftSchema(definition_json=serial_flow()))
            await service.publish(draft.id)

        async with async_db_session() as db, db.begin():
            resumed = await runtime.resubmit(
                db, instance_id=instance.id, operator=PersonRef(user_id=9001, name="PG测试")
            )
        assert resumed.definition_version_id == version_id
        assert resumed.round == 2
        round2 = {task.snapshot["node_key"] for task in resumed.tasks if task.round == 2 and task.status == "pending"}
        assert round2 == {"finance", "hrbp", "party_b_fill"}
        assert any(task.round == 1 and task.status == "approved" for task in resumed.tasks)

        async with async_db_session() as db:
            rounds = (
                await db.execute(
                    select(ApprovalNodeModel.round)
                    .where(ApprovalNodeModel.instance_id == instance.id)
                    .distinct()
                )
            ).scalars().all()
            assert sorted(rounds) == [1, 2]
    finally:
        await cleanup(code, biz_id)


async def test_adapter_failure_rolls_back_business_and_workflow_state() -> None:
    await ensure_users()
    code = f"pg_rollback_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 900000
    await prepare_flow(serial_flow(), code=code)
    try:
        class BoomAdapter(FakeAdapter):
            async def on_node_complete(self, db, context, node):
                self.events.append(f"complete:{node.key}")
                if node.key == "review":
                    raise RuntimeError("业务副作用失败")

        runtime = multi_engine(BoomAdapter(PersonRef(user_id=9001, name="PG测试")))
        async with async_db_session() as db, db.begin():
            instance = await runtime.start(
                db,
                definition_code=code,
                biz_type="demo",
                biz_id=biz_id,
                submitter=PersonRef(user_id=9001, name="PG测试"),
            )
            task_id = instance.tasks[0].id

        with pytest.raises(RuntimeError):
            async with async_db_session() as db, db.begin():
                await runtime.act(db, task_id=task_id, operator=PersonRef(user_id=9001), action="approve")

        async with async_db_session() as db:
            current = await db.get(ApprovalInstanceModel, instance.id)
            task = await db.get(WorkflowTaskModel, task_id)
            assert current is not None and current.status == "pending"
            assert task is not None and task.status == "pending"
            logs = (
                await db.execute(
                    select(ApprovalLogModel).where(
                        ApprovalLogModel.instance_id == instance.id, ApprovalLogModel.action == "approve"
                    )
                )
            ).scalars().all()
            assert logs == []
            ends = (
                await db.execute(
                    select(ApprovalNodeModel).where(
                        ApprovalNodeModel.instance_id == instance.id, ApprovalNodeModel.node_type == "END"
                    )
                )
            ).scalars().all()
            assert ends == []
            events = (
                await db.execute(
                    select(WorkflowOutboxModel).where(
                        WorkflowOutboxModel.aggregate_id == str(instance.id),
                        WorkflowOutboxModel.event_type == "workflow.task.completed",
                    )
                )
            ).scalars().all()
            assert events == []
    finally:
        await cleanup(code, biz_id)


async def test_outbox_failure_retry_and_isolation_on_pg() -> None:
    await ensure_users()
    code = f"pg_outbox_{uuid.uuid4().hex[:8]}"
    biz_id = int(uuid.uuid4().int % 1_000_000) + 950000
    await prepare_flow(serial_flow(), code=code)
    try:
        runtime = multi_engine()
        async with async_db_session() as db, db.begin():
            instance = await runtime.start(
                db,
                definition_code=code,
                biz_type="demo",
                biz_id=biz_id,
                submitter=PersonRef(user_id=9001, name="PG测试"),
            )

        async def bad_handler(db, event):
            db.add(
                ApprovalLogModel(
                    instance_id=instance.id,
                    action="probe",
                    idempotency_key=f"probe:{event.event_id}",
                    created_id=9001,
                    updated_id=9001,
                )
            )
            await db.flush()
            raise RuntimeError("处理器失败")

        async def ok_handler(db, event):
            return None

        publisher = WorkflowOutboxPublisher(
            {"workflow.node.completed": bad_handler, "workflow.instance.started": ok_handler},
            max_attempts=2,
            base_delay_seconds=0,
        )
        async with async_db_session() as db, db.begin():
            assert await publisher.publish_pending(db, limit=20) == 1
        async with async_db_session() as db:
            probes = (
                await db.execute(
                    select(ApprovalLogModel).where(ApprovalLogModel.idempotency_key.like("probe:%"))
                )
            ).scalars().all()
            assert probes == []
            failed = (
                await db.execute(
                    select(WorkflowOutboxModel).where(
                        WorkflowOutboxModel.aggregate_id == str(instance.id),
                        WorkflowOutboxModel.event_type == "workflow.node.completed",
                    )
                )
            ).scalars().one()
            assert failed.status == "pending" and failed.attempts == 1

        async with async_db_session() as db, db.begin():
            assert await publisher.publish_pending(db, limit=20) == 0
        async with async_db_session() as db:
            failed = (
                await db.execute(
                    select(WorkflowOutboxModel).where(
                        WorkflowOutboxModel.aggregate_id == str(instance.id),
                        WorkflowOutboxModel.event_type == "workflow.node.completed",
                    )
                )
            ).scalars().one()
            assert failed.status == "failed" and failed.attempts == 2
    finally:
        await cleanup(code, biz_id)
