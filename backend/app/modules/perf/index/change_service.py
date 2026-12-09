"""指标变更审批 · 业务编排。

实现旧系统 `index-change-approval.service.ts` 的三轮状态机与终态落地：
1. 提交：`pending_ops`，第 1 轮；
2. 通过：总裁办运营 → 分管 EMT → COO，末轮通过后写指标库；
3. 驳回：任一环节直接终态 `rejected`，候选收录单同步驳回。

审批动作按 `(id, current_round)` 校验并发：请求里的 `round` 与库内不一致即拒绝，
避免两个审批人同时点通过导致跳轮。
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import String, and_, cast, delete, false, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, CoreUserSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowNotificationModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
)
from app.modules.perf.approval.workflow_constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    EVENT_CC_SENT,
    INSTANCE_PENDING,
    TASK_PENDING,
)
from app.modules.perf.constants import (
    ROLE_CEO,
    ROLE_COO,
    ROLE_PRESIDENT_OFFICE_OPS,
)
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import (
    EffectiveIdentity,
    get_user_role_codes,
    period_dept_scope_filter,
    resolve_effective_scope,
)
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel

from .constants import (
    CHANGE_ACTIVE_STATUSES,
    CHANGE_CREATE,
    CHANGE_DELETE,
    CHANGE_UPDATE,
    INDEX_BIZ_TYPE,
    INDEX_CHANGE_NO_PREFIX,
    INDEX_CHANGE_NO_WIDTH,
    INDEX_CODE_SEQ_WIDTH,
    INDEX_TYPES,
    LEGACY_CHANGE_STATUSES,
    ROUND_NAME,
    ROUND_ROLE,
    STATUS_APPROVED,
    STATUS_PENDING_COO,
    STATUS_PENDING_EMT,
    STATUS_PENDING_OPS,
    STATUS_REJECTED,
    index_code_prefix,
    normalize_index_name,
    normalize_index_type,
)
from .model import IndexChangeModel, IndexCodeSequenceModel, IndexLibraryDeptModel, IndexLibraryModel, IndexLibraryVersionModel
from .schema import (
    IndexChangeCcRecordSchema,
    IndexChangeOutSchema,
    IndexChangeQueryParam,
    IndexChangeStatsSchema,
    IndexChangeWorkflowNodeSchema,
)

# 审批轮次写入的字段前缀
_ROUND_FIELDS = {
    1: ("ops_approver_id", "ops_approver_name", "ops_approved_at", "ops_reject_reason"),
    2: ("emt_approver_id", "emt_approver_name", "emt_approved_at", "emt_reject_reason"),
    3: ("coo_approver_id", "coo_approver_name", "coo_approved_at", "coo_reject_reason"),
}


# 指标审批的只读范围：管理员之外，以下职责按业务口径可查看全部指标申请。
FULL_INDEX_READ_ROLES = frozenset({ROLE_PRESIDENT_OFFICE_OPS, ROLE_COO, ROLE_CEO})


def request_fingerprint(scene: str, payload: dict[str, Any]) -> str:
    """请求内容指纹：同一幂等键重复提交时，内容不同必须拒绝而不是返回旧申请。"""
    canonical = json.dumps(
        {"scene": scene, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


async def first_level_dept_name(db: AsyncSession, dept_id: int | None) -> str | None:
    """一级部门名称；推荐应用组织、取数源、责任部门共用同一口径。"""
    if dept_id is None:
        return None
    row = (
        await db.execute(
            select(DeptModel.name)
            .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
            .where(
                DeptModel.id == int(dept_id),
                DeptModel.parent_id.is_(None),
                DeptModel.is_deleted.is_(False),  # noqa: E712
            )
        )
    ).scalar()
    return row


async def first_level_dept_id_by_name(db: AsyncSession, name: str | None) -> int | None:
    """按名称查找一级部门；候选从合约带入的责任部门只有名称。"""
    if not name:
        return None
    return await db.scalar(
        select(DeptModel.id)
        .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
        .where(
            DeptModel.name == str(name).strip(),
            DeptModel.parent_id.is_(None),
            DeptModel.is_deleted.is_(False),  # noqa: E712
        )
        .order_by(DeptModel.id)
        .limit(1)
    )


async def resolve_responsible_dept(
    db: AsyncSession,
    auth: AuthSchema,
    requested_id: int | None = None,
    *,
    fallback_id: int | None = None,
) -> tuple[int, str]:
    """申请责任部门：显式选择优先，其次当前部门身份，再次用户主部门与业务回退。

    取数源和推荐应用组织都可能与责任部门不同，不能拿其中任意一个代替。
    """
    identity = EffectiveIdentity.parse(auth.identity)
    identity_dept = identity.dept_id if identity is not None and identity.kind == "dept" else None
    candidates = (requested_id, identity_dept, auth.user.dept_id if auth.user else None, fallback_id)
    for candidate in candidates:
        name = await first_level_dept_name(db, candidate)
        if name:
            return int(candidate), name
    raise CustomException(msg="申请责任部门必填：请选择存在的一级部门", code=RET.PARAMERR.code)


async def current_period_id(db: AsyncSession) -> int | None:
    return await db.scalar(
        select(PeriodModel.id)
        .where(
            PeriodModel.is_current.is_(True),
            PeriodModel.status == 0,
            PeriodModel.is_deleted.is_(False),  # noqa: E712
        )
        .order_by(PeriodModel.id)
        .limit(1)
    )


async def allocate_index_code(db: AsyncSession, index_type: str) -> str:
    """按指标类型分配编号（前缀 + 3 位流水），提交申请时调用。

    并发安全来自数据库本身：编号流水表按前缀单行，PostgreSQL/SQLite 走
    ``INSERT ... ON CONFLICT DO UPDATE ... RETURNING``，其它方言用
    ``SELECT ... FOR UPDATE`` + ``UPDATE``（同 Frappe `tabSeries`）。
    流水只增不减：申请驳回、指标废弃都不回退，编号不复用。
    """
    prefix = index_code_prefix(index_type)
    while True:
        sequence = await _next_code_sequence(db, prefix)
        code = f"{prefix}{sequence:0{INDEX_CODE_SEQ_WIDTH}d}"
        # 兜底：流水表落后于存量编号（历史导入/人工维护）时跳过已占用编号
        taken = await db.scalar(select(IndexLibraryModel.id).where(IndexLibraryModel.code == code).limit(1))
        if taken is None:
            return code


async def _next_code_sequence(db: AsyncSession, prefix: str) -> int:
    """取下一个流水号；同一前缀的并发取号由数据库串行化。"""
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    else:
        dialect_insert = None

    if dialect_insert is not None:
        statement = (
            dialect_insert(IndexCodeSequenceModel)
            .values(prefix=prefix, current_value=1)
            .on_conflict_do_update(
                index_elements=[IndexCodeSequenceModel.prefix],
                set_={"current_value": IndexCodeSequenceModel.current_value + 1},
            )
            .returning(IndexCodeSequenceModel.current_value)
        )
        return int(await db.scalar(statement) or 0)

    statement = select(IndexCodeSequenceModel).where(IndexCodeSequenceModel.prefix == prefix).with_for_update()
    row = (await db.execute(statement)).scalars().first()
    if row is None:
        try:
            async with db.begin_nested():
                db.add(IndexCodeSequenceModel(prefix=prefix, current_value=1))
                await db.flush()
            return 1
        except IntegrityError:
            # 并发首次取号：对方已插入流水行，锁住它后继续自增
            row = (await db.execute(statement)).scalars().first()
    if row is None:
        raise CustomException(msg="指标编号分配失败，请重试", code=RET.SERVERERR.code)
    row.current_value += 1
    await db.flush()
    return row.current_value


async def allocate_application_no(db: AsyncSession) -> str:
    """分配指标申请编号（IC + 6 位全局流水），与指标编号共用原子流水表。"""
    sequence = await _next_code_sequence(db, INDEX_CHANGE_NO_PREFIX)
    return f"{INDEX_CHANGE_NO_PREFIX}{sequence:0{INDEX_CHANGE_NO_WIDTH}d}"


async def acquire_transaction_lock(db: AsyncSession, key: str) -> None:
    """事务级串行锁：PostgreSQL 用 advisory lock，其它方言由调用方的唯一约束兜底。

    用于同名校验「先查后写」的竞态：两个并发提交在同一事务内串行，后到者能看见前者。
    """
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key})


def append_history(
    obj: IndexChangeModel,
    action: str,
    *,
    operator_id: int | None = None,
    operator_name: str | None = None,
    from_status: str | None = None,
    reason: str | None = None,
    detail: dict[str, Any] | None = None,
    at: datetime | None = None,
) -> None:
    """追加一条操作/审批历史（JSON 列表，重新赋值以触发变更跟踪）。"""
    entries = list(obj.approval_history or [])
    entries.append(
        {
            "action": action,
            "fromStatus": from_status,
            "status": obj.status,
            "round": obj.current_round,
            "operatorId": operator_id,
            "operatorName": operator_name,
            "reason": reason,
            "detail": detail,
            "at": (at or _now()).isoformat(),
        }
    )
    obj.approval_history = entries


def validate_required_fields(after: dict[str, Any]) -> None:
    """提交口径的必填项：名称、定义&计算公式、类型、取数源（属性/分类选填）。"""
    missing: list[str] = []
    if not str(after.get("name") or "").strip():
        missing.append("指标名称")
    if not str(after.get("definition") or "").strip():
        missing.append("指标定义&计算公式")
    if normalize_index_type(str(after.get("indexType") or "")) not in INDEX_TYPES:
        missing.append("指标类型")
    if not after.get("dataSourceId"):
        missing.append("取数源")
    if missing:
        raise CustomException(msg=f"提交时必填：{'、'.join(missing)}", code=RET.PARAMERR.code)


async def validate_source_dept(db: AsyncSession, dept_id: int | None, *, label: str = "取数源") -> str | None:
    """校验部门：必须是存在且已配置部门档案的一级部门，返回部门名称。"""
    if dept_id is None:
        return None
    row = (
        await db.execute(
            select(DeptModel.name, DeptModel.parent_id)
            .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
            .where(DeptModel.id == int(dept_id), DeptModel.is_deleted.is_(False))  # noqa: E712
        )
    ).first()
    if row is None:
        raise CustomException(msg=f"{label}部门不存在: {dept_id}", code=RET.PARAMERR.code)
    name, parent_id = row
    if parent_id is not None:
        raise CustomException(msg=f"{label}仅支持一级部门: {dept_id}", code=RET.PARAMERR.code)
    return name


async def applicant_identity(
    db: AsyncSession, auth: AuthSchema
) -> tuple[str | None, list[str], dict[str, Any]]:
    """发起身份快照：申请人部门、实际角色集合与当前生效身份。

    `applicant_dept_name` 取用户主部门；`identity` 取会话里真正生效的身份（含职责、
    部门与周期），用于审批列表/详情的责任部门范围与历史追溯。
    """
    user_dept_id = auth.user.dept_id if auth.user else None
    dept_name = (
        await db.scalar(
            select(DeptModel.name).where(DeptModel.id == user_dept_id, DeptModel.is_deleted.is_(False))  # noqa: E712
        )
        if user_dept_id
        else None
    )
    roles = sorted(await get_user_role_codes(auth, db))
    identity = EffectiveIdentity.parse(auth.identity)
    duty_code = None
    if identity is not None:
        duty_code = await db.scalar(
            select(RoleModel.duty_code).where(
                RoleModel.code == identity.role_code,
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),  # noqa: E712
            )
        )
    snapshot: dict[str, Any] = {
        "kind": identity.kind if identity is not None else None,
        "roleCode": identity.role_code if identity is not None else None,
        "dutyCode": duty_code,
        "deptId": identity.dept_id if identity is not None and identity.kind == "dept" else user_dept_id,
        "deptName": dept_name,
        "periodId": await current_period_id(db),
        "capturedAt": _now().isoformat(),
    }
    return dept_name, roles, snapshot


def index_snapshot(index: IndexLibraryModel, dept_ids: list[int]) -> dict[str, Any]:
    """指标快照：变更单 before/after 与版本记录的公共结构（键名沿用旧系统 camelCase）。"""
    return {
        "name": index.name,
        "code": index.code,
        "indexType": normalize_index_type(index.index_type),
        "attribute": index.attribute,
        "category": index.category,
        "depts": index.depts,
        "deptIds": dept_ids,
        "ownerDeptId": index.owner_dept_id,
        "ownerDeptName": index.owner_dept_name,
        "dataSourceId": index.source_dept_id,
        "definition": index.definition,
        "targetRef": index.target_ref,
        "history": index.history,
        "status": index.status,
        "version": index.version,
        "creatorId": index.creator_id,
        "creatorName": index.creator_name,
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def index_version_snapshot(
    index: IndexLibraryModel,
    dept_pairs: list[tuple[int, str]],
    source_dept_name: str | None,
    *,
    captured_at: datetime | None = None,
) -> dict[str, Any]:
    """版本快照：完整指标字段 + 部门关联 + 取数源；键名沿用旧系统 camelCase。"""
    return {
        "uuid": index.uuid,
        "name": index.name,
        "code": index.code,
        "indexType": normalize_index_type(index.index_type),
        "attribute": index.attribute,
        "category": index.category,
        "depts": index.depts,
        "deptsTruncated": index.depts_truncated,
        "deptIds": [dept_id for dept_id, _ in dept_pairs],
        "deptNames": [name for _, name in dept_pairs],
        "ownerDeptId": index.owner_dept_id,
        "ownerDeptName": index.owner_dept_name,
        "dataSourceId": index.source_dept_id,
        "dataSourceName": source_dept_name,
        "definition": index.definition,
        "targetRef": index.target_ref,
        "history": index.history,
        "status": index.status,
        "version": index.version,
        "effectiveAt": _iso(index.effective_at),
        "expiredAt": _iso(index.expired_at),
        "creatorId": index.creator_id,
        "creatorName": index.creator_name,
        "sortOrder": index.sort_order,
        "capturedAt": (captured_at or _now()).isoformat(),
    }


def build_change_description(before: dict[str, Any] | None, after: dict[str, Any]) -> dict[str, Any] | None:
    """OpenMetadata 风格差异：fieldsAdded / fieldsUpdated / fieldsDeleted。"""
    if before is None:
        return None
    added: list[dict[str, Any]] = []
    updated: list[dict[str, Any]] = []
    deleted: list[dict[str, Any]] = []
    for key in sorted(set(before) | set(after)):
        if key == "capturedAt":
            continue
        if key not in before:
            added.append({"name": key, "newValue": after.get(key)})
        elif key not in after:
            deleted.append({"name": key, "oldValue": before.get(key)})
        elif before.get(key) != after.get(key):
            updated.append({"name": key, "oldValue": before.get(key), "newValue": after.get(key)})
    return {
        "previousVersion": before.get("version"),
        "fieldsAdded": added,
        "fieldsUpdated": updated,
        "fieldsDeleted": deleted,
    }


async def create_change_record(
    db: AsyncSession,
    *,
    applicant_id: int | None,
    applicant_name: str | None,
    change_type: str,
    index_name: str | None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    index_id: int | None = None,
    is_pending_inclusion: bool = False,
    total_rounds: int = 3,
    status: str = STATUS_PENDING_OPS,
    applied_at: datetime | None = None,
    source_uuid: str | None = None,
    base_version: int | None = None,
    name_norm: str | None = None,
    request_id: str | None = None,
    request_fingerprint: str | None = None,
    period_id: int | None = None,
    responsible_dept_id: int | None = None,
    responsible_dept_name: str | None = None,
    index_creator_id: int | None = None,
    index_creator_name: str | None = None,
    applicant_dept_name: str | None = None,
    applicant_role_names: list[str] | None = None,
    applicant_identity: dict[str, Any] | None = None,
    history_action: str = "submit",
    history_reason: str | None = None,
    submit_count: int = 1,
    current_round: int = 1,
) -> IndexChangeModel:
    """创建审批单（新增/修改/删除申请与候选收录共用）。

    `change_no` 在创建时按全局流水分配；初始操作写入 `approval_history`，
    后续提交/驳回/通过继续追加，完整保留同一单据的历史。`request_id` 由调用方
    在检查幂等后传入，唯一约束是并发重复提交的最后防线。
    """
    now = applied_at or _now()
    obj = IndexChangeModel(
        change_no=await allocate_application_no(db),
        name_norm=name_norm,
        request_id=request_id,
        change_type=change_type,
        index_id=index_id,
        index_name=index_name,
        before_data=before_data,
        after_data=after_data,
        status=status,
        base_version=base_version,
        period_id=period_id,
        responsible_dept_id=responsible_dept_id,
        responsible_dept_name=responsible_dept_name,
        index_creator_id=index_creator_id or applicant_id,
        index_creator_name=index_creator_name or applicant_name,
        request_fingerprint=request_fingerprint,
        current_round=current_round,
        total_rounds=total_rounds,
        submit_count=submit_count,
        is_pending_inclusion=is_pending_inclusion,
        applied_at=now,
        applicant_id=applicant_id,
        applicant_name=applicant_name,
        applicant_dept_name=applicant_dept_name,
        applicant_role_names=applicant_role_names,
        applicant_identity=applicant_identity,
        created_id=applicant_id,
        updated_id=applicant_id,
    )
    if source_uuid:
        obj.uuid = source_uuid
    append_history(
        obj,
        history_action,
        operator_id=applicant_id,
        operator_name=applicant_name,
        reason=history_reason or str((after_data or {}).get("changeReason") or "").strip() or None,
        at=now,
    )
    db.add(obj)
    await db.flush()
    await db.refresh(obj)
    return obj


async def validate_index_depts(db: AsyncSession, dept_ids: list[int]) -> list[str]:
    """校验推荐应用组织：只能选一级部门；空值表示通用。返回按 ID 排序的部门名称。"""
    if not dept_ids:
        return []
    try:
        ids = sorted({int(dept_id) for dept_id in dept_ids})
    except (TypeError, ValueError) as exc:
        raise CustomException(msg="推荐应用组织包含无效部门", code=RET.PARAMERR.code) from exc
    rows = (
        await db.execute(
            select(DeptModel.id, DeptModel.name, DeptModel.parent_id).where(
                DeptModel.id.in_(ids),
                DeptModel.is_deleted.is_(False),  # noqa: E712
            )
        )
    ).all()
    found = {dept_id: (name, parent_id) for dept_id, name, parent_id in rows}
    missing = sorted(set(ids) - set(found))
    if missing:
        raise CustomException(msg=f"部门不存在: {missing}", code=RET.PARAMERR.code)
    nested = sorted(dept_id for dept_id, (_, parent_id) in found.items() if parent_id is not None)
    if nested:
        raise CustomException(msg=f"推荐应用组织仅支持一级部门: {nested}", code=RET.PARAMERR.code)
    return [found[dept_id][0] for dept_id in ids]


def _engine_task_probe(user_id: int, role_codes: set[str], biz_id: Any) -> Any:
    """流程实例中与当前用户相关的节点任务探针。

    候选人口径与审批权一致：指定处理人（assignee_id）或角色候选（assignee_role）。
    审批人需要先能读到申请才能处理，处理完也要能回看，因此不按任务状态收窄。
    """
    tasks = WorkflowTaskModel
    candidates = [tasks.assignee_id == user_id]
    if role_codes:
        candidates.append(and_(tasks.assignee_id.is_(None), tasks.assignee_role.in_(sorted(role_codes))))
    return (
        select(tasks.id)
        .join(ApprovalInstanceModel, ApprovalInstanceModel.id == tasks.instance_id)
        .where(
            ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
            ApprovalInstanceModel.biz_id == biz_id,
            tasks.is_deleted.is_(False),  # noqa: E712
            or_(*candidates),
        )
    )


def _engine_participated(user_id: int) -> Any:
    """当前用户是否在公共流程实例中留下过审批操作（跨部门调岗后仍可回看已办）。"""
    return (
        select(ApprovalLogModel.id)
        .join(ApprovalInstanceModel, ApprovalInstanceModel.id == ApprovalLogModel.instance_id)
        .where(
            ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
            ApprovalInstanceModel.biz_id == IndexChangeModel.id,
            ApprovalLogModel.operator_id == user_id,
            ApprovalLogModel.is_deleted.is_(False),  # noqa: E712
        )
        .exists()
    )


def _engine_todo(user_id: int, role_codes: set[str]) -> Any:
    """流程实例当前轮次有我的待审任务（指定处理人或角色候选）。"""
    tasks = WorkflowTaskModel
    instance = ApprovalInstanceModel
    candidates = [tasks.assignee_id == user_id]
    if role_codes:
        candidates.append(and_(tasks.assignee_id.is_(None), tasks.assignee_role.in_(sorted(role_codes))))
    return (
        select(tasks.id)
        .join(instance, instance.id == tasks.instance_id)
        .where(
            instance.biz_type == INDEX_BIZ_TYPE,
            instance.biz_id == IndexChangeModel.id,
            instance.status == INSTANCE_PENDING,
            instance.is_deleted.is_(False),  # noqa: E712
            tasks.round == instance.round,
            tasks.status == TASK_PENDING,
            tasks.is_deleted.is_(False),  # noqa: E712
            or_(*candidates),
        )
        .exists()
    )


def _legacy_todo(role_codes: set[str]) -> Any:
    """存量三轮单据：当前轮次需要的角色命中本人角色。"""
    rounds = [round_no for round_no, role in ROUND_ROLE.items() if role in role_codes]
    if not rounds:
        return false()
    return and_(
        IndexChangeModel.status.in_(LEGACY_CHANGE_STATUSES),
        IndexChangeModel.current_round.in_(rounds),
    )


def _engine_decided(user_id: int) -> Any:
    """当前用户是否在流程里做过同意/驳回操作（提交、撤回不算已办）。"""
    return (
        select(ApprovalLogModel.id)
        .join(ApprovalInstanceModel, ApprovalInstanceModel.id == ApprovalLogModel.instance_id)
        .where(
            ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
            ApprovalInstanceModel.biz_id == IndexChangeModel.id,
            ApprovalLogModel.operator_id == user_id,
            ApprovalLogModel.action.in_((ACTION_APPROVE, ACTION_REJECT)),
            ApprovalLogModel.is_deleted.is_(False),  # noqa: E712
        )
        .exists()
    )


def _legacy_approved_by(user_id: int) -> Any:
    """存量三轮单据：本人留下过运营/EMT/COO 审批记录。"""
    return or_(
        IndexChangeModel.ops_approver_id == user_id,
        IndexChangeModel.emt_approver_id == user_id,
        IndexChangeModel.coo_approver_id == user_id,
    )


def _applied_at_expr() -> Any:
    """发起时间：历史单据可能没有 applied_at，退回创建时间。"""
    return func.coalesce(IndexChangeModel.applied_at, IndexChangeModel.created_time)


def _engine_cc(user_id: int) -> Any:
    """抄送我的：CC 节点事件已投递成本人站内通知。"""
    notice = WorkflowNotificationModel
    event = WorkflowOutboxModel
    instance = ApprovalInstanceModel
    return (
        select(notice.outbox_id)
        .join(event, event.id == notice.outbox_id)
        .join(
            instance,
            and_(event.aggregate_type == "instance", event.aggregate_id == cast(instance.id, String)),
        )
        .where(
            notice.recipient_id == user_id,
            event.event_type == EVENT_CC_SENT,
            instance.biz_type == INDEX_BIZ_TYPE,
            instance.biz_id == IndexChangeModel.id,
            instance.is_deleted.is_(False),  # noqa: E712
        )
        .exists()
    )


async def index_change_read_conditions(auth: AuthSchema, db: AsyncSession) -> list[Any]:
    """指标审批列表的数据范围。

    管理员、总裁办运营、COO/CEO 看全部；其余职责按周期部门授权
    只看责任部门，同时保留本人发起、本人创建与本人已处理的单据。
    """
    if has_admin_privilege(auth):
        return []
    if not auth.user:
        return [false()]
    roles = await get_user_role_codes(auth, db)
    if roles & FULL_INDEX_READ_ROLES:
        return []
    user_id = auth.user.id
    owned = or_(
        IndexChangeModel.applicant_id == user_id,
        IndexChangeModel.index_creator_id == user_id,
        IndexChangeModel.ops_approver_id == user_id,
        IndexChangeModel.emt_approver_id == user_id,
        IndexChangeModel.coo_approver_id == user_id,
        _engine_participated(user_id),
        _engine_task_probe(user_id, roles, IndexChangeModel.id).exists(),
        _engine_cc(user_id),
    )
    dept_scope = await period_dept_scope_filter(
        auth, db, IndexChangeModel.period_id, IndexChangeModel.responsible_dept_id
    )
    return [or_(owned, dept_scope)]


async def can_read_index_change(auth: AuthSchema, db: AsyncSession, change: IndexChangeModel) -> bool:
    """详情/幂等返回前的数据访问校验，与列表筛选保持同一口径。"""
    if has_admin_privilege(auth):
        return True
    if not auth.user:
        return False
    roles = await get_user_role_codes(auth, db)
    if roles & FULL_INDEX_READ_ROLES:
        return True
    user_id = auth.user.id
    if user_id in {
        change.applicant_id,
        change.index_creator_id,
        change.ops_approver_id,
        change.emt_approver_id,
        change.coo_approver_id,
    }:
        return True
    if await db.scalar(
        select(ApprovalLogModel.id)
        .join(ApprovalInstanceModel, ApprovalInstanceModel.id == ApprovalLogModel.instance_id)
        .where(
            ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
            ApprovalInstanceModel.biz_id == change.id,
            ApprovalLogModel.operator_id == user_id,
            ApprovalLogModel.is_deleted.is_(False),  # noqa: E712
        )
        .limit(1)
    ):
        return True
    # 抄送接收人（如孔令琨）可查阅被抄送的单据
    if await db.scalar(
        select(WorkflowNotificationModel.outbox_id)
        .join(WorkflowOutboxModel, WorkflowOutboxModel.id == WorkflowNotificationModel.outbox_id)
        .join(
            ApprovalInstanceModel,
            and_(
                WorkflowOutboxModel.aggregate_type == "instance",
                WorkflowOutboxModel.aggregate_id == cast(ApprovalInstanceModel.id, String),
            ),
        )
        .where(
            WorkflowNotificationModel.recipient_id == user_id,
            WorkflowOutboxModel.event_type == EVENT_CC_SENT,
            ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
            ApprovalInstanceModel.biz_id == change.id,
        )
        .limit(1)
    ):
        return True
    # 当前/历史节点候选人：审批人要先读到申请才能处理，处理完也要能回看
    if await db.scalar(_engine_task_probe(user_id, roles, change.id).limit(1)):
        return True
    # 旧三轮单据没有流程实例：当前轮次职责与该轮审批权一致
    if change.status in CHANGE_ACTIVE_STATUSES and ROUND_ROLE.get(change.current_round) in roles:
        return True
    if change.responsible_dept_id is None:
        return False
    scope = await resolve_effective_scope(auth, db, period_id=change.period_id)
    return scope.dept_ids is None or change.responsible_dept_id in scope.dept_ids


class IndexChangeService:
    """指标变更审批服务。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: IndexChangeQueryParam | None = None,
    ) -> PageResultSchema[IndexChangeOutSchema]:
        conditions = [IndexChangeModel.is_deleted.is_(False)]  # noqa: E712
        conditions.extend(await index_change_read_conditions(self.auth, self.db))
        if search:
            if search.change_no:
                conditions.append(IndexChangeModel.change_no.ilike(f"%{search.change_no}%"))
            if search.index_name:
                conditions.append(IndexChangeModel.index_name.ilike(f"%{search.index_name}%"))
            if search.change_type:
                conditions.append(IndexChangeModel.change_type == search.change_type)
            if search.status:
                conditions.append(IndexChangeModel.status == search.status)
            if search.is_pending_inclusion is not None:
                conditions.append(IndexChangeModel.is_pending_inclusion.is_(search.is_pending_inclusion))
            if search.applicant_name:
                conditions.append(IndexChangeModel.applicant_name.ilike(f"%{search.applicant_name}%"))
            if search.keyword:
                like = f"%{search.keyword}%"
                conditions.append(
                    or_(
                        IndexChangeModel.change_no.ilike(like),
                        IndexChangeModel.index_name.ilike(like),
                        IndexChangeModel.applicant_name.ilike(like),
                    )
                )
            if search.status_group == "in_review":
                conditions.append(IndexChangeModel.status.in_(CHANGE_ACTIVE_STATUSES))
            elif search.status_group == "approved":
                conditions.append(IndexChangeModel.status == STATUS_APPROVED)
            elif search.status_group == "rejected":
                conditions.append(IndexChangeModel.status == STATUS_REJECTED)
            if search.applied_from is not None:
                conditions.append(_applied_at_expr() >= search.applied_from)
            if search.applied_to is not None:
                conditions.append(_applied_at_expr() <= search.applied_to)
            if search.scope:
                conditions.extend(await self._scope_conditions(search.scope))

        total = (await self.db.execute(select(func.count()).select_from(IndexChangeModel).where(*conditions))).scalar() or 0
        stmt = select(IndexChangeModel).where(*conditions).order_by(IndexChangeModel.created_time.desc(), IndexChangeModel.id.desc()).offset((page_no - 1) * page_size).limit(page_size)
        rows = (await self.db.execute(stmt)).scalars().all()
        instance_ids = await self._workflow_instance_ids([row.id for row in rows])
        extras = await self._list_extras(rows, instance_ids)
        return PageResultSchema[IndexChangeOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[
                IndexChangeOutSchema.model_validate(row).model_copy(
                    update={"workflow_instance_id": instance_ids.get(row.id), **extras.get(row.id, {})}
                )
                for row in rows
            ],
        )

    async def _list_extras(
        self, rows: list[IndexChangeModel], instance_ids: dict[int, int]
    ) -> dict[int, dict[str, Any]]:
        """列表补齐：当前待办节点（工作流）与生效库同名数量（排除自身）。"""
        extras: dict[int, dict[str, Any]] = {}
        if instance_ids:
            nodes = (
                await self.db.execute(
                    select(ApprovalNodeModel.instance_id, ApprovalNodeModel.status, ApprovalNodeModel.node_name)
                    .where(
                        ApprovalNodeModel.instance_id.in_(set(instance_ids.values())),
                        ApprovalNodeModel.node_type == "APPROVAL",
                        ApprovalNodeModel.status.in_({"pending", "waiting"}),
                        ApprovalNodeModel.is_deleted.is_(False),  # noqa: E712
                    )
                    .order_by(ApprovalNodeModel.instance_id, ApprovalNodeModel.seq)
                )
            ).all()
            pending: dict[int, str] = {}
            waiting: dict[int, str] = {}
            for instance_id, status, node_name in nodes:
                bucket = pending if status == "pending" else waiting
                bucket.setdefault(instance_id, node_name)
            for change_id, instance_id in instance_ids.items():
                node_name = pending.get(instance_id) or waiting.get(instance_id)
                if node_name:
                    extras.setdefault(change_id, {})["current_node_name"] = node_name

        # 指标编号：新增申请取申请时已分配的编号，变更/废弃取生效库编号
        for row in rows:
            code = (row.after_data or {}).get("code") or (row.before_data or {}).get("code")
            if code:
                extras.setdefault(row.id, {})["index_code"] = code
        index_ids = {row.index_id for row in rows if row.index_id}
        if index_ids:
            codes = dict(
                (
                    await self.db.execute(
                        select(IndexLibraryModel.id, IndexLibraryModel.code).where(
                            IndexLibraryModel.id.in_(index_ids)
                        )
                    )
                ).all()
            )
            for row in rows:
                if row.index_id and codes.get(row.index_id):
                    extras.setdefault(row.id, {})["index_code"] = codes[row.index_id]

        norms: dict[int, str] = {}
        for row in rows:
            name = str((row.after_data or {}).get("name") or row.index_name or "").strip()
            if name:
                norms[row.id] = normalize_index_name(name)
        if norms:
            library_rows = (
                await self.db.execute(
                    select(IndexLibraryModel.id, IndexLibraryModel.name_norm, IndexLibraryModel.name).where(
                        IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
                        IndexLibraryModel.status == 0,
                        or_(
                            IndexLibraryModel.name_norm.in_(set(norms.values())),
                            IndexLibraryModel.name_norm.is_(None),
                        ),
                    )
                )
            ).all()
            ids_by_norm: dict[str, list[int]] = {}
            for library_id, library_norm, library_name in library_rows:
                ids_by_norm.setdefault(library_norm or normalize_index_name(library_name), []).append(library_id)
            for row in rows:
                norm = norms.get(row.id)
                if not norm:
                    continue
                count = len([library_id for library_id in ids_by_norm.get(norm, []) if library_id != row.index_id])
                if count:
                    extras.setdefault(row.id, {})["duplicate_count"] = count
        return extras

    async def _scope_conditions(self, scope: str) -> list[Any]:
        """我的视角：待我审批 / 我已审批 / 抄送给我（引擎与存量三轮单据同口径）。"""
        if not self.auth.user:
            return [false()]
        user_id = self.auth.user.id
        roles = set(await get_user_role_codes(self.auth, self.db))
        if scope == "todo":
            return [or_(_engine_todo(user_id, roles), _legacy_todo(roles))]
        if scope == "done":
            return [or_(_engine_decided(user_id), _legacy_approved_by(user_id))]
        return [_engine_cc(user_id)]

    async def stats(self) -> IndexChangeStatsSchema:
        """审批中心统计卡：全库 4 态 + 我的审批 3 态，与列表同一数据范围。"""
        base = [IndexChangeModel.is_deleted.is_(False)]  # noqa: E712
        base.extend(await index_change_read_conditions(self.auth, self.db))
        user_id = self.auth.user.id if self.auth.user else 0
        roles = set(await get_user_role_codes(self.auth, self.db))

        async def count(*extra: Any) -> int:
            return int(
                await self.db.scalar(
                    select(func.count()).select_from(IndexChangeModel).where(*base, *extra)
                )
                or 0
            )

        return IndexChangeStatsSchema(
            total=await count(),
            in_review=await count(IndexChangeModel.status.in_(CHANGE_ACTIVE_STATUSES)),
            approved=await count(IndexChangeModel.status == STATUS_APPROVED),
            rejected=await count(IndexChangeModel.status == STATUS_REJECTED),
            todo=await count(or_(_engine_todo(user_id, roles), _legacy_todo(roles))),
            done=await count(or_(_engine_decided(user_id), _legacy_approved_by(user_id))),
            cc=await count(_engine_cc(user_id)),
        )

    async def _workflow_instance_ids(self, change_ids: list[int]) -> dict[int, int]:
        if not change_ids:
            return {}
        rows = (
            await self.db.execute(
                select(ApprovalInstanceModel.biz_id, ApprovalInstanceModel.id)
                .where(
                    ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
                    ApprovalInstanceModel.biz_id.in_(change_ids),
                    ApprovalInstanceModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(ApprovalInstanceModel.id)
            )
        ).all()
        return dict(rows)

    async def detail(self, id: int) -> IndexChangeOutSchema:
        obj = await self._get_or_404(id)
        if not await can_read_index_change(self.auth, self.db, obj):
            raise CustomException(msg="无权访问该指标申请", code=RET.FORBIDDEN.code)
        from .workflow_adapter import workflow_instance_for_change

        instance = await workflow_instance_for_change(self.db, obj.id)
        result = IndexChangeOutSchema.model_validate(obj)
        if instance is None:
            return result.model_copy(update={"workflow_instance_id": None})
        return result.model_copy(
            update={
                "workflow_instance_id": instance.id,
                "workflow_nodes": await self._workflow_nodes(instance),
                "cc_records": await self._cc_records(await self._cc_recipient_map(instance)),
            }
        )

    async def _cc_recipient_map(self, instance: ApprovalInstanceModel) -> dict[int, dict[str, Any]]:
        """按 CC 事件汇总每个抄送节点的接收人与时间（node_id → {names, sent_at}）。"""
        events = (
            await self.db.execute(
                select(WorkflowOutboxModel)
                .where(
                    WorkflowOutboxModel.aggregate_type == "instance",
                    WorkflowOutboxModel.aggregate_id == str(instance.id),
                    WorkflowOutboxModel.event_type == EVENT_CC_SENT,
                    WorkflowOutboxModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(WorkflowOutboxModel.id)
            )
        ).scalars().all()
        result: dict[int, dict[str, Any]] = {}
        for event in events:
            payload = event.payload or {}
            node_id = payload.get("node_id")
            if node_id is None:
                continue
            names = [str(item["name"]) for item in payload.get("recipients") or [] if item.get("name")]
            result[int(node_id)] = {"names": names, "sent_at": event.published_at or event.created_time}
        return result

    async def _cc_records(self, cc_map: dict[int, dict[str, Any]]) -> list[IndexChangeCcRecordSchema]:
        if not cc_map:
            return []
        node_names = dict(
            (
                await self.db.execute(
                    select(ApprovalNodeModel.id, ApprovalNodeModel.node_name).where(
                        ApprovalNodeModel.id.in_(set(cc_map)),
                        ApprovalNodeModel.is_deleted.is_(False),  # noqa: E712
                    )
                )
            ).all()
        )
        return [
            IndexChangeCcRecordSchema(
                node_name=node_names.get(node_id),
                recipient_name=name,
                sent_at=info["sent_at"],
            )
            for node_id, info in cc_map.items()
            for name in info["names"]
        ]

    async def _workflow_nodes(self, instance: ApprovalInstanceModel) -> list[IndexChangeWorkflowNodeSchema]:
        """按实际执行轨迹返回审批节点；重复身份跳过的节点带说明，便于前端还原流程图。"""
        nodes = (
            await self.db.execute(
                select(ApprovalNodeModel)
                .where(
                    ApprovalNodeModel.instance_id == instance.id,
                    ApprovalNodeModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(ApprovalNodeModel.seq, ApprovalNodeModel.id)
            )
        ).scalars().all()
        tasks = (
            await self.db.execute(
                select(WorkflowTaskModel).where(
                    WorkflowTaskModel.instance_id == instance.id,
                    WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().all()
        names: dict[int, list[str]] = {}
        task_comments: dict[int, str] = {}
        for task in tasks:
            if not task.assignee_name or task.status not in {"pending", "approved", "rejected"}:
                continue
            bucket = names.setdefault(task.node_id, [])
            if task.assignee_name not in bucket:
                bucket.append(task.assignee_name)
            if task.comment:
                task_comments[task.node_id] = task.comment
        assignee_ids = {node.assignee_id for node in nodes if node.assignee_id and node.id not in names}
        user_names = (
            dict((await self.db.execute(select(UserModel.id, UserModel.name).where(UserModel.id.in_(assignee_ids)))).all())
            if assignee_ids
            else {}
        )
        result: list[IndexChangeWorkflowNodeSchema] = []
        for node in nodes:
            if node.node_type and node.node_type != "APPROVAL":
                continue
            approvers = names.get(node.id, [])
            if not approvers and node.assignee_id in user_names:
                approvers = [user_names[node.assignee_id]]
            if not approvers:
                approvers = [
                    str(candidate.get("name"))
                    for candidate in ((node.handler_snapshot or {}).get("candidates") or [])
                    if candidate.get("name")
                ]
            result.append(
                IndexChangeWorkflowNodeSchema(
                    node_key=node.node_key or node.node_code,
                    node_name=node.node_name or node.node_code,
                    node_type=node.node_type,
                    status=node.status,
                    round=node.round,
                    approvers=approvers,
                    comment=node.comment or task_comments.get(node.id),
                    acted_at=node.completed_at or node.acted_at,
                )
            )
        return result

    async def approve(
        self,
        id: int,
        round_no: int | None,
        *,
        legacy_only: bool = False,
        comment: str | None = None,
    ) -> IndexChangeOutSchema:
        """审批通过并推进轮次；末轮通过后在当前事务内落地指标库。

        终态 `approved` 的重复请求直接返回原审批单：同一申请重复落地幂等，
        不会重复生成版本或指标。幂等返回前仍校验操作人是否为申请人、已审批人
        或总裁办运营/管理员，避免凭权限标识读取他人申请。
        """
        obj = await self._get_or_404(id, for_update=True)
        if legacy_only and obj.status != STATUS_PENDING_COO:
            raise CustomException(msg="无权审批该指标申请", code=RET.FORBIDDEN.code)
        if obj.status == STATUS_APPROVED:
            await self._assert_change_access(obj)
            return IndexChangeOutSchema.model_validate(obj)
        if obj.status not in CHANGE_ACTIVE_STATUSES:
            raise CustomException(msg="当前状态不允许审批", code=RET.CONFLICT.code)
        self._assert_round(obj, round_no)
        from .workflow_adapter import act_index_change, workflow_instance_for_change

        if await workflow_instance_for_change(self.db, obj.id) is not None:
            if legacy_only:
                raise CustomException(msg="无权审批该指标申请", code=RET.FORBIDDEN.code)
            await act_index_change(self.db, self.auth, obj, "approve", comment=comment)
            await self.db.refresh(obj)
            return await self.detail(obj.id)
        # 没有流程实例的申请只允许存量在途单据按旧轮次办结；新申请不得回退旧规则。
        if obj.status not in LEGACY_CHANGE_STATUSES:
            raise CustomException(msg="当前状态不允许审批", code=RET.CONFLICT.code)
        self._assert_legacy_round(obj)
        await self._assert_change_access(obj)

        from_status = obj.status
        current_round = obj.current_round
        await self._assert_approver(current_round)
        now = _now()
        id_field, name_field, at_field, _ = _ROUND_FIELDS[current_round]
        setattr(obj, id_field, self.auth.user.id)
        setattr(obj, name_field, self.auth.user.name)
        setattr(obj, at_field, now)

        if current_round >= obj.total_rounds:
            obj.status = STATUS_APPROVED
            await self._apply_approved(obj, operator=self.auth.user)
        else:
            obj.current_round = current_round + 1
            obj.status = STATUS_PENDING_EMT if obj.current_round == 2 else STATUS_PENDING_COO

        append_history(
            obj,
            "approve",
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name,
            from_status=from_status,
            reason=comment,
            at=now,
        )
        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return IndexChangeOutSchema.model_validate(obj)

    async def reject(self, id: int, round_no: int | None, reason: str, *, legacy_only: bool = False) -> IndexChangeOutSchema:
        """审批驳回：直接终态，候选收录单保持同一行（状态转 rejected）。"""
        obj = await self._get_or_404(id, for_update=True)
        if legacy_only and obj.status != STATUS_PENDING_COO:
            raise CustomException(msg="无权审批该指标申请", code=RET.FORBIDDEN.code)
        if obj.status not in CHANGE_ACTIVE_STATUSES:
            raise CustomException(msg="当前状态不允许审批", code=RET.CONFLICT.code)
        self._assert_round(obj, round_no)
        from .workflow_adapter import act_index_change, workflow_instance_for_change

        if await workflow_instance_for_change(self.db, obj.id) is not None:
            if legacy_only:
                raise CustomException(msg="无权审批该指标申请", code=RET.FORBIDDEN.code)
            await act_index_change(self.db, self.auth, obj, "reject", comment=reason)
            await self.db.refresh(obj)
            return await self.detail(obj.id)
        if obj.status not in LEGACY_CHANGE_STATUSES:
            raise CustomException(msg="当前状态不允许审批", code=RET.CONFLICT.code)
        self._assert_legacy_round(obj)
        await self._assert_change_access(obj)

        from_status = obj.status
        current_round = obj.current_round
        await self._assert_approver(current_round)
        id_field, name_field, _, reason_field = _ROUND_FIELDS[current_round]
        setattr(obj, id_field, self.auth.user.id)
        setattr(obj, name_field, self.auth.user.name)
        setattr(obj, reason_field, reason)
        obj.status = STATUS_REJECTED
        append_history(
            obj,
            "reject",
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name,
            from_status=from_status,
            reason=reason,
        )
        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return IndexChangeOutSchema.model_validate(obj)

    async def resubmit(self, id: int) -> IndexChangeOutSchema:
        """公共流程驳回后由申请人在同一实例上重提，保留上一轮历史。"""
        obj = await self._get_or_404(id, for_update=True)
        from .workflow_adapter import resubmit_index_change

        await resubmit_index_change(self.db, self.auth, obj)
        await self.db.refresh(obj)
        return await self.detail(obj.id)

    async def withdraw(self, id: int, reason: str | None = None) -> IndexChangeOutSchema:
        """申请人撤回本轮尚未处理的申请；引擎负责校验提交人与处理进度。"""
        obj = await self._get_or_404(id, for_update=True)
        from .workflow_adapter import withdraw_index_change

        await withdraw_index_change(self.db, self.auth, obj, reason=reason)
        await self.db.refresh(obj)
        return await self.detail(obj.id)

    # ------------------------------------------------------------------ #
    # 审批辅助
    # ------------------------------------------------------------------ #
    async def _get_or_404(self, id: int, for_update: bool = False) -> IndexChangeModel:
        stmt = select(IndexChangeModel).where(IndexChangeModel.id == id, IndexChangeModel.is_deleted.is_(False))  # noqa: E712
        if for_update:
            stmt = stmt.with_for_update()
        obj = (await self.db.execute(stmt)).scalars().first()
        if obj is None:
            raise CustomException(msg="审批记录不存在", code=RET.NOT_FOUND.code)
        return obj

    async def _assert_change_access(self, obj: IndexChangeModel) -> None:
        """终态幂等返回前的数据访问校验，与列表/详情共用同一范围。"""
        if not await can_read_index_change(self.auth, self.db, obj):
            raise CustomException(msg="无权访问该指标申请", code=RET.FORBIDDEN.code)

    @staticmethod
    def _assert_round(obj: IndexChangeModel, round_no: int | None) -> None:
        """请求携带的轮次必须与库内一致，防止基于旧页面重复审批。"""
        if round_no is not None and round_no != obj.current_round:
            raise CustomException(
                msg=f"当前审批轮次为第 {obj.current_round} 轮，请刷新后重试",
                code=RET.CONFLICT.code,
            )

    @staticmethod
    def _assert_legacy_round(obj: IndexChangeModel) -> None:
        if obj.current_round not in ROUND_ROLE:
            raise CustomException(msg="审批轮次异常", code=RET.CONFLICT.code)

    async def _assert_approver(self, current_round: int) -> None:
        """校验当前轮次的业务职责；管理员也不能代行审批。"""
        roles = await get_user_role_codes(self.auth, self.db)
        required = ROUND_ROLE[current_round]
        if required not in roles:
            raise CustomException(msg=f"您没有{ROUND_NAME[current_round]}权限", code=RET.FORBIDDEN.code)

    # ------------------------------------------------------------------ #
    # 终态落地
    # ------------------------------------------------------------------ #
    async def _apply_approved(
        self,
        obj: IndexChangeModel,
        *,
        operator: CoreUserSchema,
        require_rounds: bool = True,
    ) -> None:
        """审批通过后的幂等副作用：写指标库 / 更新指标 / 停用指标 / 收录候选。

        公共工作流引擎驱动时轮次由实例管理，`require_rounds=False` 跳过旧三轮校验；
        落库逻辑与旧审批完全共用，不重复实现。
        """
        if obj.status != STATUS_APPROVED:
            raise CustomException(msg="申请未通过审批，不能落地", code=RET.CONFLICT.code)
        if require_rounds and obj.current_round < obj.total_rounds:
            raise CustomException(msg="审批轮次未完成，不能落地", code=RET.CONFLICT.code)
        if obj.is_pending_inclusion:
            await self._apply_inclusion(obj, operator)
        elif obj.change_type == CHANGE_CREATE:
            await self._apply_create(obj, operator)
        elif obj.change_type == CHANGE_UPDATE:
            await self._apply_update(obj, operator)
        elif obj.change_type == CHANGE_DELETE:
            await self._apply_delete(obj, operator)
        else:
            raise CustomException(msg=f"未知变更类型：{obj.change_type}", code=RET.BAD_REQUEST.code)

    async def land_approved(
        self,
        obj: IndexChangeModel,
        *,
        operator: CoreUserSchema,
        require_rounds: bool = True,
    ) -> None:
        """供公共工作流适配器调用：沿用旧审批的幂等落地实现。"""
        await self._apply_approved(obj, operator=operator, require_rounds=require_rounds)

    async def _assert_name_available(self, name: str, *, exclude_index_id: int | None = None) -> None:
        """生效库内不允许重名：落地前再校验一次，兜住提交后并发改名/新增的竞态。"""
        norm = normalize_index_name(name)
        rows = (
            await self.db.execute(
                select(IndexLibraryModel.id, IndexLibraryModel.name, IndexLibraryModel.code).where(
                    IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
                    IndexLibraryModel.status == 0,
                    or_(IndexLibraryModel.name_norm == norm, IndexLibraryModel.name_norm.is_(None)),
                )
            )
        ).all()
        for row in rows:
            if row.id == exclude_index_id:
                continue
            if normalize_index_name(row.name) == norm:
                raise CustomException(
                    msg=f"指标名称「{row.name}」（{row.code or '无编号'}）已存在生效指标，审批内容无法入库；请改名或撤回后重新发起",
                    code=RET.CONFLICT.code,
                )

    async def _apply_create(self, obj: IndexChangeModel, operator: CoreUserSchema) -> None:
        """新增落地：生效库内不允许重名（1207 评审口径），按申请ID幂等。

        按申请ID幂等：同一审批单重复落地时复用 `source_change_id` 指向的指标，
        不再依赖版本唯一约束事后兜底。
        """
        existing = await self.db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.source_change_id == obj.id))
        if existing is not None:
            obj.index_id = existing.id
            return

        after = obj.after_data or {}
        name = str(after.get("name") or obj.index_name or "").strip()
        if not name:
            raise CustomException(msg="审批单缺少指标名称，无法落地", code=RET.BAD_REQUEST.code)
        await self._assert_name_available(name)

        index_type = normalize_index_type(str(after.get("indexType") or ""))
        source_dept_id, source_dept_name = await self._resolve_source_dept(after)
        now = _now()
        index = IndexLibraryModel(
            name=name,
            name_norm=normalize_index_name(name),
            code=await self._reserved_or_new_code(after, index_type),
            index_type=index_type,
            attribute=after.get("attribute"),
            category=str(after.get("category") or "未分类"),
            source_dept_id=source_dept_id,
            definition=after.get("definition"),
            target_ref=after.get("targetRef"),
            history=after.get("history"),
            # 状态由后端控制：申请单不得携带 status 决定入库状态
            status=0,
            version=1,
            owner_dept_id=obj.responsible_dept_id,
            owner_dept_name=obj.responsible_dept_name,
            effective_at=now,
            sort_order=await self._next_sort_order(),
            source_change_id=obj.id,
            creator_id=obj.index_creator_id or obj.applicant_id,
            creator_name=obj.index_creator_name or obj.applicant_name,
            created_id=obj.applicant_id,
            updated_id=operator.id,
        )
        self.db.add(index)
        await self.db.flush()
        await self._sync_depts(index, after.get("deptIds"))
        obj.index_id = index.id
        await self._write_version(index, obj, CHANGE_CREATE, now, source_dept_name, operator=operator)

    async def _apply_update(self, obj: IndexChangeModel, operator: CoreUserSchema) -> None:
        """修改落地：校验基准版本、锁定指标行；类型锁定，状态/生效/失效时间不由申请单改写。"""
        if await self._version_exists_for_change(obj):
            return
        index = await self._get_index_or_404(obj.index_id, for_update=True)
        if index.status != 0:
            raise CustomException(msg="指标已停用，无法修改；如需恢复请重新发起新增申请", code=RET.CONFLICT.code)
        self._assert_base_version(obj, index)
        before_snapshot = await self._previous_version_snapshot(index)
        after = obj.after_data or {}
        if "name" in after:
            new_name = str(after.get("name") or "").strip()
            if new_name and normalize_index_name(new_name) != normalize_index_name(index.name):
                await self._assert_name_available(new_name, exclude_index_id=index.id)
        for field, column in (
            ("name", "name"),
            ("category", "category"),
            ("definition", "definition"),
            ("targetRef", "target_ref"),
            ("history", "history"),
        ):
            if field in after:
                setattr(index, column, after[field])
        if "name" in after:
            index.name_norm = normalize_index_name(index.name)
        if "attribute" in after:
            index.attribute = after["attribute"]
        if "dataSourceId" in after:
            source_dept_id, source_dept_name = await self._resolve_source_dept(after)
            index.source_dept_id = source_dept_id
        else:
            source_dept_name = None
        if "ownerDeptId" in after:
            index.owner_dept_id = after.get("ownerDeptId")
            index.owner_dept_name = after.get("ownerDeptName")
        if "deptIds" in after:
            await self._sync_depts(index, after.get("deptIds"))
        now = _now()
        index.version += 1
        index.updated_id = operator.id
        await self.db.flush()
        await self._write_version(index, obj, CHANGE_UPDATE, now, source_dept_name, operator=operator, before_snapshot=before_snapshot)

    async def _apply_delete(self, obj: IndexChangeModel, operator: CoreUserSchema) -> None:
        """废弃落地：逻辑失效，保留历史指标与版本；基准版本不符时拒绝覆盖。"""
        if await self._version_exists_for_change(obj):
            return
        index = await self._get_index_or_404(obj.index_id, for_update=True)
        if index.status != 0:
            raise CustomException(msg="指标已停用，无需重复废弃", code=RET.CONFLICT.code)
        self._assert_base_version(obj, index)
        before_snapshot = await self._previous_version_snapshot(index)
        now = _now()
        index.status = 1
        index.expired_at = now
        index.version += 1
        index.updated_id = operator.id
        await self.db.flush()
        await self._write_version(index, obj, CHANGE_DELETE, now, operator=operator, before_snapshot=before_snapshot)

    async def _apply_inclusion(self, obj: IndexChangeModel, operator: CoreUserSchema) -> None:
        """待确认指标收录：通过后落指标库并回填 index_id；同名候选也是独立指标。

        候选行的 `after_data` 保留来源合约/来源部门/责任部门/创建人，并补记正式
        指标的 ID、UUID 与编号，形成「候选 → 正式指标」的完整来源链。
        """
        existing = await self.db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.source_change_id == obj.id))
        if existing is not None:
            obj.index_id = existing.id
            return

        after = dict(obj.after_data or {})
        name = str(after.get("name") or obj.index_name or "").strip()
        if not name:
            raise CustomException(msg="候选缺少指标名称，无法收录", code=RET.BAD_REQUEST.code)

        source = after.get("sourceContractName") or after.get("sourceDeptName") or "未知"
        history = f"由待确认指标库收录，来源：{source}"
        index_type = normalize_index_type(str(after.get("indexType") or ""))
        source_dept_id, source_dept_name = await self._resolve_source_dept(after)
        now = _now()
        index = IndexLibraryModel(
            name=name,
            name_norm=normalize_index_name(name),
            code=await self._reserved_or_new_code(after, index_type),
            index_type=index_type,
            attribute=after.get("attribute"),
            category=str(after.get("category") or "未分类"),
            source_dept_id=source_dept_id,
            definition=after.get("definition") or after.get("measurementDimension") or "",
            target_ref=after.get("annualTargetValue") or "",
            history=history,
            status=0,
            version=1,
            owner_dept_id=obj.responsible_dept_id,
            owner_dept_name=obj.responsible_dept_name,
            effective_at=now,
            sort_order=await self._next_sort_order(),
            source_change_id=obj.id,
            creator_id=after.get("creatorId") or obj.index_creator_id or obj.applicant_id,
            creator_name=after.get("creatorName") or obj.index_creator_name or obj.applicant_name,
            created_id=obj.applicant_id,
            updated_id=operator.id,
        )
        self.db.add(index)
        await self.db.flush()
        obj.index_id = index.id
        after.update({"indexId": index.id, "indexUuid": index.uuid, "indexCode": index.code})
        obj.after_data = after
        await self._write_version(index, obj, CHANGE_CREATE, now, source_dept_name, operator=operator, reason="待确认指标收录")

    async def _resolve_source_dept(self, after: dict[str, Any]) -> tuple[int | None, str | None]:
        """取数源部门：审批期间部门可能被删除，落库前重新校验，失效则置空。"""
        raw_id = after.get("dataSourceId")
        if raw_id is None:
            return None, None
        try:
            dept_id = int(raw_id)
        except (TypeError, ValueError):
            return None, None
        name = await self.db.scalar(
            select(DeptModel.name).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))  # noqa: E712
        )
        return (dept_id, name) if name else (None, None)

    async def _version_exists_for_change(self, obj: IndexChangeModel) -> bool:
        """同一申请已落地过版本时直接返回，避免重复修改指标（按申请ID幂等）。"""
        return (
            await self.db.scalar(
                select(IndexLibraryVersionModel.id).where(IndexLibraryVersionModel.change_id == obj.id).limit(1)
            )
        ) is not None

    async def _write_version(
        self,
        index: IndexLibraryModel,
        obj: IndexChangeModel,
        change_type: str,
        effective_from: datetime,
        source_dept_name: str | None = None,
        *,
        operator: CoreUserSchema,
        before_snapshot: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> IndexLibraryVersionModel:
        """写不可变版本行：版本号取指标当前版本，调用前必须已把 `version` 推进到目标值。

        幂等顺序：先按申请ID查已落地版本（同一申请只生成一行），再按
        `(index_id, version)` 唯一约束兜底；`change_id` 唯一约束防止并发重复插入。
        """
        existing_by_change = await self.db.scalar(
            select(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id == obj.id)
        )
        if existing_by_change is not None:
            return existing_by_change

        existing = await self.db.scalar(
            select(IndexLibraryVersionModel).where(
                IndexLibraryVersionModel.index_id == index.id,
                IndexLibraryVersionModel.version == index.version,
            )
        )
        if existing is not None:
            raise CustomException(msg="指标版本已被其他变更占用，请刷新后重试", code=RET.CONFLICT.code)

        dept_pairs = [
            (dept_id, name)
            for dept_id, name in (
                await self.db.execute(
                    select(IndexLibraryDeptModel.dept_id, DeptModel.name)
                    .join(DeptModel, DeptModel.id == IndexLibraryDeptModel.dept_id)
                    .where(IndexLibraryDeptModel.index_id == index.id)
                    .order_by(IndexLibraryDeptModel.dept_id)
                )
            ).all()
        ]
        if source_dept_name is None and index.source_dept_id is not None:
            source_dept_name = await self.db.scalar(select(DeptModel.name).where(DeptModel.id == index.source_dept_id))
        snapshot = index_version_snapshot(index, dept_pairs, source_dept_name)
        if before_snapshot is None and change_type in (CHANGE_UPDATE, CHANGE_DELETE) and isinstance(obj.before_data, dict):
            # 存量指标没有历史版本时，退化为申请提交时的变更前快照
            before_snapshot = obj.before_data
        change_reason = str((obj.after_data or {}).get("changeReason") or reason or "").strip()
        if not change_reason:
            change_reason = {
                CHANGE_CREATE: "新增指标",
                CHANGE_UPDATE: "指标变更",
                CHANGE_DELETE: "指标废弃",
            }[change_type]
        row = IndexLibraryVersionModel(
            index_id=index.id,
            version=index.version,
            change_id=obj.id,
            change_type=change_type,
            snapshot=snapshot,
            before_snapshot=before_snapshot,
            diff=build_change_description(before_snapshot, snapshot),
            change_reason=change_reason,
            operator_id=operator.id,
            operator_name=operator.name,
            effective_from=effective_from,
        )
        self.db.add(row)
        await self.db.flush()
        return row

    async def _previous_version_snapshot(self, index: IndexLibraryModel) -> dict[str, Any] | None:
        """落地前的当前版本快照（调用时 `index.version` 尚未 +1），用作 before_snapshot。"""
        snapshot = await self.db.scalar(
            select(IndexLibraryVersionModel.snapshot)
            .where(
                IndexLibraryVersionModel.index_id == index.id,
                IndexLibraryVersionModel.version == index.version,
            )
            .limit(1)
        )
        return snapshot if isinstance(snapshot, dict) else None

    @staticmethod
    def _assert_base_version(obj: IndexChangeModel, index: IndexLibraryModel) -> None:
        """申请基准版本必须等于指标当前版本，防止旧申请覆盖新版本。

        历史在途申请可能没有 `base_version` 列值：退化为申请提交时的
        `before_data.version`；两者都没有时拒绝落地，不得跳过版本校验。
        """
        base_version = obj.base_version
        if base_version is None and isinstance(obj.before_data, dict):
            raw = obj.before_data.get("version")
            try:
                base_version = int(raw) if raw is not None else None
            except (TypeError, ValueError):
                base_version = None
        if base_version is None:
            raise CustomException(
                msg="申请缺少基准版本，无法安全落地，请驳回后重新发起",
                code=RET.CONFLICT.code,
            )
        if index.version != base_version:
            raise CustomException(
                msg=f"指标已更新到 V{index.version}，当前申请基于 V{base_version}，请驳回后重新发起",
                code=RET.CONFLICT.code,
            )

    async def _reserved_or_new_code(self, after: dict[str, Any], index_type: str) -> str:
        """优先复用提交申请时预留的编号；旧在途申请（无编号）落地时补分配。"""
        code = str(after.get("code") or "").strip()
        if code and code.startswith(index_code_prefix(index_type)):
            return code
        return await allocate_index_code(self.db, index_type)

    async def _get_index_or_404(self, index_id: int | None, *, for_update: bool = False) -> IndexLibraryModel:
        if index_id is None:
            raise CustomException(msg="审批单缺少指标关联，无法落地", code=RET.BAD_REQUEST.code)
        stmt = select(IndexLibraryModel).where(
            IndexLibraryModel.id == index_id,
            IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
        )
        if for_update:
            stmt = stmt.with_for_update()
        index = (await self.db.execute(stmt)).scalars().first()
        if index is None:
            raise CustomException(msg="指标不存在或已删除", code=RET.NOT_FOUND.code)
        return index

    async def _next_sort_order(self) -> int:
        max_order = (await self.db.execute(select(func.max(IndexLibraryModel.sort_order)))).scalar() or 0
        return int(max_order) + 1

    async def _sync_depts(self, index: IndexLibraryModel, dept_ids: Any) -> None:
        """全量替换指标适用范围，并把部门名称写入 `depts` 原文快照。"""
        if dept_ids is None:
            return
        names = await validate_index_depts(self.db, list(dept_ids))
        ids = sorted({int(dept_id) for dept_id in dept_ids})

        await self.db.execute(delete(IndexLibraryDeptModel).where(IndexLibraryDeptModel.index_id == index.id))
        for dept_id in ids:
            self.db.add(IndexLibraryDeptModel(index_id=index.id, dept_id=dept_id))
        index.depts = "、".join(names) if names else None
        index.depts_truncated = False


async def apply_direct_change(
    db: AsyncSession,
    auth: AuthSchema,
    obj: IndexChangeModel,
) -> None:
    """管理员直接维护指标库：按既有幂等落地逻辑生效。

    这是需求明确的管理员业务路径，不是替业务人员审批：不生成流程实例，也不改写
    任何任务/节点状态；历史里的 `direct_create|direct_update|direct_delete` 由
    创建申请单时写入。
    """
    if not has_admin_privilege(auth):
        raise CustomException(msg="仅管理员可直接维护指标库", code=RET.FORBIDDEN.code)
    if obj.status != STATUS_APPROVED:
        raise CustomException(msg="管理员直接维护单据必须为已通过状态", code=RET.CONFLICT.code)
    await IndexChangeService(auth, db).land_approved(obj, operator=auth.user, require_rounds=False)


__all__ = [
    "FULL_INDEX_READ_ROLES",
    "IndexChangeService",
    "acquire_transaction_lock",
    "allocate_application_no",
    "allocate_index_code",
    "applicant_identity",
    "append_history",
    "apply_direct_change",
    "can_read_index_change",
    "create_change_record",
    "current_period_id",
    "first_level_dept_id_by_name",
    "first_level_dept_name",
    "index_change_read_conditions",
    "index_snapshot",
    "request_fingerprint",
    "resolve_responsible_dept",
    "validate_index_depts",
    "validate_required_fields",
    "validate_source_dept",
]
