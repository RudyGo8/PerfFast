"""P2.5 统一任务来源：把业务表与工作流引擎投影成同一组列。

设计参考（只借鉴，不引入依赖）：
- Flowable `TaskQuery` / `HistoricTaskInstanceQuery`：待办按「处理人 + 候选人」过滤，
  已办按历史任务/审批日志过滤，均支持按创建时间倒序分页；
- RuoYi-flowable 的待办列表：`taskAssignee` + 分页 + 历史活动时间轴；
- Camunda Task REST：`assignee` / `candidateGroup` / `businessKey` / `firstResult` /
  `maxResults` / `sorting` 的查询语义。

本模块只做**只读投影**：
- 业务模块（合约 / 指标变更 / 得分评审）状态由原服务推进，这里只按状态与参与人取数；
- 通用引擎（`biz_approval_*` / `biz_workflow_*`）直接读实例、节点、任务、日志；
- 不新增待办表，不复制状态机，不提供写操作。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from pydantic import ValidationError
from sqlalchemy import DateTime, Integer, String, and_, any_, case, cast, func, literal, or_, select, type_coerce
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef, WorkflowContext
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowDefinitionModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
)
from app.modules.perf.approval.workflow_constants import (
    ACTION_CONFIRM,
    ACTION_EDIT,
    ACTION_SIGN,
    EVENT_CC_SENT,
    INSTANCE_PENDING,
    INSTANCE_TERMINATED,
    NODE_STATUS_PENDING,
    NODE_STATUS_WAITING,
    TASK_PENDING,
)
from app.modules.perf.approval.workflow_identity import WorkflowPermissionChecker
from app.modules.perf.approval.workflow_registry import workflow_adapters
from app.modules.perf.approval.workflow_runtime import build_workflow_context
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    ACTION_SUBMIT,
    APPROVAL_APPROVED,
    APPROVAL_PENDING,
    APPROVAL_REJECTED,
    APPROVAL_WITHDRAWN,
    AUDIT_MODULE_REVIEW,
    MODULE_CONTRACT,
    NODE_CEO,
    NODE_COO,
    NODE_EMT,
    NODE_REVIEW,
    ROLE_CEO,
    ROLE_CONTRACT_PARTY_A,
    ROLE_COO,
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
    ROLE_EMT,
    ROLE_PRESIDENT_OFFICE_OPS,
)
from app.modules.perf.contract.contract_service import (
    ACTION_SIGN_A,
    ACTION_SIGN_B,
    ACTION_SIGN_REJECT_A,
    ACTION_SIGN_REJECT_B,
    NODE_SIGN,
    SIGN_BOTH,
    SIGN_INITIATED,
    SIGN_PARTY_B,
    SIGN_REJECTED,
    SIGN_UNSIGNED,
    STATUS_CEO_APPROVED,
    STATUS_DRAFT,
    STATUS_PENDING_CEO,
    STATUS_PENDING_COO,
    STATUS_PENDING_EMT,
    STATUS_PENDING_REVIEW,
    STATUS_REJECTED,
)
from app.modules.perf.contract.model import ContractApprovalModel, ContractModel
from app.modules.perf.index.change_service import index_change_read_conditions
from app.modules.perf.index.constants import (
    CHANGE_ACTIVE_STATUSES,
    CHANGE_CREATE,
    CHANGE_DELETE,
    CHANGE_UPDATE,
    ROUND_NAME,
    ROUND_ROLE,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_PENDING_OPS,
    STATUS_PENDING_WORKFLOW,
    STATUS_WITHDRAWN,
)
from app.modules.perf.index.model import IndexChangeModel
from app.modules.perf.org.scope import DEPT_GRANTED_ROLES, EffectiveIdentity, period_dept_scope_filter
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel, SelfEvalModel
from app.modules.system.user.model import UserModel

from .constants import (
    ACTION_LOCK_REASON,
    INBOX_ACTIONS_ENABLED,
    KIND_CC,
    KIND_DONE,
    KIND_INITIATED,
    KIND_TODO,
)
from .schema import (
    InboxActionSchema,
    InboxActiveNodeSchema,
    InboxItemSchema,
    InboxSummaryFieldSchema,
    InboxTimelineSchema,
)


# ==================== 公共结构 ====================
@dataclass(frozen=True, slots=True)
class StatusMeta:
    """状态展示元数据：只用于列表/轨迹展示，不参与状态推进。"""

    label: str
    node: str | None = None


@dataclass(frozen=True, slots=True)
class FlowMeta:
    """流程类型元数据。"""

    biz_type: str
    label: str
    detail_path: str | None
    statuses: Mapping[str, StatusMeta]


@dataclass(frozen=True, slots=True)
class InboxContext:
    """一次查询的可信上下文。"""

    auth: AuthSchema
    db: AsyncSession
    user_id: int
    role_codes: frozenset[str]
    runtime_identity: tuple[EffectiveIdentity, str] | None


@dataclass(frozen=True, slots=True)
class InboxDetailPayload:
    """来源侧的详情内容，由服务层与统一条目拼装。"""

    summary: list[InboxSummaryFieldSchema] = field(default_factory=list)
    active_nodes: list[InboxActiveNodeSchema] = field(default_factory=list)
    timeline: list[InboxTimelineSchema] = field(default_factory=list)
    actions: list[InboxActionSchema] = field(default_factory=list)
    definition_name: str | None = None


def _text(expr: Any) -> Any:
    return cast(expr, String())


def _int(expr: Any) -> Any:
    return cast(expr, Integer())


def item_select(
    *,
    biz_type: Any,
    biz_id: Any,
    title: Any,
    status: Any,
    submitted_at: Any,
    sort_time: Any,
    period_id: Any = None,
    dept_id: Any = None,
    dept_name: Any = None,
    submitter_id: Any = None,
    submitter_name: Any = None,
    acted_at: Any = None,
    round_no: Any = None,
    total_rounds: Any = None,
    instance_id: Any = None,
    task_id: Any = None,
    outbox_id: Any = None,
    node_label: Any = None,
) -> Select:
    """构造统一列；缺失列显式给出带类型的 NULL，保证 UNION ALL 类型一致。

    时间列**不做 CAST**：SQLite 的 `CAST(... AS DATETIME)` 会按数值亲和性把时间字符串
    转成数字，因此时间列直接取原始表达式，空值用 `literal(None, DateTime)` 标注类型。
    """

    def optional(expr: Any, type_: Any) -> Any:
        if expr is None:
            return literal(None, type_)
        if isinstance(type_, DateTime):
            return expr
        return cast(expr, type_)

    return select(
        _text(biz_type).label("biz_type"),
        _int(biz_id).label("biz_id"),
        optional(instance_id, Integer()).label("instance_id"),
        optional(task_id, Integer()).label("task_id"),
        optional(outbox_id, Integer()).label("outbox_id"),
        _text(title).label("title"),
        optional(period_id, Integer()).label("period_id"),
        optional(dept_id, Integer()).label("dept_id"),
        optional(dept_name, String()).label("dept_name"),
        _text(status).label("status"),
        optional(submitter_id, Integer()).label("submitter_id"),
        optional(submitter_name, String()).label("submitter_name"),
        optional(submitted_at, DateTime(timezone=True)).label("submitted_at"),
        optional(acted_at, DateTime(timezone=True)).label("acted_at"),
        optional(round_no, Integer()).label("round_no"),
        optional(total_rounds, Integer()).label("total_rounds"),
        optional(node_label, String()).label("node_label"),
        optional(sort_time, DateTime(timezone=True)).label("sort_time"),
    )


def _concat(*parts: Any) -> Any:
    """跨方言字符串拼接（PostgreSQL/SQLite 都渲染为 `||`）。"""
    result = parts[0]
    for part in parts[1:]:
        result = result + part
    return result


def _action(action: str, label: str) -> InboxActionSchema:
    """当前阶段统一不开放写操作；动作只作为前端按钮展示依据。"""
    return InboxActionSchema(
        action=action,
        label=label,
        enabled=INBOX_ACTIONS_ENABLED,
        reason=None if INBOX_ACTIONS_ENABLED else ACTION_LOCK_REASON,
    )


ACTION_LABELS: Final[dict[str, str]] = {
    "submit": "提交",
    "resubmit": "重新提交",
    "approve": "审批通过",
    "reject": "审批驳回",
    "sign": "签署",
    "initiate": "发起签约",
    "sign_initiate": "发起签约",
    "sign_b": "乙方签署",
    "sign_a": "甲方签署",
    "sign_reject_b": "乙方拒签",
    "sign_reject_a": "甲方拒签",
    "confirm": "确认",
    "edit": "编辑",
    "withdraw": "撤回",
    "cancel": "取消",
    "terminate": "终止",
    "cc": "抄送",
    "pending": "待处理",
}


def _action_label(action: str | None) -> str:
    return ACTION_LABELS.get(action or "", action or "")


def _fmt(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    return str(value)


def _role_label(role: str) -> str:
    return {
        ROLE_PRESIDENT_OFFICE_OPS: "总裁办运营",
        ROLE_EMT: "分管EMT",
        ROLE_COO: "COO",
        ROLE_CEO: "CEO",
        ROLE_DEPT_HEAD: "部门负责人",
        ROLE_CONTRACT_PARTY_A: "签约甲方",
    }.get(role, role)


# ==================== 经营合约审批 ====================
CONTRACT_STATUS_META: Final[dict[str, StatusMeta]] = {
    STATUS_DRAFT: StatusMeta("草稿", "目标制定"),
    STATUS_PENDING_REVIEW: StatusMeta("待初审", "总裁办运营初审"),
    STATUS_PENDING_EMT: StatusMeta("待分管EMT审批", "分管EMT审批"),
    STATUS_PENDING_COO: StatusMeta("待COO审批", "COO审批"),
    STATUS_PENDING_CEO: StatusMeta("待CEO审批", "CEO审批"),
    STATUS_CEO_APPROVED: StatusMeta("审批通过", "审批完成"),
    STATUS_REJECTED: StatusMeta("已驳回", "审批驳回"),
}

CONTRACT_TODO_STATUS_BY_ROLE: Final[dict[str, str]] = {
    ROLE_PRESIDENT_OFFICE_OPS: STATUS_PENDING_REVIEW,
    ROLE_EMT: STATUS_PENDING_EMT,
    ROLE_COO: STATUS_PENDING_COO,
    ROLE_CEO: STATUS_PENDING_CEO,
}

CONTRACT_NODE_ROLE: Final[dict[str, str]] = {
    STATUS_PENDING_REVIEW: ROLE_PRESIDENT_OFFICE_OPS,
    STATUS_PENDING_EMT: ROLE_EMT,
    STATUS_PENDING_COO: ROLE_COO,
    STATUS_PENDING_CEO: ROLE_CEO,
}


class ContractApprovalSource:
    """经营合约审批（`biz_contract.approval_status`，四级审批）。"""

    meta = FlowMeta(
        biz_type="contract",
        label="经营合约审批",
        detail_path="/contract/approval",
        statuses=CONTRACT_STATUS_META,
    )

    async def selects(self, ctx: InboxContext, kind: str, biz_id: int | None = None) -> list[Select]:
        if kind == KIND_TODO:
            statuses = [status for role, status in CONTRACT_TODO_STATUS_BY_ROLE.items() if role in ctx.role_codes]
            if not statuses:
                return []
            conditions: list[Any] = [
                ContractModel.is_deleted.is_(False),
                ContractModel.approval_status.in_(statuses),
                await period_dept_scope_filter(
                    ctx.auth, ctx.db, ContractModel.period_id, ContractModel.dept_id, MODULE_CONTRACT
                ),
            ]
            # 与 P2 EMT 任务同口径：EMT 只能看到自己分管部门的待审合约。
            if ROLE_EMT in ctx.role_codes:
                conditions.append(
                    or_(ContractModel.approval_status != STATUS_PENDING_EMT, ContractModel.emt_id == ctx.user_id)
                )
            if biz_id is not None:
                conditions.append(ContractModel.id == biz_id)
            return [
                item_select(
                    biz_type=literal("contract", String()),
                    biz_id=ContractModel.id,
                    title=_concat(ContractModel.dept_name, literal(" 经营合约目标制定", String())),
                    status=ContractModel.approval_status,
                    submitted_at=func.coalesce(ContractModel.submitted_time, ContractModel.created_time),
                    sort_time=func.coalesce(ContractModel.submitted_time, ContractModel.created_time),
                    period_id=ContractModel.period_id,
                    dept_id=ContractModel.dept_id,
                    dept_name=ContractModel.dept_name,
                    submitter_id=ContractModel.party_b_id,
                    submitter_name=ContractModel.party_b_name,
                    round_no=ContractModel.submit_count + 1,
                    total_rounds=literal(4, Integer()),
                ).where(*conditions)
            ]

        if kind == KIND_DONE:
            acted = (
                select(
                    ContractApprovalModel.contract_id.label("contract_id"),
                    func.max(ContractApprovalModel.operated_time).label("acted_at"),
                )
                .where(
                    ContractApprovalModel.operator_id == ctx.user_id,
                    ContractApprovalModel.action.in_((ACTION_APPROVE, ACTION_REJECT)),
                    ContractApprovalModel.is_deleted.is_(False),
                )
                .group_by(ContractApprovalModel.contract_id)
                .subquery()
            )
            conditions = [ContractModel.is_deleted.is_(False)]
            if biz_id is not None:
                conditions.append(ContractModel.id == biz_id)
            return [
                item_select(
                    biz_type=literal("contract", String()),
                    biz_id=ContractModel.id,
                    title=_concat(ContractModel.dept_name, literal(" 经营合约目标制定", String())),
                    status=ContractModel.approval_status,
                    submitted_at=func.coalesce(ContractModel.submitted_time, ContractModel.created_time),
                    sort_time=acted.c.acted_at,
                    acted_at=acted.c.acted_at,
                    period_id=ContractModel.period_id,
                    dept_id=ContractModel.dept_id,
                    dept_name=ContractModel.dept_name,
                    submitter_id=ContractModel.party_b_id,
                    submitter_name=ContractModel.party_b_name,
                    round_no=ContractModel.submit_count + 1,
                    total_rounds=literal(4, Integer()),
                )
                .join(acted, acted.c.contract_id == ContractModel.id)
                .where(*conditions)
            ]

        if kind == KIND_INITIATED:
            conditions = [
                ContractModel.is_deleted.is_(False),
                or_(
                    ContractModel.party_b_id == ctx.user_id,
                    ContractModel.created_id == ctx.user_id,
                ),
            ]
            if biz_id is not None:
                conditions.append(ContractModel.id == biz_id)
            return [
                item_select(
                    biz_type=literal("contract", String()),
                    biz_id=ContractModel.id,
                    title=_concat(ContractModel.dept_name, literal(" 经营合约目标制定", String())),
                    status=ContractModel.approval_status,
                    submitted_at=func.coalesce(ContractModel.submitted_time, ContractModel.created_time),
                    sort_time=func.coalesce(ContractModel.submitted_time, ContractModel.created_time),
                    period_id=ContractModel.period_id,
                    dept_id=ContractModel.dept_id,
                    dept_name=ContractModel.dept_name,
                    submitter_id=ContractModel.party_b_id,
                    submitter_name=ContractModel.party_b_name,
                    round_no=ContractModel.submit_count + 1,
                    total_rounds=literal(4, Integer()),
                ).where(*conditions)
            ]
        return []

    async def detail(self, ctx: InboxContext, biz_id: int) -> InboxDetailPayload:
        contract = await _contract_or_404(ctx, biz_id)
        return InboxDetailPayload(
            summary=_contract_summary(contract),
            active_nodes=_contract_active_nodes(contract),
            timeline=await _contract_timeline(ctx, contract),
            actions=self._actions(ctx, contract),
        )

    @staticmethod
    def _actions(ctx: InboxContext, contract: ContractModel) -> list[InboxActionSchema]:
        status = contract.approval_status
        required_role = CONTRACT_NODE_ROLE.get(status)
        if required_role is None or required_role not in ctx.role_codes:
            return []
        if status == STATUS_PENDING_EMT and contract.emt_id != ctx.user_id:
            return []
        return [_action("approve", "审批通过"), _action("reject", "审批驳回")]


# ==================== 经营合约签署 ====================
SIGN_STATUS_META: Final[dict[str, StatusMeta]] = {
    SIGN_UNSIGNED: StatusMeta("待发起签约", "审批完成"),
    SIGN_INITIATED: StatusMeta("待乙方签约", "乙方签署"),
    SIGN_PARTY_B: StatusMeta("待甲方签约", "甲方签署"),
    SIGN_BOTH: StatusMeta("已签约", "签约完成"),
    SIGN_REJECTED: StatusMeta("已拒签待处理", "运营修改"),
}


class ContractSignSource:
    """经营合约签署（`biz_contract.sign_status`，甲乙双签）。"""

    meta = FlowMeta(
        biz_type="contract_sign",
        label="经营合约签署",
        detail_path="/contract/pending-sign",
        statuses=SIGN_STATUS_META,
    )

    async def selects(self, ctx: InboxContext, kind: str, biz_id: int | None = None) -> list[Select]:
        if kind == KIND_TODO:
            matches: list[Any] = []
            if ROLE_DEPT_HEAD in ctx.role_codes:
                matches.append(
                    and_(ContractModel.sign_status == SIGN_INITIATED, ContractModel.party_b_id == ctx.user_id)
                )
            if ROLE_CONTRACT_PARTY_A in ctx.role_codes:
                matches.append(
                    and_(ContractModel.sign_status == SIGN_PARTY_B, ContractModel.party_a_id == ctx.user_id)
                )
            if ROLE_PRESIDENT_OFFICE_OPS in ctx.role_codes:
                matches.append(
                    and_(
                        ContractModel.approval_status == STATUS_CEO_APPROVED,
                        ContractModel.sign_status == SIGN_UNSIGNED,
                        ContractModel.archived_at.is_(None),
                    )
                )
                matches.append(ContractModel.sign_status == SIGN_REJECTED)
            if not matches:
                return []
            conditions: list[Any] = [
                ContractModel.is_deleted.is_(False),
                or_(*matches),
                await period_dept_scope_filter(
                    ctx.auth, ctx.db, ContractModel.period_id, ContractModel.dept_id, MODULE_CONTRACT
                ),
            ]
            if biz_id is not None:
                conditions.append(ContractModel.id == biz_id)
            return [
                item_select(
                    biz_type=literal("contract_sign", String()),
                    biz_id=ContractModel.id,
                    title=_concat(ContractModel.dept_name, literal(" 经营合约签署", String())),
                    status=ContractModel.sign_status,
                    submitted_at=func.coalesce(ContractModel.submitted_time, ContractModel.created_time),
                    sort_time=func.coalesce(ContractModel.submitted_time, ContractModel.created_time),
                    period_id=ContractModel.period_id,
                    dept_id=ContractModel.dept_id,
                    dept_name=ContractModel.dept_name,
                    submitter_id=ContractModel.party_b_id,
                    submitter_name=ContractModel.party_b_name,
                    round_no=literal(1, Integer()),
                    total_rounds=literal(1, Integer()),
                ).where(*conditions)
            ]

        if kind == KIND_DONE:
            acted = (
                select(
                    ContractApprovalModel.contract_id.label("contract_id"),
                    func.max(ContractApprovalModel.operated_time).label("acted_at"),
                )
                .where(
                    ContractApprovalModel.operator_id == ctx.user_id,
                    ContractApprovalModel.action.in_(
                        (ACTION_SIGN_B, ACTION_SIGN_A, ACTION_SIGN_REJECT_B, ACTION_SIGN_REJECT_A)
                    ),
                    ContractApprovalModel.is_deleted.is_(False),
                )
                .group_by(ContractApprovalModel.contract_id)
                .subquery()
            )
            conditions = [ContractModel.is_deleted.is_(False)]
            if biz_id is not None:
                conditions.append(ContractModel.id == biz_id)
            return [
                item_select(
                    biz_type=literal("contract_sign", String()),
                    biz_id=ContractModel.id,
                    title=_concat(ContractModel.dept_name, literal(" 经营合约签署", String())),
                    status=ContractModel.sign_status,
                    submitted_at=func.coalesce(ContractModel.submitted_time, ContractModel.created_time),
                    sort_time=acted.c.acted_at,
                    acted_at=acted.c.acted_at,
                    period_id=ContractModel.period_id,
                    dept_id=ContractModel.dept_id,
                    dept_name=ContractModel.dept_name,
                    submitter_id=ContractModel.party_b_id,
                    submitter_name=ContractModel.party_b_name,
                    round_no=literal(1, Integer()),
                    total_rounds=literal(1, Integer()),
                )
                .join(acted, acted.c.contract_id == ContractModel.id)
                .where(*conditions)
            ]
        return []

    async def detail(self, ctx: InboxContext, biz_id: int) -> InboxDetailPayload:
        contract = await _contract_or_404(ctx, biz_id)
        return InboxDetailPayload(
            summary=_contract_summary(contract),
            active_nodes=_contract_active_nodes(contract),
            timeline=await _contract_timeline(ctx, contract),
            actions=self._actions(ctx, contract),
        )

    @staticmethod
    def _actions(ctx: InboxContext, contract: ContractModel) -> list[InboxActionSchema]:
        if contract.approval_status == STATUS_CEO_APPROVED and contract.sign_status == SIGN_UNSIGNED:
            if ROLE_PRESIDENT_OFFICE_OPS in ctx.role_codes:
                return [_action("initiate", "发起签约")]
            return []
        if contract.sign_status == SIGN_REJECTED:
            if ROLE_PRESIDENT_OFFICE_OPS in ctx.role_codes:
                return [_action("edit", "待运营修改")]
            return []
        if contract.sign_status == SIGN_INITIATED:
            if ROLE_DEPT_HEAD in ctx.role_codes and contract.party_b_id == ctx.user_id:
                return [_action("sign", "确认签署（乙方）"), _action("reject", "拒签")]
            return []
        if contract.sign_status == SIGN_PARTY_B:
            if ROLE_CONTRACT_PARTY_A in ctx.role_codes and contract.party_a_id == ctx.user_id:
                return [_action("sign", "确认签署（甲方）"), _action("reject", "拒签")]
        return []


# ==================== 指标变更 / 收录审批 ====================
INDEX_STATUS_META: Final[dict[str, StatusMeta]] = {
    STATUS_PENDING: StatusMeta("待提交", "待确认指标"),
    STATUS_PENDING_OPS: StatusMeta("待总裁办运营审批", "总裁办运营审批"),
    STATUS_PENDING_EMT: StatusMeta("待分管EMT审批", "分管EMT审批"),
    STATUS_PENDING_COO: StatusMeta("待COO审批", "COO审批"),
    STATUS_PENDING_WORKFLOW: StatusMeta("审批中", "公共流程审批"),
    STATUS_APPROVED: StatusMeta("审批通过", "审批完成"),
    STATUS_REJECTED: StatusMeta("已驳回", "审批驳回"),
    STATUS_WITHDRAWN: StatusMeta("已撤回", "流程撤回"),
}

INDEX_TODO_STATUS_BY_ROLE: Final[dict[str, str]] = {
    ROLE_PRESIDENT_OFFICE_OPS: STATUS_PENDING_OPS,
    ROLE_EMT: STATUS_PENDING_EMT,
    ROLE_COO: STATUS_PENDING_COO,
}

INDEX_ROUND_FIELDS: Final[dict[int, tuple[str, str, str, str]]] = {
    1: ("ops", "ops_approver_name", "ops_approved_at", "ops_reject_reason"),
    2: ("emt", "emt_approver_name", "emt_approved_at", "emt_reject_reason"),
    3: ("coo", "coo_approver_name", "coo_approved_at", "coo_reject_reason"),
}

INDEX_CHANGE_TYPE_LABELS: Final[dict[str, str]] = {
    CHANGE_CREATE: "新增",
    CHANGE_UPDATE: "修改",
    CHANGE_DELETE: "删除",
}


class IndexChangeSource:
    """指标变更 / 待确认指标收录审批（三轮或单轮）。"""

    meta = FlowMeta(
        biz_type="index_change",
        label="指标变更审批",
        detail_path="/index/change-approval",
        statuses=INDEX_STATUS_META,
    )

    async def selects(self, ctx: InboxContext, kind: str, biz_id: int | None = None) -> list[Select]:
        if kind == KIND_TODO:
            statuses = [status for role, status in INDEX_TODO_STATUS_BY_ROLE.items() if role in ctx.role_codes]
            if not statuses:
                return []
            conditions: list[Any] = [
                IndexChangeModel.is_deleted.is_(False),
                IndexChangeModel.status.in_(statuses),
                *await index_change_read_conditions(ctx.auth, ctx.db),
            ]
            if biz_id is not None:
                conditions.append(IndexChangeModel.id == biz_id)
            return [self._select(conditions)]
        if kind == KIND_DONE:
            conditions = [
                IndexChangeModel.is_deleted.is_(False),
                or_(
                    IndexChangeModel.ops_approver_id == ctx.user_id,
                    IndexChangeModel.emt_approver_id == ctx.user_id,
                    IndexChangeModel.coo_approver_id == ctx.user_id,
                ),
            ]
            if biz_id is not None:
                conditions.append(IndexChangeModel.id == biz_id)
            # 取「我实际处理的那一轮」时间：ops/emt/coo 三列各自独立，不能用 coalesce
            # 否则第二轮审批人看到的会是第一轮的时间。
            acted_at = case(
                (
                    IndexChangeModel.emt_approver_id == ctx.user_id,
                    func.coalesce(IndexChangeModel.emt_approved_at, IndexChangeModel.updated_time),
                ),
                (
                    IndexChangeModel.coo_approver_id == ctx.user_id,
                    func.coalesce(IndexChangeModel.coo_approved_at, IndexChangeModel.updated_time),
                ),
                else_=func.coalesce(IndexChangeModel.ops_approved_at, IndexChangeModel.updated_time),
            )
            return [self._select(conditions, acted_at=acted_at)]
        if kind == KIND_INITIATED:
            conditions = [IndexChangeModel.is_deleted.is_(False), IndexChangeModel.applicant_id == ctx.user_id]
            if biz_id is not None:
                conditions.append(IndexChangeModel.id == biz_id)
            return [self._select(conditions)]
        return []

    @staticmethod
    def _select(conditions: list[Any], acted_at: Any = None) -> Select:
        submitted = func.coalesce(IndexChangeModel.applied_at, IndexChangeModel.created_time)
        return item_select(
            biz_type=literal("index_change", String()),
            biz_id=IndexChangeModel.id,
            title=_concat(
                literal("指标", String()),
                IndexChangeModel.change_type,
                literal("审批：", String()),
                func.coalesce(IndexChangeModel.index_name, literal("未命名指标", String())),
            ),
            status=IndexChangeModel.status,
            submitted_at=submitted,
            sort_time=acted_at if acted_at is not None else submitted,
            acted_at=acted_at,
            submitter_id=IndexChangeModel.applicant_id,
            submitter_name=IndexChangeModel.applicant_name,
            round_no=IndexChangeModel.current_round,
            total_rounds=IndexChangeModel.total_rounds,
        ).where(*conditions)

    async def detail(self, ctx: InboxContext, biz_id: int) -> InboxDetailPayload:
        row = await _index_change_or_404(ctx, biz_id)
        timeline: list[InboxTimelineSchema] = []
        active: list[InboxActiveNodeSchema] = []
        for round_no in range(1, max(row.total_rounds, row.current_round) + 1):
            node_key, name_field, at_field, reason_field = INDEX_ROUND_FIELDS[round_no]
            name = getattr(row, name_field)
            at = getattr(row, at_field)
            reason = getattr(row, reason_field)
            is_current = row.status in CHANGE_ACTIVE_STATUSES and row.current_round == round_no
            if not (name or at or reason or is_current):
                continue
            if reason:
                state = "rejected"
            elif at:
                state = "done"
            elif is_current:
                state = "current"
            else:
                continue
            timeline.append(
                InboxTimelineSchema(
                    round_no=round_no,
                    node_key=node_key,
                    node_name=ROUND_NAME[round_no],
                    action="reject" if reason else ("approve" if at else "pending"),
                    action_label="审批驳回" if reason else ("审批通过" if at else "待处理"),
                    operator_name=name,
                    comment=reason,
                    acted_at=at,
                    state=state,
                )
            )
            if is_current:
                active.append(
                    InboxActiveNodeSchema(
                        node_key=node_key,
                        node_name=ROUND_NAME[round_no],
                        node_type="APPROVAL",
                        status=NODE_STATUS_PENDING,
                        handlers=[_role_label(ROUND_ROLE[round_no])],
                    )
                )
        change_label = INDEX_CHANGE_TYPE_LABELS.get(row.change_type, row.change_type)
        summary = [
            InboxSummaryFieldSchema(label="指标名称", value=row.index_name or "—"),
            InboxSummaryFieldSchema(label="变更类型", value=change_label),
            InboxSummaryFieldSchema(label="来源", value="待确认指标收录" if row.is_pending_inclusion else "指标库变更"),
            InboxSummaryFieldSchema(label="申请责任部门", value=row.responsible_dept_name or "—"),
            InboxSummaryFieldSchema(label="指标创建人", value=row.index_creator_name or row.applicant_name or "—"),
            InboxSummaryFieldSchema(label="申请人", value=row.applicant_name or "—"),
            InboxSummaryFieldSchema(label="申请时间", value=_fmt(row.applied_at)),
            InboxSummaryFieldSchema(label="审批进度", value=f"{row.current_round}/{row.total_rounds}"),
        ]
        return InboxDetailPayload(
            summary=summary,
            active_nodes=active,
            timeline=timeline,
            actions=self._actions(ctx, row),
        )

    @staticmethod
    def _actions(ctx: InboxContext, row: IndexChangeModel) -> list[InboxActionSchema]:
        if row.status not in CHANGE_ACTIVE_STATUSES:
            return []
        required = ROUND_ROLE.get(row.current_round)
        if required is None or required not in ctx.role_codes:
            return []
        return [_action("approve", "审批通过"), _action("reject", "审批驳回")]


# ==================== 指标初审 ====================
INITIAL_REVIEW_STATUS_META: Final[dict[str, StatusMeta]] = {
    "submitted": StatusMeta("待初审", "总裁办运营初审"),
    "approved": StatusMeta("初审通过", "得分评审"),
    "rejected": StatusMeta("初审驳回", "自评重编"),
}


class InitialReviewSource:
    """指标初审（总裁办运营）：按「周期 + 部门」聚合待初审的自评。

    P7.3 起自评提交后没有流程实例，运营的待办只能从自评状态投影出来；
    这里只读，初审打分/通过/驳回仍走 `/perf/review/initial-review/*`。
    """

    meta = FlowMeta(
        biz_type="initial_review",
        label="经营合约指标初审",
        detail_path="/review/initial",
        statuses=INITIAL_REVIEW_STATUS_META,
    )

    async def selects(self, ctx: InboxContext, kind: str, biz_id: int | None = None) -> list[Select]:
        if kind == KIND_TODO:
            # 初审已接入公共流程（图 3.1.2）：待办由 WorkflowEngineSource 按流程任务投影，
            # 业务来源再按自评状态投影会与流程任务重复计数，因此这里不再产出待办。
            return []
        if kind == KIND_DONE:
            done = (
                select(
                    AuditLogModel.target_id.label("target_id"),
                    AuditLogModel.target_name.label("target_name"),
                    AuditLogModel.operation_type.label("operation_type"),
                    AuditLogModel.operated_time.label("operated_time"),
                )
                .where(
                    AuditLogModel.operation_module == AUDIT_MODULE_REVIEW,
                    AuditLogModel.target_type == "self_eval",
                    AuditLogModel.operation_type.in_((ACTION_APPROVE, ACTION_REJECT)),
                    AuditLogModel.operator_id == ctx.user_id,
                    AuditLogModel.is_deleted.is_(False),
                )
                .subquery()
            )
            return [
                item_select(
                    biz_type=literal("initial_review", String()),
                    biz_id=cast(done.c.target_id, Integer()),
                    title=done.c.target_name,
                    status=done.c.operation_type,
                    submitted_at=done.c.operated_time,
                    sort_time=done.c.operated_time,
                    acted_at=done.c.operated_time,
                ).select_from(done)
            ]
        return []

    async def detail(self, ctx: InboxContext, biz_id: int) -> InboxDetailPayload:
        if ROLE_PRESIDENT_OFFICE_OPS not in ctx.role_codes:
            raise CustomException(msg="无权查看该初审任务", code=RET.FORBIDDEN.code)
        rows = (
            await ctx.db.execute(
                select(SelfEvalModel)
                .where(
                    SelfEvalModel.dept_id == biz_id,
                    SelfEvalModel.status == "submitted",
                    SelfEvalModel.is_deleted.is_(False),
                )
                .order_by(SelfEvalModel.period_id.asc(), SelfEvalModel.sort_order.asc())
            )
        ).scalars().all()
        if not rows:
            raise CustomException(msg="待初审记录不存在", code=RET.NOT_FOUND.code)
        period_codes = dict(
            (
                await ctx.db.execute(
                    select(PeriodModel.id, PeriodModel.period_code).where(
                        PeriodModel.id.in_({row.period_id for row in rows})
                    )
                )
            ).all()
        )
        logs = (
            await ctx.db.execute(
                select(AuditLogModel)
                .where(
                    AuditLogModel.operation_module == AUDIT_MODULE_REVIEW,
                    AuditLogModel.target_type == "self_eval",
                    AuditLogModel.target_id == str(biz_id),
                    AuditLogModel.is_deleted.is_(False),
                )
                .order_by(AuditLogModel.operated_time.asc(), AuditLogModel.id.asc())
                .limit(100)
            )
        ).scalars().all()
        action_labels = {
            ACTION_SUBMIT: ("submit", "提交自评"),
            ACTION_APPROVE: ("approve", "初审通过"),
            ACTION_REJECT: ("reject", "初审驳回"),
        }
        timeline = [
            InboxTimelineSchema(
                round_no=1,
                node_key="review",
                node_name="总裁办运营初审",
                action=action_labels.get(log.operation_type, (log.operation_type, log.operation_type))[0],
                action_label=action_labels.get(log.operation_type, (log.operation_type, log.operation_type))[1],
                operator_id=log.operator_id,
                operator_name=log.operator_name,
                comment=log.change_summary,
                acted_at=log.operated_time,
                state="rejected" if log.operation_type == ACTION_REJECT else "done",
            )
            for log in logs
        ]
        summary = [
            InboxSummaryFieldSchema(label="考核部门", value=rows[0].dept_name or "—"),
            InboxSummaryFieldSchema(
                label="考核周期", value="、".join(sorted(period_codes.get(row.period_id, "—") for row in rows)) or "—"
            ),
            InboxSummaryFieldSchema(label="待初审指标数", value=str(len(rows))),
            InboxSummaryFieldSchema(
                label="权重合计", value=str(sum(row.weight for row in rows))
            ),
            InboxSummaryFieldSchema(label="最近提交", value=_fmt(max((row.submitted_at for row in rows if row.submitted_at), default=None))),
        ]
        return InboxDetailPayload(
            summary=summary,
            active_nodes=[
                InboxActiveNodeSchema(node_key="review", node_name="总裁办运营初审", status=NODE_STATUS_PENDING)
            ],
            timeline=timeline,
            actions=[_action("approve", "初审通过"), _action("reject", "初审驳回")],
        )


# ==================== 得分评审 ====================
REVIEW_STATUS_META: Final[dict[str, StatusMeta]] = {
    "pending_emt": StatusMeta("待分管EMT评审", "分管EMT评审"),
    "pending_coo": StatusMeta("待COO评审", "COO评审"),
    "finalized": StatusMeta("评审完成", "评审完成"),
    "rejected": StatusMeta("已驳回", "评审驳回"),
}

REVIEW_TODO_STATUS_BY_ROLE: Final[dict[str, str]] = {
    ROLE_EMT: "pending_emt",
    ROLE_COO: "pending_coo",
}


class ScoreReviewSource:
    """经营合约得分评审（EMT → COO 两级）。"""

    meta = FlowMeta(
        biz_type="review",
        label="经营合约得分评审",
        detail_path="/review/score",
        statuses=REVIEW_STATUS_META,
    )

    async def selects(self, ctx: InboxContext, kind: str, biz_id: int | None = None) -> list[Select]:
        if kind == KIND_TODO:
            statuses = [status for role, status in REVIEW_TODO_STATUS_BY_ROLE.items() if role in ctx.role_codes]
            if not statuses:
                return []
            conditions: list[Any] = [
                ScoreReviewModel.is_deleted.is_(False),
                ScoreReviewModel.status.in_(statuses),
                await period_dept_scope_filter(
                    ctx.auth, ctx.db, ScoreReviewModel.period_id, ScoreReviewModel.dept_id
                ),
            ]
            if biz_id is not None:
                conditions.append(ScoreReviewModel.id == biz_id)
            return [self._select(conditions)]
        if kind == KIND_DONE:
            emt_reviewer = ScoreReviewModel.emt_reviewer_id == ctx.user_id
            coo_reviewer = ScoreReviewModel.coo_reviewer_id == ctx.user_id
            review_time = case(
                (coo_reviewer, func.coalesce(ScoreReviewModel.coo_reviewed_at, ScoreReviewModel.updated_time)),
                (emt_reviewer, func.coalesce(ScoreReviewModel.emt_reviewed_at, ScoreReviewModel.updated_time)),
            )
            audit = (
                select(AuditLogModel.target_id, func.max(AuditLogModel.operated_time).label("acted_at"))
                .where(
                    AuditLogModel.target_type == "score_review",
                    AuditLogModel.operation_type.in_((ACTION_APPROVE, ACTION_REJECT)),
                    AuditLogModel.operator_id == ctx.user_id,
                    AuditLogModel.is_deleted.is_(False),
                )
                .group_by(AuditLogModel.target_id)
                .subquery()
            )
            conditions = [
                ScoreReviewModel.is_deleted.is_(False),
                or_(emt_reviewer, coo_reviewer, audit.c.target_id.is_not(None)),
            ]
            if biz_id is not None:
                conditions.append(ScoreReviewModel.id == biz_id)
            acted_at = case(
                (audit.c.acted_at > review_time, audit.c.acted_at),
                else_=func.coalesce(review_time, audit.c.acted_at),
            )
            return [
                self._select(conditions, acted_at=acted_at)
                .outerjoin(audit, audit.c.target_id == cast(ScoreReviewModel.id, String()))
            ]
        return []

    @staticmethod
    def _select(conditions: list[Any], acted_at: Any = None) -> Select:
        submitted = ScoreReviewModel.created_time
        return item_select(
            biz_type=literal("review", String()),
            biz_id=ScoreReviewModel.id,
            title=_concat(ScoreReviewModel.dept_name, literal(" 经营合约得分评审", String())),
            status=ScoreReviewModel.status,
            submitted_at=submitted,
            sort_time=acted_at if acted_at is not None else submitted,
            acted_at=acted_at,
            period_id=ScoreReviewModel.period_id,
            dept_id=ScoreReviewModel.dept_id,
            dept_name=ScoreReviewModel.dept_name,
            round_no=literal(1, Integer()),
            total_rounds=literal(2, Integer()),
        ).where(*conditions)

    async def detail(self, ctx: InboxContext, biz_id: int) -> InboxDetailPayload:
        row = await _score_review_or_404(ctx, biz_id)
        timeline = await _review_timeline(ctx, row)
        active: list[InboxActiveNodeSchema] = []
        if row.status == "pending_emt":
            active.append(InboxActiveNodeSchema(node_key="emt", node_name="分管EMT评审", status=NODE_STATUS_PENDING))
        elif row.status == "pending_coo":
            active.append(InboxActiveNodeSchema(node_key="coo", node_name="COO评审", status=NODE_STATUS_PENDING))
        summary = [
            InboxSummaryFieldSchema(label="考核部门", value=row.dept_name or "—"),
            InboxSummaryFieldSchema(label="总分", value=str(row.total_score)),
            InboxSummaryFieldSchema(label="不含团队管理得分", value=str(row.no_team_score)),
            InboxSummaryFieldSchema(label="EMT评分", value=str(row.emt_score) if row.emt_score is not None else "—"),
            InboxSummaryFieldSchema(label="COO评分", value=str(row.coo_score) if row.coo_score is not None else "—"),
            InboxSummaryFieldSchema(
                label="当前阶段", value=REVIEW_STATUS_META.get(row.status, StatusMeta(row.status)).label
            ),
        ]
        return InboxDetailPayload(
            summary=summary,
            active_nodes=active,
            timeline=timeline,
            actions=self._actions(ctx, row),
        )

    @staticmethod
    def _actions(ctx: InboxContext, row: ScoreReviewModel) -> list[InboxActionSchema]:
        if row.status == "pending_emt" and ROLE_EMT in ctx.role_codes:
            return [_action("approve", "评审通过"), _action("reject", "评审驳回")]
        if row.status == "pending_coo" and ROLE_COO in ctx.role_codes:
            return [_action("approve", "评审通过"), _action("reject", "评审驳回")]
        return []


# ==================== 组织绩效汇总核定 ====================
SUMMARY_STATUS_META: Final[dict[str, StatusMeta]] = {
    "calculating": StatusMeta("待 COO/CEO 核定", "组织绩效核定"),
    "coo_reviewed": StatusMeta("COO 已核定", "CEO 核定"),
    "ceo_reviewed": StatusMeta("CEO 已核定", "归档"),
    "calibrated": StatusMeta("历史核定结果", "归档"),
    "archived": StatusMeta("已归档", "归档完成"),
}


class PerformanceSummarySource:
    """组织绩效汇总的 COO/CEO 核定待办（只读投影，确认动作仍在汇总页执行）。

    P2.2 流程引擎负责有明确单据的审批链；汇总核定是「整周期结果确认」，
    按业务流程图 COO/CEO 并行、双方都通过才归档，P10 统一接入流程节点前
    先以统一待办展示同一套状态，避免再造一套提醒。
    """

    meta = FlowMeta(
        biz_type="perf_summary",
        label="组织绩效汇总核定",
        detail_path="/review/summary",
        statuses=SUMMARY_STATUS_META,
    )

    async def selects(self, ctx: InboxContext, kind: str, biz_id: int | None = None) -> list[Select]:
        if kind == KIND_TODO:
            statuses: list[str] = []
            if ROLE_COO in ctx.role_codes:
                # CEO 可先核定，此时状态为 ceo_reviewed 但 COO 仍未确认
                statuses.extend(["calculating", "ceo_reviewed"])
            if ROLE_CEO in ctx.role_codes:
                statuses.extend(["calculating", "coo_reviewed"])
            if not statuses:
                return []
            conditions: list[Any] = [
                PerfSummaryModel.is_deleted.is_(False),
                PerfSummaryModel.status.in_(tuple(set(statuses))),
                await period_dept_scope_filter(
                    ctx.auth, ctx.db, PerfSummaryModel.period_id, PerfSummaryModel.dept_id
                ),
            ]
            # 各自只看到「自己尚未确认」的结果
            if ROLE_COO in ctx.role_codes and ROLE_CEO not in ctx.role_codes:
                conditions.append(PerfSummaryModel.coo_reviewed_at.is_(None))
            elif ROLE_CEO in ctx.role_codes and ROLE_COO not in ctx.role_codes:
                conditions.append(PerfSummaryModel.ceo_reviewed_at.is_(None))
            else:
                conditions.append(
                    or_(PerfSummaryModel.coo_reviewed_at.is_(None), PerfSummaryModel.ceo_reviewed_at.is_(None))
                )
            if biz_id is not None:
                conditions.append(PerfSummaryModel.id == biz_id)
            return [self._select(conditions)]

        if kind == KIND_DONE:
            coo_reviewer = PerfSummaryModel.coo_reviewer_id == ctx.user_id
            ceo_reviewer = PerfSummaryModel.ceo_reviewer_id == ctx.user_id
            acted_at = case(
                (ceo_reviewer, func.coalesce(PerfSummaryModel.ceo_reviewed_at, PerfSummaryModel.updated_time)),
                else_=func.coalesce(PerfSummaryModel.coo_reviewed_at, PerfSummaryModel.updated_time),
            )
            conditions = [
                PerfSummaryModel.is_deleted.is_(False),
                or_(coo_reviewer, ceo_reviewer),
            ]
            if biz_id is not None:
                conditions.append(PerfSummaryModel.id == biz_id)
            return [self._select(conditions, acted_at=acted_at)]
        return []

    @staticmethod
    def _select(conditions: list[Any], acted_at: Any = None) -> Select:
        return item_select(
            biz_type=literal("perf_summary", String()),
            biz_id=PerfSummaryModel.id,
            title=_concat(PerfSummaryModel.dept_name, literal(" 组织绩效核定", String())),
            status=PerfSummaryModel.status,
            submitted_at=PerfSummaryModel.updated_time,
            sort_time=acted_at if acted_at is not None else PerfSummaryModel.updated_time,
            acted_at=acted_at,
            period_id=PerfSummaryModel.period_id,
            dept_id=PerfSummaryModel.dept_id,
            dept_name=PerfSummaryModel.dept_name,
            round_no=literal(1, Integer()),
            total_rounds=literal(2, Integer()),
        ).where(*conditions)

    async def detail(self, ctx: InboxContext, biz_id: int) -> InboxDetailPayload:
        row = await ctx.db.scalar(
            select(PerfSummaryModel).where(
                PerfSummaryModel.id == biz_id,
                PerfSummaryModel.is_deleted.is_(False),  # noqa: E712
            )
        )
        if row is None:
            raise CustomException(msg="绩效汇总记录不存在", code=RET.NOT_FOUND.code)
        period_code = await ctx.db.scalar(select(PeriodModel.period_code).where(PeriodModel.id == row.period_id))
        active: list[InboxActiveNodeSchema] = []
        if row.status in ("calculating", "coo_reviewed", "ceo_reviewed") and row.coo_reviewed_at is None:
            active.append(InboxActiveNodeSchema(node_key="coo", node_name="COO 核定", status=NODE_STATUS_PENDING))
        if row.status in ("calculating", "coo_reviewed") and row.ceo_reviewed_at is None:
            active.append(InboxActiveNodeSchema(node_key="ceo", node_name="CEO 核定", status=NODE_STATUS_PENDING))
        summary = [
            InboxSummaryFieldSchema(label="考核周期", value=period_code or "—"),
            InboxSummaryFieldSchema(label="考核部门", value=row.dept_name or "—"),
            InboxSummaryFieldSchema(label="经营合约初评最终分", value=str(row.contract_final_score)),
            InboxSummaryFieldSchema(label="综合得分", value=str(row.comprehensive_score)),
            InboxSummaryFieldSchema(
                label="最终组织绩效得分",
                value=str(row.final_score) if row.final_score is not None else "—",
            ),
            InboxSummaryFieldSchema(label="PBC 结果", value=row.pbc_grade or "—"),
            InboxSummaryFieldSchema(
                label="当前状态", value=SUMMARY_STATUS_META.get(row.status, StatusMeta(row.status)).label
            ),
        ]
        return InboxDetailPayload(summary=summary, active_nodes=active, actions=self._actions(ctx, row))

    @staticmethod
    def _actions(ctx: InboxContext, row: PerfSummaryModel) -> list[InboxActionSchema]:
        if row.status in ("calculating", "coo_reviewed", "ceo_reviewed") and ROLE_COO in ctx.role_codes and row.coo_reviewed_at is None:
            return [_action("confirm", "COO 核定")]
        if row.status in ("calculating", "coo_reviewed") and ROLE_CEO in ctx.role_codes and row.ceo_reviewed_at is None:
            return [_action("confirm", "CEO 核定")]
        return []


# ==================== 公共引擎 ====================
ENGINE_STATUS_META: Final[dict[str, StatusMeta]] = {
    APPROVAL_PENDING: StatusMeta("进行中"),
    APPROVAL_APPROVED: StatusMeta("已通过"),
    APPROVAL_REJECTED: StatusMeta("已驳回"),
    APPROVAL_WITHDRAWN: StatusMeta("已撤回"),
    INSTANCE_TERMINATED: StatusMeta("已终止"),
}


class WorkflowEngineSource:
    """投影线性审批节点、运行任务和流程实例。"""

    async def selects(
        self, ctx: InboxContext, kind: str, *, biz_type: str | None = None,
        biz_id: int | None = None, instance_id: int | None = None,
    ) -> list[Select]:
        if kind == KIND_TODO:
            return [self._legacy_todo(ctx), await self._runtime_todo(
                ctx, biz_type=biz_type, biz_id=biz_id, instance_id=instance_id,
            )]
        if kind == KIND_DONE:
            return [self._done(ctx)]
        if kind == KIND_INITIATED:
            return [self._instance_select().where(ApprovalInstanceModel.submitter_id == ctx.user_id)]
        if kind == KIND_CC:
            return [self._cc(ctx)]
        return []

    def _legacy_todo(self, ctx: InboxContext) -> Select:
        matched = ApprovalNodeModel.assignee_id == ctx.user_id
        if ctx.role_codes:
            matched = or_(matched, ApprovalNodeModel.approver_role.in_(ctx.role_codes))
        return (
            self._instance_select(node_label=func.coalesce(ApprovalNodeModel.node_name, ApprovalNodeModel.node_code))
            .join(
                ApprovalNodeModel,
                and_(
                    ApprovalNodeModel.instance_id == ApprovalInstanceModel.id,
                    ApprovalNodeModel.seq == ApprovalInstanceModel.current_seq,
                ),
            )
            .where(
                ApprovalInstanceModel.status == APPROVAL_PENDING,
                ~self._has_runtime_definition(),
                ~select(WorkflowTaskModel.id)
                .where(WorkflowTaskModel.instance_id == ApprovalInstanceModel.id)
                .exists(),
                ApprovalNodeModel.status == NODE_STATUS_PENDING,
                ApprovalNodeModel.is_deleted.is_(False),
                matched,
            )
        )

    @staticmethod
    def _has_runtime_definition() -> Any:
        return or_(
            ApprovalInstanceModel.definition_id.is_not(None),
            ApprovalInstanceModel.definition_version_id.is_not(None),
            ApprovalInstanceModel.definition_snapshot.is_not(None),
        )

    async def _runtime_todo(
        self, ctx: InboxContext, *, biz_type: str | None = None, biz_id: int | None = None,
        instance_id: int | None = None,
    ) -> Select:
        task = WorkflowTaskModel
        if ctx.runtime_identity is None:
            # 兼容早期无定义版本的任务数据。正式运行实例要求有效的会话身份。
            matched = and_(
                ~self._has_runtime_definition(),
                ctx.auth.identity is None,
                or_(task.assignee_id == ctx.user_id,
                    and_(task.assignee_id.is_(None), task.assignee_role.in_(ctx.role_codes))),
            )
        else:
            identity, duty = ctx.runtime_identity
            direct = and_(task.assignee_id == ctx.user_id, or_(
                self._has_runtime_definition(), task.assignee_role.is_(None), task.assignee_role == duty,
            ))
            # 部门范围只约束「按职责领取」的任务；流程明确指派给本人的任务，
            # 不能再被周期部门授权过滤掉，否则审批人看不到自己的待办。
            by_role = and_(task.assignee_id.is_(None), task.candidate_key == f"role:{duty}")
            if identity.dept_id is not None:
                by_role = and_(by_role, ApprovalInstanceModel.dept_id == identity.dept_id)
            if duty in DEPT_GRANTED_ROLES:
                by_role = and_(by_role, await period_dept_scope_filter(
                    ctx.auth, ctx.db, ApprovalInstanceModel.period_id, ApprovalInstanceModel.dept_id,
                ))
            matched = or_(direct, by_role)
        pending = (
            self._instance_select(
                task_id=WorkflowTaskModel.id,
                node_label=func.coalesce(ApprovalNodeModel.node_name, ApprovalNodeModel.node_code),
            )
            .join(WorkflowTaskModel, WorkflowTaskModel.instance_id == ApprovalInstanceModel.id)
            .join(
                ApprovalNodeModel,
                and_(
                    ApprovalNodeModel.id == WorkflowTaskModel.node_id,
                    ApprovalNodeModel.instance_id == ApprovalInstanceModel.id,
                    ApprovalNodeModel.round == WorkflowTaskModel.round,
                ),
            )
            .where(
                ApprovalInstanceModel.status == INSTANCE_PENDING,
                ApprovalNodeModel.status == NODE_STATUS_PENDING,
                ApprovalNodeModel.is_deleted.is_(False),
                WorkflowTaskModel.status == TASK_PENDING,
                WorkflowTaskModel.round == ApprovalInstanceModel.round,
                WorkflowTaskModel.is_deleted.is_(False),
                matched,
            )
        )

        if biz_type:
            pending = pending.where(ApprovalInstanceModel.biz_type == biz_type)
        if biz_id is not None:
            pending = pending.where(ApprovalInstanceModel.biz_id == biz_id)
        if instance_id is not None:
            pending = pending.where(ApprovalInstanceModel.id == instance_id)
        if ctx.runtime_identity is None:
            return pending

        defined = self._has_runtime_definition()
        live_task_ids = await self._live_runtime_tasks(ctx, pending.where(defined), ctx.runtime_identity[1])
        if ctx.db.get_bind().dialect.name == "postgresql":
            matches_live_task = task.id == any_(literal(live_task_ids, ARRAY(Integer())))
        else:
            matches_live_task = task.id.in_(live_task_ids)
        return pending.where(or_(~defined, matches_live_task))

    @staticmethod
    async def _live_runtime_tasks(ctx: InboxContext, pending: Select, duty: str) -> list[int]:
        """重新解析 SQL 初筛命中的候选人；校验结果先于最终计数与分页。"""
        candidates = (
            await ctx.db.execute(pending.with_only_columns(
                WorkflowTaskModel.id, ApprovalNodeModel.node_key, ApprovalInstanceModel,
                maintain_column_froms=True,
            ))
        ).all()
        checker = WorkflowPermissionChecker(ctx.auth)
        operator = PersonRef(user_id=ctx.user_id)
        definitions: dict[int, WorkflowDefinitionDocument | None] = {}
        contexts: dict[int, WorkflowContext] = {}
        visible: list[int] = []
        for task_id, node_key, instance in candidates:
            if instance.id not in definitions:
                try:
                    definitions[instance.id] = WorkflowDefinitionDocument.model_validate(instance.definition_snapshot)
                except ValidationError:
                    definitions[instance.id] = None
            document = definitions[instance.id]
            node = next((node for node in document.nodes if node.key == node_key), None) if document else None
            if node is None or node.handler is None:
                continue
            adapter = workflow_adapters.get(instance.biz_type)
            try:
                if instance.id not in contexts:
                    if adapter is not None:
                        contexts[instance.id] = await build_workflow_context(ctx.db, adapter, instance)
                    else:
                        # 适配器缺席时，仅使用仓库通用的、已落库的流程字段解析候选人。
                        contexts[instance.id] = WorkflowContext(
                            biz_type=instance.biz_type, biz_id=instance.biz_id,
                            period_id=instance.period_id, dept_id=instance.dept_id,
                            submitter=PersonRef(user_id=instance.submitter_id),
                        )
                context = contexts[instance.id]
                if duty == ROLE_EDITOR:
                    # 模块和字段权限由适配器确定，编辑者必须能执行节点的编辑操作。
                    allowed = adapter is not None and await checker.check(
                        ctx.db, operator=operator, node=node, action=ACTION_EDIT, context=context,
                    )
                else:
                    people = await checker.resolver.resolve(ctx.db, node.handler, context)
                    allowed = any(
                        person.user_id == ctx.user_id and (person.role_code is None or person.role_code == duty)
                        for person in people
                    )
            except CustomException:
                continue
            if allowed:
                visible.append(task_id)
        return visible

    def _done(self, ctx: InboxContext) -> Select:
        acted = (
            select(
                ApprovalLogModel.instance_id,
                func.max(ApprovalLogModel.created_time).label("acted_at"),
            )
            .where(
                ApprovalLogModel.operator_id == ctx.user_id,
                ApprovalLogModel.action.in_((ACTION_APPROVE, ACTION_REJECT, ACTION_SIGN, ACTION_CONFIRM)),
                ApprovalLogModel.is_deleted.is_(False),
            )
            .group_by(ApprovalLogModel.instance_id)
            .subquery()
        )
        return self._instance_select(acted_at=acted.c.acted_at, sort_time=acted.c.acted_at).join(
            acted, acted.c.instance_id == ApprovalInstanceModel.id
        )

    def _cc(self, ctx: InboxContext) -> Select:
        outbox = WorkflowOutboxModel
        received_at = func.coalesce(outbox.created_time, ApprovalInstanceModel.submitted_at)
        return (
            self._instance_select(
                status=literal(KIND_CC),
                submitted_at=received_at,
                sort_time=received_at,
                node_label=outbox.payload["node_key"].as_string(),
                outbox_id=outbox.id,
            )
            .join(outbox, outbox.aggregate_id == cast(ApprovalInstanceModel.id, String()))
            .where(
                outbox.aggregate_type == "instance",
                outbox.event_type == EVENT_CC_SENT,
                outbox.is_deleted.is_(False),
                _cc_recipient_filter(ctx),
            )
        )

    @staticmethod
    def _instance_select(
        *, node_label: Any = None, acted_at: Any = None, sort_time: Any = None,
        submitted_at: Any = None, status: Any = None, task_id: Any = None, outbox_id: Any = None,
    ) -> Select:
        submitted = ApprovalInstanceModel.submitted_at if submitted_at is None else submitted_at
        return item_select(
            biz_type=ApprovalInstanceModel.biz_type,
            biz_id=ApprovalInstanceModel.biz_id,
            title=func.coalesce(
                func.nullif(ApprovalInstanceModel.biz_title, ""),
                _concat(ApprovalInstanceModel.biz_type, literal("#"), _text(ApprovalInstanceModel.biz_id)),
            ),
            status=ApprovalInstanceModel.status if status is None else status,
            submitted_at=submitted,
            sort_time=sort_time if sort_time is not None else submitted,
            acted_at=acted_at,
            period_id=ApprovalInstanceModel.period_id,
            dept_id=ApprovalInstanceModel.dept_id,
            submitter_id=ApprovalInstanceModel.submitter_id,
            round_no=ApprovalInstanceModel.round,
            # total_nodes 是节点总数，不是审批轮次；引擎实例没有固定轮次上限，
            # 直接留空，避免待办列表把 6 个节点显示成「第 1/6 轮」。
            total_rounds=None,
            instance_id=ApprovalInstanceModel.id,
            node_label=node_label,
            task_id=task_id,
            outbox_id=outbox_id,
        ).select_from(ApprovalInstanceModel).where(ApprovalInstanceModel.is_deleted.is_(False))

    async def detail(
        self,
        ctx: InboxContext,
        *,
        biz_type: str,
        biz_id: int,
        instance_id: int | None = None,
    ) -> tuple[InboxItemSchema, InboxDetailPayload]:
        instance = await self._load_instance(ctx, biz_type=biz_type, biz_id=biz_id, instance_id=instance_id)
        nodes = (
            await ctx.db.execute(
                select(ApprovalNodeModel)
                .where(
                    ApprovalNodeModel.instance_id == instance.id,
                    ApprovalNodeModel.is_deleted.is_(False),
                )
                .order_by(ApprovalNodeModel.id.asc())
            )
        ).scalars().all()
        tasks = (
            await ctx.db.execute(
                select(WorkflowTaskModel)
                .where(
                    WorkflowTaskModel.instance_id == instance.id,
                    WorkflowTaskModel.is_deleted.is_(False),
                )
                .order_by(WorkflowTaskModel.id.asc())
            )
        ).scalars().all()
        logs = (
            await ctx.db.execute(
                select(ApprovalLogModel)
                .where(
                    ApprovalLogModel.instance_id == instance.id,
                    ApprovalLogModel.is_deleted.is_(False),
                )
                .order_by(ApprovalLogModel.id.asc())
            )
        ).scalars().all()
        runtime = bool(instance.definition_id or instance.definition_version_id or instance.definition_snapshot or tasks)
        active_nodes = [
            node for node in nodes
            if instance.status == INSTANCE_PENDING
            and (
                (runtime and node.round == instance.round and node.status in (NODE_STATUS_WAITING, NODE_STATUS_PENDING))
                or (not runtime and node.seq == instance.current_seq and node.status == NODE_STATUS_PENDING)
            )
        ]
        handler_names = await self._handler_names(ctx, active_nodes)
        node_names = {
            (node.node_key or node.node_code): (node.node_name or node.node_code) for node in nodes
        }
        submitter_name = None
        if instance.submitter_id:
            submitter_name = (
                await ctx.db.execute(select(UserModel.name).where(UserModel.id == instance.submitter_id))
            ).scalar_one_or_none()
        active = [
            InboxActiveNodeSchema(
                node_key=node.node_key,
                node_name=node.node_name or node.node_code,
                node_type=node.node_type,
                approve_mode=node.approve_mode,
                status=node.status,
                branch_key=node.branch_key or None,
                entered_at=node.entered_at,
                handlers=handler_names.get(node.id, []),
            )
            for node in active_nodes
        ]
        timeline = []
        for log in logs:
            node_key = log.to_node_key or log.node_code or log.from_node_key
            timeline.append(
                InboxTimelineSchema(
                    round_no=log.round,
                    node_key=node_key,
                    node_name=node_names.get(node_key or "", node_key),
                    action=log.action,
                    action_label=_action_label(log.action),
                    operator_id=log.operator_id,
                    operator_name=log.operator_name,
                    comment=log.comment,
                    acted_at=log.created_time,
                    state="rejected" if log.action == ACTION_REJECT else "done",
                )
            )
        eligible_node_ids: set[int] = set()
        if runtime and active_nodes:
            pending = await self._runtime_todo(ctx, instance_id=instance.id)
            eligible_task_ids = {row.task_id for row in await ctx.db.execute(pending)}
            eligible_node_ids = {task.node_id for task in tasks if task.id in eligible_task_ids}
        actions = self._actions(active_nodes, eligible_node_ids)
        definition_name = await self._definition_name(ctx, instance.definition_id)
        source = get_business_source(instance.biz_type)
        item = InboxItemSchema(
            key=f"instance:{instance.id}",
            biz_type=instance.biz_type,
            biz_type_label=source.meta.label if source is not None else instance.biz_type,
            biz_id=instance.biz_id,
            instance_id=instance.id,
            title=instance.biz_title or f"{instance.biz_type}#{instance.biz_id}",
            period_id=instance.period_id,
            dept_id=instance.dept_id,
            status=instance.status,
            status_label=ENGINE_STATUS_META.get(instance.status, StatusMeta(instance.status)).label,
            node_label="、".join(node.node_name or node.node_code for node in active_nodes) or None,
            submitter_id=instance.submitter_id,
            submitter_name=submitter_name,
            submitted_at=instance.submitted_at,
            round_no=instance.round,
            detail_path=source.meta.detail_path if source is not None else None,
        )
        summary = [
            InboxSummaryFieldSchema(label="业务类型", value=instance.biz_type),
            InboxSummaryFieldSchema(label="业务标题", value=item.title),
            InboxSummaryFieldSchema(
                label="流程状态", value=ENGINE_STATUS_META.get(instance.status, StatusMeta(instance.status)).label
            ),
            InboxSummaryFieldSchema(label="当前轮次", value=f"第 {instance.round} 轮"),
            InboxSummaryFieldSchema(
                label="提交人", value=submitter_name or (str(instance.submitter_id) if instance.submitter_id else "—")
            ),
            InboxSummaryFieldSchema(label="提交时间", value=_fmt(instance.submitted_at)),
            InboxSummaryFieldSchema(label="结束时间", value=_fmt(instance.completed_at)),
            InboxSummaryFieldSchema(
                label="当前节点", value="、".join(node.node_name or node.node_code for node in active_nodes) or "—"
            ),
        ]
        return item, InboxDetailPayload(
            summary=summary,
            active_nodes=active,
            timeline=timeline,
            actions=actions,
            definition_name=definition_name,
        )

    async def _load_instance(
        self, ctx: InboxContext, *, biz_type: str, biz_id: int, instance_id: int | None
    ) -> ApprovalInstanceModel:
        conditions = [
            ApprovalInstanceModel.biz_type == biz_type,
            ApprovalInstanceModel.biz_id == biz_id,
            ApprovalInstanceModel.is_deleted.is_(False),
        ]
        if instance_id is not None:
            conditions.append(ApprovalInstanceModel.id == instance_id)
        row = (
            await ctx.db.execute(
                select(ApprovalInstanceModel).where(*conditions).order_by(ApprovalInstanceModel.id.desc()).limit(1)
            )
        ).scalars().first()
        if row is None:
            raise CustomException(msg="流程实例不存在", code=RET.NOT_FOUND.code)
        return row

    async def _handler_names(
        self, ctx: InboxContext, nodes: Sequence[ApprovalNodeModel]
    ) -> dict[int, list[str]]:
        """批量解析活动节点处理人；先取快照，缺失时按 assignee/角色回退。"""
        user_ids = {node.assignee_id for node in nodes if node.assignee_id}
        names = {}
        if user_ids:
            rows = (
                await ctx.db.execute(select(UserModel.id, UserModel.name).where(UserModel.id.in_(user_ids)))
            ).all()
            names = {row.id: row.name for row in rows}
        result: dict[int, list[str]] = {}
        for node in nodes:
            candidates = ((node.handler_snapshot or {}).get("candidates") or [])
            handlers = [
                str(candidate.get("name") or f"用户 {candidate.get('user_id')}")
                for candidate in candidates
                if candidate.get("name") or candidate.get("user_id")
            ]
            if not handlers and node.assignee_id:
                handlers = [names.get(node.assignee_id) or f"用户 {node.assignee_id}"]
            if not handlers and node.approver_role:
                handlers = [_role_label(node.approver_role)]
            result[node.id] = handlers
        return result

    @staticmethod
    def _actions(
        active_nodes: Sequence[ApprovalNodeModel],
        eligible_node_ids: set[int],
    ) -> list[InboxActionSchema]:
        actions: list[InboxActionSchema] = []
        seen: set[str] = set()
        for node in active_nodes:
            if node.id not in eligible_node_ids:
                continue
            for operation in (node.operation_whitelist or {}).get("operations") or []:
                if operation in {"approve", "reject", "sign", "confirm", ACTION_EDIT} and operation not in seen:
                    seen.add(operation)
                    actions.append(_action(operation, _action_label(operation)))
        return actions

    @staticmethod
    async def _definition_name(ctx: InboxContext, definition_id: int | None) -> str | None:
        if definition_id is None:
            return None
        return (
            await ctx.db.execute(
                select(WorkflowDefinitionModel.name).where(WorkflowDefinitionModel.id == definition_id)
            )
        ).scalar_one_or_none()


# ==================== 抄送（Outbox）====================
def _cc_recipient_filter(ctx: InboxContext) -> Any:
    payload = WorkflowOutboxModel.payload
    dialect = ctx.db.get_bind().dialect.name
    recipients = [{"recipients": [{"user_id": user_id}]} for user_id in (ctx.user_id, str(ctx.user_id))]
    if dialect == "postgresql":
        return or_(*(type_coerce(payload, JSONB()).contains(recipient) for recipient in recipients))
    if dialect in {"mysql", "mariadb"}:
        return or_(*(func.json_contains(payload, json.dumps(recipient)) == 1 for recipient in recipients))

    # SQLite JSON1 展开收件人数组。仅对 JSON 对象取 user_id，兼容旧事件中的字符串 ID。
    entry = func.json_each(payload, "$.recipients").table_valued("value", "type")
    recipient = case((entry.c.type == "object", entry.c.value), else_="{}")
    return and_(
        func.json_type(payload, "$.recipients") == "array",
        select(literal(1)).select_from(entry).where(
            func.json_type(recipient, "$.user_id").in_(("integer", "text")),
            cast(func.json_extract(recipient, "$.user_id"), String()) == str(ctx.user_id),
        ).exists(),
    )


# ==================== 详情辅助 ====================
async def _contract_or_404(ctx: InboxContext, biz_id: int) -> ContractModel:
    row = (
        await ctx.db.execute(
            select(ContractModel).where(ContractModel.id == biz_id, ContractModel.is_deleted.is_(False))
        )
    ).scalars().first()
    if row is None:
        raise CustomException(msg="经营合约不存在", code=RET.NOT_FOUND.code)
    return row


async def _index_change_or_404(ctx: InboxContext, biz_id: int) -> IndexChangeModel:
    row = (
        await ctx.db.execute(
            select(IndexChangeModel).where(IndexChangeModel.id == biz_id, IndexChangeModel.is_deleted.is_(False))
        )
    ).scalars().first()
    if row is None:
        raise CustomException(msg="指标变更单不存在", code=RET.NOT_FOUND.code)
    return row


async def _score_review_or_404(ctx: InboxContext, biz_id: int) -> ScoreReviewModel:
    row = (
        await ctx.db.execute(
            select(ScoreReviewModel).where(ScoreReviewModel.id == biz_id, ScoreReviewModel.is_deleted.is_(False))
        )
    ).scalars().first()
    if row is None:
        raise CustomException(msg="得分评审不存在", code=RET.NOT_FOUND.code)
    return row


async def _review_timeline(
    ctx: InboxContext, row: ScoreReviewModel
) -> list[InboxTimelineSchema]:
    """得分评审轨迹：优先用审计日志还原历史轮次，缺失时回落到记录上的当前阶段。"""
    stage_names = {"emt": "分管EMT评审", "coo": "COO评审"}
    logs = (
        await ctx.db.execute(
            select(AuditLogModel)
            .where(
                AuditLogModel.target_type == "score_review",
                AuditLogModel.target_id == str(row.id),
                AuditLogModel.operation_type.in_((ACTION_APPROVE, ACTION_REJECT)),
                AuditLogModel.is_deleted.is_(False),
            )
            .order_by(AuditLogModel.operated_time.asc(), AuditLogModel.id.asc())
        )
    ).scalars().all()
    timeline = [
        InboxTimelineSchema(
            round_no=1,
            node_key=(log.before_data or {}).get("review_stage"),
            node_name=stage_names.get((log.before_data or {}).get("review_stage") or "", "得分评审"),
            action=log.operation_type,
            action_label="评审通过" if log.operation_type == ACTION_APPROVE else "评审驳回",
            operator_id=log.operator_id,
            operator_name=log.operator_name,
            comment=log.change_summary,
            acted_at=log.operated_time,
            state="rejected" if log.operation_type == ACTION_REJECT else "done",
        )
        for log in logs
    ]
    if timeline:
        if row.status in ("pending_emt", "pending_coo"):
            stage = "emt" if row.status == "pending_emt" else "coo"
            timeline.append(
                InboxTimelineSchema(
                    round_no=1,
                    node_key=stage,
                    node_name=stage_names[stage],
                    action="pending",
                    action_label="待评审",
                    state="current",
                )
            )
        return timeline

    stages = (
        ("emt", row.emt_reviewer_id, row.emt_reviewed_at, row.emt_comment),
        ("coo", row.coo_reviewer_id, row.coo_reviewed_at, row.coo_comment),
    )
    for key, reviewer_id, reviewed_at, comment in stages:
        is_current = reviewer_id is None and (
            (key == "emt" and row.status in ("pending_emt", "rejected"))
            or (key == "coo" and row.status == "pending_coo")
        )
        if reviewer_id is None and reviewed_at is None and not is_current:
            continue
        state = "current" if is_current else ("rejected" if row.status == "rejected" and key == "emt" else "done")
        timeline.append(
            InboxTimelineSchema(
                round_no=1,
                node_key=key,
                node_name=stage_names[key],
                action="pending" if is_current else "approve",
                action_label="待评审" if is_current else "评审通过",
                operator_id=reviewer_id,
                comment=comment,
                acted_at=reviewed_at,
                state=state,
            )
        )
    if row.status == "rejected" and row.adjustment_reason:
        timeline.append(
            InboxTimelineSchema(
                round_no=1,
                node_key="reject",
                node_name="评审驳回",
                action="reject",
                action_label="评审驳回",
                comment=row.adjustment_reason,
                acted_at=row.updated_time,
                state="rejected",
            )
        )
    return timeline


def _contract_summary(contract: ContractModel) -> list[InboxSummaryFieldSchema]:
    return [
        InboxSummaryFieldSchema(label="考核部门", value=contract.dept_name or "—"),
        InboxSummaryFieldSchema(label="部门负责人", value=contract.party_b_name or contract.owner_name or "—"),
        InboxSummaryFieldSchema(label="分管EMT", value=contract.emt_name or "—"),
        InboxSummaryFieldSchema(label="签约甲方", value=contract.party_a_name or "—"),
        InboxSummaryFieldSchema(
            label="审批状态",
            value=CONTRACT_STATUS_META.get(contract.approval_status, StatusMeta(contract.approval_status)).label,
        ),
        InboxSummaryFieldSchema(
            label="签约状态",
            value=SIGN_STATUS_META.get(contract.sign_status, StatusMeta(contract.sign_status)).label,
        ),
        InboxSummaryFieldSchema(label="提交次数", value=f"第 {contract.submit_count + 1} 次"),
        InboxSummaryFieldSchema(label="最近提交", value=_fmt(contract.submitted_time)),
    ]


def _contract_active_nodes(contract: ContractModel) -> list[InboxActiveNodeSchema]:
    status = contract.approval_status
    if status in CONTRACT_NODE_ROLE:
        handlers = []
        if status == STATUS_PENDING_EMT and contract.emt_name:
            handlers.append(contract.emt_name)
        else:
            handlers.append(_role_label(CONTRACT_NODE_ROLE[status]))
        return [
            InboxActiveNodeSchema(
                node_key=CONTRACT_NODE_ROLE[status],
                node_name=CONTRACT_STATUS_META[status].node,
                node_type="APPROVAL",
                status=NODE_STATUS_PENDING,
                handlers=handlers,
            )
        ]
    if contract.sign_status == SIGN_REJECTED:
        return [
            InboxActiveNodeSchema(
                node_key=NODE_SIGN,
                node_name="待运营修改",
                node_type="SIGN",
                status=NODE_STATUS_PENDING,
                handlers=[_role_label(ROLE_PRESIDENT_OFFICE_OPS)],
            )
        ]
    if contract.approval_status == STATUS_CEO_APPROVED and contract.sign_status == SIGN_UNSIGNED:
        return [
            InboxActiveNodeSchema(
                node_key=NODE_SIGN,
                node_name="待发起签约",
                node_type="SIGN",
                status=NODE_STATUS_PENDING,
                handlers=[_role_label(ROLE_PRESIDENT_OFFICE_OPS)],
            )
        ]
    if contract.sign_status == SIGN_INITIATED:
        return [
            InboxActiveNodeSchema(
                node_key=NODE_SIGN,
                node_name="乙方签署",
                node_type="SIGN",
                status=NODE_STATUS_PENDING,
                handlers=[contract.party_b_name or _role_label(ROLE_DEPT_HEAD)],
            )
        ]
    if contract.sign_status == SIGN_PARTY_B:
        return [
            InboxActiveNodeSchema(
                node_key=NODE_SIGN,
                node_name="甲方签署",
                node_type="SIGN",
                status=NODE_STATUS_PENDING,
                handlers=[contract.party_a_name or _role_label(ROLE_CONTRACT_PARTY_A)],
            )
        ]
    return []


async def _contract_timeline(ctx: InboxContext, contract: ContractModel) -> list[InboxTimelineSchema]:
    rows = (
        await ctx.db.execute(
            select(ContractApprovalModel)
            .where(
                ContractApprovalModel.contract_id == contract.id,
                ContractApprovalModel.is_deleted.is_(False),
            )
            .order_by(ContractApprovalModel.operated_time.asc(), ContractApprovalModel.id.asc())
        )
    ).scalars().all()
    node_names = {
        "submit": "提交审批",
        NODE_REVIEW: "总裁办运营初审",
        NODE_EMT: "分管EMT审批",
        NODE_COO: "COO审批",
        NODE_CEO: "CEO审批",
        NODE_SIGN: "合约签署",
    }
    return [
        InboxTimelineSchema(
            round_no=row.round,
            node_key=row.node,
            node_name=node_names.get(row.node, row.node),
            action=row.action,
            action_label=_action_label(row.action),
            operator_id=row.operator_id,
            operator_name=row.operator_name,
            comment=row.comment,
            acted_at=row.operated_time,
            state="rejected"
            if row.action in (ACTION_REJECT, ACTION_SIGN_REJECT_A, ACTION_SIGN_REJECT_B)
            else "done",
        )
        for row in rows
    ]


# ==================== 注册表 ====================
BUSINESS_SOURCES: Final[tuple[Any, ...]] = (
    ContractApprovalSource(),
    ContractSignSource(),
    IndexChangeSource(),
    InitialReviewSource(),
    ScoreReviewSource(),
    PerformanceSummarySource(),
)

BUSINESS_SOURCE_BY_TYPE: Final[dict[str, Any]] = {source.meta.biz_type: source for source in BUSINESS_SOURCES}

ENGINE_SOURCE: Final = WorkflowEngineSource()


def get_business_source(biz_type: str) -> Any | None:
    return BUSINESS_SOURCE_BY_TYPE.get(biz_type)


__all__ = [
    "BUSINESS_SOURCES",
    "BUSINESS_SOURCE_BY_TYPE",
    "ContractApprovalSource",
    "ContractSignSource",
    "ENGINE_SOURCE",
    "ENGINE_STATUS_META",
    "FlowMeta",
    "InboxContext",
    "InboxDetailPayload",
    "IndexChangeSource",
    "InitialReviewSource",
    "PerformanceSummarySource",
    "ScoreReviewSource",
    "StatusMeta",
    "WorkflowEngineSource",
    "get_business_source",
    "item_select",
]
