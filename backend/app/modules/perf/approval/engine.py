"""公共审批引擎（通用流程原语）。

设计依据（源系统审计 B.0 / B.1 / B.3）：
- 仓内 4 套审批的共同骨架是「有序节点 + 节点角色 + 单据状态 + 审批记录 + 终态回调」；
- 每个节点只有**单个审批人**，源系统**不存在会签 / 转办 / 加签**，因此待办直接由 `node.status='pending'`
  派生，不建独立 task 表（P2.1 已在数据模型层预留 `biz_workflow_task` 与协议，本引擎在 P2.2 前保持不变）；
- 不可抽象的 25%（节点特殊能力、终态副作用、双签子流程）一律用注册回调表达，引擎不写死业务规则。

边界：本模块只依赖 `app.modules.perf.constants`、本模块 model 与 `app.core`，不得 import 任何 perf 业务模块。

事务：引擎只 `flush` 不 `commit`，写操作与调用方共享同一事务（HTTP 层由 `db_getter` 的
`session.begin()` 提供）。终态回调不在此事务内执行：`act()` 落到终态时注册 `after_commit` 一次性监听，
事务真正提交成功后才用独立会话执行回调，保证业务副作用不早于流程落库、回滚时绝不触发。
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import JSON, ColumnElement, and_, event, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.common.enums import RET
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.perf.constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    ACTION_RESUBMIT,
    ACTION_SUBMIT,
    ACTION_WITHDRAW,
    APPROVAL_APPROVED,
    APPROVAL_PENDING,
    APPROVAL_REJECTED,
    APPROVAL_WITHDRAWN,
    NODE_APPROVED,
    NODE_PENDING,
    NODE_REJECTED,
    NODE_SKIPPED,
    RESUBMIT_ALLOW,
    RESUBMIT_DENY,
)

from .model import ApprovalInstanceModel, ApprovalLogModel, ApprovalNodeModel, WorkflowTaskModel

# `constants.NODE_*` 只定义了 pending/approved/rejected/skipped。流程需要显式区分
# 「还没轮到」与「等待处理」，两者的待办语义相反，故在引擎内补一个 waiting 状态。
NODE_WAITING: Final = "waiting"

# 终态回调签名：`async (db, instance) -> None`
ApprovalHook = Callable[[AsyncSession, ApprovalInstanceModel], Awaitable[None]]

_ON_APPROVE_HOOKS: Final[dict[str, ApprovalHook]] = {}
_ON_REJECT_HOOKS: Final[dict[str, ApprovalHook]] = {}


def _active_key(biz_type: str, biz_id: int) -> str:
    """同一业务对象仅允许一个进行中实例；终态清空该键。"""
    return f"{biz_type}:{biz_id}"


@dataclass(frozen=True, slots=True)
class ApprovalOperator:
    """操作人上下文。

    引擎不认识 `AuthSchema`（那是 HTTP 层的东西），只接收身份 + 已解析好的业务角色码，
    以便同一套流程能被 HTTP 接口、定时任务或数据迁移复用。
    """

    id: int
    name: str | None = None
    role_codes: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ApprovalNodeSpec:
    """提交时的节点定义。`node_code` 由业务方给出，引擎不解释其业务含义。"""

    node_code: str
    approver_role: str | None = None
    assignee_id: int | None = None
    node_name: str | None = None
    capabilities: dict[str, Any] | None = None


def register_on_approve(biz_type: str, callback: ApprovalHook) -> None:
    """注册「审批通过」终态回调（P1 不注册任何回调；P3 合约签署、指标库落库在此接入）。"""
    _ON_APPROVE_HOOKS[biz_type] = callback


def register_on_reject(biz_type: str, callback: ApprovalHook) -> None:
    """注册「审批驳回」终态回调（同上，P1 不注册）。"""
    _ON_REJECT_HOOKS[biz_type] = callback


async def dispatch_terminal_hooks(db: AsyncSession, instance: ApprovalInstanceModel) -> None:
    """按实例终态调用已注册回调（签名 `async (db, instance) -> None`）。

    **必须在事务提交后调用**：回调代表业务副作用（写单据状态、沉淀指标库），若在提交前执行，
    流程回滚时副作用已经发出去、无法撤销。未注册回调的业务类型静默跳过。
    `act()` 到达终态时已通过 `after_commit` 事件在提交成功后自动调度本函数，业务方无需手工调用。
    """
    callback = _resolve_hook(biz_type=instance.biz_type, status=instance.status)
    if callback is not None:
        await callback(db, instance)


def _resolve_hook(*, biz_type: str, status: str) -> ApprovalHook | None:
    """按终态取回调：通过 → on_approve 注册表，驳回 → on_reject 注册表，其它状态无回调。"""
    if status == APPROVAL_APPROVED:
        return _ON_APPROVE_HOOKS.get(biz_type)
    if status == APPROVAL_REJECTED:
        return _ON_REJECT_HOOKS.get(biz_type)
    return None


def _schedule_terminal_hooks(db: AsyncSession, instance: ApprovalInstanceModel) -> None:
    """把终态回调挂到「本次事务提交成功」之后执行（P1 未注册回调时直接返回）。

    FastStack 的请求级事务由 `db_getter` 在响应前统一提交，引擎内不能提前 `commit`
    （提交后同一会话不可再使用），因此监听 SQLAlchemy 的 `after_commit` 事件：
    只有真正提交成功才用独立会话执行回调，事务回滚则永不触发。
    """
    if _resolve_hook(biz_type=instance.biz_type, status=instance.status) is None:
        return
    instance_id = instance.id

    @event.listens_for(db.sync_session, "after_commit", once=True)
    def _on_after_commit(session: Session) -> None:
        asyncio.get_running_loop().create_task(_run_terminal_hooks(instance_id))


async def _run_terminal_hooks(instance_id: int) -> None:
    """提交后用独立会话执行终态回调（原请求事务已结束，不能复用它持有的会话）。"""
    try:
        async with async_db_session() as db, db.begin():
            instance = await _load_instance(db, instance_id)
            await dispatch_terminal_hooks(db, instance)
    except Exception:
        # 后台任务里抛异常不会回传给客户端，必须落日志，否则副作用缺失无人知晓
        logger.exception("审批终态回调执行失败: instance_id={}", instance_id)


async def submit(
    db: AsyncSession,
    *,
    biz_type: str,
    biz_id: int,
    nodes: Sequence[ApprovalNodeSpec],
    submitter: ApprovalOperator,
    payload: dict[str, Any] | None = None,
    payload_patch: dict[str, Any] | None = None,
    biz_title: str | None = None,
    resubmit_policy: str = RESUBMIT_ALLOW,
) -> ApprovalInstanceModel:
    """提交审批：创建实例 + 全部节点 + 提交流水，三者在同一事务内完成。

    幂等与并发：
    - 同一单据存在 `status='pending'` 的实例时直接拒绝，避免重复提交产生并行流程；
    - 轮次取「历史最大轮次 + 1」（首次为 1），`uq_biz_approval_instance(biz_type, biz_id, round)`
      兜住并发：两个请求同时算出同一轮次时只有一个能落库，另一个转成冲突异常。

    参数:
    - nodes: 节点定义，按列表顺序生成 seq=1..N，首个节点 `pending`、其余 `waiting`。
    - submitter: 提交人（id 落 `submitter_id`，姓名落流水快照）。
    """
    if not nodes:
        raise CustomException(msg="审批节点不能为空", code=RET.PARAMERR.code)
    if resubmit_policy not in (RESUBMIT_ALLOW, RESUBMIT_DENY):
        raise CustomException(msg="驳回策略仅支持 allow / deny", code=RET.PARAMERR.code)

    pending_exists = (
        await db.execute(
            select(ApprovalInstanceModel.id).where(
                ApprovalInstanceModel.biz_type == biz_type,
                ApprovalInstanceModel.biz_id == biz_id,
                ApprovalInstanceModel.status == APPROVAL_PENDING,
                ApprovalInstanceModel.is_deleted.is_(False),
            )
        )
    ).scalars().first()
    if pending_exists is not None:
        raise CustomException(msg="该单据已有进行中的审批流程，请勿重复提交", code=RET.CONFLICT.code)

    max_round = (
        await db.execute(
            select(func.max(ApprovalInstanceModel.round)).where(
                ApprovalInstanceModel.biz_type == biz_type,
                ApprovalInstanceModel.biz_id == biz_id,
            )
        )
    ).scalar() or 0

    instance = ApprovalInstanceModel(
        biz_type=biz_type,
        biz_id=biz_id,
        biz_title=biz_title,
        status=APPROVAL_PENDING,
        current_seq=1,
        total_nodes=len(nodes),
        round=max_round + 1,
        submitter_id=submitter.id,
        submitted_at=datetime.now(UTC),
        payload_snapshot=payload,
        payload_patch=payload_patch,
        resubmit_policy=resubmit_policy,
        active_key=_active_key(biz_type, biz_id),
        version=0,
        created_id=submitter.id,
        updated_id=submitter.id,
    )
    db.add(instance)
    try:
        await db.flush()
    except IntegrityError as exc:
        # 并发提交撞上 (biz_type, biz_id, round) 唯一约束
        raise CustomException(msg="该单据已提交过审批，请勿重复提交", code=RET.CONFLICT.code) from exc

    for seq, spec in enumerate(nodes, start=1):
        db.add(
            ApprovalNodeModel(
                instance_id=instance.id,
                seq=seq,
                node_code=spec.node_code,
                node_name=spec.node_name,
                approver_role=spec.approver_role,
                assignee_id=spec.assignee_id,
                capabilities=spec.capabilities,
                status=NODE_PENDING if seq == 1 else NODE_WAITING,
                created_id=submitter.id,
                updated_id=submitter.id,
            )
        )
    _write_log(
        db,
        instance_id=instance.id,
        action=ACTION_SUBMIT,
        operator=submitter,
        node_code=None,
        from_status=None,
        to_status=APPROVAL_PENDING,
    )
    await db.flush()
    return instance


async def act(
    db: AsyncSession,
    instance_id: int,
    operator: ApprovalOperator,
    action: str,
    comment: str | None = None,
    *,
    expected_seq: int | None = None,
) -> ApprovalInstanceModel:
    """处理当前节点（通过 / 驳回），返回刷新后的实例。

    幂等与并发（两道数据库级闸门，不依赖 Python 判断）：
    - 节点状态即幂等判据：非 `pending` 的节点再次被处理直接返回冲突，
      同一 `(instance_id, node.seq, operator_id)` 的重复 approve 只生效一次；
    - 节点 UPDATE 带 `WHERE status='pending'`、实例 UPDATE 带 `WHERE version = :v`，
      并发时后到的事务 `rowcount=0` → 抛冲突，绝不覆盖先到者的结果。

    参数:
    - action: `approve` 或 `reject`（`resubmit` / `withdraw` 有独立函数，语义不同不混用）。
    - expected_seq: 调用方期望处理的节点序号（前端可回传当前节点号）。网络重试或双击导致
      流程已推进到下一节点时，这里直接按冲突拒绝，避免同一个人的重试把下一级也批掉。
    """
    if action not in (ACTION_APPROVE, ACTION_REJECT):
        raise CustomException(msg="不支持的审批动作", code=RET.PARAMERR.code)

    instance = await _load_instance(db, instance_id)
    if instance.status != APPROVAL_PENDING:
        raise CustomException(msg="审批流程已结束，无法继续操作", code=RET.CONFLICT.code)
    if expected_seq is not None and expected_seq != instance.current_seq:
        raise CustomException(
            msg=f"审批节点已变更（期望第 {expected_seq} 节点，当前第 {instance.current_seq} 节点），请刷新后重试",
            code=RET.CONFLICT.code,
        )

    node = await _load_node(db, instance_id=instance.id, seq=instance.current_seq)
    if node is None:
        raise CustomException(msg="当前审批节点不存在，流程数据异常", code=RET.SERVERERR.code)
    if node.status != NODE_PENDING:
        raise CustomException(msg="该审批节点已处理，请勿重复提交", code=RET.CONFLICT.code)

    _check_operator(node=node, operator=operator)

    now = datetime.now(UTC)
    node_status = NODE_APPROVED if action == ACTION_APPROVE else NODE_REJECTED
    node_result = await db.execute(
        update(ApprovalNodeModel)
        .where(ApprovalNodeModel.id == node.id, ApprovalNodeModel.status == NODE_PENDING)
        .values(status=node_status, acted_at=now, comment=comment, updated_id=operator.id)
        .execution_options(synchronize_session="evaluate")
    )
    if node_result.rowcount != 1:
        raise CustomException(msg="该审批节点已处理，请勿重复提交", code=RET.CONFLICT.code)

    if action == ACTION_REJECT:
        # 驳回即终态；能否重提由实例上的 resubmit_policy 决定（见 resubmit）
        await _bump_instance(
            db, instance, operator, {"status": APPROVAL_REJECTED, "completed_at": now, "active_key": None}
        )
        to_status = APPROVAL_REJECTED
    else:
        next_seq = instance.current_seq + 1
        next_node = await _load_node(db, instance_id=instance.id, seq=next_seq) if next_seq <= instance.total_nodes else None
        if next_node is None:
            # 已无后续节点：流程通过
            await _bump_instance(
                db, instance, operator, {"status": APPROVAL_APPROVED, "completed_at": now, "active_key": None}
            )
            to_status = APPROVAL_APPROVED
        else:
            await db.execute(
                update(ApprovalNodeModel)
                .where(ApprovalNodeModel.id == next_node.id, ApprovalNodeModel.status == NODE_WAITING)
                .values(status=NODE_PENDING, updated_id=operator.id)
                .execution_options(synchronize_session="evaluate")
            )
            await _bump_instance(db, instance, operator, {"current_seq": next_seq})
            to_status = APPROVAL_PENDING

    _write_log(
        db,
        instance_id=instance.id,
        action=action,
        operator=operator,
        node_code=node.node_code,
        from_status=APPROVAL_PENDING,
        to_status=to_status,
        comment=comment,
    )
    await db.flush()
    await db.refresh(instance)
    if instance.status in (APPROVAL_APPROVED, APPROVAL_REJECTED):
        _schedule_terminal_hooks(db, instance)
    return instance


async def resubmit(db: AsyncSession, instance_id: int, operator: ApprovalOperator) -> ApprovalInstanceModel:
    """驳回后由原提交人重提：仅 `status='rejected'` 且 `resubmit_policy='allow'` 时可用。

    轮次 `round + 1`（与 `submit` 的轮次口径一致），节点状态重置为「首节点 pending、其余 waiting」，
    清空上一轮的审批意见（历史意见仍完整保留在流水里），实例重新进入 `pending`。
    """
    instance = await _load_instance(db, instance_id)
    if instance.submitter_id != operator.id:
        raise CustomException(msg="仅提交人本人可重新提交审批", code=RET.FORBIDDEN.code)
    if instance.status != APPROVAL_REJECTED:
        raise CustomException(msg="仅已驳回的审批流程可重新提交", code=RET.CONFLICT.code)
    if instance.resubmit_policy != RESUBMIT_ALLOW:
        raise CustomException(msg="该审批流程驳回后不允许重新提交", code=RET.CONFLICT.code)

    now = datetime.now(UTC)
    await _bump_instance(
        db,
        instance,
        operator,
        {
            "status": APPROVAL_PENDING,
            "current_seq": 1,
            "round": instance.round + 1,
            "submitted_at": now,
            "completed_at": None,
            "active_key": _active_key(instance.biz_type, instance.biz_id),
        },
    )
    for seq_filter, node_status in ((ApprovalNodeModel.seq == 1, NODE_PENDING), (ApprovalNodeModel.seq > 1, NODE_WAITING)):
        await db.execute(
            update(ApprovalNodeModel)
            .where(ApprovalNodeModel.instance_id == instance.id, seq_filter)
            .values(status=node_status, acted_at=None, comment=None, updated_id=operator.id)
            .execution_options(synchronize_session="evaluate")
        )

    _write_log(
        db,
        instance_id=instance.id,
        action=ACTION_RESUBMIT,
        operator=operator,
        node_code=None,
        from_status=APPROVAL_REJECTED,
        to_status=APPROVAL_PENDING,
    )
    await db.flush()
    await db.refresh(instance)
    return instance


async def withdraw(db: AsyncSession, instance_id: int, operator: ApprovalOperator) -> ApprovalInstanceModel:
    """撤回审批：仅提交人本人，且流程仍停在第一节点未处理时可撤回。

    撤回后实例进入终态 `withdrawn`，首节点标记 `skipped`（未处理过，不算通过也不算驳回）。
    """
    instance = await _load_instance(db, instance_id)
    if instance.submitter_id != operator.id:
        raise CustomException(msg="仅提交人本人可撤回审批", code=RET.FORBIDDEN.code)
    if instance.status != APPROVAL_PENDING or instance.current_seq != 1:
        raise CustomException(msg="审批已推进，无法撤回", code=RET.CONFLICT.code)

    first_node = await _load_node(db, instance_id=instance.id, seq=1)
    if first_node is None or first_node.status != NODE_PENDING:
        raise CustomException(msg="审批已推进，无法撤回", code=RET.CONFLICT.code)

    now = datetime.now(UTC)
    # 版本锁 + 状态守卫：与并发的 approve 竞争时只有一个能成功
    version = instance.version
    result = await db.execute(
        update(ApprovalInstanceModel)
        .where(
            ApprovalInstanceModel.id == instance.id,
            ApprovalInstanceModel.version == version,
            ApprovalInstanceModel.status == APPROVAL_PENDING,
            ApprovalInstanceModel.current_seq == 1,
        )
        .values(
            status=APPROVAL_WITHDRAWN,
            completed_at=now,
            active_key=None,
            version=version + 1,
            updated_id=operator.id,
        )
        .execution_options(synchronize_session="evaluate")
    )
    if result.rowcount != 1:
        raise CustomException(msg="审批状态已被其他操作更新，请刷新后重试", code=RET.CONFLICT.code)

    await db.execute(
        update(ApprovalNodeModel)
        .where(ApprovalNodeModel.id == first_node.id, ApprovalNodeModel.status == NODE_PENDING)
        .values(status=NODE_SKIPPED, updated_id=operator.id)
        .execution_options(synchronize_session="evaluate")
    )
    _write_log(
        db,
        instance_id=instance.id,
        action=ACTION_WITHDRAW,
        operator=operator,
        node_code=first_node.node_code,
        from_status=APPROVAL_PENDING,
        to_status=APPROVAL_WITHDRAWN,
    )
    await db.flush()
    await db.refresh(instance)
    return instance


async def get_detail(
    db: AsyncSession, instance_id: int
) -> tuple[ApprovalInstanceModel, list[ApprovalNodeModel], list[ApprovalLogModel]]:
    """实例详情：实例 + 全部节点（按 seq）+ 全部流水（按发生顺序）。"""
    instance = await _load_instance(db, instance_id)
    nodes = (
        await db.execute(
            select(ApprovalNodeModel)
            .where(ApprovalNodeModel.instance_id == instance.id, ApprovalNodeModel.is_deleted.is_(False))
            .order_by(ApprovalNodeModel.seq.asc())
        )
    ).scalars().all()
    logs = (
        await db.execute(
            select(ApprovalLogModel)
            .where(ApprovalLogModel.instance_id == instance.id, ApprovalLogModel.is_deleted.is_(False))
            .order_by(ApprovalLogModel.id.asc())
        )
    ).scalars().all()
    return instance, list(nodes), list(logs)


async def list_todo(
    db: AsyncSession, *, operator: ApprovalOperator, biz_type: str | None = None
) -> list[tuple[ApprovalInstanceModel, ApprovalNodeModel]]:
    """当前用户待办：未结束实例的待处理节点。

    可见性与 `_check_operator` 口径完全一致：指定审批人 → 本人；按角色指派 → 角色命中。
    """
    stmt = (
        select(ApprovalInstanceModel, ApprovalNodeModel)
        .join(
            ApprovalNodeModel,
            and_(
                ApprovalNodeModel.instance_id == ApprovalInstanceModel.id,
                ApprovalNodeModel.seq == ApprovalInstanceModel.current_seq,
            ),
        )
        .where(
            ApprovalInstanceModel.status == APPROVAL_PENDING,
            ApprovalInstanceModel.is_deleted.is_(False),
            legacy_instance_filter(),
            ApprovalNodeModel.status == NODE_PENDING,
            ApprovalNodeModel.is_deleted.is_(False),
        )
        .order_by(ApprovalInstanceModel.submitted_at.asc(), ApprovalInstanceModel.id.asc())
    )
    if biz_type:
        stmt = stmt.where(ApprovalInstanceModel.biz_type == biz_type)
    matched = ApprovalNodeModel.assignee_id == operator.id
    if operator.role_codes:
        matched = or_(matched, ApprovalNodeModel.approver_role.in_(operator.role_codes))
    stmt = stmt.where(matched)

    rows = (await db.execute(stmt)).all()
    return [(row[0], row[1]) for row in rows]


async def _load_node(db: AsyncSession, *, instance_id: int, seq: int) -> ApprovalNodeModel | None:
    """按 `(instance_id, seq)` 取节点，不存在返回 None。"""
    stmt = select(ApprovalNodeModel).where(
        ApprovalNodeModel.instance_id == instance_id,
        ApprovalNodeModel.seq == seq,
        ApprovalNodeModel.is_deleted.is_(False),
    )
    return (await db.execute(stmt)).scalars().first()


async def _load_instance(db: AsyncSession, instance_id: int) -> ApprovalInstanceModel:
    """按主键取旧审批实例。"""
    stmt = select(ApprovalInstanceModel).where(
        ApprovalInstanceModel.id == instance_id,
        ApprovalInstanceModel.is_deleted.is_(False),
        legacy_instance_filter(),
    )
    instance = (await db.execute(stmt)).scalars().first()
    if instance is None:
        raise CustomException(msg="审批实例不存在", code=RET.NOT_FOUND.code)
    return instance


def legacy_instance_filter() -> ColumnElement[bool]:
    """旧审批无定义来源或运行任务；外键被清空的运行实例仍按运行数据识别。"""
    return and_(
        ApprovalInstanceModel.definition_id.is_(None),
        ApprovalInstanceModel.definition_version_id.is_(None),
        or_(ApprovalInstanceModel.definition_snapshot.is_(None), ApprovalInstanceModel.definition_snapshot == JSON.NULL),
        ~select(WorkflowTaskModel.id).where(WorkflowTaskModel.instance_id == ApprovalInstanceModel.id).exists(),
    )


def _check_operator(node: ApprovalNodeModel, operator: ApprovalOperator) -> None:
    """校验操作人有权处理该节点：指定审批人本人，或持有节点要求的业务角色。"""
    if node.assignee_id is not None and node.assignee_id == operator.id:
        return
    if node.approver_role and node.approver_role in operator.role_codes:
        return
    raise CustomException(msg="无权处理该审批节点", code=RET.FORBIDDEN.code)


async def _bump_instance(
    db: AsyncSession, instance: ApprovalInstanceModel, operator: ApprovalOperator, values: dict[str, Any]
) -> None:
    """推进实例状态：`WHERE version = :v` 乐观锁，更新失败即抛冲突（并发审批只有一个能成功）。"""
    version = instance.version
    result = await db.execute(
        update(ApprovalInstanceModel)
        .where(ApprovalInstanceModel.id == instance.id, ApprovalInstanceModel.version == version)
        .values(**values, version=version + 1, updated_id=operator.id)
        .execution_options(synchronize_session="evaluate")
    )
    if result.rowcount != 1:
        raise CustomException(msg="审批状态已被其他操作更新，请刷新后重试", code=RET.CONFLICT.code)


def _write_log(
    db: AsyncSession,
    *,
    instance_id: int,
    action: str,
    operator: ApprovalOperator,
    node_code: str | None,
    from_status: str | None,
    to_status: str | None,
    comment: str | None = None,
) -> None:
    """追加一条审批流水（调用方统一 flush，不在此处提交）。"""
    db.add(
        ApprovalLogModel(
            instance_id=instance_id,
            node_code=node_code,
            action=action,
            operator_id=operator.id,
            operator_name=operator.name,
            comment=comment,
            from_status=from_status,
            to_status=to_status,
            created_id=operator.id,
            updated_id=operator.id,
        )
    )

