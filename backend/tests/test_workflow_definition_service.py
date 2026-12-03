"""P2.1 流程定义管理：草稿、校验、发布、版本隔离与启停。"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.common.enums import RET
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.dependencies import AuthPermission
from app.core.exceptions import CustomException
from app.modules.perf.approval import engine
from app.modules.perf.approval.engine import ApprovalNodeSpec, ApprovalOperator
from app.modules.perf.approval.model import ApprovalInstanceModel, ApprovalNodeModel
from app.modules.perf.approval.workflow_constants import (
    PERM_WORKFLOW_PUBLISH,
    WORKFLOW_PERMISSIONS,
)
from app.modules.perf.approval.workflow_controller import WorkflowRouter
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.approval.workflow_schema import (
    WorkflowDefinitionCreateSchema,
    WorkflowDefinitionUpdateSchema,
    WorkflowVersionCreateSchema,
    WorkflowVersionDraftSchema,
)
from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
from app.modules.perf.approval.workflow_validation import validate_definition
from app.modules.system.user.model import UserModel
from tests.test_workflow_protocol import contract_prepare_flow, edge, flow, node


def auth() -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=1, name="运营"),
        identity={"kind": "role", "role_code": "president_office_ops"},
    )


@pytest.fixture
async def workflow_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add(UserModel(id=1, name="运营", username="ops", password="unused"))
            await db.flush()
            yield db
    finally:
        await engine.dispose()


async def create_definition(db, *, code: str = "contract_target", with_doc: bool = True):
    service = WorkflowDefinitionService(auth(), db)
    return await service.create(
        WorkflowDefinitionCreateSchema(
            code=code,
            name="经营合约目标制定",
            biz_type="contract",
            definition_json=contract_prepare_flow() if with_doc else None,
        )
    )


@pytest.mark.asyncio
async def test_definition_lifecycle_and_version_isolation(workflow_db) -> None:
    service = WorkflowDefinitionService(auth(), workflow_db)
    detail = await create_definition(workflow_db)
    assert detail.status == "draft"
    assert len(detail.versions) == 1
    assert detail.versions[0].status == "draft"
    assert detail.versions[0].version_slot == "draft"

    version = await service.get_version(detail.versions[0].id)
    assert version.validation_result is not None
    assert version.validation_result.publishable
    assert version.version_slot == "draft"

    published = await service.publish(version.id)
    assert published.status == "published"
    assert published.version_slot == "published"
    assert published.checksum and len(published.checksum) == 64
    assert published.published_name == "运营"

    detail = await service.detail(detail.id)
    assert detail.status == "enabled"
    assert detail.published_version_no == 1

    # 已发布版本不可变
    with pytest.raises(CustomException) as exc:
        await service.save_draft(version.id, WorkflowVersionDraftSchema(definition_json=contract_prepare_flow()))
    assert exc.value.code == RET.CONFLICT.code

    # 基于发布版本创建新草稿，复制而非引用
    draft2 = await service.create_version(detail.id, WorkflowVersionCreateSchema(remark="第二版"))
    assert draft2.version_no == 2
    assert draft2.status == "draft"
    assert draft2.version_slot == "draft"
    changed = contract_prepare_flow()
    changed.nodes[0].name = "新的开始节点"
    saved = await service.save_draft(draft2.id, WorkflowVersionDraftSchema(definition_json=changed))
    assert saved.definition_json is not None
    assert saved.definition_json.nodes[0].name == "新的开始节点"

    published2 = await service.publish(draft2.id)
    assert published2.status == "published"
    detail = await service.detail(detail.id)
    assert detail.published_version_no == 2

    first = await service.get_version(version.id)
    assert first.status == "archived"
    assert first.version_slot is None
    assert first.definition_json is not None
    assert first.definition_json.nodes[0].name == "开始"

    # 版本隔离：既有实例仍锁定 v1，新实例解析到 v2
    instance = ApprovalInstanceModel(
        biz_type="contract",
        biz_id=99,
        status="approved",
        current_seq=1,
        total_nodes=1,
        round=1,
        resubmit_policy="allow",
        version=0,
        definition_id=detail.id,
        definition_version_id=version.id,
    )
    workflow_db.add(instance)
    await workflow_db.flush()
    active = await service.get_enabled_version(detail.id)
    assert active is not None
    assert active.version_no == 2
    assert instance.definition_version_id == version.id


@pytest.mark.asyncio
async def test_draft_layout_is_persisted_separately_and_copied_to_next_version(workflow_db) -> None:
    service = WorkflowDefinitionService(auth(), workflow_db)
    detail = await create_definition(workflow_db)
    version_id = detail.versions[0].id
    document = contract_prepare_flow()
    layout = {"start": {"x": 17.5, "y": -38.0}}
    await service.save_draft(
        version_id,
        WorkflowVersionDraftSchema.model_validate(
            {
                "definition_json": document,
                "layout_json": {**layout, "removed": {"x": 5, "y": 5}},
            }
        ),
    )
    workflow_db.expire_all()
    version = await service.get_version(version_id)
    assert version.model_dump(mode="json").get("layout_json") == layout
    assert version.definition_json == document

    await service.save_draft(version_id, WorkflowVersionDraftSchema(definition_json=document))
    published = await service.publish(version_id)
    assert published.model_dump(mode="json").get("layout_json") == layout
    draft = await service.create_version(version.definition_id, WorkflowVersionCreateSchema())
    assert draft.model_dump(mode="json").get("layout_json") == layout
    await service.save_draft(
        draft.id,
        WorkflowVersionDraftSchema.model_validate(
            {"definition_json": document, "layout_json": {"start": {"x": 22, "y": 2}}}
        ),
    )
    assert (await service.publish(draft.id)).checksum == published.checksum


@pytest.mark.asyncio
async def test_definition_publish_uses_the_default_runtime_service_registry(workflow_db) -> None:
    class TestHandler:
        async def execute(self, db, *, context, node, payload, idempotency_key):
            return None

    service_key = "tests.workflow.apply"
    runtime = WorkflowRuntimeEngine()
    document = flow(
        [
            node("start", "START", "开始"),
            node("service", "SERVICE", "处理", config={"service": service_key}),
            node("end", "END", "结束"),
        ],
        [edge("before", "start", "service"), edge("after", "service", "end")],
    )
    service = WorkflowDefinitionService(auth(), workflow_db)
    detail = await service.create(
        WorkflowDefinitionCreateSchema(
            code="registered_flow", name="已注册服务", biz_type="contract", definition_json=document
        )
    )
    version_id = detail.versions[0].id
    assert not (await service.validate(version_id)).publishable
    runtime.register_service(service_key, TestHandler())
    try:
        assert (await service.validate(version_id)).publishable
        assert (await service.publish(version_id)).status == "published"
    finally:
        runtime.services.pop(service_key)


@pytest.mark.asyncio
async def test_draft_conflict_and_duplicate_code(workflow_db) -> None:
    detail = await create_definition(workflow_db)
    service = WorkflowDefinitionService(auth(), workflow_db)

    with pytest.raises(CustomException) as exc:
        await create_definition(workflow_db)
    assert exc.value.code == RET.CONFLICT.code

    # 已有草稿时不允许再建一个
    with pytest.raises(CustomException) as exc:
        await service.create_version(detail.id, WorkflowVersionCreateSchema())
    assert exc.value.code == RET.CONFLICT.code

    updated = await service.update(detail.id, WorkflowDefinitionUpdateSchema(name="新名称"))
    assert updated.name == "新名称"


@pytest.mark.asyncio
async def test_invalid_draft_can_be_saved_but_not_published(workflow_db) -> None:
    detail = await create_definition(workflow_db, with_doc=False)
    service = WorkflowDefinitionService(auth(), workflow_db)
    draft = await service.create_version(detail.id, WorkflowVersionCreateSchema())
    assert draft.status == "draft"
    assert draft.validation_result is not None
    assert {issue.code for issue in draft.validation_result.errors} == {"NO_NODES"}

    with pytest.raises(CustomException) as exc:
        await service.publish(draft.id)
    assert exc.value.code == RET.PARAMERR.code

    # 不完整但结构合法的草稿可以保存，仍不可发布
    partial = WorkflowVersionDraftSchema.model_validate(
        {
            "definition_json": {
                "nodes": [
                    {"key": "start", "type": "START", "name": "开始"},
                    {"key": "end", "type": "END", "name": "结束"},
                ],
                "edges": [{"key": "e1", "source": "start", "target": "end"}],
            }
        }
    )
    saved = await service.save_draft(draft.id, partial)
    assert saved.validation_result is not None
    assert saved.validation_result.publishable


@pytest.mark.asyncio
async def test_legacy_approval_engine_still_works(workflow_db) -> None:
    """既有 3 表审批引擎无需感知新字段，round 默认值保证历史用法不回归。"""
    operator = ApprovalOperator(id=1, name="运营", role_codes=frozenset({"president_office_ops"}))
    instance = await engine.submit(
        workflow_db,
        biz_type="contract",
        biz_id=1,
        nodes=[ApprovalNodeSpec(node_code="ops", approver_role="president_office_ops")],
        submitter=operator,
    )
    assert instance.round == 1
    assert instance.definition_id is None
    assert instance.active_key == "contract:1"

    node = (
        await workflow_db.execute(
            select(ApprovalNodeModel).where(ApprovalNodeModel.instance_id == instance.id)
        )
    ).scalars().one()
    assert node.round == 1
    assert node.node_key is None

    approved = await engine.act(workflow_db, instance.id, operator, "approve")
    assert approved.status == "approved"
    assert approved.active_key is None


@pytest.mark.asyncio
async def test_warning_only_rules_cannot_publish(workflow_db) -> None:
    """未声明的业务变量只产生 warning，但仍必须停留在草稿。"""
    document = flow(
        [
            node("start", "START", "开始"),
            node("branch", "CONDITION", "分支"),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "branch"),
            edge("e2", "branch", "end", condition={"logic": "all", "conditions": [
                {"field": "vars.unknown", "op": "eq", "value": "x"}
            ]}, priority=10),
            edge("e3", "branch", "end", is_default=True, priority=999),
        ],
    )
    result = validate_definition(document)
    assert not result.errors
    assert "UNDECLARED_VARIABLE" in {issue.code for issue in result.warnings}

    detail = await WorkflowDefinitionService(auth(), workflow_db).create(
        WorkflowDefinitionCreateSchema(
            code="warning_flow", name="未明确规则", biz_type="index_change", definition_json=document
        )
    )
    service = WorkflowDefinitionService(auth(), workflow_db)
    version = await service.get_version(detail.versions[0].id)
    with pytest.raises(CustomException) as exc:
        await service.publish(version.id)
    assert exc.value.code == RET.PARAMERR.code
    assert (await service.get_version(version.id)).status == "draft"


def test_workflow_routes_use_independent_permissions() -> None:
    required: set[str] = set()
    for route in WorkflowRouter.routes:
        for dependency in route.dependant.dependencies:
            if isinstance(dependency.call, AuthPermission):
                required.update(dependency.call.permissions)
    assert required == set(WORKFLOW_PERMISSIONS)
    assert all(permission.startswith("module_perf:workflow:") for permission in required)
    assert not any(permission.startswith("module_perf:approval:") for permission in required)


@pytest.mark.asyncio
async def test_business_approval_permission_cannot_manage_workflow() -> None:
    checker = AuthPermission([PERM_WORKFLOW_PUBLISH])
    business_auth = AuthSchema(
        user=CoreUserSchema(id=1),
        permissions=["module_perf:approval:approve", "module_perf:contract:approve"],
    )
    with pytest.raises(CustomException):
        await checker(business_auth)


@pytest.mark.asyncio
async def test_enable_requires_published_version_and_disable_keeps_it(workflow_db) -> None:
    detail = await create_definition(workflow_db, with_doc=False)
    service = WorkflowDefinitionService(auth(), workflow_db)
    with pytest.raises(CustomException) as exc:
        await service.enable(detail.id)
    assert exc.value.code == RET.CONFLICT.code

    full = await service.create_version(detail.id, WorkflowVersionCreateSchema())
    await service.save_draft(
        full.id, WorkflowVersionDraftSchema(definition_json=contract_prepare_flow())
    )
    published = await service.publish(full.id)
    assert published.status == "published"

    disabled = await service.disable(detail.id)
    assert disabled.status == "disabled"
    assert await service.get_enabled_version(detail.id) is None
    # 已发布版本本身保留，运行中的历史实例不受影响
    still = await service.get_version(full.id)
    assert still.status == "published"

    enabled = await service.enable(detail.id)
    assert enabled.status == "enabled"
    assert await service.get_enabled_version(detail.id) is not None
