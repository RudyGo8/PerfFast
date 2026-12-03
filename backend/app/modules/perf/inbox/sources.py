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

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from sqlalchemy import DateTime, Integer, String, and_, case, cast, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowDefinitionModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
)
from app.modules.perf.approval.workflow_constants import (
    EVENT_CC_SENT,
    INSTANCE_PENDING,
    INSTANCE_TERMINATED,
    NODE_STATUS_PENDING,
    NODE_STATUS_WAITING,
    TASK_PENDING,
)
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    APPROVAL_APPROVED,
    APPROVAL_PENDING,
    APPROVAL_REJECTED,
    APPROVAL_WITHDRAWN,
    MODULE_CONTRACT,
    NODE_CEO,
    NODE_COO,
    NODE_EMT,
    NODE_REVIEW,
    ROLE_CEO,
    ROLE_CONTRACT_PARTY_A,
    ROLE_COO,
    ROLE_DEPT_HEAD,
    ROLE_EMT,
    ROLE_PRESIDENT_OFFICE_OPS,
)
from app.modules.perf.contract.contract_service import (
    ACTION_SIGN_A,
    ACTION_SIGN_B,
    NODE_SIGN,
    SIGN_BOTH,
    SIGN_INITIATED,
    SIGN_PARTY_B,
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
)
from app.modules.perf.index.model import IndexChangeModel
from app.modules.perf.org.scope import period_dept_scope_filter
from app.modules.perf.review.model import ScoreReviewModel
from app.modules.system.user.model import UserModel

