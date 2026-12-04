"""P2.6 PostgreSQL 业务验收：指标新增申请贯通公共工作流。

复用系统现有用户、角色、部门与 26H2 人员映射，不新增测试角色/用户；在独立测试库
执行（需先把开发库克隆为一次性库），不改正式环境账号、角色或授权。

覆盖申请 → 人员解析/生效身份 → 审批 → 驳回 → 重提 → 抄送 → 通知 →
正式指标入库(V1) → 统一待办中心不重复计数、越权拒绝、并发或签与落地回滚。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import dataclass, field

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowDefinitionModel,
    WorkflowNotificationModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
    WorkflowVersionModel,
)
from app.modules.perf.approval.workflow_constants import (
    INSTANCE_APPROVED,
    INSTANCE_PENDING,
    INSTANCE_REJECTED,
    TASK_SKIPPED,
)
from app.modules.perf.approval.workflow_notification import deliver_workflow_outbox
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.inbox.schema import InboxQueryParam
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.index.change_service import IndexChangeService
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryModel, IndexLibraryVersionModel
from app.modules.perf.index.schema import IndexCreateSchema
from app.modules.perf.index.workflow_adapter import workflow_instance_for_change
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.index_workflow_support import disable_enabled_index_workflows

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要独立 PostgreSQL（克隆现有用户/角色/26H2 映射后执行）",
    ),
]


@dataclass
class PgData:
    period_id: int = 0
    dept_id: int = 0
    dept_name: str = ""
    applicant: tuple[int, str] = (0, "")
    emt: tuple[int, str] = (0, "")
    outsider_emt: tuple[int, str] = (0, "")
    ops: list[tuple[int, str]] = field(default_factory=list)
    definition_code: str = ""


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def pg():
    """读取现有人员与映射；缺失即失败，不在测试里补造角色或用户。"""
    engine = create_async_engine(settings.ASYNC_DB_URI)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    data = PgData()
    async with maker() as db, db.begin():
        # 测试库为一次性环境：只清理本验收流程上一轮产生的实例/事件，并停用其它
        # 启用的指标流程，保证本用例的场景定义是唯一命中项。
        test_definition_ids = (
            await db.execute(
                select(WorkflowDefinitionModel.id).where(WorkflowDefinitionModel.code.like("index_create_p26_%"))
            )
        ).scalars().all()
        if test_definition_ids:
            test_instance_ids = (
                await db.execute(
                    select(ApprovalInstanceModel.id).where(
                        ApprovalInstanceModel.definition_id.in_(test_definition_ids)
                    )
                )
            ).scalars().all()
            if test_instance_ids:
                test_outbox_ids = (
                    await db.execute(
                        select(WorkflowOutboxModel.id).where(
                            WorkflowOutboxModel.aggregate_id.in_([str(item) for item in test_instance_ids])
                        )
                    )
                ).scalars().all()
                if test_outbox_ids:
                    await db.execute(
                        delete(WorkflowNotificationModel).where(
                            WorkflowNotificationModel.outbox_id.in_(test_outbox_ids)
                        )
                    )
                    await db.execute(delete(WorkflowOutboxModel).where(WorkflowOutboxModel.id.in_(test_outbox_ids)))
                await db.execute(delete(ApprovalLogModel).where(ApprovalLogModel.instance_id.in_(test_instance_ids)))
                await db.execute(delete(WorkflowTaskModel).where(WorkflowTaskModel.instance_id.in_(test_instance_ids)))
                await db.execute(delete(ApprovalNodeModel).where(ApprovalNodeModel.instance_id.in_(test_instance_ids)))
                await db.execute(delete(ApprovalInstanceModel).where(ApprovalInstanceModel.id.in_(test_instance_ids)))
            await db.execute(
                delete(WorkflowVersionModel).where(WorkflowVersionModel.definition_id.in_(test_definition_ids))
            )
            await db.execute(delete(WorkflowDefinitionModel).where(WorkflowDefinitionModel.id.in_(test_definition_ids)))
        await db.execute(
            update(WorkflowDefinitionModel)
            .where(WorkflowDefinitionModel.code.like("index_create_p26_%"))
            .values(status="disabled")
        )
        await disable_enabled_index_workflows(db)
        period = await db.scalar(
            select(PeriodModel).where(
                PeriodModel.period_code == "26H2",
                PeriodModel.is_current.is_(True),
                PeriodModel.is_deleted.is_(False),  # noqa: E712
            )
        )
        assert period is not None, "测试库必须包含启用的 26H2 周期及人员映射"
        data.period_id = period.id
        role_emt = await db.scalar(select(RoleModel).where(RoleModel.code == "emt", RoleModel.is_deleted.is_(False)))
        role_head = await db.scalar(select(RoleModel).where(RoleModel.code == "dept_head", RoleModel.is_deleted.is_(False)))
        role_ops = await db.scalar(
            select(RoleModel).where(RoleModel.code == "president_office_ops", RoleModel.is_deleted.is_(False))
        )
        assert role_emt and role_head and role_ops, "测试库必须包含既有业务角色"

        dept_rows = (
            await db.execute(
                select(DeptModel.id, DeptModel.name)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(DeptModel.parent_id.is_(None), DeptModel.status == 0, DeptModel.is_deleted.is_(False))  # noqa: E712
                .order_by(DeptModel.id)
            )
        ).all()
        for dept_id, dept_name in dept_rows:
            emt_grant = await db.scalar(
                select(PeriodRoleGrantModel.user_id).where(
                    PeriodRoleGrantModel.period_id == period.id,
                    PeriodRoleGrantModel.dept_id == dept_id,
                    PeriodRoleGrantModel.role_id == role_emt.id,
                )
            )
            head_grant = await db.scalar(
                select(PeriodRoleGrantModel.user_id).where(
                    PeriodRoleGrantModel.period_id == period.id,
                    PeriodRoleGrantModel.dept_id == dept_id,
                    PeriodRoleGrantModel.role_id == role_head.id,
                )
            )
            if emt_grant and head_grant:
                emt_user = await db.get(UserModel, emt_grant)
                head_user = await db.get(UserModel, head_grant)
                if emt_user and head_user and emt_user.status == 0 and head_user.status == 0:
                    data.dept_id, data.dept_name = dept_id, dept_name
                    data.emt = (emt_user.id, emt_user.name or "")
                    data.applicant = (head_user.id, head_user.name or "")
                    break
        assert data.dept_id, "测试库必须存在同时配置被考核人与分管EMT的一级部门"

        ops_rows = (
            await db.execute(
                select(UserModel.id, UserModel.name)
                .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
                .where(
                    UserRolesModel.role_id == role_ops.id,
                    UserModel.status == 0,
                    UserModel.is_deleted.is_(False),  # noqa: E712
                    UserModel.id != data.applicant[0],
                )
                .order_by(UserModel.id)
            )
        ).all()
        data.ops = [(user_id, name or "") for user_id, name in ops_rows]
        assert len(data.ops) >= 2, "测试库至少需要两名既有总裁办运营用于并发或签"

        outsider = await db.scalar(
            select(UserModel.id)
            .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
            .where(
                UserRolesModel.role_id == role_emt.id,
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),  # noqa: E712
                UserModel.id != data.emt[0],
            )
            .order_by(UserModel.id)
        )
        assert outsider is not None, "测试库需要另一名既有EMT用于跨部门越权验证"
        outsider_user = await db.get(UserModel, outsider)
        data.outsider_emt = (outsider, outsider_user.name or "")

        data.definition_code = f"index_create_p26_{uuid.uuid4().hex[:8]}"
        document = WorkflowDefinitionDocument.model_validate(
            {
                "nodes": [
                    {"key": "start", "type": "START", "name": "开始"},
                    {
                        "key": "ops_review",
                        "type": "APPROVAL",
                        "name": "总裁办运营审批",
                        "handler": {"mode": "ROLE", "role_codes": ["president_office_ops"]},
                        "approve_mode": "ANY",
                        "operations": ["approve", "reject"],
                        "reject_to": "start",
                    },
                    {
                        "key": "cc_applicant",
                        "type": "CC",
                        "name": "抄送申请人",
                        "handler": {"mode": "SUBMITTER"},
                        "operations": ["cc"],
                    },
                    {
                        "key": "emt_review",
                        "type": "APPROVAL",
                        "name": "分管EMT审批",
                        "handler": {"mode": "DEPT_ROLE", "role_codes": ["emt"]},
                        "approve_mode": "ANY",
                        "operations": ["approve", "reject"],
                        "reject_to": "start",
                    },
                    {"key": "end", "type": "END", "name": "结束"},
                ],
                "edges": [
                    {"key": "e1", "source": "start", "target": "ops_review"},
                    {"key": "e2", "source": "ops_review", "target": "cc_applicant"},
                    {"key": "e3", "source": "cc_applicant", "target": "emt_review"},
                    {"key": "e4", "source": "emt_review", "target": "end"},
                ],
                "settings": {"resubmit_policy": "allow"},
            }
        )
        definition = WorkflowDefinitionModel(
            code=data.definition_code,
            name="P2.6 指标新增业务验收流程",
            biz_type="index_change",
            status="enabled",
        )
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
    try:
        yield data, maker
    finally:
        await engine.dispose()


def _auth(data: PgData, person: tuple[int, str], *, kind: str, role_code: str, dept_id: int | None = None) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=person[0], name=person[1], dept_id=data.dept_id),
        identity={"kind": kind, "role_code": role_code, "dept_id": dept_id},
    )


def _applicant_auth(data: PgData) -> AuthSchema:
    return _auth(data, data.applicant, kind="dept", role_code="dept_head", dept_id=data.dept_id)


def _emt_auth(data: PgData) -> AuthSchema:
    return _auth(data, data.emt, kind="role", role_code="emt")


def _ops_auth(data: PgData, index: int = 0) -> AuthSchema:
    return _auth(data, data.ops[index], kind="role", role_code="president_office_ops")


async def _create(data: PgData, maker: async_sessionmaker[AsyncSession], name: str) -> int:
    async with maker() as db, db.begin():
        change = await IndexLibraryService(_applicant_auth(data), db).create_application(
            IndexCreateSchema(
                name=name,
                index_type="业务指标",
                definition="指标定义与计算公式",
                source_dept_id=data.dept_id,
            )
        )
    return int(change.id)


async def _approve(maker: async_sessionmaker[AsyncSession], change_id: int, auth: AuthSchema) -> None:
    async with maker() as db, db.begin():
        await IndexChangeService(auth, db).approve(change_id, None)


async def _index_inbox_total(db: AsyncSession, auth: AuthSchema, kind: str, keyword: str | None = None) -> int:
    page = await InboxService(auth, db).page(
        kind, search=InboxQueryParam(flow_type="index_change", keyword=keyword)
    )
    return page.total


async def test_full_chain_reject_resubmit_cc_notification_and_v1(pg) -> None:
    data, maker = pg
    auth_applicant = _applicant_auth(data)
    auth_emt = _emt_auth(data)
    name = f"P26链路指标-{uuid.uuid4().hex[:8]}"
    change_id = await _create(data, maker, name)

    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.status == "pending_workflow"
        assert change.change_no and change.change_no.startswith("IC")
        assert change.after_data["code"].startswith("B")
        assert change.total_rounds == 2
        instance = await workflow_instance_for_change(db, change_id)
        assert instance is not None and instance.status == INSTANCE_PENDING and instance.round == 1
        assert instance.dept_id == data.dept_id and instance.period_id == data.period_id
        task = await db.scalar(
            select(WorkflowTaskModel).where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == 1,
                WorkflowTaskModel.status == "pending",
                WorkflowTaskModel.assignee_id == data.ops[0][0],
            )
        )
        assert task is not None
        assert await _index_inbox_total(db, _ops_auth(data), "todo", name) >= 1
        assert await _index_inbox_total(db, auth_applicant, "initiated", name) == 1

    await _approve(maker, change_id, _ops_auth(data))

    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.status == "pending_workflow"
        instance = await workflow_instance_for_change(db, change_id)
        assert instance is not None and instance.status == INSTANCE_PENDING
        emt_task = await db.scalar(
            select(WorkflowTaskModel).where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == 1,
                WorkflowTaskModel.status == "pending",
            )
        )
        assert emt_task is not None and emt_task.assignee_id == data.emt[0]
        assert await _index_inbox_total(db, auth_emt, "todo", name) == 1
        assert await _index_inbox_total(db, auth_applicant, "cc", name) >= 1

    async with maker() as db, db.begin():
        rejected = await IndexChangeService(auth_emt, db).reject(change_id, None, "补充指标定义")
    assert rejected.status == "rejected"
    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.status == "rejected"
        instance = await workflow_instance_for_change(db, change_id)
        assert instance is not None and instance.status == INSTANCE_REJECTED
        assert [entry["action"] for entry in change.approval_history or []] == ["submit", "approve", "reject"]
        assert change.approval_history[2]["reason"] == "补充指标定义"
        assert change.approval_history[2]["operatorId"] == data.emt[0]
        assert await db.scalar(
            select(func.count()).select_from(IndexLibraryModel).where(IndexLibraryModel.name == name)
        ) == 0

    async with maker() as db, db.begin():
        resubmitted = await IndexChangeService(auth_applicant, db).resubmit(change_id)
    assert resubmitted.status == "pending_workflow" and resubmitted.submit_count == 2

    await _approve(maker, change_id, _ops_auth(data))
    await _approve(maker, change_id, auth_emt)

    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.status == "approved" and change.index_id is not None
        assert [entry["action"] for entry in change.approval_history or []][-1] == "approve"
        instance = await workflow_instance_for_change(db, change_id)
        assert instance is not None and instance.status == INSTANCE_APPROVED and instance.round == 2
        index = await db.get(IndexLibraryModel, change.index_id)
        assert index is not None and index.status == 0 and index.version == 1
        assert index.source_change_id == change_id and index.name == name
        versions = (
            await db.execute(
                select(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id == change_id)
            )
        ).scalars().all()
        assert len(versions) == 1 and versions[0].version == 1
        assert versions[0].snapshot["name"] == name and versions[0].snapshot["code"] == index.code
        assert versions[0].operator_id == data.emt[0]
        assert await _index_inbox_total(db, auth_applicant, "initiated", name) == 1
        assert await _index_inbox_total(db, _ops_auth(data), "todo", name) == 0
        assert await _index_inbox_total(db, auth_emt, "todo", name) == 0

    # 引擎已落地后重复调用旧审批入口：幂等返回，不生成第二个指标或版本。
    async with maker() as db, db.begin():
        again = await IndexChangeService(auth_applicant, db).approve(change_id, None)
    assert again.status == "approved"
    async with maker() as db:
        assert await db.scalar(
            select(func.count())
            .select_from(IndexLibraryVersionModel)
            .where(IndexLibraryVersionModel.change_id == change_id)
        ) == 1

    await deliver_workflow_outbox()
    async with maker() as db:
        instance = await workflow_instance_for_change(db, change_id)
        assert instance is not None
        outbox_ids = (
            await db.execute(
                select(WorkflowOutboxModel.id).where(WorkflowOutboxModel.aggregate_id == str(instance.id))
            )
        ).scalars().all()
        delivered = await db.scalar(
            select(func.count())
            .select_from(WorkflowNotificationModel)
            .where(WorkflowNotificationModel.outbox_id.in_(outbox_ids))
        )
        assert delivered >= 1
    await deliver_workflow_outbox()
    async with maker() as db:
        delivered_again = await db.scalar(
            select(func.count())
            .select_from(WorkflowNotificationModel)
            .where(WorkflowNotificationModel.outbox_id.in_(outbox_ids))
        )
        assert delivered_again == delivered


async def test_initiation_identity_and_task_role_are_enforced(pg) -> None:
    data, maker = pg
    auth_emt = _emt_auth(data)
    name = f"P26身份指标-{uuid.uuid4().hex[:8]}"

    # 未切换业务身份的会话不能发起流程：引擎拒绝，事务整体回滚。
    no_identity = AuthSchema(user=CoreUserSchema(id=data.applicant[0], name=data.applicant[1], dept_id=data.dept_id))
    with pytest.raises(CustomException) as exc:
        async with maker() as db, db.begin():
            await IndexLibraryService(no_identity, db).create_application(
                IndexCreateSchema(
                    name=name,
                    index_type="业务指标",
                    definition="定义",
                    source_dept_id=data.dept_id,
                )
            )
    assert exc.value.code == RET.FORBIDDEN.code
    async with maker() as db:
        assert await db.scalar(
            select(func.count()).select_from(IndexChangeModel).where(IndexChangeModel.index_name == name)
        ) == 0

    change_id = await _create(data, maker, name)
    # 当前节点是运营审批，分管 EMT 不能越权处理。
    with pytest.raises(CustomException) as exc:
        async with maker() as db, db.begin():
            await IndexChangeService(auth_emt, db).approve(change_id, None)
    assert exc.value.code == RET.FORBIDDEN.code

    await _approve(maker, change_id, _ops_auth(data))
    # 非本部门 EMT 的周期授权不覆盖该实例，无法处理本部门 EMT 节点。
    outsider = _auth(data, data.outsider_emt, kind="role", role_code="emt")
    with pytest.raises(CustomException) as exc:
        async with maker() as db, db.begin():
            await IndexChangeService(outsider, db).approve(change_id, None)
    assert exc.value.code == RET.FORBIDDEN.code
    await _approve(maker, change_id, auth_emt)


async def test_parallel_any_approval_is_serialized(pg) -> None:
    data, maker = pg
    name = f"P26或签指标-{uuid.uuid4().hex[:8]}"
    change_id = await _create(data, maker, name)
    barrier = asyncio.Barrier(2)

    async def act(auth: AuthSchema):
        try:
            async with maker() as db, db.begin():
                await barrier.wait()
                await IndexChangeService(auth, db).approve(change_id, None)
            return "ok"
        except CustomException as exc:
            assert exc.code in {RET.CONFLICT.code, RET.FORBIDDEN.code}
            return "rejected"

    outcomes = await asyncio.gather(act(_ops_auth(data, 0)), act(_ops_auth(data, 1)))
    assert sorted(outcomes) == ["ok", "rejected"]

    async with maker() as db:
        instance = await workflow_instance_for_change(db, change_id)
        assert instance is not None and instance.status == INSTANCE_PENDING and instance.round == 1
        ops_tasks = (
            await db.execute(
                select(WorkflowTaskModel).where(
                    WorkflowTaskModel.instance_id == instance.id,
                    WorkflowTaskModel.round == 1,
                    WorkflowTaskModel.assignee_id.in_([person[0] for person in data.ops]),
                )
            )
        ).scalars().all()
        assert sum(1 for task in ops_tasks if task.status == "approved") == 1
        assert all(task.status in {"approved", TASK_SKIPPED} for task in ops_tasks)
        emt_task = await db.scalar(
            select(WorkflowTaskModel).where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == 1,
                WorkflowTaskModel.status == "pending",
            )
        )
        assert emt_task is not None and emt_task.assignee_id == data.emt[0]

    await _approve(maker, change_id, _emt_auth(data))
    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.index_id is not None and change.status == "approved"
        assert await db.scalar(
            select(func.count())
            .select_from(IndexLibraryVersionModel)
            .where(IndexLibraryVersionModel.change_id == change_id)
        ) == 1


async def test_landing_failure_rolls_back_approval_state(pg, monkeypatch) -> None:
    data, maker = pg
    auth_emt = _emt_auth(data)
    name = f"P26回滚指标-{uuid.uuid4().hex[:8]}"
    change_id = await _create(data, maker, name)
    await _approve(maker, change_id, _ops_auth(data))

    async def fail_landing(self, obj, *, operator, require_rounds=True):
        raise CustomException(msg="模拟指标落地失败", code=RET.SERVERERR.code)

    monkeypatch.setattr(IndexChangeService, "land_approved", fail_landing)
    with pytest.raises(CustomException) as exc:
        async with maker() as db, db.begin():
            await IndexChangeService(auth_emt, db).approve(change_id, None)
    assert exc.value.code == RET.SERVERERR.code

    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.status == "pending_workflow" and change.index_id is None
        instance = await workflow_instance_for_change(db, change_id)
        assert instance is not None and instance.status == INSTANCE_PENDING
        pending = await db.scalar(
            select(func.count())
            .select_from(WorkflowTaskModel)
            .where(
                WorkflowTaskModel.instance_id == instance.id,
                WorkflowTaskModel.round == instance.round,
                WorkflowTaskModel.status == "pending",
            )
        )
        assert pending == 1
        assert await db.scalar(
            select(func.count()).select_from(IndexLibraryModel).where(IndexLibraryModel.name == name)
        ) == 0
