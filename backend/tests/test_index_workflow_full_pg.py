"""在当前开发库复用现有用户、角色和 26H2 映射验收指标审批。

用本轮唯一前缀清理申请、流程与关联数据。库内已启用指标流程时停止验收。
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, text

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
from app.modules.perf.approval.workflow_constants import INSTANCE_PENDING
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.inbox.schema import InboxQueryParam
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.index.change_service import IndexChangeService
from app.modules.perf.index.constants import (
    STATUS_APPROVED,
    STATUS_PENDING_OPS,
    STATUS_PENDING_WORKFLOW,
)
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import (
    IndexChangeModel,
    IndexLibraryDeptModel,
    IndexLibraryModel,
    IndexLibraryVersionModel,
)
from app.modules.perf.index.pending_service import PendingIndexService
from app.modules.perf.index.schema import (
    IndexChangeQueryParam,
    IndexCreateSchema,
    IndexUpdateSchema,
    PendingIndexCreateSchema,
    PendingIndexSubmitSchema,
)
from app.modules.perf.index.workflow_adapter import workflow_instance_for_change
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要开发/独立 PostgreSQL 库与 26H2 真实人员映射",
    ),
]

@dataclass
class PgData:
    period_id: int = 0
    dept_id: int = 0
    dept_name: str = ""
    outsider_dept_id: int = 0
    outsider_dept_name: str = ""
    source_dept_id: int = 0
    applicant: tuple[int, str] = (0, "")
    emt: tuple[int, str] = (0, "")
    outsider_head: tuple[int, str] = (0, "")
    outsider_emt: tuple[int, str] = (0, "")
    ops: list[tuple[int, str]] = field(default_factory=list)
    coo: tuple[int, str] = (0, "")
    admin: tuple[int, str] = (0, "")
    suffix: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def name_prefix(self) -> str:
        return f"P36-{self.suffix}-"


async def _create_definitions(db, suffix: str, document: dict) -> dict[str, int]:
    result: dict[str, int] = {}
    for scene in ("create", "update", "delete", "inclusion"):
        code = f"index_{scene}_p36_{suffix}"
        definition = WorkflowDefinitionModel(
            code=code,
            name=f"P3.6 {scene} 业务验收流程",
            biz_type="index_change",
            status="enabled",
        )
        db.add(definition)
        await db.flush()
        doc = WorkflowDefinitionDocument.model_validate(document)
        db.add(
            WorkflowVersionModel(
                definition_id=definition.id,
                version_no=1,
                status="published",
                version_slot="published",
                schema_version="1.0",
                definition_json=doc.model_dump(mode="json"),
            )
        )
        result[scene] = definition.id
    return result


def _document() -> dict:
    return {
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
            {"key": "e2", "source": "ops_review", "target": "emt_review"},
            {"key": "e3", "source": "emt_review", "target": "end"},
        ],
        "settings": {"resubmit_policy": "allow"},
    }


async def _cleanup(db, data: PgData) -> None:
    change_ids = (
        await db.execute(
            select(IndexChangeModel.id).where(IndexChangeModel.index_name.like(f"{data.name_prefix}%"))
        )
    ).scalars().all()
    if change_ids:
        instance_ids = (
            await db.execute(
                select(ApprovalInstanceModel.id).where(
                    ApprovalInstanceModel.biz_type == "index_change",
                    ApprovalInstanceModel.biz_id.in_(change_ids),
                )
            )
        ).scalars().all()
        if instance_ids:
            outbox_ids = (
                await db.execute(
                    select(WorkflowOutboxModel.id).where(
                        WorkflowOutboxModel.aggregate_type == "instance",
                        WorkflowOutboxModel.aggregate_id.in_([str(item) for item in instance_ids])
                    )
                )
            ).scalars().all()
            if outbox_ids:
                await db.execute(
                    delete(WorkflowNotificationModel).where(WorkflowNotificationModel.outbox_id.in_(outbox_ids))
                )
                await db.execute(delete(WorkflowOutboxModel).where(WorkflowOutboxModel.id.in_(outbox_ids)))
            await db.execute(delete(ApprovalLogModel).where(ApprovalLogModel.instance_id.in_(instance_ids)))
            await db.execute(delete(WorkflowTaskModel).where(WorkflowTaskModel.instance_id.in_(instance_ids)))
            await db.execute(delete(ApprovalNodeModel).where(ApprovalNodeModel.instance_id.in_(instance_ids)))
            await db.execute(delete(ApprovalInstanceModel).where(ApprovalInstanceModel.id.in_(instance_ids)))
        library_ids = (
            await db.execute(
                select(IndexLibraryModel.id).where(IndexLibraryModel.source_change_id.in_(change_ids))
            )
        ).scalars().all()
        if library_ids:
            await db.execute(delete(IndexLibraryDeptModel).where(IndexLibraryDeptModel.index_id.in_(library_ids)))
            await db.execute(
                delete(IndexLibraryVersionModel).where(IndexLibraryVersionModel.index_id.in_(library_ids))
            )
            await db.execute(delete(IndexLibraryModel).where(IndexLibraryModel.id.in_(library_ids)))
        await db.execute(delete(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id.in_(change_ids)))
        await db.execute(delete(IndexChangeModel).where(IndexChangeModel.id.in_(change_ids)))

    definition_ids = (
        await db.execute(
            select(WorkflowDefinitionModel.id).where(
                WorkflowDefinitionModel.code.in_(
                    f"index_{scene}_p36_{data.suffix}" for scene in ("create", "update", "delete", "inclusion")
                )
            )
        )
    ).scalars().all()
    if definition_ids:
        definitions = (
            await db.execute(
                select(ApprovalInstanceModel.id).where(ApprovalInstanceModel.definition_id.in_(definition_ids))
            )
        ).scalars().all()
        if definitions:
            await db.execute(delete(WorkflowTaskModel).where(WorkflowTaskModel.instance_id.in_(definitions)))
            await db.execute(delete(ApprovalNodeModel).where(ApprovalNodeModel.instance_id.in_(definitions)))
            await db.execute(delete(ApprovalLogModel).where(ApprovalLogModel.instance_id.in_(definitions)))
            await db.execute(delete(ApprovalInstanceModel).where(ApprovalInstanceModel.id.in_(definitions)))
        await db.execute(delete(WorkflowVersionModel).where(WorkflowVersionModel.definition_id.in_(definition_ids)))
        await db.execute(delete(WorkflowDefinitionModel).where(WorkflowDefinitionModel.id.in_(definition_ids)))


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def pg():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(settings.ASYNC_DB_URI)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    data = PgData()
    async with maker() as db, db.begin():
        active = await db.scalar(select(WorkflowDefinitionModel.code).where(
            WorkflowDefinitionModel.biz_type == "index_change",
            WorkflowDefinitionModel.status == "enabled",
            WorkflowDefinitionModel.is_deleted.is_(False),
        ).limit(1))
        assert active is None, f"开发库已有启用的指标流程 {active}，停止以保护现有配置"
        period = await db.scalar(
            select(PeriodModel).where(
                PeriodModel.period_code == "26H2",
                PeriodModel.is_current.is_(True),
                PeriodModel.is_deleted.is_(False),
            )
        )
        assert period is not None, "测试库必须包含启用的 26H2 周期"
        data.period_id = period.id
        role_head = await db.scalar(select(RoleModel).where(RoleModel.code == "dept_head", RoleModel.is_deleted.is_(False)))
        role_emt = await db.scalar(select(RoleModel).where(RoleModel.code == "emt", RoleModel.is_deleted.is_(False)))
        role_ops = await db.scalar(
            select(RoleModel).where(RoleModel.code == "president_office_ops", RoleModel.is_deleted.is_(False))
        )
        role_coo = await db.scalar(select(RoleModel).where(RoleModel.code == "coo", RoleModel.is_deleted.is_(False)))
        assert role_head and role_emt and role_ops and role_coo

        dept_rows = (
            await db.execute(
                select(DeptModel.id, DeptModel.name)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(DeptModel.parent_id.is_(None), DeptModel.status == 0, DeptModel.is_deleted.is_(False))
                .order_by(DeptModel.id)
            )
        ).all()
        for dept_id, dept_name in dept_rows:
            head_grant = await db.scalar(
                select(PeriodRoleGrantModel.user_id).where(
                    PeriodRoleGrantModel.period_id == period.id,
                    PeriodRoleGrantModel.dept_id == dept_id,
                    PeriodRoleGrantModel.role_id == role_head.id,
                )
            )
            emt_grant = await db.scalar(
                select(PeriodRoleGrantModel.user_id).where(
                    PeriodRoleGrantModel.period_id == period.id,
                    PeriodRoleGrantModel.dept_id == dept_id,
                    PeriodRoleGrantModel.role_id == role_emt.id,
                )
            )
            if not head_grant or not emt_grant:
                continue
            head = await db.get(UserModel, head_grant)
            emt = await db.get(UserModel, emt_grant)
            if not (head and emt and head.status == 0 and emt.status == 0):
                continue
            if not data.dept_id:
                data.dept_id, data.dept_name = dept_id, dept_name
                data.applicant = (head.id, head.name or "")
                data.emt = (emt.id, emt.name or "")
            elif not data.outsider_dept_id and head.id != data.applicant[0] and emt.id != data.emt[0]:
                data.outsider_dept_id, data.outsider_dept_name = dept_id, dept_name
                data.outsider_head = (head.id, head.name or "")
                data.outsider_emt = (emt.id, emt.name or "")
        assert data.dept_id and data.emt[0], "测试库必须存在配置被考核人与分管EMT的一级部门"
        assert data.outsider_dept_id and data.outsider_head[0], "需要另一个部门验证数据范围"

        data.source_dept_id = next(
            (dept_id for dept_id, _ in dept_rows if dept_id != data.dept_id),
            data.dept_id,
        )
        ops_rows = (
            await db.execute(
                select(UserModel.id, UserModel.name)
                .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
                .where(
                    UserRolesModel.role_id == role_ops.id,
                    UserModel.status == 0,
                    UserModel.is_deleted.is_(False),
                    UserModel.id != data.applicant[0],
                )
                .order_by(UserModel.id)
            )
        ).all()
        data.ops = [(user_id, name or "") for user_id, name in ops_rows]
        assert data.ops, "测试库必须存在既有总裁办运营"
        coo_rows = (
            await db.execute(
                select(UserModel.id, UserModel.name)
                .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
                .where(
                    UserRolesModel.role_id == role_coo.id,
                    UserModel.status == 0,
                    UserModel.is_deleted.is_(False),
                )
                .order_by(UserModel.id)
            )
        ).all()
        assert coo_rows, "测试库必须存在既有COO"
        data.coo = (coo_rows[0].id, coo_rows[0].name or "")
        admin = await db.scalar(
            select(UserModel).where(UserModel.id == 1, UserModel.is_deleted.is_(False), UserModel.status == 0)
        )
        assert admin is not None and admin.is_superuser, "测试库必须保留既有超级管理员账号"
        data.admin = (admin.id, admin.name or "")
        await _create_definitions(db, data.suffix, _document())
    try:
        yield data, maker
    finally:
        async with maker() as db, db.begin():
            await _cleanup(db, data)
        await engine.dispose()


def _auth(person, role_code: str, *, kind: str = "role", dept_id: int | None = None) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=person[0], name=person[1], dept_id=dept_id),
        identity={"kind": kind, "role_code": role_code, "dept_id": dept_id},
    )


def _applicant_auth(data: PgData) -> AuthSchema:
    return _auth(data.applicant, "dept_head", kind="dept", dept_id=data.dept_id)


def _emt_auth(data: PgData, outsider: bool = False) -> AuthSchema:
    return _auth(data.outsider_emt if outsider else data.emt, "emt")


def _ops_auth(data: PgData, index: int = 0) -> AuthSchema:
    return _auth(data.ops[index], "president_office_ops")


def _admin_auth(data: PgData) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=data.admin[0], name=data.admin[1], is_superuser=True),
        identity={"kind": "admin", "role_code": "SUPER_ADMIN"},
    )


async def _create(data: PgData, maker, name: str, **overrides) -> int:
    payload = {
        "name": name,
        "index_type": "业务指标",
        "definition": "P3.4 指标定义与计算公式",
        "source_dept_id": data.source_dept_id,
        "responsible_dept_id": data.dept_id,
    }
    payload.update(overrides)
    async with maker() as db, db.begin():
        change = await IndexLibraryService(_applicant_auth(data), db).create_application(
            IndexCreateSchema(**payload)
        )
    return int(change.id)


async def _act(maker, change_id: int, auth: AuthSchema, action: str = "approve", reason: str | None = None) -> None:
    async with maker() as db, db.begin():
        service = IndexChangeService(auth, db)
        if action == "approve":
            await service.approve(change_id, None)
        else:
            await service.reject(change_id, None, reason or "驳回补充")


async def _approve_both(data: PgData, maker, change_id: int, *, ops_index: int = 0) -> None:
    await _act(maker, change_id, _ops_auth(data, ops_index))
    await _act(maker, change_id, _emt_auth(data))


async def _assert_index(pg, change_id: int) -> IndexLibraryModel:
    data, maker = pg
    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.index_id is not None
        index = await db.get(IndexLibraryModel, change.index_id)
        assert index is not None
        return index


async def _inbox_total(maker, auth: AuthSchema, kind: str, keyword: str) -> int:
    async with maker() as db:
        page = await InboxService(auth, db).page(kind, search=InboxQueryParam(flow_type="index_change", keyword=keyword))
        return page.total


# --------------------------------------------------------------------------- #
# 新增 → 变更 → 废弃
# --------------------------------------------------------------------------- #
async def test_create_update_delete_full_chain(pg) -> None:
    data, maker = pg
    name = f"{data.name_prefix}四类闭环-{uuid.uuid4().hex[:8]}"
    change_id = await _create(data, maker, name)

    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None
        assert change.status == STATUS_PENDING_WORKFLOW
        assert change.total_rounds == 2
        assert change.period_id == data.period_id
        assert change.responsible_dept_id == data.dept_id
        assert change.responsible_dept_name == data.dept_name
        assert change.index_creator_id == data.applicant[0]
        assert change.applicant_identity["kind"] == "dept"
        assert change.applicant_identity["roleCode"] == "dept_head"
        assert change.request_fingerprint
        instance = await workflow_instance_for_change(db, change_id)
        assert instance is not None and instance.status == INSTANCE_PENDING and instance.dept_id == data.dept_id
        # 取数源与申请责任部门严格区分
        assert change.after_data["dataSourceId"] == data.source_dept_id
        assert change.after_data["ownerDeptId"] == data.dept_id

    # 申请人只在「我发起的」可见，待办按引擎任务归属，不按业务表轮次重复计数。
    assert await _inbox_total(maker, _applicant_auth(data), "initiated", name) == 1
    assert await _inbox_total(maker, _ops_auth(data), "todo", name) == 1

    await _act(maker, change_id, _ops_auth(data))
    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.current_round == 2
        assert await _inbox_total(maker, _emt_auth(data), "todo", name) == 1

    # 非本部门 EMT 不能处理本部门节点
    with pytest.raises(CustomException) as exc:
        await _act(maker, change_id, _emt_auth(data, outsider=True))
    assert exc.value.code == RET.FORBIDDEN.code

    await _act(maker, change_id, _emt_auth(data))
    index = await _assert_index(pg, change_id)
    async with maker() as db:
        change = await db.get(IndexChangeModel, change_id)
        assert change is not None and change.status == STATUS_APPROVED
        assert index.version == 1 and index.status == 0
        assert index.owner_dept_id == data.dept_id and index.owner_dept_name == data.dept_name
        assert index.source_dept_id == data.source_dept_id
        assert index.creator_id == data.applicant[0]
        version = await db.scalar(
            select(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id == change_id)
        )
        assert version is not None and version.version == 1
        assert version.snapshot["ownerDeptId"] == data.dept_id
        assert version.snapshot["creatorId"] == data.applicant[0]

    # 变更：责任部门/创建人沿用指标归属，审批通过后 V2。
    async with maker() as db, db.begin():
        update = await IndexLibraryService(_applicant_auth(data), db).update_application(
            int(index.id),
            IndexUpdateSchema(change_reason="测试变更原因", definition="P3.4 变更后的公式"),
        )
        update_id = int(update.id)
    async with maker() as db:
        update_row = await db.get(IndexChangeModel, update_id)
        assert update_row is not None and update_row.responsible_dept_id == data.dept_id
    await _approve_both(data, maker, update_id)
    async with maker() as db:
        current = await db.get(IndexLibraryModel, index.id)
        assert current is not None and current.version == 2 and current.definition == "P3.4 变更后的公式"
        versions = (
            await db.execute(
                select(IndexLibraryVersionModel)
                .where(IndexLibraryVersionModel.index_id == index.id)
                .order_by(IndexLibraryVersionModel.version)
            )
        ).scalars().all()
        assert [row.version for row in versions] == [1, 2]

    # 废弃：审批通过后逻辑失效，历史版本保留。
    async with maker() as db, db.begin():
        change_nos = await IndexLibraryService(_applicant_auth(data), db).delete_applications(
            [int(index.id)], reason="流程审计废弃"
        )
    assert len(change_nos) == 1
    async with maker() as db:
        delete_id = await db.scalar(
            select(IndexChangeModel.id).where(
                IndexChangeModel.index_id == index.id,
                IndexChangeModel.change_type == "delete",
                IndexChangeModel.status == STATUS_PENDING_WORKFLOW,
            )
        )
        assert delete_id is not None
    await _approve_both(data, maker, int(delete_id))
    async with maker() as db:
        current = await db.get(IndexLibraryModel, index.id)
        assert current is not None and current.status == 1 and current.expired_at is not None
        assert current.version == 3


# --------------------------------------------------------------------------- #
# 待确认指标收录：原始创建人 / 责任部门 / 版本
# --------------------------------------------------------------------------- #
async def test_pending_inclusion_uses_creator_and_responsible_dept(pg) -> None:
    data, maker = pg
    name = f"{data.name_prefix}收录-{uuid.uuid4().hex[:8]}"
    async with maker() as db, db.begin():
        candidate = await PendingIndexService(_ops_auth(data), db).create(
            PendingIndexCreateSchema(
                index_name=name,
                index_type="业务指标",
                measurement_dimension="%",
                source_type="contract",
                source_contract_name="P3.4 来源合约",
                owner_dept_name=data.dept_name,
            )
        )
        row = await db.get(IndexChangeModel, candidate.id)
        assert row is not None
        after = dict(row.after_data or {})
        after["creatorId"] = data.applicant[0]
        after["creatorName"] = data.applicant[1]
        row.after_data = after
        candidate_id = int(row.id)
    async with maker() as db, db.begin():
        submitted = await PendingIndexService(_ops_auth(data), db).submit(
            PendingIndexSubmitSchema(
                id=candidate_id,
                definition="P3.4 收录定义",
                source_dept_id=data.source_dept_id,
                responsible_dept_id=data.dept_id,
            )
        )
        assert submitted.status == "in_approval"
    async with maker() as db:
        row = await db.get(IndexChangeModel, candidate_id)
        assert row is not None and row.status == STATUS_PENDING_WORKFLOW
        assert row.responsible_dept_id == data.dept_id
        assert row.index_creator_id == data.applicant[0]
        assert row.index_creator_name == data.applicant[1]

    await _approve_both(data, maker, candidate_id)
    async with maker() as db:
        row = await db.get(IndexChangeModel, candidate_id)
        assert row is not None and row.status == STATUS_APPROVED and row.index_id is not None
        index = await db.get(IndexLibraryModel, row.index_id)
        assert index is not None
        assert index.owner_dept_id == data.dept_id
        assert index.creator_id == data.applicant[0]
        assert index.creator_name == data.applicant[1]
        version = await db.scalar(
            select(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id == candidate_id)
        )
        assert version is not None and version.change_reason == "待确认指标收录"
        assert version.snapshot["ownerDeptId"] == data.dept_id


# --------------------------------------------------------------------------- #
# 未配置场景流程 / 存量在途 / 管理员直接新增 / 数据范围
# --------------------------------------------------------------------------- #
async def test_missing_scene_definition_refuses_new_submission(pg) -> None:
    data, maker = pg
    name = f"{data.name_prefix}无流程拒绝-{uuid.uuid4().hex[:8]}"
    async with maker() as db, db.begin():
        definition = await db.scalar(
            select(WorkflowDefinitionModel).where(
                WorkflowDefinitionModel.code == f"index_create_p36_{data.suffix}"
            )
        )
        assert definition is not None
        definition.status = "disabled"
    with pytest.raises(CustomException) as exc:
        await _create(data, maker, name)
    assert exc.value.code == RET.CONFLICT.code
    assert "未配置" in exc.value.msg
    async with maker() as db, db.begin():
        assert await db.scalar(
            select(func.count()).select_from(IndexChangeModel).where(IndexChangeModel.index_name == name)
        ) == 0
        definition = await db.scalar(
            select(WorkflowDefinitionModel).where(
                WorkflowDefinitionModel.code == f"index_create_p36_{data.suffix}"
            )
        )
        assert definition is not None
        definition.status = "enabled"


async def test_legacy_in_flight_application_still_completes(pg) -> None:
    data, maker = pg
    name = f"{data.name_prefix}旧流程-{uuid.uuid4().hex[:8]}"
    async with maker() as db, db.begin():
        row = IndexChangeModel(
            change_no=f"IC9{uuid.uuid4().hex[:6].upper()}",
            change_type="create",
            index_name=name,
            after_data={
                "name": name,
                "indexType": "业务指标",
                "definition": "存量旧流程定义",
                "dataSourceId": data.source_dept_id,
            },
            status=STATUS_PENDING_OPS,
            current_round=1,
            total_rounds=3,
            submit_count=1,
            applicant_id=data.applicant[0],
            applicant_name=data.applicant[1],
            period_id=data.period_id,
            responsible_dept_id=data.dept_id,
            responsible_dept_name=data.dept_name,
            index_creator_id=data.applicant[0],
            index_creator_name=data.applicant[1],
            approval_history=[],
        )
        db.add(row)
        await db.flush()
        change_id = int(row.id)
    # 没有公共实例：按旧三轮字段继续办结，不要求当前场景流程。
    await _act(maker, change_id, _ops_auth(data))
    await _act(maker, change_id, _emt_auth(data))
    async with maker() as db, db.begin():
        await IndexChangeService(_auth(data.coo, "coo"), db).approve(change_id, None)
    async with maker() as db:
        row = await db.get(IndexChangeModel, change_id)
        assert row is not None and row.status == STATUS_APPROVED and row.index_id is not None
        assert await workflow_instance_for_change(db, change_id) is None


async def test_admin_direct_create_has_no_engine_instance(pg) -> None:
    data, maker = pg
    name = f"{data.name_prefix}管理员直增-{uuid.uuid4().hex[:8]}"
    async with maker() as db, db.begin():
        change = await IndexLibraryService(_admin_auth(data), db).create_application(
            IndexCreateSchema(
                name=name,
                index_type="业务指标",
                definition="管理员直接维护定义",
                source_dept_id=data.source_dept_id,
                responsible_dept_id=data.dept_id,
            )
        )
        change_id = int(change.id)
    async with maker() as db:
        row = await db.get(IndexChangeModel, change_id)
        assert row is not None and row.status == STATUS_APPROVED and row.index_id is not None
        assert row.applicant_identity["kind"] == "admin"
        assert row.approval_history[-1]["action"] == "direct_create"
        assert await workflow_instance_for_change(db, change_id) is None
        index = await db.get(IndexLibraryModel, row.index_id)
        assert index is not None and index.version == 1 and index.owner_dept_id == data.dept_id
        version = await db.scalar(
            select(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id == change_id)
        )
        assert version is not None and version.version == 1

    # 管理员切到业务身份后失去直接写入资格，按业务身份重新校验；失败整体回滚。
    business_admin = AuthSchema(
        user=CoreUserSchema(id=data.admin[0], name=data.admin[1], dept_id=data.dept_id, is_superuser=True),
        identity={"kind": "dept", "role_code": "dept_head", "dept_id": data.dept_id},
    )
    with pytest.raises(CustomException) as exc:
        async with maker() as db, db.begin():
            await IndexLibraryService(business_admin, db).create_application(
                IndexCreateSchema(
                    name=f"{data.name_prefix}切身份-{uuid.uuid4().hex[:8]}",
                    index_type="业务指标",
                    definition="不应落库",
                    source_dept_id=data.source_dept_id,
                    responsible_dept_id=data.dept_id,
                )
            )
    assert exc.value.code in {RET.FORBIDDEN.code, RET.CONFLICT.code}


async def test_approval_list_and_detail_respect_department_scope(pg) -> None:
    data, maker = pg
    name = f"{data.name_prefix}数据范围-{uuid.uuid4().hex[:8]}"
    change_id = await _create(data, maker, name)
    async with maker() as db:
        applicant_page = await IndexChangeService(_applicant_auth(data), db).page(
            search=IndexChangeQueryParam(index_name=name)
        )
        assert [item.id for item in applicant_page.items] == [change_id]
        ops_page = await IndexChangeService(_ops_auth(data), db).page(
            search=IndexChangeQueryParam(index_name=name)
        )
        assert [item.id for item in ops_page.items] == [change_id]
        emt_page = await IndexChangeService(_emt_auth(data), db).page(
            search=IndexChangeQueryParam(index_name=name)
        )
        assert [item.id for item in emt_page.items] == [change_id]

        outsider = _auth(data.outsider_head, "dept_head", kind="dept", dept_id=data.outsider_dept_id)
        outsider_page = await IndexChangeService(outsider, db).page(
            search=IndexChangeQueryParam(index_name=name)
        )
        assert outsider_page.total == 0
        with pytest.raises(CustomException) as exc:
            await IndexChangeService(outsider, db).detail(change_id)
        assert exc.value.code == RET.FORBIDDEN.code


async def test_request_fingerprint_rejects_reused_key_with_new_content(pg) -> None:
    data, maker = pg
    name = f"{data.name_prefix}指纹-{uuid.uuid4().hex[:8]}"
    request_id = f"p34-{uuid.uuid4().hex[:8]}"
    first = await _create(data, maker, name, request_id=request_id)
    again = await _create(data, maker, name, request_id=request_id)
    assert first == again
    with pytest.raises(CustomException) as exc:
        await _create(data, maker, name, request_id=request_id, definition="不同内容的定义")
    assert exc.value.code == RET.CONFLICT.code
    async with maker() as db:
        assert await db.scalar(
            select(func.count())
            .select_from(IndexChangeModel)
            .where(IndexChangeModel.request_id == request_id)
        ) == 1


async def test_inclusion_landing_failure_rolls_back_approval_state(pg, monkeypatch) -> None:
    data, maker = pg
    name = f"{data.name_prefix}回滚-{uuid.uuid4().hex[:8]}"
    async with maker() as db, db.begin():
        candidate = await PendingIndexService(_ops_auth(data), db).create(
            PendingIndexCreateSchema(index_name=name, index_type="业务指标")
        )
        candidate_id = int(candidate.id)
    async with maker() as db, db.begin():
        await PendingIndexService(_ops_auth(data), db).submit(
            PendingIndexSubmitSchema(
                id=candidate_id,
                definition="回滚验证定义",
                source_dept_id=data.source_dept_id,
                responsible_dept_id=data.dept_id,
            )
        )
    await _act(maker, candidate_id, _ops_auth(data))

    async def fail_landing(self, obj, *, operator, require_rounds=True):
        raise CustomException(msg="模拟收录落地失败", code=RET.SERVERERR.code)

    monkeypatch.setattr(IndexChangeService, "land_approved", fail_landing)
    with pytest.raises(CustomException) as exc:
        await _act(maker, candidate_id, _emt_auth(data))
    assert exc.value.code == RET.SERVERERR.code

    async with maker() as db:
        row = await db.get(IndexChangeModel, candidate_id)
        assert row is not None and row.status == STATUS_PENDING_WORKFLOW and row.index_id is None
        instance = await workflow_instance_for_change(db, candidate_id)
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


async def test_index_collab_role_has_initiation_permissions(pg) -> None:
    data, maker = pg
    async with maker() as db:
        assert await db.scalar(select(RoleModel.id).where(RoleModel.code == "index_collab")) is not None
        granted = set(
            (
                await db.execute(
                    text(
                        """
                        SELECT DISTINCT m.permission
                        FROM sys_role r
                        JOIN sys_role_menus rm ON rm.role_id = r.id
                        JOIN sys_menu m ON m.id = rm.menu_id
                        WHERE r.code = 'index_collab' AND m.permission LIKE 'module_perf:index:%'
                        """
                    )
                )
            ).scalars().all()
        )
        assert {"module_perf:index:add", "module_perf:index:edit", "module_perf:index:delete"} <= granted
    assert granted.isdisjoint({
        "module_perf:index:approve",
        "module_perf:index:submit",
        "module_perf:index:pending_add",
        "module_perf:index:pending_edit",
        "module_perf:index:pending_delete",
    })


async def test_index_page_grants_match_role_matrix() -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with engine.connect() as db:
            rows = (await db.execute(text("""
                SELECT r.code, m.route_name
                FROM sys_role r
                LEFT JOIN sys_role_menus rm ON rm.role_id = r.id
                LEFT JOIN sys_menu m ON m.id = rm.menu_id AND m.route_name IN (
                    'ModulePerfIndexManagement', 'ModulePerfIndexLibrary',
                    'ModulePerfIndexChangeApproval', 'ModulePerfPendingIndexLibrary'
                )
                WHERE r.status = 0 AND NOT r.is_deleted
            """))).all()
    finally:
        await engine.dispose()
    pages = {
        "management": "ModulePerfIndexManagement",
        "library": "ModulePerfIndexLibrary",
        "review": "ModulePerfIndexChangeApproval",
        "pending": "ModulePerfPendingIndexLibrary",
    }
    actual = {}
    for code, route in rows:
        actual.setdefault(code, set())
        if route:
            actual[code].add(route)
    all_pages = tuple(pages)
    expected = {
        "SUPER_ADMIN": all_pages,
        "president_office_ops": all_pages,
        "coo": all_pages,
        "ceo": all_pages,
        "emt": all_pages,
        "dept_head": ("management", "library", "pending"),
        "editor": all_pages,
        "contract_party_a": ("library", "pending"),
        "index_collab": all_pages,
        "data_provider": ("library",),
        "finance": ("library",),
        "hrbp": ("library",),
        "strategy_admin": ("library",),
    }
    assert {code: actual[code] for code in expected} == {
        code: {pages[page] for page in page_names} for code, page_names in expected.items()
    }