from .constants import (
    ACTION_LOCK_REASON,
    BUSINESS_OWNED_TYPES,
    CC_SCAN_LIMIT,
    INBOX_ACTIONS_ENABLED,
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
    "sign_b": "乙方签署",
    "sign_a": "甲方签署",
    "confirm": "确认",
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
            # 与合约服务 `_assert_node_role` 同口径：EMT 只能审批自己分管部门的合约。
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
                    ContractApprovalModel.action.in_((ACTION_SIGN_B, ACTION_SIGN_A)),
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
        if contract.sign_status == SIGN_INITIATED:
            if ROLE_DEPT_HEAD in ctx.role_codes and contract.party_b_id == ctx.user_id:
                return [_action("sign", "确认签署（乙方）")]
            return []
        if contract.sign_status == SIGN_PARTY_B:
            if ROLE_CONTRACT_PARTY_A in ctx.role_codes and contract.party_a_id == ctx.user_id:
                return [_action("sign", "确认签署（甲方）")]
        return []


# ==================== 指标变更 / 收录审批 ====================
INDEX_STATUS_META: Final[dict[str, StatusMeta]] = {
    STATUS_PENDING: StatusMeta("待提交", "待确认指标"),
    STATUS_PENDING_OPS: StatusMeta("待总裁办运营审批", "总裁办运营审批"),
    STATUS_PENDING_EMT: StatusMeta("待分管EMT审批", "分管EMT审批"),
    STATUS_PENDING_COO: StatusMeta("待COO审批", "COO审批"),
    STATUS_APPROVED: StatusMeta("审批通过", "审批完成"),
    STATUS_REJECTED: StatusMeta("已驳回", "审批驳回"),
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
            selects: list[Select] = []
            actor = or_(
                ScoreReviewModel.emt_reviewer_id == ctx.user_id,
                ScoreReviewModel.coo_reviewer_id == ctx.user_id,
            )
            conditions = [ScoreReviewModel.is_deleted.is_(False), actor]
            if biz_id is not None:
                conditions.append(ScoreReviewModel.id == biz_id)
            selects.append(
                self._select(
                    conditions,
                    acted_at=case(
                        (
                            ScoreReviewModel.coo_reviewer_id == ctx.user_id,
                            ScoreReviewModel.coo_reviewed_at,
                        ),
                        else_=ScoreReviewModel.emt_reviewed_at,
                    ),
                )
            )
            # 驳回不写 reviewer 字段（原服务只在通过时回填），用审计日志补全「我的已办」。
            # 已通过/已记录评审人的行排除，避免同一单据重复出现。
            rejected = (
                select(
                    ScoreReviewModel,
                    func.max(AuditLogModel.operated_time).label("acted_at"),
                )
                .join(
                    AuditLogModel,
                    and_(
                        AuditLogModel.target_type == "score_review",
                        AuditLogModel.target_id == cast(ScoreReviewModel.id, String()),
                        AuditLogModel.operation_type == ACTION_REJECT,
                        AuditLogModel.operator_id == ctx.user_id,
                    ),
                )
                .where(
                    ScoreReviewModel.is_deleted.is_(False),
                    AuditLogModel.is_deleted.is_(False),
                    ScoreReviewModel.emt_reviewer_id.is_(None),
                    ScoreReviewModel.coo_reviewer_id.is_(None),
                )
                .group_by(ScoreReviewModel.id)
                .subquery()
            )
            rejected_conditions: list[Any] = []
            if biz_id is not None:
                rejected_conditions.append(rejected.c.id == biz_id)
            selects.append(
                item_select(
                    biz_type=literal("review", String()),
                    biz_id=rejected.c.id,
                    title=_concat(rejected.c.dept_name, literal(" 经营合约得分评审", String())),
                    status=rejected.c.status,
                    submitted_at=rejected.c.created_time,
                    sort_time=rejected.c.acted_at,
                    acted_at=rejected.c.acted_at,
                    period_id=rejected.c.period_id,
                    dept_id=rejected.c.dept_id,
                    dept_name=rejected.c.dept_name,
                    round_no=literal(1, Integer()),
                    total_rounds=literal(2, Integer()),
                ).where(*rejected_conditions)
            )
            return selects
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


# ==================== 公共引擎 ====================
ENGINE_STATUS_META: Final[dict[str, StatusMeta]] = {
    APPROVAL_PENDING: StatusMeta("进行中"),
    APPROVAL_APPROVED: StatusMeta("已通过"),
    APPROVAL_REJECTED: StatusMeta("已驳回"),
    APPROVAL_WITHDRAWN: StatusMeta("已撤回"),
    INSTANCE_TERMINATED: StatusMeta("已终止"),
}


class WorkflowEngineSource:
    """通用审批引擎（既有 `biz_approval_*` + P2.2 `biz_workflow_*`）。

    业务模块自维护的类型由各自适配器提供，这里排除，避免同一对象重复出现。
    """

    meta = FlowMeta(
        biz_type="workflow",
        label="工作流",
        detail_path=None,
        statuses=ENGINE_STATUS_META,
    )

    async def selects(self, ctx: InboxContext, kind: str, biz_id: int | None = None) -> list[Select]:
        excluded = tuple(BUSINESS_OWNED_TYPES)
        if kind == KIND_TODO:
            return [
                select_
                for select_ in (
                    self._legacy_todo(ctx, excluded, biz_id),
                    self._runtime_todo(ctx, excluded, biz_id),
                )
                if select_ is not None
            ]
        if kind == KIND_DONE:
            return [self._done(ctx, excluded, biz_id)]
        if kind == KIND_INITIATED:
            return [self._initiated(ctx, excluded, biz_id)]
        return []

    def _legacy_todo(self, ctx: InboxContext, excluded: tuple[str, ...], biz_id: int | None) -> Select | None:
        matched = ApprovalNodeModel.assignee_id == ctx.user_id
        if ctx.role_codes:
            matched = or_(matched, ApprovalNodeModel.approver_role.in_(ctx.role_codes))
        conditions = [
            ApprovalInstanceModel.status == APPROVAL_PENDING,
            ApprovalInstanceModel.is_deleted.is_(False),
            ApprovalNodeModel.status == NODE_STATUS_PENDING,
            ApprovalNodeModel.is_deleted.is_(False),
            ApprovalInstanceModel.biz_type.notin_(excluded),
            matched,
        ]
        if biz_id is not None:
            conditions.append(ApprovalInstanceModel.biz_id == biz_id)
        return (
            self._instance_select(node_label=func.coalesce(ApprovalNodeModel.node_name, ApprovalNodeModel.node_code))
            .select_from(ApprovalInstanceModel)
            .join(
                ApprovalNodeModel,
                and_(
                    ApprovalNodeModel.instance_id == ApprovalInstanceModel.id,
                    ApprovalNodeModel.seq == ApprovalInstanceModel.current_seq,
                ),
            )
            .where(*conditions)
        )

    def _runtime_todo(self, ctx: InboxContext, excluded: tuple[str, ...], biz_id: int | None) -> Select | None:
        matched = WorkflowTaskModel.assignee_id == ctx.user_id
        if ctx.role_codes:
            matched = or_(
                matched,
                and_(WorkflowTaskModel.assignee_id.is_(None), WorkflowTaskModel.assignee_role.in_(ctx.role_codes)),
            )
        conditions = [
            ApprovalInstanceModel.status == INSTANCE_PENDING,
            ApprovalInstanceModel.is_deleted.is_(False),
            WorkflowTaskModel.status == TASK_PENDING,
            WorkflowTaskModel.round == ApprovalInstanceModel.round,
            WorkflowTaskModel.is_deleted.is_(False),
            ApprovalInstanceModel.biz_type.notin_(excluded),
            matched,
        ]
        if biz_id is not None:
            conditions.append(ApprovalInstanceModel.biz_id == biz_id)
        return (
            self._instance_select(node_label=func.coalesce(ApprovalNodeModel.node_name, ApprovalNodeModel.node_code))
            .select_from(ApprovalInstanceModel)
            .join(WorkflowTaskModel, WorkflowTaskModel.instance_id == ApprovalInstanceModel.id)
            .join(ApprovalNodeModel, ApprovalNodeModel.id == WorkflowTaskModel.node_id)
            .where(*conditions)
        )

    def _done(self, ctx: InboxContext, excluded: tuple[str, ...], biz_id: int | None) -> Select:
        acted = (
            select(
                ApprovalLogModel.instance_id.label("instance_id"),
                func.max(ApprovalLogModel.created_time).label("acted_at"),
            )
            .where(
                ApprovalLogModel.operator_id == ctx.user_id,
                ApprovalLogModel.action.in_((ACTION_APPROVE, ACTION_REJECT)),
                ApprovalLogModel.is_deleted.is_(False),
            )
            .group_by(ApprovalLogModel.instance_id)
            .subquery()
        )
        conditions = [
            ApprovalInstanceModel.is_deleted.is_(False),
            ApprovalInstanceModel.biz_type.notin_(excluded),
        ]
        if biz_id is not None:
            conditions.append(ApprovalInstanceModel.biz_id == biz_id)
        return (
            self._instance_select(acted_at=acted.c.acted_at, sort_time=acted.c.acted_at)
            .select_from(ApprovalInstanceModel)
            .join(acted, acted.c.instance_id == ApprovalInstanceModel.id)
            .where(*conditions)
        )

    def _initiated(self, ctx: InboxContext, excluded: tuple[str, ...], biz_id: int | None) -> Select:
        conditions = [
            ApprovalInstanceModel.is_deleted.is_(False),
            ApprovalInstanceModel.submitter_id == ctx.user_id,
            ApprovalInstanceModel.biz_type.notin_(excluded),
        ]
        if biz_id is not None:
            conditions.append(ApprovalInstanceModel.biz_id == biz_id)
        return self._instance_select().where(*conditions)

    @staticmethod
    def _instance_select(
        *, node_label: Any = None, acted_at: Any = None, sort_time: Any = None
    ) -> Select:
        submitted = ApprovalInstanceModel.submitted_at
        return item_select(
            biz_type=ApprovalInstanceModel.biz_type,
            biz_id=ApprovalInstanceModel.biz_id,
            title=func.coalesce(ApprovalInstanceModel.biz_title, ApprovalInstanceModel.biz_type),
            status=ApprovalInstanceModel.status,
            submitted_at=submitted,
            sort_time=sort_time if sort_time is not None else submitted,
            acted_at=acted_at,
            period_id=ApprovalInstanceModel.period_id,
            dept_id=ApprovalInstanceModel.dept_id,
            submitter_id=ApprovalInstanceModel.submitter_id,
            round_no=ApprovalInstanceModel.round,
            total_rounds=ApprovalInstanceModel.total_nodes,
            instance_id=ApprovalInstanceModel.id,
            node_label=node_label,
        )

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
        await self._assert_visible(ctx, instance, tasks, logs)

        active_nodes = [node for node in nodes if node.round == instance.round and node.status in (NODE_STATUS_WAITING, NODE_STATUS_PENDING)]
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
        actions = self._actions(ctx, active_nodes, tasks)
        definition_name = await self._definition_name(ctx, instance.definition_id)
        item = InboxItemSchema(
            key=f"{instance.biz_type}:{instance.biz_id}:{instance.id}",
            biz_type=instance.biz_type,
            biz_type_label=instance.biz_type,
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
            detail_path=None,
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

    async def _assert_visible(
        self,
        ctx: InboxContext,
        instance: ApprovalInstanceModel,
        tasks: Sequence[WorkflowTaskModel],
        logs: Sequence[ApprovalLogModel],
    ) -> None:
        """可见性 = 参与人：提交人 / 处理人（含角色候选人）/ 操作过 / 抄送对象。"""
        if instance.submitter_id == ctx.user_id:
            return
        if any(log.operator_id == ctx.user_id for log in logs):
            return
        for task in tasks:
            if task.assignee_id == ctx.user_id:
                return
            if task.assignee_id is None and task.assignee_role and task.assignee_role in ctx.role_codes:
                return
        cc_rows = (
            await ctx.db.execute(
                select(WorkflowOutboxModel.payload).where(
                    WorkflowOutboxModel.event_type == EVENT_CC_SENT,
                    WorkflowOutboxModel.aggregate_id == str(instance.id),
                    WorkflowOutboxModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for payload in cc_rows:
            recipients = (payload or {}).get("recipients") or []
            if any(str(item.get("user_id")) == str(ctx.user_id) for item in recipients):
                return
        raise CustomException(msg="无权查看该流程", code=RET.FORBIDDEN.code)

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
        ctx: InboxContext,
        active_nodes: Sequence[ApprovalNodeModel],
        tasks: Sequence[WorkflowTaskModel],
    ) -> list[InboxActionSchema]:
        actions: list[InboxActionSchema] = []
        seen: set[str] = set()
        for node in active_nodes:
            candidate = any(
                task.node_id == node.id
                and task.status == TASK_PENDING
                and (
                    task.assignee_id == ctx.user_id
                    or (task.assignee_id is None and task.assignee_role in ctx.role_codes)
                )
                for task in tasks
            )
            if not candidate:
                continue
            for operation in (node.operation_whitelist or {}).get("operations") or []:
                if operation in {"approve", "reject", "sign", "confirm"} and operation not in seen:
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
@dataclass(frozen=True, slots=True)
class CcEvent:
    """一条抄送事件；payload 内是收件人快照。"""

    outbox_id: int
    instance_id: int
    node_key: str | None
    created_at: datetime | None


async def load_cc_events(ctx: InboxContext) -> list[CcEvent]:
    """读取最近的 CC 事件并在内存中按收件人过滤。

    事件量小（仅 CC 节点产生），扫描窗口有上限；不使用 JSON 文本匹配，
    避免依赖各数据库 JSON 序列化后的空白格式。
    """
    rows = (
        await ctx.db.execute(
            select(
                WorkflowOutboxModel.id,
                WorkflowOutboxModel.aggregate_id,
                WorkflowOutboxModel.payload,
                WorkflowOutboxModel.created_time,
            )
            .where(
                WorkflowOutboxModel.event_type == EVENT_CC_SENT,
                WorkflowOutboxModel.is_deleted.is_(False),
            )
            .order_by(WorkflowOutboxModel.id.desc())
            .limit(CC_SCAN_LIMIT)
        )
    ).all()
    events: list[CcEvent] = []
    for row in rows:
        payload = dict(row.payload or {})
        recipients = payload.get("recipients") or []
        if not any(str(item.get("user_id")) == str(ctx.user_id) for item in recipients):
            continue
        try:
            instance_id = int(row.aggregate_id)
        except (TypeError, ValueError):
            continue
        events.append(
            CcEvent(
                outbox_id=row.id,
                instance_id=instance_id,
                node_key=payload.get("node_key"),
                created_at=row.created_time,
            )
        )
    return events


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


def _contract_summary(contract: ContractModel) -> list[InboxSummaryFieldSchema]:    return [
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
            state="rejected" if row.action == ACTION_REJECT else "done",
        )
        for row in rows
    ]


# ==================== 注册表 ====================
BUSINESS_SOURCES: Final[tuple[Any, ...]] = (
    ContractApprovalSource(),
    ContractSignSource(),
    IndexChangeSource(),
    ScoreReviewSource(),
)

BUSINESS_SOURCE_BY_TYPE: Final[dict[str, Any]] = {source.meta.biz_type: source for source in BUSINESS_SOURCES}

ENGINE_SOURCE: Final = WorkflowEngineSource()


def get_business_source(biz_type: str) -> Any | None:
    return BUSINESS_SOURCE_BY_TYPE.get(biz_type)


__all__ = [
    "BUSINESS_SOURCES",
    "BUSINESS_SOURCE_BY_TYPE",
    "CcEvent",
    "ContractApprovalSource",
    "ContractSignSource",
    "ENGINE_SOURCE",
    "ENGINE_STATUS_META",
    "FlowMeta",
    "InboxContext",
    "InboxDetailPayload",
    "IndexChangeSource",
    "ScoreReviewSource",
    "StatusMeta",
    "WorkflowEngineSource",
    "get_business_source",
    "item_select",
    "load_cc_events",
]
