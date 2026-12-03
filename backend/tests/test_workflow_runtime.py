"""P2.2 运行引擎：串行/或签/会签/驳回重提/并行汇聚/CC/SERVICE/幂等/Outbox。"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.common.enums import RET
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval import engine as legacy_approval
from app.modules.perf.approval.engine import ApprovalNodeSpec, ApprovalOperator
from app.modules.perf.approval.interfaces import PersonRef, WorkflowContext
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
    WorkflowVersionCreateSchema,
    WorkflowVersionDraftSchema,
)
from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
from app.modules.system.user.model import UserModel
from tests.test_workflow_protocol import (
    approval,
    contract_assessment_flow,
    contract_prepare_flow,
    edge,
    fill,
    flow,
    node,
)


class FakeResolver:
    def __init__(self, people: dict[str, list[PersonRef]]) -> None:
        self.people = people

    async def resolve(self, db, rule, context):
        if rule.mode == "USER":
            return [person for person in self.people.get("users", []) if person.user_id in rule.user_ids]
        if rule.mode in {"ROLE", "DEPT_ROLE", "PERIOD_ROLE"}:
            result = []
            for role in rule.role_codes:
                result.extend(self.people.get(role, []))
            return result
        if rule.mode == "RELATION":
            return self.people.get(rule.relation or "", [])
        if rule.mode == "SUBMITTER":
            return [context.submitter]
        if rule.mode == "BIZ_CREATOR":
            return [context.business_creator] if context.business_creator else []
        if rule.mode == "BUSINESS_OWNER":
            return [context.business_owner] if context.business_owner else []
        if rule.mode == "PREVIOUS_ASSIGNEE":
            return [context.previous_assignee] if context.previous_assignee else []
        return []


class FakeChecker:
    def __init__(self) -> None:
        self.actions: list[tuple[str, str]] = []

    async def check(self, db, *, operator, node, action, context):
        return True

    async def check_task(self, db, *, task, operator, action, context, replay=False):
        self.actions.append(("task", action))
        return True

    async def check_instance(self, db, *, operator, action, context):
        self.actions.append(("instance", action))
        return True


class FakeAdapter:
    biz_type = "demo"

    def __init__(self, submitter: PersonRef, creator: PersonRef | None = None, owner: PersonRef | None = None):
        self.submitter = submitter
        self.creator = creator
        self.owner = owner
        self.events: list[str] = []

    async def build_context(self, db, instance_id):
        return WorkflowContext(
            biz_type="demo",
            biz_id=1,
            biz_title="测试单据",
            period_id=1,
            dept_id=1,
            submitter=self.submitter,
            business_creator=self.creator,
            business_owner=self.owner,
        )

    async def validate_submit(self, db, context):
        self.events.append("validate_submit")

    async def validate_action(self, db, *, context, node, action, payload=None):
        self.events.append(f"validate_action:{action}")

    async def snapshot(self, db, context):
        return {"biz": "snapshot"}

    async def on_node_enter(self, db, context, node):
        self.events.append(f"enter:{node.key}")

    async def on_node_complete(self, db, context, node):
        self.events.append(f"complete:{node.key}")

    async def on_reject(self, db, *, context, node, reason=None):
        self.events.append(f"reject:{node.key}")

    async def on_cancel(self, db, *, context, reason=None):
        self.events.append("cancel")

    async def on_terminal(self, db, context, status):
        self.events.append(f"terminal:{status}")


class FakeService:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute(self, db, *, context, node, payload, idempotency_key):
        self.calls.append(idempotency_key)
        return {"ok": True}


def auth() -> AuthSchema:
    return AuthSchema(user=CoreUserSchema(id=1, name="运营"), identity={"kind": "role"})


@pytest.fixture
async def runtime_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add_all(
                [
                    UserModel(id=1, name="运营", username="ops", password="unused"),
                    UserModel(id=2, name="财务", username="finance", password="unused"),
                    UserModel(id=3, name="乙方", username="party_b", password="unused"),
                ]
            )
            await db.flush()
            yield db
    finally:
        await engine.dispose()


async def publish_flow(db, document, *, code: str = "demo_flow") -> None:
    service = WorkflowDefinitionService(auth(), db)
    detail = await service.create(
        WorkflowDefinitionCreateSchema(code=code, name="运行引擎测试", biz_type="demo", definition_json=document)
    )
    await service.publish(detail.versions[0].id)


async def publish_service_flow(db, document, *, code: str = "demo_flow") -> None:
    """SERVICE 节点在定义管理阶段未注册，直接写入已发布版本供运行引擎测试。"""
    definition = WorkflowDefinitionModel(code=code, name="服务流程", biz_type="demo", status="enabled")
    db.add(definition)
    await db.flush()
    db.add(
        WorkflowVersionModel(
            definition_id=definition.id,
            version_no=1,
            status="published",
            version_slot="published",
            schema_version="1.0",
            definition_json=document.model_dump(mode="json"),
        )
    )
    await db.flush()


def serial_flow():
    return flow(
        [
            node("start", "START", "开始"),
            approval("review", "审批", {"mode": "ROLE", "role_codes": ["president_office_ops"]}, approve_mode="SINGLE"),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )


async def start_engine(db, document, *, code="demo_flow", resolver=None, adapters=None, publish=True, biz_id=1):
    if publish:
        await publish_flow(db, document, code=code)
    people = {
        "president_office_ops": [PersonRef(user_id=1, name="运营", role_code="president_office_ops")],
        "finance": [PersonRef(user_id=2, name="财务", role_code="finance")],
        "dept_head": [PersonRef(user_id=3, name="乙方", role_code="dept_head")],
        "emt": [PersonRef(user_id=1, name="运营", role_code="emt")],
        "hrbp": [PersonRef(user_id=2, name="财务", role_code="hrbp")],
        "coo": [PersonRef(user_id=1, name="运营", role_code="coo")],
        "ceo": [PersonRef(user_id=1, name="运营", role_code="ceo")],
    }
    resolver = resolver or FakeResolver(people)
    checker = FakeChecker()
    adapter = FakeAdapter(PersonRef(user_id=1, name="运营", role_code="president_office_ops"))
    engine = WorkflowRuntimeEngine(
        resolver=resolver,
        checker=checker,
        adapters=adapters or {"demo": adapter},
        services={"demo.service": FakeService()},
    )
    instance = await engine.start(
        db,
        definition_code=code,
        biz_type="demo",
        biz_id=biz_id,
        submitter=PersonRef(user_id=1, name="运营", role_code="president_office_ops"),
    )
    return engine, instance


@pytest.mark.asyncio
async def test_serial_start_and_approve(runtime_db) -> None:
    engine, instance = await start_engine(runtime_db, serial_flow())
    assert instance.status == "pending"
    assert len(instance.tasks) == 1
    task = instance.tasks[0]
    assert task.status == "pending"

    result = await engine.act(runtime_db, task_id=task.id, operator=PersonRef(user_id=1, name="运营"), action="approve")
    assert result.status == "approved"
    assert result.tasks[0].status == "approved"
    assert result.active_node_keys == []
    logs = (await runtime_db.execute(select(ApprovalLogModel))).scalars().all()
    assert {log.action for log in logs} >= {"submit", "approve"}
    outbox = (await runtime_db.execute(select(WorkflowOutboxModel))).scalars().all()
    assert {event.event_type for event in outbox} >= {"workflow.instance.started", "workflow.instance.finished"}
    task_created = [event for event in outbox if event.event_type == "workflow.task.created"]
    assert {event.dedup_key for event in task_created} == {f"task:{task.id}:created" for task in result.tasks}
    assert {tuple(event.payload[key] for key in ("task_id", "node_id", "recipient_id")) for event in task_created} == {
        (task.id, task.node_id, task.assignee_id) for task in result.tasks
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["detail", "act", "withdraw", "resubmit", "todo"])
async def test_legacy_approval_rejects_runtime_instances(runtime_db, operation):
    runtime, instance = await start_engine(runtime_db, serial_flow())
    operator = ApprovalOperator(id=1)
    if operation == "resubmit":
        await runtime.act(runtime_db, task_id=instance.tasks[0].id, operator=PersonRef(user_id=1), action="reject")
    if operation in {"act", "todo"}:
        row = await runtime_db.get(ApprovalNodeModel, instance.tasks[0].node_id)
        row.assignee_id = operator.id
        await runtime_db.flush()
    if operation == "todo":
        assert await legacy_approval.list_todo(runtime_db, operator=operator) == []
        return

    with pytest.raises(CustomException) as denied:
        if operation == "detail":
            await legacy_approval.get_detail(runtime_db, instance.id)
        elif operation == "act":
            await legacy_approval.act(runtime_db, instance.id, operator, "approve")
        elif operation == "withdraw":
            await legacy_approval.withdraw(runtime_db, instance.id, operator)
        else:
            await legacy_approval.resubmit(runtime_db, instance.id, operator)
    assert denied.value.code == RET.NOT_FOUND.code


@pytest.mark.asyncio
async def test_legacy_approval_excludes_runtime_task_without_definition(runtime_db):
    _, instance = await start_engine(runtime_db, serial_flow())
    stored = await runtime_db.get(ApprovalInstanceModel, instance.id)
    stored.definition_id = None
    stored.definition_version_id = None
    stored.definition_snapshot = None
    await runtime_db.flush()

    with pytest.raises(CustomException) as denied:
        await legacy_approval.get_detail(runtime_db, instance.id)
    assert denied.value.code == RET.NOT_FOUND.code


@pytest.mark.asyncio
async def test_legacy_resubmit_requires_original_submitter(runtime_db):
    submitter, reviewer = ApprovalOperator(id=1), ApprovalOperator(id=2)
    instance = await legacy_approval.submit(
        runtime_db,
        biz_type="demo",
        biz_id=1,
        nodes=[ApprovalNodeSpec(node_code="review", assignee_id=reviewer.id)],
        submitter=submitter,
    )
    await legacy_approval.act(runtime_db, instance.id, reviewer, "reject")
    with pytest.raises(CustomException) as denied:
        await legacy_approval.resubmit(runtime_db, instance.id, reviewer)
    assert denied.value.code == RET.FORBIDDEN.code

    retried = await legacy_approval.resubmit(runtime_db, instance.id, submitter)
    assert retried.status == "pending"
    assert retried.round == 2
    todo = await legacy_approval.list_todo(runtime_db, operator=reviewer)
    assert [item.id for item, _ in todo] == [instance.id]


@pytest.mark.asyncio
async def test_any_sign_closes_other_tasks(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval(
                "review",
                "或签",
                {"mode": "USER", "user_ids": [1, 2]},
                approve_mode="ANY",
            ),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )
    engine, instance = await start_engine(
        runtime_db,
        document,
        resolver=FakeResolver({"users": [PersonRef(user_id=1, name="A"), PersonRef(user_id=2, name="B")]}),
    )
    assert len(instance.tasks) == 2
    first, second = instance.tasks
    result = await engine.act(runtime_db, task_id=first.id, operator=PersonRef(user_id=1), action="approve")
    assert result.status == "approved"
    statuses = {task.id: task.status for task in result.tasks}
    assert statuses[first.id] == "approved"
    assert statuses[second.id] == "skipped"


@pytest.mark.asyncio
async def test_all_sign_waits_for_every_task(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval(
                "review",
                "会签",
                {"mode": "USER", "user_ids": [1, 2]},
                approve_mode="ALL",
            ),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )
    engine, instance = await start_engine(
        runtime_db,
        document,
        resolver=FakeResolver({"users": [PersonRef(user_id=1, name="A"), PersonRef(user_id=2, name="B")]}),
    )
    first, second = instance.tasks
    result = await engine.act(runtime_db, task_id=first.id, operator=PersonRef(user_id=1), action="approve")
    assert result.status == "pending"
    assert {task.id: task.status for task in result.tasks}[second.id] == "pending"
    result = await engine.act(runtime_db, task_id=second.id, operator=PersonRef(user_id=2), action="approve")
    assert result.status == "approved"
    assert {task.id: task.status for task in result.tasks}[first.id] == "approved"


@pytest.mark.asyncio
async def test_reject_and_resubmit_new_round(runtime_db) -> None:
    engine, instance = await start_engine(
        runtime_db,
        flow(
            [
                node("start", "START", "开始"),
                fill("fill", "填写", {"mode": "SUBMITTER"}),
                approval("review", "审批", {"mode": "ROLE", "role_codes": ["president_office_ops"]}, reject_to="fill"),
                node("end", "END", "结束"),
            ],
            [edge("e1", "start", "fill"), edge("e2", "fill", "review"), edge("e3", "review", "end")],
        ),
    )
    fill_task = next(task for task in instance.tasks if task.status == "pending")
    instance = await engine.act(runtime_db, task_id=fill_task.id, operator=PersonRef(user_id=1), action="submit")
    review_task = next(task for task in instance.tasks if task.status == "pending")
    result = await engine.act(
        runtime_db, task_id=review_task.id, operator=PersonRef(user_id=1), action="reject", comment="改一下"
    )
    assert result.status == "rejected"
    assert result.reject_target == "fill"
    rejected_nodes = {item.node_key: item.status for item in result.nodes if item.round == 1}
    assert rejected_nodes["review"] == "rejected"

    result = await engine.resubmit(runtime_db, instance_id=result.id, operator=PersonRef(user_id=1))
    assert result.status == "pending"
    assert result.round == 2
    assert any(task.round == 2 and task.status == "pending" for task in result.tasks)
    assert any(task.round == 1 and task.status == "rejected" for task in result.tasks)


@pytest.mark.asyncio
async def test_parallel_join_and_assessment_contract(runtime_db) -> None:
    engine, instance = await start_engine(runtime_db, contract_assessment_flow())
    assert {node.node_key for node in instance.nodes if node.node_type == "PARALLEL"}
    assert len([task for task in instance.tasks if task.status == "pending"]) == 3

    # 三方并行录入完成后，JOIN 只推进一次，随后出现乙方确认任务
    for task in list(instance.tasks):
        if task.status != "pending":
            continue
        operator_id = task.assignee_id or 1
        instance = await engine.act(runtime_db, task_id=task.id, operator=PersonRef(user_id=operator_id), action="submit")
    assert instance.status == "pending"
    assert any(task.status == "pending" for task in instance.tasks)
    confirm_task = next(task for task in instance.tasks if task.status == "pending")
    instance = await engine.act(runtime_db, task_id=confirm_task.id, operator=PersonRef(user_id=3), action="confirm")
    submit_task = next(task for task in instance.tasks if task.status == "pending")
    instance = await engine.act(runtime_db, task_id=submit_task.id, operator=PersonRef(user_id=3), action="submit")
    assert instance.status == "pending"
    assert {task.assignee_role for task in instance.tasks if task.status == "pending"} >= {"coo", "ceo"}


@pytest.mark.asyncio
async def test_condition_branch_uses_initiator_identity(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node("branch", "CONDITION", "发起身份"),
            approval("ops", "运营审批", {"mode": "ROLE", "role_codes": ["president_office_ops"]}),
            approval("emt", "EMT审批", {"mode": "ROLE", "role_codes": ["emt"]}),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "branch"),
            edge("e2", "branch", "ops", condition={"logic": "all", "conditions": [
                {"field": "context.initiator_role", "op": "eq", "value": "president_office_ops"}
            ]}, priority=10),
            edge("e3", "branch", "emt", is_default=True, priority=999),
            edge("e4", "ops", "end"),
            edge("e5", "emt", "end"),
        ],
    )
    await publish_flow(runtime_db, document, code="condition_flow")
    resolver = FakeResolver(
        {
            "president_office_ops": [PersonRef(user_id=1, name="运营", role_code="president_office_ops")],
            "emt": [PersonRef(user_id=2, name="EMT", role_code="emt")],
        }
    )
    adapter = FakeAdapter(PersonRef(user_id=1, name="运营", role_code="president_office_ops"))
    engine = WorkflowRuntimeEngine(resolver=resolver, checker=FakeChecker(), adapters={"demo": adapter})
    instance = await engine.start(
        runtime_db,
        definition_code="condition_flow",
        biz_type="demo",
        biz_id=10,
        submitter=PersonRef(user_id=1, name="运营", role_code="president_office_ops"),
    )
    assert instance.tasks[0].assignee_role == "president_office_ops"

    adapter2 = FakeAdapter(PersonRef(user_id=3, name="乙方", role_code="dept_head"))
    engine2 = WorkflowRuntimeEngine(resolver=resolver, checker=FakeChecker(), adapters={"demo": adapter2})
    instance2 = await engine2.start(
        runtime_db,
        definition_code="condition_flow",
        biz_type="demo",
        biz_id=11,
        submitter=PersonRef(user_id=3, name="乙方", role_code="dept_head"),
    )
    assert instance2.tasks[0].assignee_role == "emt"


@pytest.mark.asyncio
async def test_contract_prepare_full_path_and_join_once(runtime_db) -> None:
    engine, instance = await start_engine(runtime_db, contract_prepare_flow(), biz_id=20)
    for task in list(instance.tasks):
        if task.status == "pending":
            instance = await engine.act(
                runtime_db,
                task_id=task.id,
                operator=PersonRef(user_id=task.assignee_id or 1),
                action="submit",
            )
    confirm = next(task for task in instance.tasks if task.status == "pending" and task.assignee_role == "dept_head")
    instance = await engine.act(runtime_db, task_id=confirm.id, operator=PersonRef(user_id=3), action="confirm")
    submit = next(task for task in instance.tasks if task.status == "pending")
    instance = await engine.act(runtime_db, task_id=submit.id, operator=PersonRef(user_id=3), action="submit")
    emt = next(task for task in instance.tasks if task.status == "pending" and task.assignee_role == "emt")
    instance = await engine.act(runtime_db, task_id=emt.id, operator=PersonRef(user_id=1), action="approve")
    ops = next(task for task in instance.tasks if task.status == "pending" and task.assignee_role == "president_office_ops")
    instance = await engine.act(runtime_db, task_id=ops.id, operator=PersonRef(user_id=1), action="approve")
    assert instance.status == "approved"
    assert len([node for node in instance.nodes if node.node_key == "join_input"]) == 3
    assert len([task for task in instance.tasks if task.assignee_role == "dept_head" and task.status == "pending"]) == 0


@pytest.mark.asyncio
async def test_cc_and_service(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node("service", "SERVICE", "受控服务", config={"service": "demo.service"}),
            node("cc", "CC", "抄送", handler={"mode": "USER", "user_ids": [2]}, operations=["cc"]),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "service"),
            edge("e2", "service", "cc"),
            edge("e3", "cc", "end"),
        ],
    )
    await publish_service_flow(runtime_db, document)
    engine = WorkflowRuntimeEngine(
        resolver=FakeResolver({"users": [PersonRef(user_id=2, name="财务")]}),
        checker=FakeChecker(),
        adapters={"demo": FakeAdapter(PersonRef(user_id=1, name="运营"))},
        services={"demo.service": FakeService()},
    )
    instance = await engine.start(
        runtime_db,
        definition_code="demo_flow",
        biz_type="demo",
        biz_id=1,
        submitter=PersonRef(user_id=1, name="运营"),
    )
    assert instance.status == "approved"
    events = (await runtime_db.execute(select(WorkflowOutboxModel))).scalars().all()
    event_types = {event.event_type for event in events}
    assert {"workflow.service.completed", "workflow.cc.sent"} <= event_types


@pytest.mark.asyncio
async def test_missing_resolver_or_checker_refuses_execution(runtime_db) -> None:
    await publish_flow(runtime_db, serial_flow())
    engine = WorkflowRuntimeEngine(adapters={"demo": FakeAdapter(PersonRef(user_id=1))})
    with pytest.raises(CustomException) as exc:
        await engine.start(
            runtime_db,
            definition_code="demo_flow",
            biz_type="demo",
            biz_id=1,
            submitter=PersonRef(user_id=1),
        )
    assert exc.value.code == RET.SERVERERR.code


@pytest.mark.asyncio
async def test_withdraw_cancel_archive(runtime_db) -> None:
    engine, instance = await start_engine(runtime_db, serial_flow())
    withdrawn = await engine.withdraw(
        runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1), comment="不想提了"
    )
    assert withdrawn.status == "withdrawn"
    assert all(task.status == "cancelled" for task in withdrawn.tasks if task.status != "skipped")

    engine, instance = await start_engine(runtime_db, serial_flow(), code="demo_flow_2", biz_id=2)
    cancelled = await engine.cancel(runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1), reason="终止")
    assert cancelled.status == "terminated"

    engine, instance = await start_engine(runtime_db, serial_flow(), code="demo_flow_3", biz_id=3)
    approved = await engine.act(
        runtime_db, task_id=instance.tasks[0].id, operator=PersonRef(user_id=1), action="approve"
    )
    archived = await engine.archive(runtime_db, instance_id=approved.id, operator=PersonRef(user_id=1))
    assert archived.archived_at is not None


@pytest.mark.asyncio
async def test_duplicate_identity_skips_approval_node(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval("first", "首次审批", {"mode": "ROLE", "role_codes": ["president_office_ops"]}),
            approval(
                "second",
                "重复身份跳过",
                {"mode": "USER", "user_ids": [1]},
                skip_duplicate=True,
            ),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "first"), edge("e2", "first", "second"), edge("e3", "second", "end")],
    )
    engine, instance = await start_engine(
        runtime_db,
        document,
        resolver=FakeResolver(
            {
                "president_office_ops": [PersonRef(user_id=1, name="运营")],
                "users": [PersonRef(user_id=1, name="运营")],
            }
        ),
    )
    result = await engine.act(
        runtime_db, task_id=instance.tasks[0].id, operator=PersonRef(user_id=1), action="approve"
    )
    assert result.status == "approved"
    assert not any(node.node_key == "second" and node.status == "pending" for node in result.nodes)
    second = next(node for node in result.nodes if node.node_key == "second")
    assert second.status == "approved"
    assert second.comment == "重复身份，跳过审批"


@pytest.mark.asyncio
async def test_missing_service_handler_refuses_start(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node("service", "SERVICE", "服务", config={"service": "demo.service"}),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "service"), edge("e2", "service", "end")],
    )
    await publish_service_flow(runtime_db, document)
    engine = WorkflowRuntimeEngine(
        resolver=FakeResolver({"users": []}),
        checker=FakeChecker(),
        adapters={"demo": FakeAdapter(PersonRef(user_id=1, name="运营"))},
        services={},
    )
    with pytest.raises(CustomException) as exc:
        await engine.start(
            runtime_db,
            definition_code="demo_flow",
            biz_type="demo",
            biz_id=1,
            submitter=PersonRef(user_id=1, name="运营"),
        )
    assert exc.value.code == RET.CONFLICT.code


@pytest.mark.asyncio
async def test_version_binding_and_resume(runtime_db) -> None:
    service = WorkflowDefinitionService(auth(), runtime_db)
    detail = await service.create(
        WorkflowDefinitionCreateSchema(
            code="version_flow", name="版本绑定", biz_type="demo", definition_json=serial_flow()
        )
    )
    v1 = await service.publish(detail.versions[0].id)
    engine, instance = await start_engine(
        runtime_db,
        serial_flow(),
        code="version_flow",
        publish=False,
    )
    assert instance.definition_version_id == v1.id

    # 新版本发布后，旧实例仍按启动时快照运行
    draft = await service.create_version(detail.id, WorkflowVersionCreateSchema(remark="v2"))
    changed = serial_flow()
    changed.nodes[0].name = "V2 开始"
    await service.save_draft(draft.id, WorkflowVersionDraftSchema(definition_json=changed))
    await service.publish(draft.id)

    # 换一个引擎实例模拟进程重启后继续处理
    resumed_engine = WorkflowRuntimeEngine(
        resolver=FakeResolver(
            {"president_office_ops": [PersonRef(user_id=1, name="运营")], "users": [], "dept_head": []}
        ),
        checker=FakeChecker(),
        adapters={"demo": FakeAdapter(PersonRef(user_id=1, name="运营"))},
    )
    resumed = await resumed_engine.resume(runtime_db, instance_id=instance.id)
    assert resumed.status == "pending"
    assert len(resumed.tasks) == 1
    result = await resumed_engine.act(
        runtime_db, task_id=resumed.tasks[0].id, operator=PersonRef(user_id=1), action="approve"
    )
    assert result.status == "approved"
    assert result.definition_version_id == v1.id


@pytest.mark.asyncio
async def test_outbox_retry_and_dedup(runtime_db) -> None:
    engine, instance = await start_engine(runtime_db, serial_flow())
    attempts: dict[int, int] = {}

    async def flaky(db, event):
        attempts[event.id] = attempts.get(event.id, 0) + 1
        if event.event_type == "workflow.instance.started" and attempts[event.id] == 1:
            raise RuntimeError("临时失败")

    publisher = WorkflowOutboxPublisher(
        dict.fromkeys({"workflow.instance.started", "workflow.node.completed", "workflow.task.completed", "workflow.instance.finished"}, flaky),
        max_attempts=3,
        base_delay_seconds=0,
    )
    first = await publisher.publish_pending(runtime_db, limit=20)
    assert first >= 1
    events = (await runtime_db.execute(select(WorkflowOutboxModel))).scalars().all()
    started = next(event for event in events if event.event_type == "workflow.instance.started")
    assert started.attempts == 1
    second = await publisher.publish_pending(runtime_db, limit=20)
    assert second == 1
    await runtime_db.refresh(started)
    assert started.status == "published"


async def test_validate_action_failure_leaves_state_untouched(runtime_db) -> None:
    class RejectingAdapter(FakeAdapter):
        async def validate_action(self, db, *, context, node, action, payload=None):
            raise CustomException(msg="业务校验失败", code=RET.PARAMERR.code)

    await publish_flow(runtime_db, serial_flow())
    adapter = RejectingAdapter(PersonRef(user_id=1, name="运营"))
    engine = WorkflowRuntimeEngine(
        resolver=FakeResolver({"president_office_ops": [PersonRef(user_id=1, name="运营")]}),
        checker=FakeChecker(),
        adapters={"demo": adapter},
    )
    instance = await engine.start(
        runtime_db,
        definition_code="demo_flow",
        biz_type="demo",
        biz_id=1,
        submitter=PersonRef(user_id=1, name="运营"),
    )
    with pytest.raises(CustomException) as exc:
        await engine.act(
            runtime_db, task_id=instance.tasks[0].id, operator=PersonRef(user_id=1), action="approve"
        )
    assert exc.value.code == RET.PARAMERR.code
    task = await runtime_db.get(WorkflowTaskModel, instance.tasks[0].id)
    assert task is not None and task.status == "pending"


async def test_any_reject_cancels_other_candidates(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval(
                "review", "或签", {"mode": "USER", "user_ids": [1, 2]}, approve_mode="ANY", reject_to="start"
            ),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )
    engine, instance = await start_engine(
        runtime_db,
        document,
        resolver=FakeResolver({"users": [PersonRef(user_id=1, name="A"), PersonRef(user_id=2, name="B")]}),
    )
    first = instance.tasks[0]
    result = await engine.act(
        runtime_db, task_id=first.id, operator=PersonRef(user_id=1), action="reject", comment="不通过"
    )
    assert result.status == "rejected"
    assert all(task.status in {"rejected", "cancelled"} for task in result.tasks)


async def test_fill_confirm_sign_node_actions(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            fill("fill", "填写", {"mode": "SUBMITTER"}),
            node(
                "confirm",
                "CONFIRM",
                "确认",
                handler={"mode": "SUBMITTER"},
                operations=["confirm", "reject"],
            ),
            node(
                "sign",
                "SIGN",
                "签署",
                handler={"mode": "SUBMITTER"},
                approve_mode="SINGLE",
                operations=["sign", "reject"],
            ),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "fill"),
            edge("e2", "fill", "confirm"),
            edge("e3", "confirm", "sign"),
            edge("e4", "sign", "end"),
        ],
    )
    engine, instance = await start_engine(runtime_db, document)
    actions = ["submit", "confirm", "sign"]
    for action in actions:
        task = next(task for task in instance.tasks if task.status == "pending")
        instance = await engine.act(
            runtime_db, task_id=task.id, operator=PersonRef(user_id=1), action=action
        )
    assert instance.status == "approved"


async def test_idempotent_act(runtime_db) -> None:
    engine, instance = await start_engine(runtime_db, serial_flow())
    task = instance.tasks[0]
    first = await engine.act(
        runtime_db, task_id=task.id, operator=PersonRef(user_id=1), action="approve", idempotency_key="req-1"
    )
    second = await engine.act(
        runtime_db, task_id=task.id, operator=PersonRef(user_id=1), action="approve", idempotency_key="req-1"
    )
    assert first.status == second.status == "approved"
    logs = (await runtime_db.execute(select(ApprovalLogModel).where(ApprovalLogModel.idempotency_key == "req-1"))).scalars().all()
    assert len(logs) == 1


async def test_idempotency_key_binds_operator_action_and_request(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval("review", "或签", {"mode": "USER", "user_ids": [1, 2]}, approve_mode="ANY"),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )
    engine, instance = await start_engine(
        runtime_db,
        document,
        resolver=FakeResolver({"users": [PersonRef(user_id=1, name="A"), PersonRef(user_id=2, name="B")]}),
    )
    first, second = instance.tasks
    await engine.act(
        runtime_db, task_id=first.id, operator=PersonRef(user_id=1), action="approve", idempotency_key="key-bind"
    )

    # 他人复用幂等键读取详情必须拒绝
    with pytest.raises(CustomException) as other_user:
        await engine.act(
            runtime_db, task_id=second.id, operator=PersonRef(user_id=2), action="approve", idempotency_key="key-bind"
        )
    assert other_user.value.code == RET.CONFLICT.code

    # 同一操作人换任务或改请求内容同样视为键复用
    with pytest.raises(CustomException) as other_task:
        await engine.act(
            runtime_db, task_id=second.id, operator=PersonRef(user_id=1), action="approve", idempotency_key="key-bind"
        )
    assert other_task.value.code == RET.CONFLICT.code
    with pytest.raises(CustomException) as other_comment:
        await engine.act(
            runtime_db,
            task_id=first.id,
            operator=PersonRef(user_id=1),
            action="approve",
            comment="换个意见",
            idempotency_key="key-bind",
        )
    assert other_comment.value.code == RET.CONFLICT.code

    logs = (
        await runtime_db.execute(
            select(ApprovalLogModel).where(ApprovalLogModel.idempotency_key == "key-bind")
        )
    ).scalars().all()
    assert len(logs) == 1


async def test_idempotent_withdraw_and_cancel(runtime_db) -> None:
    engine, instance = await start_engine(runtime_db, serial_flow())
    first = await engine.withdraw(
        runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1), idempotency_key="withdraw-1"
    )
    assert first.status == "withdrawn"
    replay = await engine.withdraw(
        runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1), idempotency_key="withdraw-1"
    )
    assert replay.status == "withdrawn"
    with pytest.raises(CustomException) as exc:
        await engine.withdraw(
            runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1), comment="不同请求", idempotency_key="withdraw-1"
        )
    assert exc.value.code == RET.CONFLICT.code
    with pytest.raises(CustomException) as stolen:
        await engine.withdraw(
            runtime_db, instance_id=instance.id, operator=PersonRef(user_id=2), idempotency_key="withdraw-1"
        )
    assert stolen.value.code == RET.CONFLICT.code


async def test_unsupported_operations_never_approve(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node(
                "review",
                "APPROVAL",
                "审批",
                handler={"mode": "USER", "user_ids": [1]},
                approve_mode="SINGLE",
                operations=["approve", "reject", "transfer", "add_sign"],
            ),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )
    engine, instance = await start_engine(
        runtime_db, document, resolver=FakeResolver({"users": [PersonRef(user_id=1, name="A")]})
    )
    task = instance.tasks[0]
    for action in ("transfer", "add_sign", "skip"):
        with pytest.raises(CustomException) as exc:
            await engine.act(runtime_db, task_id=task.id, operator=PersonRef(user_id=1), action=action)
        assert exc.value.code == RET.FORBIDDEN.code
    stored = await runtime_db.get(WorkflowTaskModel, task.id)
    assert stored is not None and stored.status == "pending"


async def test_parallel_branch_reject_restarts_whole_region(runtime_db) -> None:
    engine, instance = await start_engine(runtime_db, contract_prepare_flow(), biz_id=30)
    for task in [item for item in instance.tasks if item.status == "pending"]:
        instance = await engine.act(
            runtime_db,
            task_id=task.id,
            operator=PersonRef(user_id=task.assignee_id or 1),
            action="submit",
        )
    confirm = next(task for task in instance.tasks if task.status == "pending")
    instance = await engine.act(
        runtime_db, task_id=confirm.id, operator=PersonRef(user_id=3), action="reject", comment="权重重填"
    )
    assert instance.status == "rejected"
    assert instance.reject_target == "party_b_fill"

    resumed = await engine.resubmit(runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1))
    assert resumed.round == 2
    pending = [task for task in resumed.tasks if task.round == 2 and task.status == "pending"]
    # 重提必须恢复整条并行区域的三路分支，而不是只启动被驳回的孤立分支
    assert {task.snapshot["node_key"] for task in pending} == {"finance", "hrbp", "party_b_fill"}
    assert any(task.round == 1 and task.status == "approved" for task in resumed.tasks)


async def test_nested_parallel_reject_lifts_to_outermost_split(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            node("outer_split", "PARALLEL", "外层并行"),
            approval("a1", "A1审批", {"mode": "ROLE", "role_codes": ["emt"]}),
            node("inner_split", "PARALLEL", "内层并行"),
            approval("b1", "B1审批", {"mode": "ROLE", "role_codes": ["coo"]}),
            approval("b2", "B2审批", {"mode": "ROLE", "role_codes": ["ceo"]}),
            node("inner_join", "JOIN", "内层汇聚"),
            approval("a2", "A2审批", {"mode": "ROLE", "role_codes": ["hrbp"]}, reject_to="b1"),
            node("outer_join", "JOIN", "外层汇聚"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "outer_split"),
            edge("e2", "outer_split", "a1"),
            edge("e3", "outer_split", "inner_split"),
            edge("e4", "a1", "outer_join"),
            edge("e5", "inner_split", "b1"),
            edge("e6", "inner_split", "b2"),
            edge("e7", "b1", "inner_join"),
            edge("e8", "b2", "inner_join"),
            edge("e9", "inner_join", "a2"),
            edge("e10", "a2", "outer_join"),
            edge("e11", "outer_join", "end"),
        ],
    )
    engine, instance = await start_engine(runtime_db, document, biz_id=31)
    for _ in range(3):
        task = next(item for item in instance.tasks if item.status == "pending")
        instance = await engine.act(
            runtime_db, task_id=task.id, operator=PersonRef(user_id=task.assignee_id or 1), action="approve"
        )
    a2 = next(item for item in instance.tasks if item.status == "pending")
    assert a2.snapshot["node_key"] == "a2"
    instance = await engine.act(
        runtime_db, task_id=a2.id, operator=PersonRef(user_id=2), action="reject", comment="内层重来"
    )
    assert instance.reject_target == "b1"
    resumed = await engine.resubmit(runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1))
    pending = [task for task in resumed.tasks if task.round == 2 and task.status == "pending"]
    assert {task.snapshot["node_key"] for task in pending} == {"a1", "b1", "b2"}


async def test_resubmit_respects_max_rounds_and_archive(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            fill("fill", "填写", {"mode": "SUBMITTER"}),
            approval("review", "审批", {"mode": "ROLE", "role_codes": ["president_office_ops"]}, reject_to="fill"),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "fill"), edge("e2", "fill", "review"), edge("e3", "review", "end")],
        settings={"max_rounds": 1},
    )
    engine, instance = await start_engine(runtime_db, document, biz_id=32)
    fill_task = next(task for task in instance.tasks if task.status == "pending")
    instance = await engine.act(
        runtime_db, task_id=fill_task.id, operator=PersonRef(user_id=1), action="submit"
    )
    review_task = next(task for task in instance.tasks if task.status == "pending")
    instance = await engine.act(
        runtime_db, task_id=review_task.id, operator=PersonRef(user_id=1), action="reject"
    )
    with pytest.raises(CustomException) as exc:
        await engine.resubmit(runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1))
    assert exc.value.code == RET.CONFLICT.code

    archived = await engine.archive(runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1))
    assert archived.archived_at is not None
    with pytest.raises(CustomException) as archived_exc:
        await engine.resubmit(runtime_db, instance_id=instance.id, operator=PersonRef(user_id=1))
    assert "归档" in archived_exc.value.msg


async def test_start_binds_definition_biz_type_and_declared_variables(runtime_db) -> None:
    document = flow(
        [
            node("start", "START", "开始"),
            approval("review", "审批", {"mode": "ROLE", "role_codes": ["president_office_ops"]}),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
        variables=[{"name": "amount", "type": "number", "required": True}],
    )
    await publish_flow(runtime_db, document, code="strict_flow")
    engine = WorkflowRuntimeEngine(
        resolver=FakeResolver(
            {"president_office_ops": [PersonRef(user_id=1, name="运营", role_code="president_office_ops")]}
        ),
        checker=FakeChecker(),
        adapters={"demo": FakeAdapter(PersonRef(user_id=1, name="运营"))},
    )

    with pytest.raises(CustomException) as unknown:
        await engine.start(
            runtime_db,
            definition_code="strict_flow",
            biz_type="demo",
            biz_id=34,
            submitter=PersonRef(user_id=1),
            variables={"amount": 1, "injected": "x"},
        )
    assert unknown.value.code == RET.PARAMERR.code

    with pytest.raises(CustomException) as missing:
        await engine.start(
            runtime_db, definition_code="strict_flow", biz_type="demo", biz_id=35, submitter=PersonRef(user_id=1)
        )
    assert missing.value.code == RET.PARAMERR.code

    other_engine = WorkflowRuntimeEngine(
        resolver=FakeResolver({}),
        checker=FakeChecker(),
        adapters={
            "demo": FakeAdapter(PersonRef(user_id=1)),
            "other": type("OtherAdapter", (FakeAdapter,), {"biz_type": "other"})(PersonRef(user_id=1)),
        },
    )
    with pytest.raises(CustomException) as mismatch:
        await other_engine.start(
            runtime_db,
            definition_code="strict_flow",
            biz_type="other",
            biz_id=36,
            submitter=PersonRef(user_id=1),
            variables={"amount": 1},
        )
    assert mismatch.value.code == RET.PARAMERR.code


async def test_outbox_failure_rolls_back_only_that_event(runtime_db) -> None:
    _, instance = await start_engine(runtime_db, serial_flow())

    async def bad_handler(db, event):
        db.add(
            ApprovalLogModel(
                instance_id=instance.id,
                action="probe",
                idempotency_key=f"probe:{event.event_id}",
                created_id=1,
                updated_id=1,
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
    published = await publisher.publish_pending(runtime_db, limit=20)
    assert published == 1
    probes = (
        await runtime_db.execute(
            select(ApprovalLogModel).where(ApprovalLogModel.idempotency_key.like("probe:%"))
        )
    ).scalars().all()
    assert probes == []
    failed = (
        await runtime_db.execute(
            select(WorkflowOutboxModel).where(WorkflowOutboxModel.event_type == "workflow.node.completed")
        )
    ).scalars().one()
    assert failed.status == "pending" and failed.attempts == 1

    assert await publisher.publish_pending(runtime_db, limit=20) == 0
    await runtime_db.refresh(failed)
    assert failed.status == "failed" and failed.attempts == 2
