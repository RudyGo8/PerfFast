"""经营合约 · 业务编排。

业务事实来源：妙搭 `server/modules/contracts/contracts.service.ts`（2331 行）与
`client/src/pages/contract-target/ContractTargetPage.tsx`（1678 行）。本文件按项目规范重写为
异步 SQLAlchemy，口径不变：

1. **审批由 P2 流程实例驱动**：乙方提交 → `pending_emt` → `pending_review`（初审、运营提交）
   → `pending_coo` → `ceo_approved`，这些状态只是 P2 节点进入事件的投影
   （见 `workflow_adapter.py`），服务层不再自行推进审批；签约状态独立：
   `unsigned` →（运营发起）`sign_initiated` → `party_b_signed` → `both_signed`；
   任一签约方拒签则置 `sign_rejected` 并退回 `rejected` 重新审批。COO 驳回直接退回运营提交，
   其他审批驳回由乙方修改重提，从 EMT 开始。
2. **权重不变式（G6 修复点）**：
   - 整表保存草稿时（财务、人力分段保存除外），若所有目标都已填权重，则合计必须 = 100（存在未填权重时允许存草稿）；
   - 提交/重提时必须 = 100（复刻 `validateSubmitRequirements`）；
   - 初审通过时（含目标调整后）必须 = 100 —— 源系统此处**没有**校验，可写出 105% 的合约，
     按看板 §6.4 G6 补齐，调整后不合法直接拒绝。
3. **锁定矩阵的服务端兜底**：来源为 `strategy` 的目标不可删除、指标名/类型/衡量维度/目标值
   不可改，权重可填（H2 实证；初审可调并留痕）；`library` / `ai` 目标的指标名/类型/衡量维度
   不可改（前端逐格置灰，后端拒绝伪造请求）。`cap_score` 在目标页一律只读，保存时忽略入参
   （初审的增量调整走审批接口）。团队管理指标合计 ≤10%（提交与初审通过时校验）。
4. **稳定明细与快照**：目标行 `uuid` 是跨模块稳定 ID（保存/驳回/重提不换行）；指标库引用写入
   `index_library_uuid` 与 `index_snapshot`（名称/定义/类型/取数源/版本），库条目后续变更不回写。
5. **数据范围**：统一走 `resolve_scope_dept_ids(auth, db, MODULE_CONTRACT, period_id)`，来源为
   部门负责人 + 编制授权；指定周期时按该周期人员映射解析。`None` 表示全量，空列表表示无权限。
6. **并发与审计**：审批并发由 P2 引擎的实例/任务行锁与乐观锁兜底；签约仍用
   `UPDATE ... WHERE sign_status = 期望值` 防并发。保存/提交/审批/驳回/签约均写
   `biz_audit_log` 行级快照，审批时间轴写 `biz_contract_approval` 供页面与待办读取。
7. **与 P2 的边界**：四级审批链（分管EMT→运营初审→运营提交→COO）通过版本化流程模板表达
   （`workflow.py` 生成、`contract_approval` 发布），由 `ContractWorkflowAdapter` 接入
   `WorkflowRuntimeEngine`；适配器声明允许直接退回的节点对。
   偏离已确认链路的模板只能存草稿、禁止发布，运行期 `require_contract_workflow` 再次校验。
8. **签署冻结**：甲乙双签完成后写入 `biz_contract_version`（V1 完整快照，只追加不修改），
   `signed_snapshot` 与后续自评优先读快照，目标 `uuid`/`id` 在保存、驳回、重提、签约后不变。

事务边界在 HTTP 层（`db_getter`），本层只 `flush`，不 `commit`。
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import Select, and_, case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef
from app.modules.perf.approval.model import ApprovalInstanceModel, ApprovalNodeModel, WorkflowOutboxModel, WorkflowTaskModel
from app.modules.perf.approval.workflow_constants import (
    EVENT_CONTRACT_EVALUATION_LAUNCHED,
    EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED,
    EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED,
    EVENT_CONTRACT_SECTION_SUBMITTED,
    INSTANCE_APPROVED,
    INSTANCE_PENDING,
    TASK_PENDING,
)
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    ACTION_RESUBMIT,
    ACTION_SUBMIT,
    ALL_INDEX_TYPES,
    ATTRIBUTE_WEIGHT,
    AUDIT_MODULE_CONTRACT,
    AUDIT_TYPE_APPROVE,
    AUDIT_TYPE_CREATE,
    AUDIT_TYPE_REJECT,
    AUDIT_TYPE_SIGN,
    AUDIT_TYPE_SUBMIT,
    AUDIT_TYPE_UPDATE,
    INDEX_TYPE_FINANCE,
    INDEX_TYPE_STRATEGY,
    INDEX_TYPE_TEAM,
    INDEX_TYPE_TEAM_LEGACY,
    MODULE_CONTRACT,
    NODE_CEO,
    NODE_COO,
    NODE_COO_SUBMIT,
    NODE_EMT,
    NODE_REVIEW,
    OBJECT_CONTRACT_TARGET,
    ORG_INDEX_TYPES,
    ROLE_CEO,
    ROLE_CONTRACT_PARTY_A,
    ROLE_COO,
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
    ROLE_EMT,
    ROLE_FINANCE,
    ROLE_HRBP,
    ROLE_PRESIDENT_OFFICE_OPS,
    ROLE_STRATEGY_ADMIN,
    TEAM_INDEX_TYPES,
)
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.index.schema import IndexQueryParam
from app.modules.perf.org.field_perm_service import assert_editable_fields, effective_field_permissions, mask_hidden_fields
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import department_authorization, get_user_role_codes, period_dept_scope_filter, resolve_scope_dept_ids, roles_for_department, writable_index_types
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.org_mapping.schema import MappingRow
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import StrategyL2Model
from app.modules.perf.strategy.strategy_service import contract_strategy_rows
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

from .contract_schema import (
    OPINION_FIELDS,
    ContractApprovalOutSchema,
    ContractApprovalStatsOutSchema,
    ContractApprovalTargetEditSchema,
    ContractApproveSchema,
    ContractArchiveOutSchema,
    ContractArchiveSchema,
    ContractBatchSubmitOutSchema,
    ContractBatchSubmitSchema,
    ContractDeptOptionSchema,
    ContractDetailOutSchema,
    ContractEvaluationBatchLaunchOutSchema,
    ContractEvaluationBatchLaunchSchema,
    ContractEvaluationLaunchSchema,
    ContractLegacyResetSchema,
    ContractLibraryOptionSchema,
    ContractOptionsOutSchema,
    ContractOutSchema,
    ContractPendingSignQueryParam,
    ContractPeriodOptionSchema,
    ContractQueryParam,
    ContractRejectSchema,
    ContractRemindBatchSchema,
    ContractRemindOutSchema,
    ContractRemindSchema,
    ContractSignedOutSchema,
    ContractSignedTargetOutSchema,
    ContractSignInitiateBatchOutSchema,
    ContractSignInitiateBatchSchema,
    ContractSignInitiateSchema,
    ContractSignRecordOutSchema,
    ContractSignRejectSchema,
    ContractSignSchema,
    ContractStatsOutSchema,
    ContractStrategyOptionSchema,
    ContractSubmitSchema,
    ContractTargetAdjustmentSchema,
    ContractTargetInSchema,
    ContractTargetOpinionSchema,
    ContractTargetOutSchema,
    ContractTargetSaveSchema,
    ContractTargetSheetOutSchema,
    ContractTransferSchema,
    ContractVersionOutSchema,
    decimal_to_str,
    parse_decimal,
)
from .model import ContractApprovalModel, ContractModel, ContractTargetModel, ContractVersionModel

# 审批状态由 P2 流程节点投影；这里 re-export 供待办/评价等模块继续按旧路径导入
from .workflow import (
    CONTRACT_BIZ_TYPE,
    CONTRACT_NODE_STATUS,
    CONTRACT_WORKFLOW_CODE,
    STATUS_CEO_APPROVED,
    STATUS_DRAFT,
    STATUS_PENDING_CEO,
    STATUS_PENDING_COO,
    STATUS_PENDING_EMT,
    STATUS_PENDING_REVIEW,
    STATUS_REJECTED,
    require_contract_workflow,
)
from .workflow_adapter import ContractWorkflowAdapter  # noqa: F401  (注册 biz_type=contract 适配器)

EDITABLE_STATUSES = frozenset({STATUS_DRAFT, STATUS_REJECTED})
PENDING_STATUSES = (STATUS_PENDING_REVIEW, STATUS_PENDING_EMT, STATUS_PENDING_COO, STATUS_PENDING_CEO)
IN_APPROVAL_STATUSES = frozenset(PENDING_STATUSES)
# 审批页「全部」页签：已进入审批流程的 6 个状态（含驳回），与前端 REVIEWED_STATUSES 同口径
REVIEWED_STATUSES = (*PENDING_STATUSES, STATUS_CEO_APPROVED, STATUS_REJECTED)

# 当前状态 → 应处理的审批节点
STATUS_NODE: dict[str, str] = {
    STATUS_PENDING_REVIEW: NODE_REVIEW,
    STATUS_PENDING_EMT: NODE_EMT,
    STATUS_PENDING_COO: NODE_COO,
    STATUS_PENDING_CEO: NODE_CEO,
}
# 无进行中实例的历史在途合约按状态回落到业务节点（与前端 CONTRACT_STATUS_NODE 同口径）
LEGACY_NODE_STATUSES: dict[str, str] = {
    node: status for status, node in STATUS_NODE.items()
}
NODE_LABEL: dict[str, str] = {
    NODE_REVIEW: "总裁办运营初审",
    NODE_EMT: "EMT 审批",
    NODE_COO_SUBMIT: "运营提交COO审批",
    NODE_COO: "COO 审批",
    NODE_CEO: "CEO 审批",
}

# 引擎节点 key → 业务节点编码；「运营提交COO」与运营初审共用 pending_review 状态，
# 必须按实际待办节点区分，不能只看合约状态。
ENGINE_NODE_TO_BUSINESS: dict[str, str] = {
    "ops_review": NODE_REVIEW,
    "emt_review": NODE_EMT,
    "coo_submit": NODE_COO_SUBMIT,
    "coo_review": NODE_COO,
}
BUSINESS_NODE_TO_ENGINE: dict[str, str] = {
    business: engine for engine, business in ENGINE_NODE_TO_BUSINESS.items()
}
# 审批节点 → 该节点唯一可写的逐条意见列（其他列由服务端拒绝，防越权改写他人意见）
NODE_OPINION_FIELD: dict[str, str] = {
    NODE_REVIEW: "review_opinion",
    NODE_COO_SUBMIT: "review_opinion",
    NODE_EMT: "emt_opinion",
    NODE_COO: "coo_opinion",
    NODE_CEO: "ceo_opinion",
}

# ==================== 签约状态 ====================
SIGN_UNSIGNED = "unsigned"
SIGN_INITIATED = "sign_initiated"
SIGN_PARTY_B = "party_b_signed"
SIGN_BOTH = "both_signed"
SIGN_REJECTED = "sign_rejected"
SIGN_STATUSES = frozenset({SIGN_UNSIGNED, SIGN_INITIATED, SIGN_PARTY_B, SIGN_BOTH, SIGN_REJECTED})

# ==================== 目标来源 ====================
SOURCE_STRATEGY = "strategy"
SOURCE_LIBRARY = "library"
SOURCE_AI = "ai"
SOURCE_MANUAL = "manual"
TARGET_SOURCES = frozenset({SOURCE_STRATEGY, SOURCE_LIBRARY, SOURCE_AI, SOURCE_MANUAL})

# 审批/签约流水节点
NODE_SUBMIT = "submit"
NODE_SIGN = "sign"
NODE_SYSTEM = "system"
ACTION_SIGN_INITIATE = "sign_initiate"
ACTION_SIGN_B = "sign_b"
ACTION_SIGN_A = "sign_a"
ACTION_SIGN_REJECT_B = "sign_reject_b"
ACTION_SIGN_REJECT_A = "sign_reject_a"
ACTION_LEGACY_RESET = "legacy_reset"

# 权重不变式：四类指标合计必须 100，容差 0.01（与源系统 `Math.abs(total - 100) > 0.01` 一致）
WEIGHT_TARGET = Decimal("100")
WEIGHT_TOLERANCE = Decimal("0.01")
# 赋分上限：默认 100、由初审调整；H2 实证取值 100/110/120/130，上限不超过 150（00-总体架构 §11.2）
DEFAULT_CAP_SCORE = Decimal("100")
MAX_CAP_SCORE = Decimal("150")
# 团队管理指标合计权重上限（XLSX·H2合约·AT305「团队管理指标不能超过10%」）
TEAM_WEIGHT_LIMIT = Decimal("10")
# 提交时视为「未填写」的目标值（需求 4.2.2：目标值为空或为「—」不允许提交）
EMPTY_TARGET_VALUES = frozenset({"", "—", "-"})

# 合约业务操作的角色门禁：保存草稿含辅助编辑者、财务/人力BP 与战略管理（字段范围另行收窄），
# 提交审批只认被考核人与总裁办运营（需求「权限管理」矩阵）。
CONTRACT_EDIT_ROLES = frozenset(
    {ROLE_DEPT_HEAD, ROLE_EDITOR, ROLE_PRESIDENT_OFFICE_OPS, ROLE_FINANCE, ROLE_HRBP, ROLE_STRATEGY_ADMIN}
)
CONTRACT_SUBMIT_ROLES = frozenset({ROLE_DEPT_HEAD, ROLE_PRESIDENT_OFFICE_OPS})

# 四方并行编制里「提交给乙方部门负责人」的三个部分：角色 → 合约完成标记。
# 辅助编辑者协助乙方编业务指标，不单独成段；乙方本人直接「提交审批」进审批流。
CONTRACT_SECTION_ROLES = {
    ROLE_STRATEGY_ADMIN: "strategy",
    ROLE_FINANCE: "finance",
    ROLE_HRBP: "hrbp",
}
# 段位 → 该段负责的指标类型（提交前校验该段已录完）
CONTRACT_SECTION_TYPES = {
    "strategy": frozenset({INDEX_TYPE_STRATEGY}),
    "finance": frozenset({INDEX_TYPE_FINANCE}),
    "hrbp": frozenset(TEAM_INDEX_TYPES),
}
CONTRACT_SECTION_LABELS = {
    "strategy": INDEX_TYPE_STRATEGY,
    "finance": INDEX_TYPE_FINANCE,
    "hrbp": INDEX_TYPE_TEAM,
}


TARGET_FIELD_ALIASES = {
    "indexName": ("index_name", "index_snapshot"),
    "indexType": ("index_type", "index_snapshot"),
    "attribute": ("attribute",),
    "dataSourceDept": ("data_source_dept",),
    "measureDim": ("measure_dimension", "index_snapshot"),
    "yearTarget": ("annual_target", "index_snapshot"),
    "weight": ("weight", "excess_score"),
    "scoreCeiling": ("cap_score", "excess_score"),
}
TARGET_AGGREGATE_ALIASES = {
    "weight": ("weight_total", "team_weight_total"),
    "scoreCeiling": ("cap_score_total",),
}

# 版本差异口径（对齐 Frappe Version 的 changed/row_changed 与 OpenMetadata changeDescription）：
# 合约头字段 + 目标行逐字段；版本号、快照来源、冻结时间每次都会变化，不进入差异。
VERSION_DIFF_HEADER_FIELDS: tuple[str, ...] = (
    "period_code",
    "dept_name",
    "dept_type",
    "owner_name",
    "party_a_name",
    "party_b_name",
    "party_b_signed_time",
    "party_a_signed_time",
    "signed_time",
    "target_count",
    "weight_total",
    "cap_score_total",
    "team_weight_total",
)
VERSION_DIFF_TARGET_FIELDS: tuple[str, ...] = (
    "seq",
    "source",
    "strategy_name",
    "index_name",
    "index_type",
    "attribute",
    "data_source_dept",
    "measure_dimension",
    "annual_target",
    "weight",
    "cap_score",
    "strategy_level2_id",
    "index_library_uuid",
    "review_opinion",
    "emt_opinion",
    "coo_opinion",
    "ceo_opinion",
)


def _same_text(left: str | None, right: str | None) -> bool:
    """文本字段比较：空值与空串等价，忽略首尾空白。"""
    return (left or "").strip() == (right or "").strip()


def _weight_total(weights: list[Decimal | None]) -> Decimal:
    return sum((weight for weight in weights if weight is not None), Decimal("0"))


def _is_weighted(target: ContractTargetModel) -> bool:
    """只有「权重指标」参与权重合计；历史空值或未带该字段的草稿按权重指标处理。"""
    return (getattr(target, "attribute", None) or ATTRIBUTE_WEIGHT) == ATTRIBUTE_WEIGHT


def _weighted_condition():
    """SQL 侧权重指标条件（与 `_is_weighted` 同口径）。"""
    return or_(
        ContractTargetModel.attribute.is_(None),
        ContractTargetModel.attribute == ATTRIBUTE_WEIGHT,
    )


def _weight_values(targets: list[ContractTargetModel]) -> list[Decimal | None]:
    return [target.weight for target in targets if _is_weighted(target)]


def _sum_optional(values: list[Decimal | None]) -> Decimal | None:
    """可空数值列求和：全部未填时返回 None（与 SQL `SUM` 一致），避免把「未填」显示成 0。"""
    present = [value for value in values if value is not None]
    return sum(present, Decimal("0")) if present else None


def _excess_score(weight: Decimal | None, cap_score: Decimal | None) -> Decimal | None:
    """超额赋分值 = 权重 ×（赋分上限 − 100）/ 100（00-总体架构 §11.4 实证公式）。"""
    if weight is None or cap_score is None:
        return None
    return (weight * (cap_score - DEFAULT_CAP_SCORE) / WEIGHT_TARGET).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def missing_index_types(org_type: str, present: set[str | None]) -> list[str]:
    """按组织类型检查必备分类，团队管理新旧名称计作同一类。旧组织无映射时沿用原校验。"""
    required = ORG_INDEX_TYPES.get(org_type, frozenset())
    if INDEX_TYPE_TEAM_LEGACY in present:
        present = present | {INDEX_TYPE_TEAM}
    return [
        kind for kind in ALL_INDEX_TYPES
        if kind != INDEX_TYPE_TEAM_LEGACY and kind in required and kind not in present
    ]


def _team_weight_total(targets: list[ContractTargetModel]) -> Decimal:
    """团队管理指标权重合计（含旧名兼容）；底限型/红黑榜不占权重。"""
    return sum(
        (
            target.weight
            for target in targets
            if target.index_type in TEAM_INDEX_TYPES and _is_weighted(target) and target.weight is not None
        ),
        Decimal("0"),
    )


class ContractService:
    """经营合约服务：目标矩阵、提交、4 级审批、双签。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db
        self._org_maps: dict[int | None, dict[int, str]] = {}

    async def _finance_only(self) -> bool:
        return not has_admin_privilege(self.auth) and ROLE_FINANCE in await get_user_role_codes(self.auth, self.db)

    async def _org_map(self, period_id: int | None) -> dict[int, str]:
        """有周期映射时以完整名单为准，旧周期沿用部门画像。"""
        if period_id not in self._org_maps:
            stmt = select(PeriodOrgMappingModel.dept_id, PeriodOrgMappingModel.source)
            if period_id is None:
                stmt = stmt.join(PeriodModel).where(PeriodModel.is_current.is_(True))
            else:
                stmt = stmt.where(PeriodOrgMappingModel.period_id == period_id)
            self._org_maps[period_id] = {
                dept: MappingRow.normalize_type(source.get("type") or "")
                for dept, source in await self.db.execute(stmt)
            }
        return self._org_maps[period_id]

    async def _org_type(self, dept_id: int, period_id: int | None) -> str:
        mapping = await self._org_map(period_id)
        if mapping:
            return mapping.get(dept_id, "")
        profile = await self._profile(dept_id)
        return MappingRow.normalize_type(profile.dept_type or "") if profile else ""

    async def _visible_types(self, dept_id: int, period_id: int | None) -> frozenset[str]:
        org_type = await self._org_type(dept_id, period_id)
        applicable = ORG_INDEX_TYPES.get(org_type, frozenset(ALL_INDEX_TYPES))
        section = await self._section_detail_types(dept_id, period_id)
        return applicable if section is None else applicable & section

    async def _section_detail_types(self, dept_id: int, period_id: int | None) -> frozenset[str] | None:
        """财务、人力只读写本人负责的明细，其他身份沿用原有可见范围。"""
        types = await self._index_write_types(dept_id, period_id)
        if types and types & (CONTRACT_SECTION_TYPES["finance"] | CONTRACT_SECTION_TYPES["hrbp"]):
            return types
        return None

    # ==================== 查询：列表 / 详情 / 选项 ====================

    async def page(self, page_no: int, page_size: int, search: ContractQueryParam) -> PageResultSchema[ContractOutSchema]:
        """合约分页列表（总表、我的合约、审批页左栏共用同一套行结构）。

        指定周期时按该周期的人员映射解析部门范围，避免责任人换岗后凭旧周期授予看新周期合约。
        """
        conditions = await self._build_conditions(search)
        period_id = await self._search_period_id(search)
        conditions.append(await self._period_scope_condition(period_id))
        return await self._page(page_no=page_no, page_size=page_size, conditions=conditions)

    async def my(self, page_no: int, page_size: int, search: ContractQueryParam) -> PageResultSchema[ContractOutSchema]:
        """我的合约沿用当前身份及考核周期的数据范围。"""
        return await self.page(page_no, page_size, search)

    async def pending_approval(self, page_no: int, page_size: int, search: ContractQueryParam) -> PageResultSchema[ContractOutSchema]:
        """待审批列表：只返回审批中的 4 个状态，默认全部，可按状态子集筛选。"""
        statuses = self._split_statuses(search.approval_status)
        statuses = [status for status in statuses if status in IN_APPROVAL_STATUSES] if statuses else list(PENDING_STATUSES)
        conditions = await self._build_conditions(search, statuses=statuses)
        # 已初审待提交 COO 的合约进入独立缓冲池，不混在「待我审批/待运营初审」列表
        conditions.append(ContractModel.id.not_in(self._coo_submit_contract_ids()))
        conditions.append(await self._period_scope_condition(await self._search_period_id(search)))
        return await self._page(page_no=page_no, page_size=page_size, conditions=conditions)

    async def coo_buffer(self, page_no: int, page_size: int, search: ContractQueryParam) -> PageResultSchema[ContractOutSchema]:
        """已初审待提交 COO 缓冲池：当前待办节点为「运营提交COO」的合约。"""
        conditions = await self._build_conditions(search, statuses=[STATUS_PENDING_REVIEW])
        conditions.append(ContractModel.id.in_(self._coo_submit_contract_ids()))
        conditions.append(await self._period_scope_condition(await self._search_period_id(search)))
        return await self._page(page_no=page_no, page_size=page_size, conditions=conditions)

    async def batch_submit_coo(self, data: ContractBatchSubmitSchema) -> ContractBatchSubmitOutSchema:
        """运营缓冲池一键批量提交 COO：逐份校验当前节点，单份失败不影响其他合约。"""
        submitted: list[int] = []
        failed: list[dict[str, Any]] = []
        for contract_id in data.contract_ids:
            try:
                async with self.db.begin_nested():
                    contract = await self._get_contract(contract_id, for_update=True)
                    task = await self._pending_task(contract)
                    node = await self._task_node(task)
                    if node != NODE_COO_SUBMIT:
                        raise CustomException(msg="当前合约不在「运营提交COO」节点", code=RET.CONFLICT.code)
                    await self.approve(ContractApproveSchema(contract_id=contract_id))
                submitted.append(contract_id)
            except CustomException as exc:
                failed.append({"contract_id": contract_id, "msg": exc.msg})
        return ContractBatchSubmitOutSchema(submitted=submitted, failed=failed)

    def _pending_node_contract_ids(self, node_key: str):
        """有进行中实例、且当前待办节点为指定引擎节点的合约ID子查询。"""
        return (
            select(ApprovalInstanceModel.biz_id)
            .select_from(ApprovalInstanceModel)
            .join(WorkflowTaskModel, WorkflowTaskModel.instance_id == ApprovalInstanceModel.id)
            .join(ApprovalNodeModel, ApprovalNodeModel.id == WorkflowTaskModel.node_id)
            .where(
                ApprovalInstanceModel.biz_type == CONTRACT_BIZ_TYPE,
                ApprovalInstanceModel.status == INSTANCE_PENDING,
                ApprovalInstanceModel.is_deleted.is_(False),  # noqa: E712
                WorkflowTaskModel.status == TASK_PENDING,
                WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
                ApprovalNodeModel.node_key == node_key,
            )
        )

    def _coo_submit_contract_ids(self):
        """已初审待提交 COO 缓冲池（当前待办节点为 coo_submit）的合约ID子查询。"""
        return self._pending_node_contract_ids(NODE_COO_SUBMIT)

    async def pending_sign(self, page_no: int, page_size: int, search: ContractPendingSignQueryParam) -> PageResultSchema[ContractOutSchema]:
        """签约列表：按签约状态区分「待发起」「待乙方签」「待甲方签」「已拒签」「已归档生效」。

        全部签约状态包含已归档生效（1209 评审：签约状态筛选覆盖 5 态）。

        `mine=True` 时只保留当前用户需要处理的合约（与 P2.5 待办中心的
        `contract_sign` 来源同口径），避免非签约人看到并点击无效的签署按钮。
        """
        conditions: list[Any] = [ContractModel.is_deleted.is_(False)]
        if search.tab == "pending_init":
            conditions.append(
                and_(
                    ContractModel.approval_status == STATUS_CEO_APPROVED,
                    ContractModel.sign_status == SIGN_UNSIGNED,
                    ContractModel.archived_at.is_(None),
                )
            )
        elif search.tab == "pending_rejected":
            conditions.append(ContractModel.sign_status == SIGN_REJECTED)
        elif search.tab == "pending_b":
            conditions.append(ContractModel.sign_status == SIGN_INITIATED)
        elif search.tab == "pending_a":
            conditions.append(ContractModel.sign_status == SIGN_PARTY_B)
        elif search.tab == "signed":
            conditions.append(ContractModel.sign_status == SIGN_BOTH)
        else:
            conditions.append(
                or_(
                    and_(
                        ContractModel.approval_status == STATUS_CEO_APPROVED,
                        ContractModel.sign_status == SIGN_UNSIGNED,
                        ContractModel.archived_at.is_(None),
                    ),
                    ContractModel.sign_status.in_(
                        (SIGN_INITIATED, SIGN_PARTY_B, SIGN_REJECTED, SIGN_BOTH)
                    ),
                )
            )
        if search.mine:
            roles = await get_user_role_codes(self.auth, self.db)
            matches = []
            if ROLE_DEPT_HEAD in roles:
                matches.append(and_(ContractModel.sign_status == SIGN_INITIATED, ContractModel.party_b_id == self._user_id()))
            if ROLE_CONTRACT_PARTY_A in roles:
                matches.append(and_(ContractModel.sign_status == SIGN_PARTY_B, ContractModel.party_a_id == self._user_id()))
            if ROLE_PRESIDENT_OFFICE_OPS in roles or has_admin_privilege(self.auth):
                matches.append(
                    and_(
                        ContractModel.approval_status == STATUS_CEO_APPROVED,
                        ContractModel.sign_status == SIGN_UNSIGNED,
                        ContractModel.archived_at.is_(None),
                    )
                )
                matches.append(ContractModel.sign_status == SIGN_REJECTED)
            conditions.append(or_(*matches) if matches else ContractModel.id < 0)
        period_id = await self._search_period_id(search)
        if search.period_id is not None or search.period_code:
            conditions.append(ContractModel.period_id == period_id if period_id is not None else ContractModel.id < 0)
        if search.dept_id is not None:
            conditions.append(ContractModel.dept_id == search.dept_id)
        if search.party_a_id is not None:
            conditions.append(ContractModel.party_a_id == search.party_a_id)
        if search.party_b_id is not None:
            conditions.append(ContractModel.party_b_id == search.party_b_id)
        if search.keyword:
            conditions.append(self._keyword_condition(search.keyword))
        conditions.append(await self._period_scope_condition(period_id))
        return await self._page(page_no=page_no, page_size=page_size, conditions=conditions)

    async def stats(self, search: ContractQueryParam) -> ContractStatsOutSchema:
        """统计卡片：总数 / 已提交 / 审批中 / 已通过 / 已签约 / 已驳回。

        一次聚合查询完成（不再把全部行读回 Python 计数），与列表共享同一套筛选条件。
        """
        conditions = await self._build_conditions(search)
        conditions.append(await self._period_scope_condition(await self._search_period_id(search)))
        stmt = select(
            func.count(ContractModel.id),
            func.sum(case((ContractModel.submitted_time.is_not(None), 1), else_=0)),
            func.sum(case((ContractModel.approval_status.in_(IN_APPROVAL_STATUSES), 1), else_=0)),
            func.sum(case((ContractModel.approval_status == STATUS_CEO_APPROVED, 1), else_=0)),
            func.sum(case((ContractModel.sign_status == SIGN_BOTH, 1), else_=0)),
            func.sum(case((ContractModel.approval_status == STATUS_REJECTED, 1), else_=0)),
        ).where(*conditions)
        total, submitted, in_approval, approved, signed, rejected = (await self.db.execute(stmt)).one()
        return ContractStatsOutSchema(
            total=int(total or 0),
            submitted=int(submitted or 0),
            in_approval=int(in_approval or 0),
            approved=int(approved or 0),
            signed=int(signed or 0),
            rejected=int(rejected or 0),
        )

    async def approval_stats(self, search: ContractQueryParam) -> ContractApprovalStatsOutSchema:
        """审批页顶部统计：一次聚合查询算出各状态数量，与各列表接口同口径。

        各统计项只是在同一组基础筛选（周期 / 部门 / 签约方 / 关键词 + 周期数据范围）上
        叠加状态、COO 缓冲池与「待我处理」条件，用条件聚合一次取回，
        避免前端为 7 个数字各发一次 `page_size=1` 的列表请求。
        """
        base = search.model_copy(
            update={
                "approval_status": None,
                "sign_status": None,
                "todo": False,
                "legacy_only": False,
                "incomplete_only": False,
            }
        )
        conditions = await self._build_conditions(base)
        conditions.append(await self._period_scope_condition(await self._search_period_id(search)))
        in_buffer = ContractModel.id.in_(self._coo_submit_contract_ids())
        out_buffer = ContractModel.id.not_in(self._coo_submit_contract_ids())
        pending = ContractModel.approval_status.in_(PENDING_STATUSES)
        todo_ids = sorted(await self._approval_todo_ids(select(ContractModel.id).where(*conditions, pending)))

        def counted(*extra: Any):
            return func.sum(case((and_(*extra), 1), else_=0))

        can_buffer = has_admin_privilege(self.auth) or "module_perf:contract:approve" in self.auth.permissions
        columns = [
            counted(pending, out_buffer, ContractModel.id.in_(todo_ids)),
            counted(ContractModel.approval_status == STATUS_PENDING_EMT, out_buffer),
            counted(ContractModel.approval_status == STATUS_PENDING_REVIEW, out_buffer),
            counted(ContractModel.approval_status == STATUS_PENDING_COO, out_buffer),
            counted(ContractModel.approval_status.in_(REVIEWED_STATUSES)),
            counted(ContractModel.approval_status == STATUS_REJECTED),
        ]
        if can_buffer:
            columns.append(counted(ContractModel.approval_status == STATUS_PENDING_REVIEW, in_buffer))
        row = (await self.db.execute(select(*columns).where(*conditions))).one()
        return ContractApprovalStatsOutSchema(
            todo=int(row[0] or 0),
            pending_emt=int(row[1] or 0),
            pending_review=int(row[2] or 0),
            pending_coo=int(row[3] or 0),
            reviewed=int(row[4] or 0),
            rejected=int(row[5] or 0),
            coo_buffer=int(row[6] or 0) if can_buffer else None,
        )

    async def detail(self, id: int) -> ContractDetailOutSchema:
        """合约详情（含目标与审批时间轴），记录级数据范围校验。"""
        contract = await self._get_contract(id)
        await self._assert_visible(contract)
        return await self._to_detail(contract)

    async def options(self, period_id: int | None = None) -> ContractOptionsOutSchema:
        """目标制定页选项：全部周期 + 当前用户可写的考核部门 + 取数源候选部门。"""
        period_rows = (await self.db.execute(select(PeriodModel).order_by(PeriodModel.period_code.asc()))).scalars().all()
        periods = [self._period_option(period) for period in period_rows]
        return ContractOptionsOutSchema(
            periods=periods,
            depts=await self._dept_options(period_id),
            source_depts=await self._source_dept_names(),
        )

    async def _source_dept_names(self) -> list[str]:
        """取数源候选：启用的一级部门名称。"""
        rows = await self.db.execute(
            select(DeptModel.name)
            .where(
                DeptModel.is_deleted.is_(False),  # noqa: E712
                DeptModel.status == 0,
                DeptModel.parent_id.is_(None),
            )
            .order_by(DeptModel.order.asc(), DeptModel.id.asc())
        )
        return [name for (name,) in rows.all()]

    async def source_dept_names(self) -> list[str]:
        """公开的取数源候选；AI 填充与目标页使用同一口径。"""
        return await self._source_dept_names()

    async def strategy_options(self, dept_id: int, period_id: int | None = None) -> list[ContractStrategyOptionSchema]:
        """战略承接选项：部门对应的 active 二级策略（旧库 dept_id 全空，按展示名称精确匹配）。"""
        dept = await self._get_dept(dept_id)
        await self._assert_dept_readable(dept.id, period_id)
        if INDEX_TYPE_STRATEGY not in await self._visible_types(dept_id, period_id):
            return []
        return [
            ContractStrategyOptionSchema(
                id=strategy.id,
                uuid=strategy.uuid,
                strategy_name=level1_name or "",
                index_name=strategy.name,
                measure_dimension=strategy.measurement_dimension,
                annual_target=strategy.annual_target,
            )
            for strategy, level1_name in await self._strategy_rows(dept, period_id)
        ]

    async def _strategy_year(self, period_id: int | None) -> int | None:
        period = await self.db.get(PeriodModel, period_id) if period_id is not None else None
        return period.start_date.year if period and period.start_date else None

    async def _strategy_rows(self, dept: DeptModel, period_id: int | None) -> list[tuple[StrategyL2Model, str | None]]:
        stmt = contract_strategy_rows(dept.id, dept.name, await self._strategy_year(period_id))
        return list((await self.db.execute(stmt)).tuples())

    async def library_options(self, dept_id: int | None, index_type: str | None, keyword: str | None, period_id: int | None = None) -> list[ContractLibraryOptionSchema]:
        """指标库选项：复用指标库服务（同一事务、同一套启停/分类口径），不复制查询逻辑。

        受限角色（财务/人力BP）只能看到并选择本角色可维护的指标类型；指定部门时按
        「推荐应用组织」过滤，留空或「通用」的指标一并命中（方案 §3.1 查询口径）。
        """
        if dept_id is not None:
            await self._assert_dept_readable(dept_id, period_id)
        write_types = await self._index_write_types(dept_id, period_id)
        if dept_id is not None:
            visible = await self._visible_types(dept_id, period_id)
            write_types = visible if write_types is None else visible & write_types
        if index_type and write_types is not None and index_type not in write_types:
            raise CustomException(msg=f"当前身份只能选择{'、'.join(sorted(write_types))}", code=RET.FORBIDDEN.code)
        page = await IndexLibraryService(self.auth, self.db).page(
            page_no=1,
            page_size=200,
            search=IndexQueryParam(keyword=keyword, index_type=index_type, usable=True, dept_id=dept_id),
        )
        items = page.items if write_types is None else [item for item in page.items if item.index_type in write_types]
        return [
            ContractLibraryOptionSchema(
                id=item.id or 0,
                uuid=item.uuid,
                version=item.updated_time.isoformat() if item.updated_time else None,
                name=item.name,
                index_type=item.index_type,
                attribute=item.attribute,
                category=item.category,
                definition=item.definition,
                target_ref=item.target_ref,
                source_dept=item.source_dept_name,
                dept_names=item.dept_names,
            )
            for item in items
        ]

    async def target_sheet(self, contract_id: int | None, dept_id: int | None, period_id: int | None) -> ContractTargetSheetOutSchema:
        """目标制定页整表：优先按合约 ID 取，否则按部门 + 周期取（没有合约时返回空表）。"""
        contract: ContractModel | None = None
        if contract_id is not None:
            contract = await self._get_contract(contract_id)
            await self._assert_visible(contract)
            dept_id, period_id = contract.dept_id, contract.period_id
        if dept_id is None or period_id is None:
            raise CustomException(msg="请选择考核部门与考核周期", code=RET.PARAMERR.code)
        await self._assert_dept_readable(dept_id, period_id)

        await self._get_dept(dept_id)
        period = await self._get_period(period_id)
        if contract is None:
            contract = await self._find_contract(dept_id=dept_id, period_id=period_id)
        field_permissions = await self._target_field_levels(dept_id, period_id)
        write_types = await self._index_write_types(dept_id, period_id)
        visible = await self._visible_types(dept_id, period_id)
        if write_types is not None:
            write_types &= visible
        policy = sorted(write_types) if write_types is not None else None
        can_edit, can_submit = await self._capabilities(
            dept_id=dept_id,
            period_id=period_id,
            approval_status=contract.approval_status if contract is not None else STATUS_DRAFT,
            party_b_id=contract.party_b_id if contract is not None else None,
        )
        # 能否「提交给乙方」：财务/人力BP/战略管理在可编辑状态下提交本人负责的部分；
        # 能直接提交审批的身份（乙方本人/运营）不再显示第二个提交按钮。
        can_edit = can_edit and write_types != frozenset()
        ready = {k: v for k, v in self._section_ready(contract).items() if CONTRACT_SECTION_TYPES[k] & visible}
        option = await self._dept_option(dept_id)
        if option:
            option.dept_type = await self._org_type(dept_id, period_id)
        can_submit_section = can_edit and not can_submit and bool(await self._section_keys(dept_id, period_id))
        if contract is not None:
            targets = await self._targets(contract.id)
            detail = await self._to_detail(contract, targets)
            return ContractTargetSheetOutSchema(
                index_type_counts=Counter(row.index_type for row in targets if row.index_type),
                contract=detail,
                targets=detail.targets,
                field_permissions=field_permissions,
                index_write_types=policy,
                can_edit=can_edit,
                can_submit=can_submit,
                can_submit_section=can_submit_section,
                section_ready=ready,
                visible_index_types=sorted(visible),
                dept=option,
                period=self._period_option(period),
            )
        return ContractTargetSheetOutSchema(
            contract=None,
            targets=[],
            field_permissions=field_permissions,
            index_write_types=policy,
            can_edit=can_edit,
            can_submit=can_submit,
            can_submit_section=can_submit_section,
            section_ready=ready,
            visible_index_types=sorted(visible),
            dept=option,
            period=self._period_option(period),
        )

    async def signed_snapshot(self, *, dept_id: int, period_id: int | None, period_code: str | None) -> ContractSignedOutSchema:
        """已签约合约与指标明细数据契约（评价模块取数入口）。

        只返回**双方签署完成**（`both_signed`）的合约：此时目标行已不可编辑，`signed_time`
        即冻结时间；优先读取签约时冻结的版本快照（历史版本仅追加、不回写），没有版本行的
        历史合约回落到实时目标行。指标明细以 `uuid` 为稳定主键，供 `biz_self_eval`
        等下游表引用，不再依赖名称字符串匹配（名称可重复、可改名）。
        """
        resolved_period_id = await self._resolve_period_id(period_id=period_id, period_code=period_code)
        if resolved_period_id is None:
            raise CustomException(msg="请选择考核周期", code=RET.PARAMERR.code)
        await self._assert_dept_readable(dept_id, resolved_period_id)
        contract = await self._find_contract(dept_id=dept_id, period_id=resolved_period_id)
        if contract is None or contract.sign_status != SIGN_BOTH:
            raise CustomException(msg="该部门本期不存在已签署完成的合约", code=RET.NOT_FOUND.code)

        period = await self._get_period(contract.period_id)
        levels = await self._target_field_levels(contract.dept_id, contract.period_id)
        version = await self._latest_version(contract.id)
        if version is not None:
            out = ContractSignedOutSchema.model_validate(version.snapshot)
            out.period_code = period.period_code
            out.version_no = version.version_no
            # 以版本行作为来源事实，避免历史快照 JSON 缺少标记时被误认为真实签约快照
            out.snapshot_origin = version.snapshot_origin
        else:
            out = self._signed_out(
                contract=contract,
                period=period,
                targets=await self._targets(contract.id),
                version_no=contract.version_no,
                snapshot_origin="live",
            )
        section = await self._section_detail_types(contract.dept_id, contract.period_id)
        if section is not None:
            out.targets = [target for target in out.targets if target.index_type in section]
        out.targets = [mask_hidden_fields(target, levels, TARGET_FIELD_ALIASES) for target in out.targets]
        return out

    async def versions(self, id: int) -> list[ContractVersionOutSchema]:
        """合约冻结版本历史（新版本在前）及相对上一版本的差异。

        快照与差异都先按当前身份的字段权限脱敏，再返回给前端；版本行只读，
        差异口径完全由服务端生成，避免前端各自拼装出不同的“版本变更”。
        """
        contract = await self._get_contract(id)
        await self._assert_visible(contract)
        rows = (
            await self.db.execute(
                select(ContractVersionModel)
                .where(
                    ContractVersionModel.contract_id == contract.id,
                    ContractVersionModel.is_deleted.is_(False),
                )
                .order_by(ContractVersionModel.version_no.desc())
            )
        ).scalars().all()
        levels = await self._target_field_levels(contract.dept_id, contract.period_id)
        snapshots = [self._masked_snapshot(row.snapshot, levels) for row in rows]
        section = await self._section_detail_types(contract.dept_id, contract.period_id)
        if section is not None:
            for snapshot in snapshots:
                snapshot["targets"] = [t for t in snapshot["targets"] if t.get("index_type") in section]
        # rows 为新→旧；同一轮遍历中当前行的“上一版本”是它后面最近的一条带旧版本号记录
        result: list[ContractVersionOutSchema] = []
        for index, row in enumerate(rows):
            previous = next(
                (snapshot for older, snapshot in zip(rows[index + 1 :], snapshots[index + 1 :], strict=False) if older.version_no < row.version_no),
                None,
            )
            result.append(
                ContractVersionOutSchema(
                    id=row.id,
                    contract_id=row.contract_id,
                    version_no=row.version_no,
                    version_type=row.version_type,
                    snapshot_origin=row.snapshot_origin,
                    reason=row.reason,
                    operator_name=row.operator_name,
                    created_time=row.created_time,
                    snapshot=snapshots[index],
                    diff=self._version_diff(previous, snapshots[index]) if previous is not None else None,
                )
            )
        return result

    @staticmethod
    def _masked_snapshot(snapshot: dict[str, Any], levels: dict[str, str]) -> dict[str, Any]:
        """版本快照 → 当前身份可见的出参（目标列沿用目标制定页的字段权限）。"""
        signed = ContractSignedOutSchema.model_validate(snapshot)
        signed.targets = [mask_hidden_fields(target, levels, TARGET_FIELD_ALIASES) for target in signed.targets]
        return signed.model_dump(mode="json")

    @classmethod
    def _version_diff(cls, previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
        """比较两个不可变快照，返回 Frappe/OpenMetadata 风格的字段与目标行差异。"""
        previous_header, current_header = cls._snapshot_header(previous), cls._snapshot_header(current)
        added, updated, deleted = [], [], []
        for name in VERSION_DIFF_HEADER_FIELDS:
            old, new = previous_header.get(name), current_header.get(name)
            if old == new:
                continue
            if name not in previous_header:
                added.append({"name": name, "newValue": new})
            elif name not in current_header:
                deleted.append({"name": name, "oldValue": old})
            else:
                updated.append({"name": name, "oldValue": old, "newValue": new})

        previous_targets = {cls._target_key(target): target for target in previous.get("targets") or []}
        current_targets = {cls._target_key(target): target for target in current.get("targets") or []}
        targets_added = [cls._target_summary(current_targets[key]) for key in current_targets.keys() - previous_targets.keys()]
        targets_removed = [cls._target_summary(previous_targets[key]) for key in previous_targets.keys() - current_targets.keys()]
        targets_updated = []
        for key in current_targets.keys() & previous_targets.keys():
            old, new = previous_targets[key], current_targets[key]
            changes = [
                {"name": name, "oldValue": old.get(name), "newValue": new.get(name)}
                for name in VERSION_DIFF_TARGET_FIELDS
                if old.get(name) != new.get(name)
            ]
            if changes:
                targets_updated.append(
                    {
                        "uuid": new.get("uuid"),
                        "id": new.get("id"),
                        "index_name": new.get("index_name"),
                        "changes": changes,
                    }
                )
        return {
            "previousVersion": previous.get("version_no"),
            "fieldsAdded": added,
            "fieldsUpdated": updated,
            "fieldsDeleted": deleted,
            "targetsAdded": sorted(targets_added, key=lambda item: item.get("seq") or 0),
            "targetsRemoved": sorted(targets_removed, key=lambda item: item.get("seq") or 0),
            "targetsUpdated": sorted(targets_updated, key=lambda item: item.get("index_name") or ""),
        }

    @staticmethod
    def _snapshot_header(snapshot: dict[str, Any]) -> dict[str, Any]:
        """差异比较用的头部摘要；目标合计按快照目标行现算，兼容未落合计字段的历史快照。"""
        targets = snapshot.get("targets") or []
        weights = [target.get("weight") for target in targets if target.get("weight") not in (None, "")]
        caps = [target.get("cap_score") for target in targets if target.get("cap_score") not in (None, "")]
        team_weights = [
            target.get("weight")
            for target in targets
            if target.get("index_type") in TEAM_INDEX_TYPES and target.get("weight") not in (None, "")
        ]
        header = {name: snapshot.get(name) for name in VERSION_DIFF_HEADER_FIELDS if name in snapshot}
        header.update(
            {
                "target_count": len(targets),
                "weight_total": decimal_to_str(sum((parse_decimal(value, "权重") or Decimal("0") for value in weights), Decimal("0"))) if weights else None,
                "cap_score_total": decimal_to_str(sum((parse_decimal(value, "赋分上限") or Decimal("0") for value in caps), Decimal("0"))) if caps else None,
                "team_weight_total": decimal_to_str(sum((parse_decimal(value, "权重") or Decimal("0") for value in team_weights), Decimal("0"))) if team_weights else None,
            }
        )
        return header

    @staticmethod
    def _target_key(target: dict[str, Any]) -> str:
        """目标行差异主键：uuid 稳定优先，历史快照缺 uuid 时退化到主键/序号。"""
        return str(target.get("uuid") or (f"id:{target['id']}" if target.get("id") is not None else f"seq:{target.get('seq')}"))

    @staticmethod
    def _target_summary(target: dict[str, Any]) -> dict[str, Any]:
        return {
            "uuid": target.get("uuid"),
            "id": target.get("id"),
            "seq": target.get("seq"),
            "index_name": target.get("index_name"),
            "index_type": target.get("index_type"),
            "weight": target.get("weight"),
            "cap_score": target.get("cap_score"),
        }

    async def backfill_signed_versions(self, *, dry_run: bool = True) -> int:
        """为历史已签约但缺版本快照的合约补齐 V1（幂等）。

        自评与评分在签约后只应读冻结快照；存量合约若在快照上线前签署，
        在此补一份与当时实时目标一致的 V1，避免继续依赖可变行。
        """
        contracts = (
            await self.db.execute(
                select(ContractModel).where(
                    ContractModel.sign_status == SIGN_BOTH,
                    ContractModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        pending = 0
        for contract in contracts:
            latest = await self._latest_version(contract.id)
            if latest is not None:
                if contract.version_no != latest.version_no and not dry_run:
                    contract.version_no = latest.version_no
                continue
            pending += 1
            if not dry_run:
                # 无版本行时当前指针视为未冻结，从 V1 重新建立
                contract.version_no = 0
                await self._freeze_contract_version(
                    contract,
                    version_type="signed",
                    snapshot_origin="backfill",
                    reason="历史签约合约版本快照补齐（按当前目标重建，非签约时快照）",
                )
        if not dry_run:
            await self.db.flush()
        return pending

    async def _latest_version(self, contract_id: int) -> ContractVersionModel | None:
        return (
            await self.db.execute(
                select(ContractVersionModel)
                .where(
                    ContractVersionModel.contract_id == contract_id,
                    ContractVersionModel.is_deleted.is_(False),
                )
                .order_by(ContractVersionModel.version_no.desc())
                .limit(1)
            )
        ).scalars().first()

    async def _freeze_contract_version(
        self,
        contract: ContractModel,
        *,
        version_type: str = "signed",
        snapshot_origin: str = "signing",
        reason: str | None = None,
    ) -> ContractVersionModel:
        """写入不可变版本快照并把合约指向新版本（与签约状态流转同一事务）。

        `snapshot_origin` 区分真实签约时写入的快照与历史重建快照：
        `signing` 只能由双签终态调用，`backfill` 仅由历史补齐脚本使用。
        """
        if snapshot_origin not in {"signing", "backfill"}:
            raise CustomException(msg="快照来源只能是 signing 或 backfill", code=RET.PARAMERR.code)
        period = await self._get_period(contract.period_id)
        version_no = contract.version_no + 1
        payload = self._signed_payload(
            contract=contract,
            period=period,
            targets=await self._targets(contract.id),
            version_no=version_no,
            snapshot_origin=snapshot_origin,
        )
        version = ContractVersionModel(
            contract_id=contract.id,
            version_no=version_no,
            version_type=version_type,
            snapshot_origin=snapshot_origin,
            reason=reason,
            operator_name=self._operator_name(),
            snapshot=payload,
            created_id=self._user_id(),
            updated_id=self._user_id(),
        )
        self.db.add(version)
        contract.version_no = version_no
        contract.updated_id = self._user_id()
        await self.db.flush()
        return version

    def _signed_out(
        self,
        *,
        contract: ContractModel,
        period: PeriodModel,
        targets: list[ContractTargetModel],
        version_no: int,
        snapshot_origin: str,
    ) -> ContractSignedOutSchema:
        return ContractSignedOutSchema(
            contract_id=contract.id,
            contract_uuid=contract.uuid,
            period_id=contract.period_id,
            period_code=period.period_code,
            dept_id=contract.dept_id,
            dept_name=contract.dept_name,
            dept_type=contract.dept_type,
            owner_name=contract.owner_name,
            party_a_id=contract.party_a_id,
            party_a_name=contract.party_a_name,
            party_b_id=contract.party_b_id,
            party_b_name=contract.party_b_name,
            party_b_signed_time=contract.party_b_signed_time,
            party_a_signed_time=contract.party_a_signed_time,
            signed_time=contract.signed_time,
            frozen_time=contract.signed_time,
            version_no=version_no,
            snapshot_origin=snapshot_origin,
            targets=[self._signed_target(target) for target in targets],
        )

    def _signed_payload(
        self,
        *,
        contract: ContractModel,
        period: PeriodModel,
        targets: list[ContractTargetModel],
        version_no: int,
        snapshot_origin: str,
    ) -> dict[str, Any]:
        """版本快照载荷：字段名与 `ContractSignedOutSchema` 一致，读写共用一份契约。"""
        payload = self._signed_out(
            contract=contract,
            period=period,
            targets=targets,
            version_no=version_no,
            snapshot_origin=snapshot_origin,
        ).model_dump(mode="json")
        return payload

    @staticmethod
    def _signed_target(target: ContractTargetModel) -> ContractSignedTargetOutSchema:
        return ContractSignedTargetOutSchema(
            id=target.id,
            uuid=target.uuid,
            seq=target.seq,
            source=target.source,
            strategy_name=target.strategy_name,
            index_name=target.index_name,
            index_type=target.index_type,
            attribute=target.attribute,
            data_source_dept=target.data_source_dept,
            measure_dimension=target.measure_dimension,
            annual_target=target.annual_target,
            weight=target.weight,
            cap_score=target.cap_score,
            excess_score=_excess_score(target.weight, target.cap_score),
            strategy_level2_id=target.strategy_level2_id,
            index_library_uuid=target.index_library_uuid,
            index_snapshot=target.index_snapshot,
            review_opinion=target.review_opinion,
            emt_opinion=target.emt_opinion,
            coo_opinion=target.coo_opinion,
            ceo_opinion=target.ceo_opinion,
        )

    # ==================== 写：目标整表保存 ====================

    async def save_targets(self, data: ContractTargetSaveSchema) -> ContractDetailOutSchema:
        """保存目标草稿（不存在则创建合约）。

        - 写入前锁合约行（并发保存/提交串行化），新建时用嵌套事务兜住 dept+period 唯一键竞争；
        - 战略指标按部门战略承接自动带入并去重，再整表同步（同一次保存内不会产生重复行）；
        - G6 第一道闸：整表保存时，若所有目标都已填权重，合计必须 = 100；存在未填权重则允许存草稿。
        """
        dept = await self._get_dept(data.dept_id)
        period = await self._get_period(data.period_id)
        await self._assert_dept_writable(dept.id, period.id)

        contract = await self._find_contract(dept_id=dept.id, period_id=period.id, for_update=True)
        if data.contract_id is not None and (contract is None or contract.id != data.contract_id):
            raise CustomException(msg="合约不存在", code=RET.NOT_FOUND.code)
        created = contract is None
        if created:
            try:
                # 两个请求同时首次保存时只有一方能插入成功；失败方回到外层事务后按已存在合约继续。
                async with self.db.begin_nested():
                    contract = await self._create_contract(dept=dept, period=period)
            except IntegrityError:
                if contract in self.db:
                    self.db.expunge(contract)
                contract = await self._find_contract(dept_id=dept.id, period_id=period.id, for_update=True)
                if contract is None:
                    raise CustomException(msg="合约创建冲突，请刷新后重试", code=RET.CONFLICT.code) from None
                created = False
        if not created:
            self._assert_not_archived(contract)
            if contract.approval_status not in EDITABLE_STATUSES:
                raise CustomException(msg="仅草稿或已驳回状态的合约可编辑", code=RET.CONFLICT.code)
            contract.updated_id = self._user_id()

        existing = [] if created else await self._targets(contract.id)
        before = None if created else self._contract_snapshot(contract, existing)
        contract.dept_type = await self._org_type(dept.id, period.id)
        targets = await self._sync_targets(contract=contract, items=data.targets, existing_rows=existing)
        # 再次保存 = 撤回自己「提交给乙方」的完成标记，乙方看到的就是「编制中」
        for key in await self._section_keys(dept.id, period.id):
            setattr(contract, f"{key}_ready", False)
        await self.db.flush()
        await self.db.refresh(contract)
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_CREATE if created else AUDIT_TYPE_UPDATE,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=(
                f"新建合约草稿：{contract.dept_name}（{len(targets)} 项指标）"
                if created
                else f"保存合约目标：{contract.dept_name}（{len(targets)} 项指标，权重合计 {decimal_to_str(_sum_optional([t.weight for t in targets])) or '未填'}）"
            ),
            before_data=before,
            after_data=self._contract_snapshot(contract, targets),
        )
        return await self._to_detail(contract, targets=targets)

    async def submit_section(self, data: ContractTargetSaveSchema) -> ContractTargetSheetOutSchema:
        """财务/人力BP/战略管理把本人负责的部分提交给乙方部门负责人。

        - 先按整表保存（权限、来源锁定、权重闸门与保存草稿同源），再给本角色对应的段打完成标记；
        - 只标记自己的段，不推进审批状态：审批由乙方确认后点「提交审批」发起；
        - 提交前校验该段目标值已录完（权重由乙方统筹，段位提交不卡权重）；
        - 返回整表，前端据此刷新按钮与进度卡，无需二次请求。
        """
        sections = await self._section_keys(data.dept_id, data.period_id)
        if not sections:
            raise CustomException(msg="当前身份没有需要提交的编制部分", code=RET.FORBIDDEN.code)
        detail = await self.save_targets(data)
        contract = await self._get_contract(detail.id, for_update=True)
        targets = await self._targets(contract.id)
        for key in sorted(sections):
            self._check_section_ready(targets, key)
            if key == "hrbp":
                self._check_team_weight(targets)
            setattr(contract, f"{key}_ready", True)
        contract.updated_id = self._user_id()
        await self.db.flush()
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_UPDATE,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=(
                f"提交{'/'.join(CONTRACT_SECTION_LABELS[key] for key in sorted(sections))}"
                f"给乙方部门负责人：{contract.dept_name}"
            ),
        )
        if contract.party_b_id and contract.party_b_id != self._user_id():
            # 站内通知乙方：事件与业务同事务写入，由 Outbox 投递器补建通知行（铃铛未读）
            self.db.add(
                WorkflowOutboxModel(
                    aggregate_type="contract",
                    aggregate_id=str(contract.id),
                    event_type=EVENT_CONTRACT_SECTION_SUBMITTED,
                    payload={
                        "contract_id": contract.id,
                        "recipient_id": contract.party_b_id,
                        "section_label": "、".join(CONTRACT_SECTION_LABELS[key] for key in sorted(sections)),
                        "operator_name": self._operator_name(),
                    },
                    dedup_key=f"contract:{contract.id}:section-submit:{uuid4().hex}",
                    created_id=self._user_id(),
                    updated_id=self._user_id(),
                )
            )
            await self.db.flush()
        return await self.target_sheet(contract_id=contract.id, dept_id=None, period_id=None)

    # ==================== 写：提交 / 重提 ====================

    async def submit(self, data: ContractSubmitSchema) -> ContractDetailOutSchema:
        """提交审批：由 P2 流程实例推进，`draft` / `rejected` → 待初审，驳回后轮次 +1。

        业务校验（目标值、权重齐备 = 100、团队管理指标 ≤10%）在启动流程前完成；
        状态流转由 `ContractWorkflowAdapter` 在节点进入时投影回合约，服务层不再维护
        第二套审批推进逻辑。
        """
        contract = await self._get_contract(data.contract_id, for_update=True)
        self._assert_not_archived(contract)
        await self._assert_dept_writable(contract.dept_id, contract.period_id, submit=True)
        if contract.approval_status not in EDITABLE_STATUSES:
            raise CustomException(msg="仅草稿或已驳回状态的合约可提交", code=RET.CONFLICT.code)
        targets = await self._ensure_strategy_targets(contract)
        visible = await self._visible_types(contract.dept_id, contract.period_id)
        if any(row.index_type not in visible for row in targets):
            raise CustomException(msg="组织类型已变化，请重新保存合约后再提交", code=RET.CONFLICT.code)
        if not targets:
            raise CustomException(msg="至少需要 1 个指标才能提交", code=RET.PARAMERR.code)
        if not all((contract.emt_id, contract.party_a_id, contract.party_b_id)):
            await self._fill_missing_parties(contract)
        if not contract.emt_id:
            raise CustomException(msg="分管 EMT 不能为空", code=RET.PARAMERR.code)
        if not contract.party_b_id:
            raise CustomException(msg="被考核人（乙方）不能为空", code=RET.PARAMERR.code)

        # 提交前逐条校验目标值（需求 4.2.2）+ G6 权重齐备且合计 = 100 + 团队管理指标 ≤10%
        self._check_targets_ready(targets)
        self._check_weight_total(_weight_values(targets), require_complete=True)
        self._check_team_weight(targets)
        if has_admin_privilege(self.auth) and self.auth.role_permissions is None:
            raise CustomException(msg="提交审批需由被考核人办理", code=RET.FORBIDDEN.code)
        if contract.party_b_id != self._user_id():
            raise CustomException(msg="仅被考核人本人可提交经营合约审批", code=RET.FORBIDDEN.code)
        org_type = await self._org_type(contract.dept_id, contract.period_id)
        missing = missing_index_types(org_type, {row.index_type for row in targets})
        if missing:
            raise CustomException(
                msg=f"指标类型不完整（{org_type}），缺少：{'、'.join(missing)}",
                code=RET.PARAMERR.code,
            )
        # 流程必须已发布且等于已确认的四级审批链，避免运行未确认规则
        await require_contract_workflow(self.db)

        resubmit = contract.approval_status == STATUS_REJECTED
        before = self._contract_snapshot(contract, targets)
        if resubmit:
            contract.submit_count += 1
        if contract.sign_status == SIGN_REJECTED:
            # 拒签退回后重新审批，签约流程从「待运营发起」重新开始
            contract.sign_status = SIGN_UNSIGNED
        contract.submitted_time = datetime.now(UTC)
        contract.reject_reason = None
        contract.updated_id = self._user_id()
        await self.db.flush()

        engine = WorkflowRuntimeEngine.for_auth(self.auth)
        last_instance = await self._last_instance(contract.id) if resubmit else None
        if last_instance is not None and last_instance.status == INSTANCE_APPROVED:
            # 签约拒签退回时上一轮实例已通过，重新审批开启下一轮新实例
            await engine.start(
                self.db,
                definition_code=CONTRACT_WORKFLOW_CODE,
                biz_type=CONTRACT_BIZ_TYPE,
                biz_id=contract.id,
                submitter=self._submitter(contract),
                biz_title=f"{contract.dept_name} 经营合约目标审批",
                period_id=contract.period_id,
                dept_id=contract.dept_id,
                idempotency_key=f"contract:{contract.id}:submit:{contract.submit_count}",
                round_no=last_instance.round + 1,
            )
        elif last_instance is not None:
            await engine.resubmit(
                self.db,
                instance_id=last_instance.id,
                operator=self._operator(),
                idempotency_key=f"contract:{contract.id}:resubmit:{contract.submit_count}",
            )
        elif resubmit:
            raise CustomException(msg="该合约未接入公共审批流程，无法重新提交", code=RET.CONFLICT.code)
        else:
            await engine.start(
                self.db,
                definition_code=CONTRACT_WORKFLOW_CODE,
                biz_type=CONTRACT_BIZ_TYPE,
                biz_id=contract.id,
                submitter=self._submitter(contract),
                biz_title=f"{contract.dept_name} 经营合约目标审批",
                period_id=contract.period_id,
                dept_id=contract.dept_id,
                idempotency_key=f"contract:{contract.id}:submit:{contract.submit_count}",
            )

        await self._append_approval_record(
            contract,
            node=NODE_SUBMIT,
            action=ACTION_RESUBMIT if resubmit else ACTION_SUBMIT,
            comment=data.comment or ("重新提交审批" if resubmit else "提交审批"),
        )
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_SUBMIT,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=f"{'重新提交' if resubmit else '提交'}合约审批：{contract.dept_name}（第 {contract.submit_count + 1} 轮）",
            before_data=before,
            after_data=self._contract_snapshot(contract),
        )
        await self.db.flush()
        return await self._to_detail(contract)

    # ==================== 写：审批通过 / 驳回 ====================

    async def approve(self, data: ContractApproveSchema, *, expected_task_id: int | None = None) -> ContractDetailOutSchema:
        """当前节点审批通过：业务校验交给 P2 任务，意见/初审调整在本事务内先落库。

        - 任务归属与节点角色由 P2 `WorkflowPermissionChecker` 实时校验，不再另写一套；
        - 初审节点：可携带目标调整；**无论是否调整**都重新校验权重合计 = 100（G6）；
        - CEO 节点通过后由引擎终态回调把签约状态置为 `sign_initiated`。
        """
        contract = await self._get_contract(data.contract_id, for_update=True)
        await self._assert_visible(contract)
        if has_admin_privilege(self.auth) and self.auth.role_permissions is None:
            raise CustomException(msg="审批需由授权的业务角色办理", code=RET.FORBIDDEN.code)
        task = await self._pending_task(contract, expected_task_id=expected_task_id)
        node = await self._task_node(task)

        before = self._contract_snapshot(contract)
        opinions = await self._apply_opinions(contract=contract, node=node, items=data.opinions or [])
        adjustments = await self._apply_adjustments(contract=contract, node=node, items=data.adjustments or [])
        target_diffs = await self._apply_target_adds(
            contract=contract,
            node=node,
            items=data.target_adds,
        )
        target_diffs.extend(
            await self._apply_target_edits(
                contract=contract,
                node=node,
                items=data.target_edits,
                delete_ids=data.target_deletes,
            )
        )
        if node == NODE_REVIEW:
            # G6：初审无论是否调整都复核权重合计与团队管理指标上限
            targets = await self._targets(contract.id)
            self._check_weight_total(_weight_values(targets), require_complete=True)
            self._check_team_weight(targets)

        comment = data.comment or f"{NODE_LABEL[node]}通过"
        await WorkflowRuntimeEngine.for_auth(self.auth).act(
            self.db,
            task_id=task.id,
            operator=self._operator(),
            action=ACTION_APPROVE,
            comment=comment,
            idempotency_key=f"contract:{contract.id}:act:{task.id}:approve",
        )
        await self._append_approval_record(
            contract,
            node=node,
            action=ACTION_APPROVE,
            comment=comment,
            adjustments=adjustments or None,
            opinions=opinions or None,
            target_diffs=target_diffs or None,
        )
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_APPROVE,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=f"{NODE_LABEL[node]}通过：{contract.dept_name}" + (f"（调整 {len(adjustments)} 项目标）" if adjustments else ""),
            before_data=before,
            after_data=self._contract_snapshot(contract, adjustments=adjustments or None),
        )
        await self.db.flush()
        return await self._to_detail(contract)

    async def reject(self, data: ContractRejectSchema, *, expected_task_id: int | None = None) -> ContractDetailOutSchema:
        """COO 驳回直接退回运营提交，其他审批驳回由乙方修改重提。"""
        contract = await self._get_contract(data.contract_id, for_update=True)
        await self._assert_visible(contract)
        if has_admin_privilege(self.auth) and self.auth.role_permissions is None:
            raise CustomException(msg="审批需由授权的业务角色办理", code=RET.FORBIDDEN.code)
        task = await self._pending_task(contract, expected_task_id=expected_task_id)
        node = await self._task_node(task)

        before = self._contract_snapshot(contract)
        await WorkflowRuntimeEngine.for_auth(self.auth).act(
            self.db,
            task_id=task.id,
            operator=self._operator(),
            action=ACTION_REJECT,
            comment=data.comment,
            idempotency_key=f"contract:{contract.id}:act:{task.id}:reject",
        )
        await self._append_approval_record(contract, node=node, action=ACTION_REJECT, comment=data.comment)
        # 驳回流水属于上一轮，后续运营提交和 COO 审批记入新轮次。
        if node == NODE_COO and contract.approval_status == STATUS_PENDING_REVIEW:
            contract.submit_count += 1
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_REJECT,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=f"{NODE_LABEL[node]}驳回：{contract.dept_name}（{data.comment}）",
            before_data=before,
            after_data=self._contract_snapshot(contract),
        )
        await self.db.flush()
        return await self._to_detail(contract)

    # ==================== 写：历史在途合约兼容 ====================

    async def reset_legacy_in_flight(self, data: ContractLegacyResetSchema) -> ContractDetailOutSchema:
        """把接入 P2 前已提交、但没有流程实例的存量合约退回草稿，由被考核人重新提交。

        兼容范围仅限「审批状态在途 + 无进行中的 P2 实例」。操作只允许退回 `draft`，
        不允许写成任何通过/待审状态，也不补造审批记录；已接入 P2 的合约必须走正常
        审批或撤回，避免绕过工作流引擎直接篡改审批状态。轮次 +1，时间轴与审计留痕。
        """
        contract = await self._get_contract(data.contract_id, for_update=True)
        await self._assert_visible(contract)
        if contract.approval_status not in IN_APPROVAL_STATUSES:
            raise CustomException(msg="仅审批中的历史在途合约可执行兼容重置", code=RET.CONFLICT.code)
        if await self._pending_instance(contract.id) is not None:
            raise CustomException(
                msg="该合约已接入公共审批流程，请使用正常审批或撤回，不允许重置",
                code=RET.CONFLICT.code,
            )
        if not has_admin_privilege(self.auth):
            roles = await get_user_role_codes(self.auth, self.db)
            if ROLE_PRESIDENT_OFFICE_OPS not in roles:
                raise CustomException(msg="仅总裁办运营或管理员可重置历史在途合约", code=RET.FORBIDDEN.code)

        before = self._contract_snapshot(contract)
        previous = contract.approval_status
        previous_label = NODE_LABEL.get(STATUS_NODE.get(previous, ""), previous)
        contract.approval_status = STATUS_DRAFT
        contract.reject_reason = None
        contract.submit_count += 1
        contract.updated_id = self._user_id()
        await self.db.flush()
        await self._append_approval_record(
            contract,
            node=NODE_SYSTEM,
            action=ACTION_LEGACY_RESET,
            comment=f"兼容重置（{previous_label} → 草稿），重新提交后从初审开始：{data.reason}",
        )
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_UPDATE,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=f"历史在途合约兼容重置：{contract.dept_name}（{previous} → draft，{data.reason}）",
            before_data=before,
            after_data=self._contract_snapshot(contract),
        )
        await self.db.flush()
        return await self._to_detail(contract)

    # ==================== 写：发起考核（1209 评审） ====================

    async def _assert_evaluation_operator(self) -> None:
        if has_admin_privilege(self.auth):
            return
        roles = await get_user_role_codes(self.auth, self.db)
        if ROLE_PRESIDENT_OFFICE_OPS not in roles:
            raise CustomException(msg="仅总裁办运营或管理员可发起考核", code=RET.FORBIDDEN.code)

    async def launch_evaluation(self, data: ContractEvaluationLaunchSchema) -> ContractDetailOutSchema:
        """发起考核：签约归档后由运营/管理员解锁该部门 P7.1 完成情况录入。

        只记发起时间，不改审批/签约状态；已发起过直接 409，避免重复触发。
        """
        await self._assert_evaluation_operator()
        contract = await self._get_contract(data.contract_id, for_update=True)
        await self._assert_visible(contract)
        if contract.evaluation_launched_at is not None:
            raise CustomException(msg="该部门本期考核已发起，请勿重复操作", code=RET.CONFLICT.code)
        if contract.sign_status != SIGN_BOTH:
            raise CustomException(msg="仅双方签署完成的合约可发起考核", code=RET.CONFLICT.code)
        if contract.archived_at is not None:
            raise CustomException(msg="已归档的合约不可发起考核", code=RET.CONFLICT.code)
        await self._launch_evaluation(contract)
        return await self._to_detail(contract)

    async def launch_evaluation_batch(
        self, data: ContractEvaluationBatchLaunchSchema
    ) -> ContractEvaluationBatchLaunchOutSchema:
        """一键批量发起考核：扫描当前筛选范围（周期 + 可选部门）内可发起的合约。

        `dry_run=True` 只回预览清单（前端二次确认弹窗用），不写库。
        """
        await self._assert_evaluation_operator()
        await self._get_period(data.period_id)
        conditions = [
            ContractModel.is_deleted.is_(False),
            ContractModel.period_id == data.period_id,
            ContractModel.sign_status == SIGN_BOTH,
            ContractModel.archived_at.is_(None),
            ContractModel.evaluation_launched_at.is_(None),
        ]
        if data.dept_id is not None:
            conditions.append(ContractModel.dept_id == data.dept_id)
        if data.dept_type:
            conditions.append(ContractModel.dept_type == data.dept_type)
        scope = await self._scope(data.period_id)
        if scope is not None:
            conditions.append(ContractModel.dept_id.in_(scope) if scope else ContractModel.id < 0)
        rows = (
            (await self.db.execute(
                select(ContractModel).where(*conditions).order_by(ContractModel.id).with_for_update()
            )).scalars().all()
        )
        if not data.dry_run:
            for row in rows:
                await self._launch_evaluation(row)
        return ContractEvaluationBatchLaunchOutSchema(
            count=len(rows),
            dept_names=[row.dept_name for row in rows],
            dry_run=data.dry_run,
        )

    async def _launch_evaluation(self, contract: ContractModel) -> None:
        """写发起时间 + 审计 + 提醒自评人；状态校验与行锁由调用方负责。"""
        contract.evaluation_launched_at = datetime.now(UTC)
        contract.updated_id = self._user_id()
        await self.db.flush()
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_UPDATE,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=f"发起考核：{contract.dept_name}（解锁 P7.1 完成情况录入）",
        )
        if contract.party_b_id:
            self.db.add(
                WorkflowOutboxModel(
                    aggregate_type="contract",
                    aggregate_id=str(contract.id),
                    event_type=EVENT_CONTRACT_EVALUATION_LAUNCHED,
                    payload={"contract_id": contract.id, "recipient_id": contract.party_b_id},
                    dedup_key=f"contract:{contract.id}:evaluation-launch:{uuid4().hex}",
                    created_id=self._user_id(),
                    updated_id=self._user_id(),
                )
            )
            await self.db.flush()

    # ==================== 写：飞书催办（模拟） ====================

    # 卡点角色 → 责任方展示标签；具体姓名按合约快照或角色持有人解析
    REMIND_ROLE_LABELS = {
        ROLE_PRESIDENT_OFFICE_OPS: "运营",
        ROLE_COO: "COO",
        ROLE_CEO: "CEO",
        ROLE_DEPT_HEAD: "乙方",
        ROLE_EMT: "分管EMT",
        ROLE_CONTRACT_PARTY_A: "甲方",
    }

    async def remind(self, data: ContractRemindSchema) -> ContractRemindOutSchema:
        """向当前卡点责任人发送飞书催办（外部消息按需求先做模拟：只落审计与回执）。"""
        await self._assert_evaluation_operator()
        contract = await self._get_contract(data.contract_id)
        await self._assert_visible(contract)
        targets = await self._remind_targets(contract)
        if not targets:
            raise CustomException(msg="该合约已完成签约归档，无需催办", code=RET.CONFLICT.code)
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_UPDATE,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=f"飞书催办（模拟）：{contract.dept_name} → {'、'.join(targets)}",
        )
        await self.db.flush()
        return ContractRemindOutSchema(count=1, targets=targets)

    async def remind_batch(self, data: ContractRemindBatchSchema) -> ContractRemindOutSchema:
        """批量催办当前筛选范围内尚未完成签约归档的合约。"""
        await self._assert_evaluation_operator()
        await self._get_period(data.period_id)
        conditions = [
            ContractModel.is_deleted.is_(False),
            ContractModel.period_id == data.period_id,
            ContractModel.sign_status != SIGN_BOTH,
            ContractModel.archived_at.is_(None),
        ]
        if data.dept_id is not None:
            conditions.append(ContractModel.dept_id == data.dept_id)
        if data.dept_type:
            conditions.append(ContractModel.dept_type == data.dept_type)
        scope = await self._scope(data.period_id)
        if scope is not None:
            conditions.append(ContractModel.dept_id.in_(scope) if scope else ContractModel.id < 0)
        rows = (
            (await self.db.execute(select(ContractModel).where(*conditions).order_by(ContractModel.id)))
            .scalars()
            .all()
        )
        targets: set[str] = set()
        reminded = 0
        for contract in rows:
            people = await self._remind_targets(contract)
            if not people:
                continue
            reminded += 1
            targets.update(people)
            await record_audit_log(
                self.db,
                operator_id=self._user_id(),
                operator_name=self._operator_name(),
                operation_module=AUDIT_MODULE_CONTRACT,
                operation_type=AUDIT_TYPE_UPDATE,
                target_type="contract",
                target_id=contract.id,
                target_name=contract.dept_name,
                change_summary=f"飞书催办（模拟）：{contract.dept_name} → {'、'.join(people)}",
            )
        await self.db.flush()
        return ContractRemindOutSchema(count=reminded, targets=sorted(targets))

    async def _remind_targets(self, contract: ContractModel) -> list[str]:
        """当前卡点责任人（与合约总表「当前卡点与停留」同口径）；已签约归档返回空。"""
        if contract.sign_status == SIGN_BOTH or contract.archived_at is not None:
            return []
        role = self._holder_role(contract)
        if role is None:
            return []
        label = self.REMIND_ROLE_LABELS.get(role, role)
        if role == ROLE_DEPT_HEAD:
            return [f"{contract.party_b_name or '乙方'}({label})"]
        if role == ROLE_EMT:
            return [f"{contract.emt_name or '分管EMT'}({label})"]
        if role == ROLE_CONTRACT_PARTY_A:
            return [f"{contract.party_a_name or '甲方'}({label})"]
        names = await self._role_holder_names(role)
        return [f"{name}({label})" for name in names] or [label]

    @staticmethod
    def _holder_role(contract: ContractModel) -> str | None:
        """按审批/签约状态定位卡在谁手上（与前端 currentHolder 一致）。"""
        if contract.sign_status == SIGN_REJECTED:
            return ROLE_PRESIDENT_OFFICE_OPS
        if contract.approval_status == STATUS_REJECTED:
            return ROLE_DEPT_HEAD
        if contract.approval_status == STATUS_PENDING_EMT:
            return ROLE_EMT
        if contract.approval_status == STATUS_PENDING_REVIEW:
            return ROLE_PRESIDENT_OFFICE_OPS
        if contract.approval_status == STATUS_PENDING_COO:
            return ROLE_COO
        if contract.approval_status == STATUS_PENDING_CEO:
            return ROLE_CEO
        if contract.approval_status == STATUS_CEO_APPROVED:
            if contract.sign_status == SIGN_UNSIGNED:
                return ROLE_PRESIDENT_OFFICE_OPS
            if contract.sign_status == SIGN_INITIATED:
                return ROLE_DEPT_HEAD
            if contract.sign_status == SIGN_PARTY_B:
                return ROLE_CONTRACT_PARTY_A
            return None
        if contract.approval_status == STATUS_DRAFT:
            return ROLE_DEPT_HEAD
        return None

    async def _role_holder_names(self, code: str) -> list[str]:
        names = (
            (await self.db.execute(
                select(UserModel.name)
                .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
                .join(RoleModel, RoleModel.id == UserRolesModel.role_id)
                .where(
                    RoleModel.code == code,
                    UserModel.is_deleted.is_(False),
                    UserModel.status == 0,
                )
                .order_by(UserModel.id)
            )).scalars().all()
        )
        return [name for name in names if name][:5]

    # ==================== P2 流程辅助 ====================

    def _operator(self) -> PersonRef:
        identity = self.auth.identity if isinstance(self.auth.identity, dict) else {}
        return PersonRef(
            user_id=self._user_id(),
            name=self._operator_name(),
            role_code=identity.get("role_code"),
            dept_id=identity.get("dept_id"),
        )

    @staticmethod
    def _submitter(contract: ContractModel) -> PersonRef:
        return PersonRef(
            user_id=contract.party_b_id,
            name=contract.party_b_name,
            role_code=ROLE_DEPT_HEAD,
            dept_id=contract.dept_id,
        )

    async def _last_instance(self, contract_id: int) -> ApprovalInstanceModel | None:
        return (
            await self.db.execute(
                select(ApprovalInstanceModel)
                .where(
                    ApprovalInstanceModel.biz_type == CONTRACT_BIZ_TYPE,
                    ApprovalInstanceModel.biz_id == contract_id,
                    ApprovalInstanceModel.is_deleted.is_(False),
                )
                .order_by(ApprovalInstanceModel.id.desc())
                .limit(1)
            )
        ).scalars().first()

    async def _pending_instance(self, contract_id: int) -> ApprovalInstanceModel | None:
        return (
            await self.db.execute(
                select(ApprovalInstanceModel)
                .where(
                    ApprovalInstanceModel.biz_type == CONTRACT_BIZ_TYPE,
                    ApprovalInstanceModel.biz_id == contract_id,
                    ApprovalInstanceModel.status == INSTANCE_PENDING,
                    ApprovalInstanceModel.is_deleted.is_(False),
                )
                .order_by(ApprovalInstanceModel.id.desc())
                .limit(1)
            )
        ).scalars().first()

    async def _pending_task(self, contract: ContractModel, *, expected_task_id: int | None = None) -> WorkflowTaskModel:
        """当前用户在当前节点的待办；节点是否轮到本人最终仍由 P2 权限校验器复核。"""
        instance = await self._pending_instance(contract.id)
        if instance is None:
            raise CustomException(
                msg="该合约没有进行中的审批流程；若为接入公共流程前的历史数据，请由总裁办运营执行兼容重置",
                code=RET.CONFLICT.code,
            )
        task = (
            await self.db.execute(
                select(WorkflowTaskModel)
                .where(
                    WorkflowTaskModel.instance_id == instance.id,
                    WorkflowTaskModel.round == instance.round,
                    WorkflowTaskModel.status == TASK_PENDING,
                    WorkflowTaskModel.assignee_id == self._user_id(),
                    WorkflowTaskModel.is_deleted.is_(False),
                )
                .order_by(WorkflowTaskModel.id)
                .limit(1)
            )
        ).scalars().first()
        if task is None:
            raise CustomException(msg="您没有该合约当前节点的待办", code=RET.FORBIDDEN.code)
        if expected_task_id is not None and task.id != expected_task_id:
            raise CustomException(msg="审批待办已更新，请返回待办中心重新打开", code=RET.CONFLICT.code)
        node = await self.db.get(ApprovalNodeModel, task.node_id)
        if node is None or CONTRACT_NODE_STATUS.get(node.node_key) != contract.approval_status:
            raise CustomException(msg="合约状态与流程节点不一致，请刷新后重试", code=RET.CONFLICT.code)
        return task

    async def _task_node(self, task: WorkflowTaskModel) -> str:
        """按当前待办的实际节点返回业务节点编码，兼容共用状态的节点。"""
        node = await self.db.get(ApprovalNodeModel, task.node_id)
        business = ENGINE_NODE_TO_BUSINESS.get(node.node_key) if node is not None else None
        if business is None:
            raise CustomException(msg="当前节点不在合约审批链内，请刷新后重试", code=RET.CONFLICT.code)
        return business

    async def _append_approval_record(
        self,
        contract: ContractModel,
        *,
        node: str,
        action: str,
        comment: str | None,
        adjustments: list[dict[str, Any]] | None = None,
        opinions: list[dict[str, Any]] | None = None,
        target_diffs: list[dict[str, Any]] | None = None,
    ) -> None:
        self.db.add(
            ContractApprovalModel(
                contract_id=contract.id,
                round=contract.submit_count + 1,
                node=node,
                action=action,
                operator_id=self._user_id(),
                operator_name=self._operator_name(),
                comment=comment,
                adjustments=adjustments,
                opinions=opinions,
                target_diffs=target_diffs,
                operated_time=datetime.now(UTC),
                created_id=self._user_id(),
                updated_id=self._user_id(),
            )
        )
        await self.db.flush()

    # ==================== 写：双签 ====================

    async def initiate_sign(self, data: ContractSignInitiateSchema) -> ContractDetailOutSchema:
        """发起签约：审批通过后由总裁办运营发起，乙方才会收到待签任务。

        审批终态不再自动进入待签，运营可在此前完成最后一轮核对。
        """
        contract = await self._get_contract(data.contract_id, for_update=True)
        await self._assert_visible(contract)
        self._assert_not_archived(contract)
        codes = await get_user_role_codes(self.auth, self.db)
        if not (has_admin_privilege(self.auth) or ROLE_PRESIDENT_OFFICE_OPS in codes):
            raise CustomException(msg="仅总裁办运营可发起签约", code=RET.FORBIDDEN.code)
        if contract.approval_status != STATUS_CEO_APPROVED or contract.sign_status != SIGN_UNSIGNED:
            raise CustomException(msg="仅审批通过且未发起签约的合约可发起签约", code=RET.CONFLICT.code)
        if not (contract.party_a_id and contract.party_b_id):
            raise CustomException(msg="合约缺少甲方或乙方，无法发起签约", code=RET.PARAMERR.code)
        targets = await self._targets(contract.id)
        if not targets:
            raise CustomException(msg="经营合约至少需要 1 个指标才能发起签约", code=RET.PARAMERR.code)
        self._check_weight_total(_weight_values(targets), require_complete=True)
        self._check_team_weight(targets)
        detail = await self._transition(
            contract=contract,
            from_status=contract.approval_status,
            values={"sign_status": SIGN_INITIATED},
            node=NODE_SIGN,
            action=ACTION_SIGN_INITIATE,
            comment="总裁办运营发起签约",
            sign_from=contract.sign_status,
            audit_type=AUDIT_TYPE_SIGN,
            audit_summary=f"发起合约签约：{contract.dept_name}",
        )
        if contract.party_b_id:
            self.db.add(
                WorkflowOutboxModel(
                    aggregate_type="contract",
                    aggregate_id=str(contract.id),
                    event_type=EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED,
                    payload={"contract_id": contract.id, "recipient_id": contract.party_b_id},
                    dedup_key=f"contract:{contract.id}:party-b-sign:{contract.submit_count}",
                    created_id=self._user_id(),
                    updated_id=self._user_id(),
                )
            )
            await self.db.flush()
        return detail

    async def initiate_sign_batch(
        self, data: ContractSignInitiateBatchSchema
    ) -> ContractSignInitiateBatchOutSchema:
        """一键发起签约：批量推进当前筛选范围内待运营发起的合约，单份失败不影响其他合约。"""
        codes = await get_user_role_codes(self.auth, self.db)
        if not (has_admin_privilege(self.auth) or ROLE_PRESIDENT_OFFICE_OPS in codes):
            raise CustomException(msg="仅总裁办运营可发起签约", code=RET.FORBIDDEN.code)
        conditions: list[Any] = [
            ContractModel.is_deleted.is_(False),
            ContractModel.approval_status == STATUS_CEO_APPROVED,
            ContractModel.sign_status == SIGN_UNSIGNED,
            ContractModel.archived_at.is_(None),
        ]
        if data.period_id is not None:
            conditions.append(ContractModel.period_id == data.period_id)
        if data.dept_id is not None:
            conditions.append(ContractModel.dept_id == data.dept_id)
        if data.party_a_id is not None:
            conditions.append(ContractModel.party_a_id == data.party_a_id)
        if data.party_b_id is not None:
            conditions.append(ContractModel.party_b_id == data.party_b_id)
        conditions.append(await self._period_scope_condition(data.period_id))
        contract_ids = (
            await self.db.execute(
                select(ContractModel.id)
                .where(and_(*conditions))
                .order_by(ContractModel.id)
            )
        ).scalars().all()
        initiated: list[int] = []
        failed: list[dict[str, Any]] = []
        for contract_id in contract_ids:
            try:
                async with self.db.begin_nested():
                    await self.initiate_sign(
                        ContractSignInitiateSchema(contract_id=contract_id)
                    )
                initiated.append(contract_id)
            except CustomException as exc:
                failed.append({"contract_id": contract_id, "msg": exc.msg})
        return ContractSignInitiateBatchOutSchema(initiated=initiated, failed=failed)

    async def reject_sign(self, data: ContractSignRejectSchema) -> ContractDetailOutSchema:
        """签约方拒签：记录拒签方与原因，合约退回已驳回，由运营修改后重新提交审批。

        任一签约方拒签都会作废本轮已完成的签署，重走审批后从乙方重新签起。
        """
        contract = await self._get_contract(data.contract_id, for_update=True)
        await self._assert_visible(contract)
        self._assert_not_archived(contract)
        user_id = self._user_id()
        codes = await self._signing_roles(self.auth, contract)
        if data.party == "b":
            if ROLE_DEPT_HEAD not in codes or contract.party_b_id != user_id:
                raise CustomException(msg="仅被考核人本人可拒签乙方", code=RET.FORBIDDEN.code)
            if contract.sign_status != SIGN_INITIATED:
                raise CustomException(msg="当前签约状态不可由乙方拒签", code=RET.CONFLICT.code)
            action, party_label = ACTION_SIGN_REJECT_B, "乙方"
        else:
            if ROLE_CONTRACT_PARTY_A not in codes or contract.party_a_id != user_id:
                raise CustomException(msg="仅甲方本人可拒签甲方", code=RET.FORBIDDEN.code)
            if contract.sign_status != SIGN_PARTY_B:
                raise CustomException(msg="当前签约状态不可由甲方拒签", code=RET.CONFLICT.code)
            action, party_label = ACTION_SIGN_REJECT_A, "甲方"
        return await self._transition(
            contract=contract,
            from_status=contract.approval_status,
            values={
                "approval_status": STATUS_REJECTED,
                "sign_status": SIGN_REJECTED,
                "reject_reason": f"{party_label}拒签：{data.reason}",
                "party_b_signed_time": None,
                "party_a_signed_time": None,
                "signed_time": None,
            },
            node=NODE_SIGN,
            action=action,
            comment=data.reason,
            sign_from=contract.sign_status,
            audit_type=AUDIT_TYPE_REJECT,
            audit_summary=f"{party_label}拒签：{contract.dept_name}（原因：{data.reason}）",
        )

    async def sign(self, data: ContractSignSchema) -> ContractDetailOutSchema:
        """签署：乙方先签（`party_b_signed`），甲方后签（`both_signed` 并落 `signed_time`）。

        签约授权和合约签约人均须匹配。
        """
        contract = await self._get_contract(data.contract_id, for_update=True)
        await self._assert_visible(contract)
        self._assert_not_archived(contract)
        user_id = self._user_id()
        codes = await self._signing_roles(self.auth, contract)
        now = datetime.now(UTC)

        if data.party == "b":
            if ROLE_DEPT_HEAD not in codes or contract.party_b_id != user_id:
                raise CustomException(msg="仅被考核人本人可签署乙方", code=RET.FORBIDDEN.code)
            if contract.sign_status != SIGN_INITIATED:
                raise CustomException(msg="当前签约状态不可由乙方签署", code=RET.CONFLICT.code)
            values: dict[str, Any] = {"sign_status": SIGN_PARTY_B, "party_b_signed_time": now}
            action = ACTION_SIGN_B
        else:
            if ROLE_CONTRACT_PARTY_A not in codes or contract.party_a_id != user_id:
                raise CustomException(msg="仅甲方本人可签署甲方", code=RET.FORBIDDEN.code)
            if contract.sign_status != SIGN_PARTY_B:
                raise CustomException(msg="当前签约状态不可由甲方签署", code=RET.CONFLICT.code)
            values = {"sign_status": SIGN_BOTH, "party_a_signed_time": now, "signed_time": now}
            action = ACTION_SIGN_A

        detail = await self._transition(
            contract=contract,
            from_status=contract.approval_status,
            values=values,
            node=NODE_SIGN,
            action=action,
            comment="乙方签署" if data.party == "b" else "甲方签署，合约生效",
            sign_from=contract.sign_status,
            audit_type=AUDIT_TYPE_SIGN,
            audit_summary=("乙方签署：" if data.party == "b" else "甲方签署（合约生效，生成版本快照）：") + contract.dept_name,
            freeze_version=data.party == "a",
        )
        if data.party == "b" and contract.party_a_id:
            self.db.add(WorkflowOutboxModel(
                aggregate_type="contract",
                aggregate_id=str(contract.id),
                event_type=EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED,
                payload={"contract_id": contract.id, "recipient_id": contract.party_a_id},
                dedup_key=f"contract:{contract.id}:party-a-sign:{contract.submit_count}",
                created_id=user_id,
                updated_id=user_id,
            ))
            await self.db.flush()
        return detail

    # ==================== 目标同步与校验 ====================

    async def _create_contract(self, *, dept: DeptModel, period: PeriodModel) -> ContractModel:
        """新建草稿合约，记录本周期的工作流人员快照。"""
        profile = await self._profile(dept.id)
        parties = await self._period_parties(period.id, dept.id)
        user_id = self._user_id()
        contract = ContractModel(
            period_id=period.id,
            dept_id=dept.id,
            dept_name=dept.name,
            dept_type=profile.dept_type if profile else "",
            owner_name=parties["party_b"][1],
            **{
                f"{party}_{field}": value
                for party, snapshot in parties.items()
                for field, value in zip(("id", "name"), snapshot, strict=True)
            },
            approval_status=STATUS_DRAFT,
            sign_status=SIGN_UNSIGNED,
            submit_count=0,
            created_id=user_id,
            updated_id=user_id,
        )
        self.db.add(contract)
        await self.db.flush()
        return contract

    async def _ensure_strategy_targets(
        self,
        contract: ContractModel,
        existing_rows: list[ContractTargetModel] | None = None,
    ) -> list[ContractTargetModel]:
        """按部门战略承接补齐缺失的战略指标行（去重键 = 二级策略 ID）。

        新合约首次保存、提交审批前都会执行；已存在的战略行不覆盖（保持首次带入时的快照），
        未出现在本次入参里的战略行也不会被删除。战略指标权重可填（00-总体架构 §11.3）。
        `existing_rows` 传入时复用调用方已加载的目标行，避免同一次保存重复查询。
        """
        rows = existing_rows if existing_rows is not None else await self._targets(contract.id)
        if INDEX_TYPE_STRATEGY not in await self._visible_types(contract.dept_id, contract.period_id):
            return rows
        existing_keys = {row.strategy_level2_id for row in rows if row.source == SOURCE_STRATEGY}
        dept = await self._get_dept(contract.dept_id)
        # 临时序号从现有最小序号之下顺延：上一次补齐的战略行若尚未重新编号（仍是 -900001…），
        # 固定从 -900001 起算会撞 (contract_id, seq) 唯一键。
        seq = min([row.seq for row in rows], default=0)
        added = 0
        for strategy, level1_name in await self._strategy_rows(dept, contract.period_id):
            if str(strategy.id) in existing_keys or strategy.uuid in existing_keys:
                continue
            added += 1
            seq = min(seq, -900000) - 1
            row = ContractTargetModel(
                contract_id=contract.id,
                seq=seq,
                source=SOURCE_STRATEGY,
                strategy_name=level1_name or "",
                index_name=strategy.name,
                index_type=INDEX_TYPE_STRATEGY,
                attribute=ATTRIBUTE_WEIGHT,
                measure_dimension=strategy.measurement_dimension,
                annual_target=strategy.annual_target,
                weight=None,
                cap_score=DEFAULT_CAP_SCORE,
                strategy_level2_id=str(strategy.id),
                created_id=self._user_id(),
                updated_id=self._user_id(),
            )
            self.db.add(row)
            rows.append(row)
        if added:
            await self.db.flush()
        return rows

    async def _sync_targets(
        self,
        *,
        contract: ContractModel,
        items: list[ContractTargetInSchema],
        existing_rows: list[ContractTargetModel] | None = None,
    ) -> list[ContractTargetModel]:
        """整表同步目标行：按 id / uuid / 二级战略ID 匹配已有行，无匹配则新增。

        - 稳定明细 ID：`uuid` 与 `id` 等价定位同一行；同一 uuid 永远不删旧建新；
        - 去重：战略指标以 `strategy_level2_id` 为业务键，重复行（含同一次入参内重复）直接拒绝；
        - 顺序：先把所有已有行挪到负数临时 seq 再统一编号，避免 (contract_id, seq) 唯一键冲突；
        - 删除：入参中缺失的非战略行删除；战略行保留（由部门承接自动带入，不允许手工删除）。

        返回同步后的目标行（已按 seq 排序），调用方直接复用，不再回查一次。
        """
        existing_rows = await self._ensure_strategy_targets(contract, existing_rows)
        visible = await self._visible_types(contract.dept_id, contract.period_id)
        partial = await self._section_detail_types(contract.dept_id, contract.period_id) is not None
        by_id = {row.id: row for row in existing_rows}
        by_uuid = {row.uuid: row for row in existing_rows}
        # 战略/指标库引用一次性预加载，循环内只做字典查找（原先每个新行各查一次）
        strategy_sources, level1_names, libraries_by_id, libraries_by_uuid = await self._preload_target_sources(contract=contract, items=items, existing_rows=existing_rows)

        by_strategy = {}
        for row in existing_rows:
            if row.source == SOURCE_STRATEGY and row.strategy_level2_id:
                source = strategy_sources.get(row.strategy_level2_id)
                by_strategy[str(source.id) if source else row.strategy_level2_id] = row

        levels = await self._target_field_levels(contract.dept_id, contract.period_id)
        # 财务只写财务指标、人力BP 只写团队管理指标；其他类型必须原样保留。
        write_types = await self._index_write_types(contract.dept_id, contract.period_id)
        plan: list[ContractTargetModel] = []
        matched: set[int] = set()
        strategy_keys: set[str] = set()
        for item in items:
            strategy_source = strategy_sources.get(item.strategy_level2_id or "")
            strategy_key = str(strategy_source.id) if strategy_source else item.strategy_level2_id
            if item.source == SOURCE_STRATEGY and strategy_key:
                if strategy_key in strategy_keys:
                    raise CustomException(msg="战略指标重复提交，请刷新后重试", code=RET.PARAMERR.code)
                strategy_keys.add(strategy_key)

            row: ContractTargetModel | None = None
            if item.id is not None:
                row = by_id.get(item.id)
                if row is None:
                    raise CustomException(msg="目标不存在或不属于该合约", code=RET.PARAMERR.code)
                if item.uuid and row.uuid != item.uuid:
                    raise CustomException(msg="目标ID与UUID不匹配，请刷新后重试", code=RET.PARAMERR.code)
            elif item.uuid:
                row = by_uuid.get(item.uuid)
                if row is None:
                    raise CustomException(msg="目标不存在或不属于该合约", code=RET.PARAMERR.code)
            elif item.source == SOURCE_STRATEGY and item.strategy_level2_id:
                row = by_strategy.get(strategy_key)

            if row is not None and row.index_type not in visible:
                raise CustomException(msg="无权维护该指标", code=RET.FORBIDDEN.code)
            if row is not None:
                if strategy_source and row.strategy_level2_id in (str(strategy_source.id), strategy_source.uuid):
                    item = item.model_copy(update={"strategy_level2_id": row.strategy_level2_id})
                if row.id in matched:
                    raise CustomException(msg="目标行重复提交", code=RET.PARAMERR.code)
                matched.add(row.id)
                if write_types is not None and row.index_type not in write_types:
                    # 非本角色指标类型：允许随整表回传，但任何字段改动都视为越权。
                    self._assert_target_untouched(row=row, item=item)
                    plan.append(row)
                    continue
                restored = {}
                for code, (field, *_) in TARGET_FIELD_ALIASES.items():
                    if levels.get(code) == "edit" or field == "cap_score":
                        continue
                    incoming = getattr(item, field)
                    stored = getattr(row, field)
                    candidate = parse_decimal(incoming, "权重") if field == "weight" else incoming
                    if field in item.model_fields_set and not (levels.get(code) == "hidden" and incoming is None):
                        if candidate != stored:
                            assert_editable_fields(levels, {code})
                    restored[field] = decimal_to_str(stored) if field == "weight" else stored
                if write_types is not None:
                    # 二级策略名称不在字段权限矩阵内，受限角色一律保留原值。
                    restored["strategy_name"] = row.strategy_name
                    if item.index_type and item.index_type not in write_types:
                        raise CustomException(msg=f"当前身份只能维护{'、'.join(sorted(write_types))}", code=RET.FORBIDDEN.code)
                item = item.model_copy(update=restored)
                self._assert_target_mutable(row=row, item=item)
                self._assign_target(row=row, item=item, libraries_by_id=libraries_by_id, libraries_by_uuid=libraries_by_uuid)
            else:
                row = self._build_new_target(
                    contract=contract,
                    item=item,
                    temp_seq=-(1000000 + len(plan)),
                    strategy_sources=strategy_sources,
                    level1_names=level1_names,
                    libraries_by_id=libraries_by_id,
                )
                if write_types is not None:
                    if row.index_type not in write_types:
                        raise CustomException(msg=f"当前身份只能新增{'、'.join(sorted(write_types))}", code=RET.FORBIDDEN.code)
                else:
                    assert_editable_fields(levels, {
                        code for code, (field, *_) in TARGET_FIELD_ALIASES.items()
                        if field != "cap_score" and getattr(row, field) is not None
                    })
                self.db.add(row)
            plan.append(row)

        if any(row.index_type not in visible for row in plan):
            raise CustomException(msg="指标类型不适用于当前组织或身份", code=RET.FORBIDDEN.code)

        # 入参里没出现的战略行保留并排在末尾，其余未匹配行删除
        deleted: set[int] = set()
        for row in existing_rows:
            if row.id in matched:
                continue
            if partial and row.index_type not in visible:
                continue
            if row.index_type not in visible:
                if write_types is not None:
                    plan.append(row)
                    continue
            elif row.source == SOURCE_STRATEGY:
                plan.append(row)
                continue
            if write_types is not None:
                raise CustomException(msg=f"当前身份只能维护{'、'.join(sorted(write_types))}，不能删除目标", code=RET.FORBIDDEN.code)
            assert_editable_fields(levels, {
                code for code, (field, *_) in TARGET_FIELD_ALIASES.items()
                if getattr(row, field) is not None
            })
            deleted.add(row.id)
            await self.db.delete(row)

        if partial:
            # 已有行原位更新，仅追加新行，避免重排或写入其他段。整表权重由乙方提交时校验。
            last_seq = max((row.seq for row in existing_rows), default=0)
            additions = [row for row in plan if row.id not in matched]
            for seq, row in enumerate(additions, start=last_seq + 1):
                row.seq = seq
            await self.db.flush()
            return [*existing_rows, *additions]

        # 先挪到负数临时序号，再统一编号，规避唯一键 (contract_id, seq) 的中途冲突
        for row in existing_rows:
            if row.id is not None and row.id not in deleted:
                row.seq = -row.id
        await self.db.flush()
        for seq, row in enumerate(plan, start=1):
            row.seq = seq
        await self.db.flush()

        # G6 第一道闸：权重齐备时必须 = 100
        self._check_weight_total(_weight_values(plan), require_complete=False)
        return plan

    async def _preload_target_sources(
        self,
        *,
        contract: ContractModel,
        items: list[ContractTargetInSchema],
        existing_rows: list[ContractTargetModel],
    ) -> tuple[dict[str, StrategyL2Model], dict[int, str], dict[int, IndexLibraryModel], dict[str, IndexLibraryModel]]:
        """预加载目标行引用的战略承接 / 一级策略名 / 指标库条目。

        每类来源最多一条查询；非法 ID 不在此处报错，仍由 `_parse_source_id` 在循环内按原顺序拒绝。
        已有指标库行缺快照时也要回查（可能是数字 ID，也可能是迁移保留的旧库 UUID）。
        """
        strategy_ids: set[int] = set()
        strategy_uuids: set[str] = set()
        library_ids: set[int] = set()
        library_uuids: set[str] = set()
        for item in items:
            if item.source == SOURCE_STRATEGY and item.strategy_level2_id:
                raw = str(item.strategy_level2_id)
                if raw.isascii() and raw.isdecimal():
                    strategy_ids.add(int(raw))
                else:
                    strategy_uuids.add(raw)
            elif item.source == SOURCE_LIBRARY and item.index_library_id:
                raw = str(item.index_library_id)
                if raw.isdigit():
                    library_ids.add(int(raw))
                else:
                    library_uuids.add(raw)
        for row in existing_rows:
            if row.source != SOURCE_LIBRARY or (row.index_snapshot and row.index_library_uuid):
                continue
            raw = str(row.index_library_id or "")
            if raw.isdigit():
                library_ids.add(int(raw))
            elif raw:
                library_uuids.add(raw)

        dept = await self._get_dept(contract.dept_id) if strategy_ids or strategy_uuids else None
        strategy_sources: dict[str, StrategyL2Model] = {}
        level1_names: dict[int, str] = {}
        if dept is not None:
            stmt = contract_strategy_rows(
                dept.id, dept.name, await self._strategy_year(contract.period_id),
            ).where(or_(StrategyL2Model.id.in_(strategy_ids), StrategyL2Model.uuid.in_(strategy_uuids)))
            for strategy, level1_name in (await self.db.execute(stmt)).tuples():
                strategy_sources[str(strategy.id)] = strategy
                strategy_sources[strategy.uuid] = strategy
                level1_names[strategy.level1_id] = level1_name
        libraries_by_id: dict[int, IndexLibraryModel] = {}
        libraries_by_uuid: dict[str, IndexLibraryModel] = {}
        if library_ids:
            libraries_by_id = {row.id: row for row in (await self.db.execute(select(IndexLibraryModel).where(IndexLibraryModel.id.in_(library_ids)))).scalars().all()}
        if library_uuids:
            libraries_by_uuid = {str(row.uuid): row for row in (await self.db.execute(select(IndexLibraryModel).where(IndexLibraryModel.uuid.in_(library_uuids)))).scalars().all()}
        return strategy_sources, level1_names, libraries_by_id, libraries_by_uuid

    def _build_new_target(
        self,
        *,
        contract: ContractModel,
        item: ContractTargetInSchema,
        temp_seq: int,
        strategy_sources: dict[str, StrategyL2Model],
        level1_names: dict[int, str],
        libraries_by_id: dict[int, IndexLibraryModel],
    ) -> ContractTargetModel:
        """新增目标：字段取自真实上游数据，不信任客户端伪造的名称/类型/衡量维度。

        - `manual`：名称/类型/衡量维度/目标值/权重均由用户填写（不允许手工录入战略指标）；
        - `strategy`：按 `strategy_level2_id` 查部门承接的二级策略，名称/类型/维度/目标值取自战略，
          权重可填（H2 实证战略指标占权重）；
        - `library`：按 `index_library_id` 查启用指标，名称/类型/维度取自指标库并落版本快照；
        - `ai`：AI 建议通道（P6）未接入，拒绝手工新增。
        """
        common: dict[str, Any] = {
            "contract_id": contract.id,
            "seq": temp_seq,
            "cap_score": DEFAULT_CAP_SCORE,
            "attribute": self._normalize_attribute(item.attribute),
            "data_source_dept": item.data_source_dept,
            "created_id": self._user_id(),
            "updated_id": self._user_id(),
        }
        if item.source == SOURCE_MANUAL:
            if not (item.index_name or "").strip():
                raise CustomException(msg="指标名称不能为空", code=RET.PARAMERR.code)
            self._assert_manual_index_type(item.index_type)
            weight = self._attribute_weight(common["attribute"], parse_decimal(item.weight, "权重"))
            self._assert_weight_range(weight)
            return ContractTargetModel(
                **common,
                source=SOURCE_MANUAL,
                strategy_name=item.strategy_name,
                index_name=item.index_name.strip(),
                index_type=item.index_type,
                measure_dimension=item.measure_dimension,
                annual_target=item.annual_target,
                weight=weight,
            )
        if item.source == SOURCE_STRATEGY:
            strategy = self._load_strategy_source(sources=strategy_sources, raw_id=item.strategy_level2_id)
            level1_name = level1_names.get(strategy.level1_id)
            weight = self._attribute_weight(common["attribute"], parse_decimal(item.weight, "权重"))
            self._assert_weight_range(weight)
            return ContractTargetModel(
                **common,
                source=SOURCE_STRATEGY,
                strategy_name=level1_name or item.strategy_name,
                index_name=strategy.name,
                index_type=INDEX_TYPE_STRATEGY,
                measure_dimension=strategy.measurement_dimension,
                annual_target=strategy.annual_target,
                weight=weight,
                strategy_level2_id=str(strategy.id),
            )
        if item.source == SOURCE_LIBRARY:
            library = self._load_library_source(libraries=libraries_by_id, raw_id=item.index_library_id)
            weight = self._attribute_weight(common["attribute"], parse_decimal(item.weight, "权重"))
            self._assert_weight_range(weight)
            return ContractTargetModel(
                **common,
                source=SOURCE_LIBRARY,
                strategy_name=item.strategy_name,
                index_name=library.name,
                index_type=library.index_type,
                measure_dimension=library.definition,
                annual_target=item.annual_target,
                weight=weight,
                index_library_id=str(library.id),
                index_library_uuid=library.uuid,
                index_snapshot=self._library_snapshot(library),
            )
        raise CustomException(msg="AI 建议通道尚未接入，暂不支持手工新增 AI 目标", code=RET.PARAMERR.code)

    @staticmethod
    def _library_snapshot(library: IndexLibraryModel) -> dict[str, Any]:
        """指标库引用版本快照：库条目后续变更不回写已引用行（方案 §10.2 冻结契约）。"""
        return {
            "library_id": library.id,
            "library_uuid": library.uuid,
            "code": library.code,
            "version": library.updated_time.isoformat() if library.updated_time else None,
            "captured_at": datetime.now(UTC).isoformat(),
            "name": library.name,
            "index_type": library.index_type,
            "category": library.category,
            "definition": library.definition,
            "target_ref": library.target_ref,
        }

    @staticmethod
    def _assert_manual_index_type(index_type: str | None) -> None:
        """手工录入不得生成战略指标（战略指标只能由战略承接带入）；类型限四类标准值。"""
        if not index_type:
            return
        if index_type not in ALL_INDEX_TYPES:
            raise CustomException(msg=f"指标类型无效：{index_type}", code=RET.PARAMERR.code)
        if index_type == INDEX_TYPE_STRATEGY:
            raise CustomException(msg="战略指标由部门战略承接带入，不能手工新增", code=RET.PARAMERR.code)

    def _load_strategy_source(self, *, sources: dict[str, StrategyL2Model], raw_id: str | None) -> StrategyL2Model:
        """按稳定 UUID 或既有数字 ID 校验部门战略承接。"""
        strategy = sources.get(raw_id or "")
        if strategy is None:
            raise CustomException(msg="战略承接不存在或不属于该部门", code=RET.PARAMERR.code)
        return strategy

    def _load_library_source(self, *, libraries: dict[int, IndexLibraryModel], raw_id: str | None) -> IndexLibraryModel:
        """校验指标库指标存在、启用且在生效期内（失效指标不能进入新合约）。"""
        library_id = self._parse_source_id(raw_id, "指标库ID")
        library = libraries.get(library_id)
        now = datetime.now(UTC)
        # SQLite 读回的时间可能不带时区，先补齐再比较
        effective_at = self._as_aware(library.effective_at) if library else None
        expired_at = self._as_aware(library.expired_at) if library else None
        expired = expired_at is not None and expired_at <= now
        pending_effective = effective_at is not None and effective_at > now
        if library is None or library.is_deleted or library.status != 0 or expired or pending_effective:
            raise CustomException(msg="指标库指标不存在、已停用或已失效", code=RET.PARAMERR.code)
        return library

    @staticmethod
    def _as_aware(value: datetime | None) -> datetime | None:
        if value is None or value.tzinfo is not None:
            return value
        return value.replace(tzinfo=UTC)

    @staticmethod
    def _parse_source_id(raw_id: str | None, label: str) -> int:
        try:
            return int(str(raw_id))
        except (TypeError, ValueError) as exc:
            raise CustomException(msg=f"{label}无效", code=RET.PARAMERR.code) from exc

    def _assert_target_mutable(self, *, row: ContractTargetModel, item: ContractTargetInSchema) -> None:
        """服务端锁定矩阵：前端逐格置灰之外，再拒绝伪造的锁定字段修改。

        战略指标的权重不锁定（H2 实证占权重，初审可调）；名称/类型/衡量维度/年度目标值锁定。
        """
        if item.source != row.source:
            raise CustomException(msg="目标来源不可修改", code=RET.PARAMERR.code)
        if row.source == SOURCE_MANUAL:
            return

        locked_text = [
            ("index_name", item.index_name, row.index_name, "指标名称"),
            ("index_type", item.index_type, row.index_type, "指标类型"),
            ("measure_dimension", item.measure_dimension, row.measure_dimension, "衡量维度"),
        ]
        if row.source == SOURCE_STRATEGY:
            locked_text.append(("annual_target", item.annual_target, row.annual_target, "年度目标值"))
        for _field, incoming, current, label in locked_text:
            if not _same_text(incoming, current):
                raise CustomException(msg=f"{label}由目标来源锁定，不允许修改", code=RET.PARAMERR.code)

    def _assert_target_untouched(self, *, row: ContractTargetModel, item: ContractTargetInSchema) -> None:
        """受限角色回传非本角色指标类型时，只允许原样带回，任何改动都拒绝。"""
        if item.source != row.source:
            raise CustomException(msg="当前身份不能修改其他类型指标", code=RET.FORBIDDEN.code)
        for field, label in (
            ("strategy_name", "二级策略名称"),
            ("index_name", "指标名称"),
            ("index_type", "指标类型"),
            ("attribute", "指标属性"),
            ("data_source_dept", "取数源"),
            ("measure_dimension", "衡量维度"),
            ("annual_target", "年度目标值"),
        ):
            if field in item.model_fields_set and not _same_text(getattr(item, field), getattr(row, field)):
                raise CustomException(msg=f"当前身份不能修改{label}", code=RET.FORBIDDEN.code)
        if "weight" in item.model_fields_set and parse_decimal(item.weight, "权重") != row.weight:
            raise CustomException(msg="当前身份不能修改其他类型指标的权重", code=RET.FORBIDDEN.code)

    def _assign_target(
        self,
        *,
        row: ContractTargetModel,
        item: ContractTargetInSchema,
        libraries_by_id: dict[int, IndexLibraryModel],
        libraries_by_uuid: dict[str, IndexLibraryModel],
    ) -> None:
        """按来源写入可编辑字段；`cap_score` 在目标页只读，一律保留库中值。

        四列审批意见不属于目标制定页的编辑范围：只由审批节点写入，目标保存不得覆盖。
        指标属性与取数源对所有来源可改；非权重属性的权重强制归 0。
        """
        row.strategy_name = item.strategy_name
        row.attribute = self._normalize_attribute(item.attribute)
        row.data_source_dept = item.data_source_dept
        row.updated_id = self._user_id()
        if row.source == SOURCE_STRATEGY:
            row.weight = self._attribute_weight(row.attribute, parse_decimal(item.weight, "权重"))
            self._assert_weight_range(row.weight)
            return
        if row.source in (SOURCE_LIBRARY, SOURCE_AI):
            row.annual_target = item.annual_target
            row.weight = self._attribute_weight(row.attribute, parse_decimal(item.weight, "权重"))
            self._assert_weight_range(row.weight)
            if row.source == SOURCE_LIBRARY:
                self._backfill_library_snapshot(row, libraries_by_id, libraries_by_uuid)
            return
        if not (item.index_name or "").strip():
            raise CustomException(msg="指标名称不能为空", code=RET.PARAMERR.code)
        self._assert_manual_index_type(item.index_type)
        row.index_name = item.index_name.strip()
        row.index_type = item.index_type
        row.measure_dimension = item.measure_dimension
        row.annual_target = item.annual_target
        row.weight = self._attribute_weight(row.attribute, parse_decimal(item.weight, "权重"))
        self._assert_weight_range(row.weight)

    def _backfill_library_snapshot(
        self,
        row: ContractTargetModel,
        libraries_by_id: dict[int, IndexLibraryModel],
        libraries_by_uuid: dict[str, IndexLibraryModel],
    ) -> None:
        """旧库引用行补写稳定 UUID 与版本快照（已有快照不覆盖，保持冻结语义）。"""
        if row.index_snapshot and row.index_library_uuid:
            return
        raw_id = str(row.index_library_id or "")
        if raw_id.isdigit():
            library = libraries_by_id.get(int(raw_id))
        else:
            # 迁移行保存的是旧库 uuid（ETL 原样保留），按稳定 uuid 回查
            library = libraries_by_uuid.get(raw_id) if raw_id else None
        if library is None or library.is_deleted:
            return
        row.index_library_uuid = library.uuid
        row.index_snapshot = self._library_snapshot(library)

    @staticmethod
    def _normalize_attribute(attribute: str | None) -> str:
        if attribute == "红黑榜指标":
            return "红黑榜"
        return attribute or ATTRIBUTE_WEIGHT

    @staticmethod
    def _attribute_weight(attribute: str, weight: Decimal | None) -> Decimal | None:
        """底限型/红黑榜不占权重：入库固定 0；权重指标保留用户填写值（含未填）。"""
        if attribute != ATTRIBUTE_WEIGHT:
            return Decimal("0")
        return weight

    @staticmethod
    def _assert_weight_range(weight: Decimal | None) -> None:
        if weight is not None and (weight < 0 or weight > WEIGHT_TARGET):
            raise CustomException(msg="权重必须在 0 ~ 100 之间", code=RET.PARAMERR.code)

    @staticmethod
    def _check_targets_ready(targets: list[ContractTargetModel]) -> None:
        """提交前逐条校验指标名称与年度目标值（需求 4.2.2：目标值为空或为「—」不允许提交）。"""
        for index, target in enumerate(targets, start=1):
            name = (target.index_name or "").strip()
            if not name:
                raise CustomException(msg=f"第 {index} 条指标未填写指标名称", code=RET.PARAMERR.code)
            if (target.annual_target or "").strip() in EMPTY_TARGET_VALUES:
                raise CustomException(msg=f"第 {index} 条指标「{name}」未填写年度目标值", code=RET.PARAMERR.code)

    @staticmethod
    def _check_section_ready(targets: list[ContractTargetModel], section: str) -> None:
        """段位提交前校验：本段有指标，且每条都有指标名称与目标值。

        权重不在段位校验内——全表权重由乙方统筹，财务/人力BP 提交时可能还没平衡。
        """
        label = CONTRACT_SECTION_LABELS[section]
        types = CONTRACT_SECTION_TYPES[section]
        rows = [row for row in targets if (row.index_type or "") in types]
        if not rows:
            raise CustomException(msg=f"本部门本期没有{label}，无需提交", code=RET.PARAMERR.code)
        for row in rows:
            name = (row.index_name or "").strip()
            if not name:
                raise CustomException(msg=f"{label}存在未填写指标名称的行", code=RET.PARAMERR.code)
            if (row.annual_target or "").strip() in EMPTY_TARGET_VALUES:
                raise CustomException(msg=f"{label}「{name}」未填写目标值，暂不能提交", code=RET.PARAMERR.code)

    @staticmethod
    def _check_weight_total(weights: list[Decimal | None], *, require_complete: bool) -> None:
        """权重合计校验（G6）。

        - 提交（`require_complete=True`）：每条目标都必须有权重，且合计 = 100；
        - 保存草稿：允许未填权重，也允许「全为 0」的未开始草稿；
          一旦开始填权重（合计 > 0），合计就必须 = 100，避免存出 105% 的合约。
        """
        if any(weight is None for weight in weights):
            if require_complete:
                raise CustomException(msg="指标权重合计必须等于 100，当前存在未填写权重的指标", code=RET.PARAMERR.code)
            return
        total = _weight_total(weights)
        if not require_complete and total == 0:
            return
        if abs(total - WEIGHT_TARGET) > WEIGHT_TOLERANCE:
            raise CustomException(msg=f"指标权重合计必须等于 100，当前为 {decimal_to_str(total)}", code=RET.PARAMERR.code)

    @staticmethod
    def _check_team_weight(targets: list[ContractTargetModel]) -> None:
        """团队管理指标合计权重 ≤ 10%（00-总体架构 §11.3）。"""
        total = _team_weight_total(targets)
        if total > TEAM_WEIGHT_LIMIT:
            raise CustomException(
                msg=f"团队管理指标合计权重不能超过 10%，当前为 {decimal_to_str(total)}%",
                code=RET.PARAMERR.code,
            )

    def _contract_snapshot(
        self,
        contract: ContractModel,
        targets: list[ContractTargetModel] | None = None,
        adjustments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """审计用行级快照（只保留状态 + 目标摘要，不复制整张表）。"""
        snapshot: dict[str, Any] = {
            "approval_status": contract.approval_status,
            "sign_status": contract.sign_status,
            "submit_count": contract.submit_count,
            "version_no": contract.version_no,
            "reject_reason": contract.reject_reason,
            "signed_time": contract.signed_time.isoformat() if contract.signed_time else None,
        }
        if targets is not None:
            snapshot["target_count"] = len(targets)
            snapshot["weight_total"] = decimal_to_str(_sum_optional(_weight_values(targets)))
            snapshot["team_weight_total"] = decimal_to_str(_team_weight_total(targets))
            snapshot["targets"] = [
                {
                    "uuid": target.uuid,
                    "index_name": target.index_name,
                    "index_type": target.index_type,
                    "attribute": target.attribute,
                    "data_source_dept": target.data_source_dept,
                    "weight": decimal_to_str(target.weight),
                    "cap_score": decimal_to_str(target.cap_score),
                }
                for target in targets
            ]
        if adjustments:
            snapshot["adjustments"] = adjustments
        return snapshot

    # ==================== 审批：调整 ====================

    async def _apply_adjustments(self, *, contract: ContractModel, node: str, items: list[ContractTargetAdjustmentSchema]) -> list[dict[str, Any]]:
        """初审目标调整：在现值上叠加增量，随后校验权重合计 = 100（G6 修复点）。

        调整权由「当前审批节点 + 角色」决定（需求 4.3.2），不再套用目标制定页的字段权限：
        该页面对运营是只读（`contract_target` 字段矩阵），但初审必须能改权重与赋分上限。
        """
        if not items:
            return []
        if node != NODE_REVIEW:
            raise CustomException(msg="仅初审节点可调整目标", code=RET.PARAMERR.code)
        targets = await self._targets(contract.id)
        by_id = {target.id: target for target in targets}
        applied: list[dict[str, Any]] = []
        for item in items:
            target = by_id.get(item.target_id)
            if target is None:
                raise CustomException(msg=f"目标不存在：{item.target_id}", code=RET.PARAMERR.code)
            weight_delta = parse_decimal(item.weight_delta, "权重调整值") or Decimal("0")
            cap_delta = parse_decimal(item.cap_score_delta, "赋分上限调整值") or Decimal("0")
            if weight_delta == 0 and cap_delta == 0:
                continue
            if target.source == SOURCE_STRATEGY:
                # 需求「二次修改 4」：战略指标的权重与赋分上限既定，审批环节不得调整
                raise CustomException(msg="战略指标的权重与赋分上限既定，初审不可调整", code=RET.PARAMERR.code)
            if not _is_weighted(target) and weight_delta != 0:
                raise CustomException(msg=f"指标「{target.index_name}」为{target.attribute}，不占权重", code=RET.PARAMERR.code)
            new_weight = (target.weight or Decimal("0")) + weight_delta
            if new_weight < 0 or new_weight > WEIGHT_TARGET:
                raise CustomException(msg="权重调整后必须在 0 ~ 100 之间", code=RET.PARAMERR.code)
            new_cap_score = (target.cap_score or DEFAULT_CAP_SCORE) + cap_delta
            if new_cap_score < 0 or new_cap_score > MAX_CAP_SCORE:
                raise CustomException(msg=f"赋分上限调整后必须在 0 ~ {decimal_to_str(MAX_CAP_SCORE)} 之间", code=RET.PARAMERR.code)
            if _is_weighted(target):
                target.weight = new_weight
            target.cap_score = new_cap_score
            target.updated_id = self._user_id()
            applied.append(
                {
                    "target_id": target.id,
                    "index_name": target.index_name,
                    "weight_delta": decimal_to_str(weight_delta),
                    "cap_score_delta": decimal_to_str(cap_delta),
                }
            )
        self._check_weight_total(_weight_values(targets), require_complete=True)
        return applied

    async def _apply_target_edits(
        self,
        *,
        contract: ContractModel,
        node: str,
        items: list[ContractApprovalTargetEditSchema] | None,
        delete_ids: list[int] | None,
    ) -> list[dict[str, Any]]:
        """审核期在线编辑/删除非战略指标，并生成字段级变更留痕。

        锁定边界（1209 文档）：指标名称、指标类型、指标 UUID 不可改；战略指标不可删除。
        其余 `定义与公式 / 指标属性 / 目标值 / 权重 / 取数源` 可由当前审批人直接修改；
        新增的 `赋分上限` 仅总裁办运营初审节点可改。
        修改后强制校验权重合计 = 100（底限型/红黑榜不占权重）。
        """
        edits = items or []
        deletes = delete_ids or []
        if not edits and not deletes:
            return []
        targets = await self._targets(contract.id)
        by_id = {target.id: target for target in targets}
        diffs: list[dict[str, Any]] = []

        def record(target: ContractTargetModel, field: str, old: Any, new: Any, action: str = "modify_field") -> None:
            if action == "modify_field" and _same_text(old, new):
                return
            diffs.append(
                {
                    "item_id": target.id,
                    "item_uuid": target.uuid,
                    "item_name": target.index_name,
                    "action": action,
                    "field": field,
                    "old": old,
                    "new": new,
                }
            )

        for item in edits:
            target = by_id.get(item.id)
            if target is None:
                raise CustomException(msg=f"目标不存在：{item.id}", code=RET.PARAMERR.code)
            for field in ("measure_dimension", "attribute", "annual_target", "weight", "cap_score", "data_source_dept"):
                if field not in item.model_fields_set:
                    continue
                value = getattr(item, field)
                if field == "cap_score":
                    if node != NODE_REVIEW:
                        raise CustomException(msg="仅总裁办运营初审节点可修改赋分上限", code=RET.PARAMERR.code)
                    new_cap = parse_decimal(value, "赋分上限")
                    if new_cap is None:
                        raise CustomException(msg="赋分上限不能为空", code=RET.PARAMERR.code)
                    if new_cap < 0 or new_cap > MAX_CAP_SCORE:
                        raise CustomException(msg=f"赋分上限必须在 0 ~ {decimal_to_str(MAX_CAP_SCORE)} 之间", code=RET.PARAMERR.code)
                    old_cap = decimal_to_str(target.cap_score)
                    target.cap_score = new_cap
                    record(target, "cap_score", old_cap, decimal_to_str(new_cap))
                elif field == "attribute":
                    old = target.attribute
                    new_attribute = self._normalize_attribute(value)
                    target.attribute = new_attribute
                    record(target, "attribute", old, new_attribute)
                    if new_attribute != ATTRIBUTE_WEIGHT and target.weight not in (None, Decimal("0")):
                        old_weight = decimal_to_str(target.weight)
                        target.weight = Decimal("0")
                        record(target, "weight", old_weight, "0")
                elif field == "weight":
                    if not _is_weighted(target):
                        new_weight = Decimal("0")
                    else:
                        new_weight = parse_decimal(value, "权重")
                        self._assert_weight_range(new_weight)
                    old_weight = decimal_to_str(target.weight)
                    target.weight = new_weight
                    record(target, "weight", old_weight, decimal_to_str(new_weight))
                else:
                    old = getattr(target, field)
                    setattr(target, field, value)
                    record(target, field, old, value)
            target.updated_id = self._user_id()

        for target_id in deletes:
            target = by_id.get(target_id)
            if target is None:
                raise CustomException(msg=f"目标不存在：{target_id}", code=RET.PARAMERR.code)
            if target.source == SOURCE_STRATEGY:
                raise CustomException(msg="战略指标不可删除", code=RET.PARAMERR.code)
            record(
                target,
                "weight",
                f"权重 {decimal_to_str(target.weight) or '未填'}",
                "已删除",
                action="delete_item",
            )
            await self.db.delete(target)
        await self.db.flush()

        if diffs:
            remaining = await self._targets(contract.id)
            self._check_weight_total(_weight_values(remaining), require_complete=True)
            self._check_team_weight(remaining)
        return diffs

    async def _apply_target_adds(
        self,
        *,
        contract: ContractModel,
        node: str,
        items: list[ContractTargetInSchema] | None,
    ) -> list[dict[str, Any]]:
        """总裁办运营初审新增指标：仅支持指标库指标或自主新增非库指标。

        复用目标制定的创建规则（战略不可手工新增、指标库取真实主数据并落快照），
        非库指标来源记为 manual，合约终审通过后由 `_sink_manual_targets` 沉淀至待确认指标库。
        """
        if not items:
            return []
        if node != NODE_REVIEW:
            raise CustomException(msg="仅总裁办运营初审节点可新增指标", code=RET.PARAMERR.code)
        for item in items:
            if item.id is not None or item.uuid:
                raise CustomException(msg="新增指标不能携带已有目标ID", code=RET.PARAMERR.code)
            if item.source not in (SOURCE_MANUAL, SOURCE_LIBRARY):
                raise CustomException(msg="仅支持新增指标库指标或非库指标", code=RET.PARAMERR.code)
            if item.strategy_level2_id:
                raise CustomException(msg="战略指标由部门战略承接带入，不能手工新增", code=RET.PARAMERR.code)
        existing = await self._targets(contract.id)
        strategy_sources, level1_names, libraries_by_id, libraries_by_uuid = await self._preload_target_sources(
            contract=contract,
            items=items,
            existing_rows=[],
        )
        max_seq = max((row.seq for row in existing), default=0)
        visible = await self._visible_types(contract.dept_id, contract.period_id)
        added: list[ContractTargetModel] = []
        for offset, item in enumerate(items, start=1):
            if item.source == SOURCE_MANUAL:
                for field, label in (
                    ("index_name", "指标名称"),
                    ("index_type", "指标类型"),
                    ("measure_dimension", "定义与公式"),
                    ("annual_target", "目标值"),
                    ("data_source_dept", "取数源"),
                ):
                    if not (getattr(item, field) or "").strip():
                        raise CustomException(msg=f"新增指标缺少{label}", code=RET.PARAMERR.code)
                self._assert_manual_index_type(item.index_type)
            row = self._build_new_target(
                contract=contract,
                item=item,
                temp_seq=max_seq + offset,
                strategy_sources=strategy_sources,
                level1_names=level1_names,
                libraries_by_id=libraries_by_id,
            )
            row.seq = max_seq + offset
            if row.index_type not in visible:
                raise CustomException(msg="指标类型不适用于当前组织或身份", code=RET.FORBIDDEN.code)
            if item.source == SOURCE_LIBRARY and item.measure_dimension is not None:
                row.measure_dimension = item.measure_dimension
            if "cap_score" in item.model_fields_set and item.cap_score not in (None, ""):
                cap = parse_decimal(item.cap_score, "赋分上限")
                if cap is None or cap < 0 or cap > MAX_CAP_SCORE:
                    raise CustomException(msg=f"赋分上限必须在 0 ~ {decimal_to_str(MAX_CAP_SCORE)} 之间", code=RET.PARAMERR.code)
                row.cap_score = cap
            self.db.add(row)
            added.append(row)
        if not added:
            return []
        self._check_targets_ready(added)
        await self.db.flush()
        return [
            {
                "item_id": row.id,
                "item_uuid": row.uuid,
                "item_name": row.index_name,
                "action": "add_item",
                "field": "source",
                "old": None,
                "new": row.source,
            }
            for row in added
        ]

    async def _apply_opinions(self, *, contract: ContractModel, node: str, items: list[ContractTargetOpinionSchema]) -> list[dict[str, Any]]:
        """写入当前节点的逐条意见（四列互不覆盖），并返回本次写入快照。

        - 只有当前节点对应的那一列可写，其余三列出现在入参里直接 403（越权改他人意见）；
        - `null` / 不传 = 不改动该列，空串 = 清空该列，其余原文写入；
        - 同一 `target_id` 重复出现直接 400，避免同一请求内互相覆盖；
        - 返回的写入快照随后追加到审批流水，四列被重提覆盖后仍能追溯历史意见。
        """
        if not items:
            return []
        field = NODE_OPINION_FIELD[node]
        targets = {target.id: target for target in await self._targets(contract.id)}
        seen: set[int] = set()
        written: list[dict[str, Any]] = []
        for item in items:
            if item.target_id in seen:
                raise CustomException(msg=f"目标重复提交：{item.target_id}", code=RET.PARAMERR.code)
            seen.add(item.target_id)
            target = targets.get(item.target_id)
            if target is None:
                raise CustomException(msg=f"目标不存在：{item.target_id}", code=RET.PARAMERR.code)
            forbidden = [name for name in OPINION_FIELDS if name != field and name in item.model_fields_set]
            if forbidden:
                raise CustomException(msg=f"仅可填写{NODE_LABEL[node]}的逐条意见，不可写入其他审批节点的意见", code=RET.FORBIDDEN.code)
            if field not in item.model_fields_set:
                continue
            value = getattr(item, field) or None
            setattr(target, field, value)
            target.updated_id = self._user_id()
            written.append({"target_id": target.id, "index_name": target.index_name, "field": field, "value": value})
        return written

    # ==================== 状态流转（乐观并发） ====================

    async def _transition(
        self,
        *,
        contract: ContractModel,
        from_status: str,
        values: dict[str, Any],
        node: str,
        action: str,
        comment: str | None,
        audit_type: str,
        audit_summary: str,
        adjustments: list[dict[str, Any]] | None = None,
        sign_from: str | None = None,
        freeze_version: bool = False,
    ) -> ContractDetailOutSchema:
        """统一状态流转：`UPDATE ... WHERE 状态 = 期望值` 防并发，成功后补流水与审计。"""
        before = self._contract_snapshot(contract)
        conditions = [ContractModel.id == contract.id, ContractModel.is_deleted.is_(False)]
        if sign_from is None:
            conditions.append(ContractModel.approval_status == from_status)
        else:
            conditions.append(ContractModel.sign_status == sign_from)
        values = {**values, "updated_id": self._user_id()}
        result = await self.db.execute(update(ContractModel).where(and_(*conditions)).values(**values))
        if result.rowcount == 0:
            raise CustomException(msg="合约状态已变更，请刷新后重试", code=RET.CONFLICT.code)
        await self.db.refresh(contract)
        self.db.add(
            ContractApprovalModel(
                contract_id=contract.id,
                round=contract.submit_count + 1,
                node=node,
                action=action,
                operator_id=self._user_id(),
                operator_name=self._operator_name(),
                comment=comment,
                adjustments=adjustments,
                operated_time=datetime.now(UTC),
                created_id=self._user_id(),
                updated_id=self._user_id(),
            )
        )
        if freeze_version:
            # 签约冻结：先生成不可变版本快照，再写审计（审计里能看到 version_no）
            await self._freeze_contract_version(contract, reason="双方签署完成，合约生效")
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=audit_type,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=audit_summary,
            before_data=before,
            after_data=self._contract_snapshot(contract, adjustments=adjustments),
        )
        await self.db.flush()
        return await self._to_detail(contract)

    # ==================== 数据范围与权限 ====================

    async def _target_field_levels(self, dept_id: int, period_id: int) -> dict[str, str]:
        target_auth = await department_authorization(self.auth, self.db, dept_id, period_id, MODULE_CONTRACT)
        return await effective_field_permissions(self.db, target_auth, OBJECT_CONTRACT_TARGET)

    async def _scope(self, period_id: int | None = None) -> list[int] | None:
        scope = await resolve_scope_dept_ids(self.auth, self.db, MODULE_CONTRACT, period_id)
        mapping = await self._org_map(period_id)
        finance = await self._finance_only()
        if mapping:
            return [dept for dept, kind in mapping.items() if (scope is None or dept in scope) and (not finance or kind == "经营体")]
        if finance:
            ids = await self.db.scalars(select(DeptProfileModel.dept_id).where(
                DeptProfileModel.is_deleted.is_(False), DeptProfileModel.dept_type == "经营体",
            ))
            return [dept for dept in ids if scope is None or dept in scope]
        return scope

    async def readable_dept_ids(self, period_id: int | None = None) -> list[int] | None:
        """合约可读部门范围（None = 不限部门）；AI 对标与跨部门校验复用同一口径。"""
        return await self._scope(period_id)

    async def _signing_roles(self, auth: AuthSchema, contract: ContractModel) -> set[str]:
        if auth.role_permissions is None:
            return await get_user_role_codes(auth, self.db)
        return await roles_for_department(auth, self.db, contract.dept_id, contract.period_id, MODULE_CONTRACT)

    async def _assert_dept_readable(self, dept_id: int, period_id: int | None = None) -> None:
        scope = await self._scope(period_id)
        if scope is None or dept_id in scope:
            return
        raise CustomException(msg="无权访问该部门数据", code=RET.FORBIDDEN.code)

    async def _assert_dept_writable(self, dept_id: int, period_id: int | None = None, *, submit: bool = False) -> None:
        """合约写入口径：提交只认被考核人/运营；保存草稿额外允许编制人、财务、人力BP。

        财务与人力BP 的指标类型、字段与状态限制在 `_sync_targets` 内二次校验，
        部门范围仍由 `resolve_scope_dept_ids` 解析（财务全量、人力BP 按周期映射）。
        """
        await self._assert_dept_readable(dept_id, period_id)
        allowed = CONTRACT_SUBMIT_ROLES if submit else CONTRACT_EDIT_ROLES
        if not has_admin_privilege(self.auth) and not (allowed & await get_user_role_codes(self.auth, self.db)):
            raise CustomException(msg="当前身份无权执行该合约操作", code=RET.FORBIDDEN.code)
        if not await self._can_write(dept_id, period_id, submit=submit):
            raise CustomException(msg="无权操作该部门合约", code=RET.FORBIDDEN.code)

    async def _can_write(self, dept_id: int, period_id: int | None, *, submit: bool) -> bool:
        """合约写能力按目标部门的实际授权计算。"""
        if has_admin_privilege(self.auth) and not submit:
            scope = await self._scope(period_id)
            return scope is None or dept_id in scope
        allowed = CONTRACT_SUBMIT_ROLES if submit else CONTRACT_EDIT_ROLES
        return bool(allowed & await roles_for_department(
            self.auth, self.db, dept_id, period_id, MODULE_CONTRACT
        ))

    async def _capabilities(
        self,
        *,
        dept_id: int,
        period_id: int,
        approval_status: str,
        party_b_id: int | None = None,
    ) -> tuple[bool, bool]:
        """返回 (can_edit, can_submit)：状态可编辑 + 角色门禁 + 部门范围 + 指标类型收窄。

        前端不再自行推断角色（旧实现读 `basicInfo.roles[].duty_code`，该字段并不存在，
        导致真实被考核人看不到提交按钮）；按钮状态一律以本接口返回值为准。
        `can_submit` 与 `submit()` 同源：只对被考核人本人为真，运营等有保存权限但非乙方的
        身份不显示提交按钮，避免点击后才被服务端以 403 拒绝。
        """
        editable = approval_status in EDITABLE_STATUSES
        can_edit = editable and await self._can_write(dept_id, period_id, submit=False)
        if party_b_id is None:
            # 尚未建合约时按周期人员映射解析乙方（与 _create_contract 同源），
            # 避免页面先按部门快照放行、保存后合约责任人却不同
            party_b_id = (await self._period_parties(period_id, dept_id))["party_b"][0]
        can_submit = (
            can_edit
            # 提交进入 P2 流程，必须是业务身份；管理员身份只用于维护草稿
            and (self.auth.role_permissions is not None or not has_admin_privilege(self.auth))
            and party_b_id == self._user_id()
            and await self._can_write(dept_id, period_id, submit=True)
            and (await self._index_write_types(dept_id, period_id)) is None
        )
        return can_edit, can_submit

    async def _section_keys(self, dept_id: int | None, period_id: int | None) -> set[str]:
        """当前身份负责「提交给乙方」的部分（strategy/finance/hrbp）。

        按目标部门的角色解析，与 `_can_write` 同源；乙方/辅助编辑者/运营不对应任何段，
        返回空集合，前端因此不会给他们显示「提交」按钮。
        """
        roles = (
            await roles_for_department(self.auth, self.db, dept_id, period_id, MODULE_CONTRACT)
            if dept_id is not None
            else await get_user_role_codes(self.auth, self.db)
        )
        return {CONTRACT_SECTION_ROLES[role] for role in roles if role in CONTRACT_SECTION_ROLES}

    @staticmethod
    def _section_ready(contract: ContractModel | None) -> dict[str, bool]:
        if contract is None:
            return dict.fromkeys(CONTRACT_SECTION_TYPES, False)
        return {key: bool(getattr(contract, f"{key}_ready", False)) for key in CONTRACT_SECTION_TYPES}

    async def _index_write_types(self, dept_id: int | None = None, period_id: int | None = None) -> frozenset[str] | None:
        """当前身份可写的指标类型；`None` 表示不限。管理员不按类型收窄。"""
        if has_admin_privilege(self.auth):
            return None
        roles = (
            await roles_for_department(self.auth, self.db, dept_id, period_id, MODULE_CONTRACT)
            if dept_id is not None
            else await get_user_role_codes(self.auth, self.db)
        )
        return writable_index_types(roles)

    async def _assert_visible(self, contract: ContractModel) -> None:
        """用记录所属周期约束详情和业务动作。"""
        await self._assert_dept_readable(contract.dept_id, contract.period_id)

    async def _period_scope_condition(self, period_id: int | None):
        condition = await period_dept_scope_filter(
            self.auth, self.db, ContractModel.period_id, ContractModel.dept_id, MODULE_CONTRACT, period_id,
        )

        mapping = PeriodOrgMappingModel
        period_rows = select(mapping.dept_id).where(mapping.period_id == ContractModel.period_id)
        match = period_rows.where(mapping.dept_id == ContractModel.dept_id)
        fallback = ~period_rows.exists()
        if await self._finance_only():
            match = match.where(mapping.source["type"].as_string() == "经营体")
            fallback = and_(fallback, ContractModel.dept_id.in_(select(DeptProfileModel.dept_id).where(
                DeptProfileModel.is_deleted.is_(False), DeptProfileModel.dept_type == "经营体",
            )))
        return and_(condition, or_(fallback, match.exists()))

    def _user_id(self) -> int:
        if not self.auth.user or not self.auth.user.id:
            raise CustomException(msg="未登录", code=RET.UNAUTHORIZED.code)
        return self.auth.user.id

    def _operator_name(self) -> str:
        user = self.auth.user
        return user.name or user.username or ""

    # ==================== 查询辅助 ====================

    async def _build_conditions(self, search: ContractQueryParam, *, statuses: list[str] | None = None) -> list[Any]:
        conditions: list[Any] = [ContractModel.is_deleted.is_(False)]
        period_id = await self._resolve_period_id(period_id=search.period_id, period_code=search.period_code)
        if search.period_id is not None or search.period_code:
            conditions.append(ContractModel.period_id == period_id if period_id is not None else ContractModel.id < 0)
        if search.dept_id is not None:
            conditions.append(ContractModel.dept_id == search.dept_id)
        if search.dept_type:
            conditions.append(ContractModel.dept_type == search.dept_type)
        if search.party_a_id is not None:
            conditions.append(ContractModel.party_a_id == search.party_a_id)
        if search.party_b_id is not None:
            conditions.append(ContractModel.party_b_id == search.party_b_id)
        if statuses is not None:
            conditions.append(ContractModel.approval_status.in_(statuses) if statuses else ContractModel.id < 0)
        elif search.approval_status:
            selected = self._split_statuses(search.approval_status)
            conditions.append(ContractModel.approval_status.in_(selected) if selected else ContractModel.id < 0)
        if search.sign_status:
            selected = self._split_statuses(search.sign_status)
            conditions.append(ContractModel.sign_status.in_(selected) if selected else ContractModel.id < 0)
        if search.current_node:
            node_key = BUSINESS_NODE_TO_ENGINE.get(search.current_node)
            node_match = (
                ContractModel.id.in_(self._pending_node_contract_ids(node_key))
                if node_key
                else ContractModel.id < 0
            )
            legacy_status = LEGACY_NODE_STATUSES.get(search.current_node)
            if legacy_status:
                node_match = or_(
                    node_match,
                    and_(
                        ContractModel.approval_status == legacy_status,
                        ContractModel.id.not_in(self._pending_instance_subquery()),
                    ),
                )
            conditions.append(node_match)
        if search.keyword:
            conditions.append(self._keyword_condition(search.keyword))
        if search.todo:
            candidate_ids = select(ContractModel.id).where(*conditions)
            conditions.append(ContractModel.id.in_(await self._approval_todo_ids(candidate_ids)))
        if search.legacy_only:
            conditions.append(ContractModel.approval_status.in_(PENDING_STATUSES))
            conditions.append(ContractModel.id.not_in(self._pending_instance_subquery()))
        if search.incomplete_only:
            conditions.append(ContractModel.sign_status != SIGN_BOTH)
        return conditions

    def _pending_instance_subquery(self):
        """进行中的合约流程实例（按 biz_id 去重由 IN 语义保证）。"""
        return select(ApprovalInstanceModel.biz_id).where(
            ApprovalInstanceModel.biz_type == CONTRACT_BIZ_TYPE,
            ApprovalInstanceModel.status == INSTANCE_PENDING,
            ApprovalInstanceModel.is_deleted.is_(False),
        )

    @staticmethod
    def _split_statuses(raw: str | None) -> list[str]:
        if not raw:
            return []
        return [part.strip() for part in raw.split(",") if part.strip()]

    @staticmethod
    def _keyword_condition(keyword: str):
        like = f"%{keyword.strip()}%"
        return or_(ContractModel.dept_name.ilike(like), ContractModel.party_a_name.ilike(like), ContractModel.party_b_name.ilike(like), ContractModel.owner_name.ilike(like))

    async def _page(self, *, page_no: int, page_size: int, conditions: list[Any]) -> PageResultSchema[ContractOutSchema]:
        base = select(ContractModel).where(and_(*conditions))
        total = await self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = (await self.db.execute(base.order_by(ContractModel.updated_time.desc(), ContractModel.id.desc()).offset((page_no - 1) * page_size).limit(page_size))).scalars().all()
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=await self._to_out_list(list(rows)),
        )

    async def _to_out_list(self, rows: list[ContractModel]) -> list[ContractOutSchema]:
        if not rows:
            return []
        ids = [row.id for row in rows]
        period_ids = {row.period_id for row in rows}
        periods = {
            period.id: period
            for period in (await self.db.execute(select(PeriodModel).where(PeriodModel.id.in_(period_ids)))).scalars().all()
        }
        agg_stmt = (
            select(
                ContractTargetModel.contract_id,
                func.count(ContractTargetModel.id),
                func.sum(case((_weighted_condition(), ContractTargetModel.weight), else_=None)),
                func.sum(ContractTargetModel.cap_score),
                func.sum(
                    case(
                        (
                            and_(_weighted_condition(), ContractTargetModel.index_type.in_(TEAM_INDEX_TYPES)),
                            ContractTargetModel.weight,
                        ),
                        else_=None,
                    )
                ),
            )
            .where(ContractTargetModel.contract_id.in_(ids), ContractTargetModel.is_deleted.is_(False))
            .group_by(ContractTargetModel.contract_id)
        )
        if await self._finance_only():
            agg_stmt = agg_stmt.where(ContractTargetModel.index_type == INDEX_TYPE_FINANCE)
        agg = {contract_id: (count, weight, cap, team_weight) for contract_id, count, weight, cap, team_weight in (await self.db.execute(agg_stmt)).all()}
        flags = await self._access_flags(rows)
        current_nodes = await self._current_node_map(ids)
        items: list[ContractOutSchema] = []
        for row in rows:
            out = self._to_out(row=row, period=periods.get(row.period_id), agg=agg.get(row.id), flags=flags.get(row.id))
            out.current_node = current_nodes.get(row.id)
            levels = await self._target_field_levels(row.dept_id, row.period_id)
            items.append(mask_hidden_fields(out, levels, TARGET_AGGREGATE_ALIASES))
        return items

    async def _current_node_map(self, ids: list[int]) -> dict[int, str]:
        """合约 → 当前待办业务节点编码（列表与详情共用）。"""
        if not ids:
            return {}
        rows = (
            await self.db.execute(
                select(ApprovalInstanceModel.biz_id, ApprovalNodeModel.node_key)
                .select_from(ApprovalInstanceModel)
                .join(WorkflowTaskModel, WorkflowTaskModel.instance_id == ApprovalInstanceModel.id)
                .join(ApprovalNodeModel, ApprovalNodeModel.id == WorkflowTaskModel.node_id)
                .where(
                    ApprovalInstanceModel.biz_type == CONTRACT_BIZ_TYPE,
                    ApprovalInstanceModel.status == INSTANCE_PENDING,
                    ApprovalInstanceModel.is_deleted.is_(False),  # noqa: E712
                    ApprovalInstanceModel.biz_id.in_(ids),
                    WorkflowTaskModel.status == TASK_PENDING,
                    WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(WorkflowTaskModel.id.asc())
            )
        ).all()
        return {biz_id: ENGINE_NODE_TO_BUSINESS.get(node_key, node_key) for biz_id, node_key in rows}

    def _to_out(
        self,
        *,
        row: ContractModel,
        period: PeriodModel | None,
        agg: tuple[int, Decimal | None, Decimal | None, Decimal | None] | None,
        flags: dict[str, Any] | None = None,
    ) -> ContractOutSchema:
        out = ContractOutSchema.model_validate(row)
        out.archived = row.archived_at is not None
        if period is not None:
            out.period_code = period.period_code
            out.period_name = period.name
        if agg is not None:
            out.target_count = int(agg[0] or 0)
            out.weight_total = decimal_to_str(agg[1])
            out.cap_score_total = decimal_to_str(agg[2])
            out.team_weight_total = decimal_to_str(agg[3])
        if flags:
            out.legacy_in_flight = bool(flags.get("legacy_in_flight"))
            out.can_approve = bool(flags.get("can_approve"))
            out.can_sign = bool(flags.get("can_sign"))
            out.sign_party = flags.get("sign_party")
            out.can_initiate = bool(flags.get("can_initiate"))
            out.can_reset_legacy = bool(flags.get("can_reset_legacy"))
        return out

    async def _access_flags(self, rows: list[ContractModel]) -> dict[int, dict[str, Any]]:
        """批量计算列表行的服务端按钮闸门与历史在途标记。

        批量初筛待办，只对已指派给本人的节点按生效身份校验审批权限。
        """
        if not rows:
            return {}
        ids = [row.id for row in rows]
        active_ids = set(
            (await self.db.execute(self._pending_instance_subquery().where(ApprovalInstanceModel.biz_id.in_(ids)))).scalars().all()
        )
        admin = has_admin_privilege(self.auth)
        todo_ids = await self._approval_todo_ids(active_ids) if active_ids else set()
        roles = await get_user_role_codes(self.auth, self.db)
        can_ops_manage = admin or ROLE_PRESIDENT_OFFICE_OPS in roles
        result: dict[int, dict[str, Any]] = {}
        for row in rows:
            sign_party = None
            is_next_signer = (
                row.sign_status == SIGN_INITIATED and row.party_b_id == self._user_id()
                or row.sign_status == SIGN_PARTY_B and row.party_a_id == self._user_id()
            )
            if is_next_signer and (not admin or self.auth.role_permissions is not None):
                sign_auth = self.auth
                if self.auth.role_permissions is not None:
                    sign_auth = self.auth.model_copy(update={
                        "allowed_role_codes": self.auth.roles_granting("module_perf:contract:sign"),
                    })
                sign_roles = await self._signing_roles(sign_auth, row)
                sign_party = self._sign_party(row, sign_roles)
            legacy = row.approval_status in IN_APPROVAL_STATUSES and row.id not in active_ids
            result[row.id] = {
                "legacy_in_flight": legacy,
                "can_approve": row.id in todo_ids,
                "can_sign": sign_party is not None,
                "sign_party": sign_party,
                "can_initiate": (
                    can_ops_manage
                    and row.approval_status == STATUS_CEO_APPROVED
                    and row.sign_status == SIGN_UNSIGNED
                    and row.archived_at is None
                ),
                "can_reset_legacy": legacy and can_ops_manage,
            }
        return result

    async def _approval_todo_ids(self, contract_ids: Select | set[int]) -> set[int]:
        """合约待办列表与审批按钮使用同一节点权限。"""
        if has_admin_privilege(self.auth) and self.auth.role_permissions is None:
            return set()
        task_rows = await self.db.execute(
            select(ApprovalInstanceModel, WorkflowTaskModel, ApprovalNodeModel)
            .join(WorkflowTaskModel, WorkflowTaskModel.instance_id == ApprovalInstanceModel.id)
            .join(ApprovalNodeModel, ApprovalNodeModel.id == WorkflowTaskModel.node_id)
            .where(
                ApprovalInstanceModel.biz_type == CONTRACT_BIZ_TYPE,
                ApprovalInstanceModel.biz_id.in_(contract_ids),
                ApprovalInstanceModel.status == INSTANCE_PENDING,
                ApprovalInstanceModel.is_deleted.is_(False),
                WorkflowTaskModel.status == TASK_PENDING,
                WorkflowTaskModel.round == ApprovalInstanceModel.round,
                WorkflowTaskModel.is_deleted.is_(False),
                WorkflowTaskModel.assignee_id == self._user_id(),
                # 缓冲池任务只能由「已初审待提交 COO」批量提交推进，不算普通审批待办
                ApprovalNodeModel.node_key != NODE_COO_SUBMIT,
            )
        )
        approval_auth = self.auth
        if self.auth.role_permissions is not None:
            approval_auth = self.auth.model_copy(update={
                "allowed_role_codes": self.auth.roles_granting("module_perf:contract:approve"),
            })
        engine = WorkflowRuntimeEngine.for_auth(approval_auth)
        operator = self._operator()
        todo_ids: set[int] = set()
        for instance, task, node in task_rows:
            try:
                if await engine.can_act_on_task(
                    self.db, instance=instance, node=node, task=task, operator=operator, action=ACTION_APPROVE
                ):
                    todo_ids.add(instance.biz_id)
            except (CustomException, ValidationError):
                # 历史实例的定义或业务上下文失效时，按不可审批展示。
                continue
        return todo_ids

    def _sign_party(self, contract: ContractModel, roles: frozenset[str] | set[str]) -> str | None:
        """当前用户可签署的签约方：角色 + 签约人双重要求，与 `sign()` 校验一致。"""
        user_id = self._user_id()
        if contract.sign_status == SIGN_INITIATED and contract.party_b_id == user_id and ROLE_DEPT_HEAD in roles:
            return "b"
        if contract.sign_status == SIGN_PARTY_B and contract.party_a_id == user_id and ROLE_CONTRACT_PARTY_A in roles:
            return "a"
        return None

    async def _to_detail(
        self, contract: ContractModel, targets: list[ContractTargetModel] | None = None
    ) -> ContractDetailOutSchema:
        """详情组装；`targets` 传入时复用调用方刚同步完的行，避免保存后再回查一次。"""
        targets = targets if targets is not None else await self._targets(contract.id)
        visible = await self._visible_types(contract.dept_id, contract.period_id)
        targets = [target for target in targets if target.index_type in visible]
        records = (
            (
                await self.db.execute(
                    select(ContractApprovalModel)
                    .where(ContractApprovalModel.contract_id == contract.id, ContractApprovalModel.is_deleted.is_(False))
                    .order_by(ContractApprovalModel.operated_time.asc(), ContractApprovalModel.id.asc())
                )
            )
            .scalars()
            .all()
        )
        period = await self.db.get(PeriodModel, contract.period_id)
        flags = await self._access_flags([contract])
        base = self._to_out(
            row=contract,
            period=period,
            agg=(
                len(targets),
                _sum_optional(_weight_values(targets)),
                _sum_optional([target.cap_score for target in targets]),
                _team_weight_total(targets),
            ),
            flags=flags.get(contract.id),
        )
        base.current_node = (await self._current_node_map([contract.id])).get(contract.id)
        detail = ContractDetailOutSchema(**base.model_dump())
        levels = await self._target_field_levels(contract.dept_id, contract.period_id)
        detail.targets = [mask_hidden_fields(self._to_target_out(target), levels, TARGET_FIELD_ALIASES) for target in targets]
        detail.approval_records = [ContractApprovalOutSchema.model_validate(record) for record in records]
        detail.sign_records = self._sign_records(contract, detail.approval_records)
        if await self._section_detail_types(contract.dept_id, contract.period_id) is not None or any(
            levels.get(code) == "hidden" for code in TARGET_FIELD_ALIASES
        ):
            for record in detail.approval_records:
                record.adjustments = None
                record.opinions = None
        return mask_hidden_fields(detail, levels, TARGET_AGGREGATE_ALIASES)

    def _sign_records(
        self,
        contract: ContractModel,
        records: list[ContractApprovalOutSchema],
    ) -> list[ContractSignRecordOutSchema]:
        """签署记录：只取当前审批轮次的 sign_b/sign_a；历史合约无流水时按签署时间合成。"""
        if contract.sign_status == SIGN_REJECTED:
            # 拒签会作废本轮签署，历史签署在审批时间轴里保留
            return []
        party_by_action = {ACTION_SIGN_B: "b", ACTION_SIGN_A: "a"}
        result = [
            ContractSignRecordOutSchema(
                party=party_by_action[record.action],
                action=record.action,
                operator_id=record.operator_id,
                operator_name=record.operator_name,
                comment=record.comment,
                operated_time=record.operated_time,
                version_no=contract.version_no if record.action == ACTION_SIGN_A else 0,
            )
            for record in records
            if record.node == NODE_SIGN
            and record.action in party_by_action
            and record.round == contract.submit_count + 1
        ]
        if result:
            return result
        if contract.party_b_signed_time is not None:
            result.append(
                ContractSignRecordOutSchema(
                    party="b",
                    action=ACTION_SIGN_B,
                    operator_id=contract.party_b_id,
                    operator_name=contract.party_b_name,
                    operated_time=contract.party_b_signed_time,
                    comment="历史签约记录（无审批流水）",
                )
            )
        if contract.party_a_signed_time is not None:
            result.append(
                ContractSignRecordOutSchema(
                    party="a",
                    action=ACTION_SIGN_A,
                    operator_id=contract.party_a_id,
                    operator_name=contract.party_a_name,
                    operated_time=contract.party_a_signed_time,
                    comment="历史签约记录（无审批流水）",
                    version_no=contract.version_no,
                )
            )
        return result

    @staticmethod
    def _to_target_out(target: ContractTargetModel) -> ContractTargetOutSchema:
        out = ContractTargetOutSchema.model_validate(target)
        out.excess_score = decimal_to_str(_excess_score(target.weight, target.cap_score))
        return out

    async def _targets(self, contract_id: int) -> list[ContractTargetModel]:
        stmt = (
            select(ContractTargetModel)
            .where(ContractTargetModel.contract_id == contract_id, ContractTargetModel.is_deleted.is_(False))
            .order_by(ContractTargetModel.seq.asc(), ContractTargetModel.id.asc())
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def _get_contract(self, id: int, *, for_update: bool = False) -> ContractModel:
        stmt = select(ContractModel).where(ContractModel.id == id, ContractModel.is_deleted.is_(False))
        if for_update:
            stmt = stmt.with_for_update()
        contract = (await self.db.execute(stmt)).scalars().first()
        if contract is None:
            raise CustomException(msg="合约不存在", code=RET.NOT_FOUND.code)
        return contract

    async def _find_contract(self, *, dept_id: int, period_id: int, for_update: bool = False) -> ContractModel | None:
        stmt = select(ContractModel).where(
            ContractModel.dept_id == dept_id,
            ContractModel.period_id == period_id,
            ContractModel.is_deleted.is_(False),
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self.db.execute(stmt)).scalars().first()

    async def _get_dept(self, dept_id: int) -> DeptModel:
        dept = await self.db.get(DeptModel, dept_id)
        if dept is None:
            raise CustomException(msg="考核部门不存在", code=RET.NOT_FOUND.code)
        return dept

    async def _get_period(self, period_id: int) -> PeriodModel:
        period = await self.db.get(PeriodModel, period_id)
        if period is None:
            raise CustomException(msg="考核周期不存在", code=RET.NOT_FOUND.code)
        return period

    async def _search_period_id(self, search: Any) -> int | None:
        """列表查询条件里的周期（`period_id` / `period_code` 二选一）。"""
        return await self._resolve_period_id(period_id=getattr(search, "period_id", None), period_code=getattr(search, "period_code", None))

    async def _resolve_period_id(self, *, period_id: int | None, period_code: str | None) -> int | None:
        if period_id is not None:
            return period_id
        if not period_code:
            return None
        return await self.db.scalar(select(PeriodModel.id).where(PeriodModel.period_code == period_code))

    async def _profile(self, dept_id: int) -> DeptProfileModel | None:
        stmt = select(DeptProfileModel).where(DeptProfileModel.dept_id == dept_id, DeptProfileModel.is_deleted.is_(False))
        return (await self.db.execute(stmt)).scalars().first()

    async def _dept_options(self, period_id: int | None = None) -> list[ContractDeptOptionSchema]:
        """可写部门 = 数据范围内的考核部门（有 `biz_dept_profile` 的启用部门）。"""
        scope = await self._scope(period_id)
        mapping = await self._org_map(period_id)
        stmt = (
            select(DeptModel, DeptProfileModel)
            .join(DeptProfileModel, and_(DeptProfileModel.dept_id == DeptModel.id, DeptProfileModel.is_deleted.is_(False)), isouter=bool(mapping))
            .where(DeptModel.is_deleted.is_(False), DeptModel.status == 0)
            .order_by(DeptModel.order.asc(), DeptModel.id.asc())
        )
        if scope is not None:
            if not scope:
                return []
            stmt = stmt.where(DeptModel.id.in_(scope))
        rows = (await self.db.execute(stmt)).all()
        return [
            ContractDeptOptionSchema(
                dept_id=dept.id,
                dept_name=dept.name,
                dept_type=mapping.get(dept.id) or (profile.dept_type if profile else ""),
                party_a_id=profile.party_a_id if profile else None,
                party_a_name=profile.party_a_name if profile else "",
                party_b_id=profile.head_id if profile else None,
                party_b_name=profile.head_name if profile else "",
            )
            for dept, profile in rows
        ]

    async def _dept_option(self, dept_id: int) -> ContractDeptOptionSchema | None:
        stmt = select(DeptModel, DeptProfileModel).outerjoin(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))
        row = (await self.db.execute(stmt)).first()
        if row is None:
            return None
        dept, profile = row
        return ContractDeptOptionSchema(
            dept_id=dept.id,
            dept_name=dept.name,
            dept_type=profile.dept_type if profile else "",
            party_a_id=profile.party_a_id if profile else None,
            party_a_name=profile.party_a_name if profile else "",
            party_b_id=profile.head_id if profile else None,
            party_b_name=profile.head_name if profile else "",
        )

    @staticmethod
    def _period_option(period: PeriodModel) -> ContractPeriodOptionSchema:
        return ContractPeriodOptionSchema(id=period.id, period_code=period.period_code, name=period.name, is_current=period.is_current)

    async def _period_parties(self, period_id: int, dept_id: int) -> dict[str, tuple[int | None, str]]:
        confirmed = await self.db.scalar(
            select(PeriodOrgMappingModel.period_id).where(PeriodOrgMappingModel.period_id == period_id).limit(1)
        )
        if confirmed is None:
            profile = await self._profile(dept_id)
            party_a = (profile.party_a_id, profile.party_a_name) if profile else (None, "")
            party_b = (profile.head_id, profile.head_name) if profile else (None, "")
            return {"emt": party_a, "party_a": party_a, "party_b": party_b}

        roles = {ROLE_EMT: "emt", ROLE_CONTRACT_PARTY_A: "party_a", ROLE_DEPT_HEAD: "party_b"}
        rows = await self.db.execute(
            select(RoleModel.duty_code, UserModel.id, UserModel.name)
            .select_from(PeriodRoleGrantModel)
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
            .where(
                PeriodRoleGrantModel.period_id == period_id,
                PeriodRoleGrantModel.dept_id == dept_id,
                RoleModel.duty_code.in_(roles),
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),
            )
        )
        parties: dict[str, tuple[int | None, str]] = dict.fromkeys(roles.values(), (None, ""))
        for duty, user_id, name in rows:
            party = roles[duty]
            if parties[party][0] is not None:
                raise CustomException(msg="本周期部门有重复责任人，请先修正人员映射", code=RET.CONFLICT.code)
            parties[party] = (user_id, name or "")
        return parties

    async def _fill_missing_parties(self, contract: ContractModel) -> None:
        """只补齐未指定的草稿责任人，保留已经记录的工作流人员。"""
        parties = await self._period_parties(contract.period_id, contract.dept_id)
        for party, (user_id, name) in parties.items():
            if user_id and getattr(contract, f"{party}_id") is None:
                setattr(contract, f"{party}_id", user_id)
                setattr(contract, f"{party}_name", name)
        await self.db.flush()

    # ==================== 写：归属人变更 / 一键归档（设计 §4.10.2） ====================

    def _assert_not_archived(self, contract: ContractModel) -> None:
        if contract.archived_at is not None:
            raise CustomException(msg="合约已归档，只读；如需调整请走合约调整审批", code=RET.CONFLICT.code)

    async def transfer(self, data: ContractTransferSchema) -> ContractDetailOutSchema:
        """变更合约归属人（管理员）：原负责人编辑权限随乙方字段立即失效。

        只改乙方/负责人快照，不动甲方、分管 EMT 与已冻结的历史版本；
        审批/签约进行中或已归档时拒绝，避免流程任务与签约主体失配。
        """
        if not has_admin_privilege(self.auth):
            raise CustomException(msg="仅系统管理员可变更合约归属人", code=RET.FORBIDDEN.code)
        contract = await self._get_contract(data.contract_id, for_update=True)
        self._assert_not_archived(contract)
        # 审批/签约进行中时，当前节点处理人与签约主体已固化在流程任务里；
        # 此时换人会破坏审批身份一致性，必须等流程结束（草稿或双方已签约）再变更。
        if contract.approval_status in PENDING_STATUSES or contract.sign_status in (SIGN_INITIATED, SIGN_PARTY_B):
            raise CustomException(msg="审批或签约进行中的合约不能变更归属人", code=RET.CONFLICT.code)
        user = await self.db.get(UserModel, data.new_party_b_id)
        if user is None or user.is_deleted or user.status != 0:
            raise CustomException(msg="新负责人不存在或已停用", code=RET.NOT_FOUND.code)
        before = {
            "party_b_id": contract.party_b_id,
            "party_b_name": contract.party_b_name,
            "owner_name": contract.owner_name,
        }
        contract.party_b_id = user.id
        contract.party_b_name = user.name or ""
        contract.owner_name = user.name or ""
        contract.updated_id = self._user_id()
        await self.db.flush()
        await record_audit_log(
            self.db,
            operator_id=self._user_id(),
            operator_name=self._operator_name(),
            operation_module=AUDIT_MODULE_CONTRACT,
            operation_type=AUDIT_TYPE_UPDATE,
            target_type="contract",
            target_id=contract.id,
            target_name=contract.dept_name,
            change_summary=f"变更合约归属人：{contract.dept_name}（{before['party_b_name']} → {user.name}），原因：{data.reason}",
            before_data=before,
            after_data={
                "party_b_id": contract.party_b_id,
                "party_b_name": contract.party_b_name,
                "owner_name": contract.owner_name,
                "reason": data.reason,
            },
        )
        return await self._to_detail(contract)

    async def archive(self, data: ContractArchiveSchema) -> ContractArchiveOutSchema:
        """按周期一键归档：仅双方已签约且考核完成（评价定稿 + P8 核定完成）的合约。

        考核完成的判定放在 P8 结果之后：得分评审 finalized 只代表评价链路结束，
        组织绩效还需 COO/CEO 核定。提前归档会让后续核定误以为合约仍在流转，
        因此这里要求 `biz_perf_summary.status` 已到 `ceo_reviewed/calibrated/archived`。
        """
        if not has_admin_privilege(self.auth):
            raise CustomException(msg="仅系统管理员可一键归档", code=RET.FORBIDDEN.code)
        period = (
            await self.db.execute(
                select(PeriodModel).where(
                    PeriodModel.period_code == data.period_code, PeriodModel.is_deleted.is_(False)
                )
            )
        ).scalars().first()
        if period is None:
            raise CustomException(msg=f"考核周期不存在：{data.period_code}", code=RET.NOT_FOUND.code)
        contracts = (
            await self.db.execute(
                select(ContractModel).where(
                    ContractModel.period_id == period.id,
                    ContractModel.sign_status == SIGN_BOTH,
                    ContractModel.archived_at.is_(None),
                    ContractModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        if not contracts:
            return ContractArchiveOutSchema()
        # 只读判定考核完成：评价域得分评审已定稿，且 P8 汇总已由 COO/CEO 核定。
        # 不反向写评价/汇总表，只做完成度闸门。
        from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel

        finalized = set(
            (
                await self.db.execute(
                    select(ScoreReviewModel.dept_id).where(
                        ScoreReviewModel.period_id == period.id,
                        ScoreReviewModel.status == "finalized",
                        ScoreReviewModel.is_deleted.is_(False),
                    )
                )
            ).scalars().all()
        )
        confirmed = set(
            (
                await self.db.execute(
                    select(PerfSummaryModel.dept_id).where(
                        PerfSummaryModel.period_id == period.id,
                        PerfSummaryModel.status.in_(("ceo_reviewed", "calibrated", "archived")),
                        PerfSummaryModel.is_deleted.is_(False),
                    )
                )
            ).scalars().all()
        )
        completed = finalized & confirmed
        now = datetime.now(UTC)
        archived_names: list[str] = []
        skipped = 0
        for contract in contracts:
            if contract.dept_id not in completed:
                skipped += 1
                continue
            contract.archived_at = now
            contract.archive_reason = data.reason or None
            contract.updated_id = self._user_id()
            archived_names.append(contract.dept_name)
            await record_audit_log(
                self.db,
                operator_id=self._user_id(),
                operator_name=self._operator_name(),
                operation_module=AUDIT_MODULE_CONTRACT,
                operation_type=AUDIT_TYPE_UPDATE,
                target_type="contract",
                target_id=contract.id,
                target_name=contract.dept_name,
                change_summary=f"归档合约：{contract.dept_name}（{period.period_code}）"
                + (f"，原因：{data.reason}" if data.reason else ""),
                after_data={"period_code": period.period_code, "archived_at": now.isoformat()},
            )
        await self.db.flush()
        return ContractArchiveOutSchema(
            archived_count=len(archived_names), skipped_count=skipped, dept_names=archived_names
        )
