"""经营合约 · 业务编排。

业务事实来源：妙搭 `server/modules/contracts/contracts.service.ts`（2331 行）与
`client/src/pages/contract-target/ContractTargetPage.tsx`（1678 行）。本文件按项目规范重写为
异步 SQLAlchemy，口径不变：

1. **状态机**：`draft` ⇄ `rejected` →（提交/重提）`pending_review` → `pending_emt` → `pending_coo`
   → `pending_ceo` → `ceo_approved`；签约状态独立：`unsigned` → `sign_initiated` → `party_b_signed`
   → `both_signed`。任一级可驳回，驳回后原单据可重新保存并重提（`submit_count + 1`）。
2. **权重不变式（G6 修复点）**：
   - 目标页保存草稿时，若所有目标都已填权重，则合计必须 = 100（存在未填权重时允许存草稿）；
   - 提交/重提时必须 = 100（复刻 `validateSubmitRequirements`）；
   - 初审通过时（含目标调整后）必须 = 100 —— 源系统此处**没有**校验，可写出 105% 的合约，
     按看板 §6.4 G6 补齐，调整后不合法直接拒绝。
3. **锁定矩阵的服务端兜底**：来源为 `strategy` 的目标不可删除、指标名/类型/衡量维度/目标值/权重
   不可改；`library` / `ai` 目标的指标名/类型/衡量维度不可改（前端逐格置灰，后端拒绝伪造请求）。
   `cap_score` 在目标页一律只读，保存时忽略入参（初审的增量调整走审批接口）。
4. **数据范围**：统一走 `resolve_scope_dept_ids(auth, db, MODULE_CONTRACT)`，来源为部门负责人 +
   编制授权；`None` 表示全量（system_admin / ops / coo / ceo / 超管），空列表表示无权限。
5. **并发**：所有状态流转都是 `UPDATE ... WHERE approval_status = 期望值`，影响行数为 0 时返回
   409「状态已变更」，避免重复审批与并发覆盖。

事务边界在 HTTP 层（`db_getter`），本层只 `flush`，不 `commit`。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    ACTION_RESUBMIT,
    ACTION_SUBMIT,
    MODULE_CONTRACT,
    NODE_CEO,
    NODE_COO,
    NODE_EMT,
    NODE_REVIEW,
    ROLE_CEO,
    ROLE_COO,
    ROLE_EMT,
    ROLE_PRESIDENT_OFFICE_OPS,
    ROLE_SYSTEM_ADMIN,
)
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.index.schema import IndexQueryParam
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import get_user_role_codes, resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import StrategyL1Model, StrategyL2Model
from app.modules.system.dept.model import DeptModel

from .contract_schema import (
    OPINION_FIELDS,
    ContractApprovalOutSchema,
    ContractApproveSchema,
    ContractDeptOptionSchema,
    ContractDetailOutSchema,
    ContractLibraryOptionSchema,
    ContractOptionsOutSchema,
    ContractOutSchema,
    ContractPendingSignQueryParam,
    ContractPeriodOptionSchema,
    ContractQueryParam,
    ContractRejectSchema,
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
    decimal_to_str,
    parse_decimal,
)
from .model import ContractApprovalModel, ContractModel, ContractTargetModel

# ==================== 审批状态 ====================
STATUS_DRAFT = "draft"
STATUS_PENDING_REVIEW = "pending_review"
STATUS_PENDING_EMT = "pending_emt"
STATUS_PENDING_COO = "pending_coo"
STATUS_PENDING_CEO = "pending_ceo"
STATUS_CEO_APPROVED = "ceo_approved"
STATUS_REJECTED = "rejected"

EDITABLE_STATUSES = frozenset({STATUS_DRAFT, STATUS_REJECTED})
PENDING_STATUSES = (STATUS_PENDING_REVIEW, STATUS_PENDING_EMT, STATUS_PENDING_COO, STATUS_PENDING_CEO)
IN_APPROVAL_STATUSES = frozenset(PENDING_STATUSES)

# 当前状态 → 应处理的审批节点
STATUS_NODE: dict[str, str] = {
    STATUS_PENDING_REVIEW: NODE_REVIEW,
    STATUS_PENDING_EMT: NODE_EMT,
    STATUS_PENDING_COO: NODE_COO,
    STATUS_PENDING_CEO: NODE_CEO,
}
# 节点通过后的下一状态
NODE_NEXT_STATUS: dict[str, str] = {
    NODE_REVIEW: STATUS_PENDING_EMT,
    NODE_EMT: STATUS_PENDING_COO,
    NODE_COO: STATUS_PENDING_CEO,
    NODE_CEO: STATUS_CEO_APPROVED,
}
NODE_ROLE: dict[str, str] = {
    NODE_REVIEW: ROLE_PRESIDENT_OFFICE_OPS,
    NODE_EMT: ROLE_EMT,
    NODE_COO: ROLE_COO,
    NODE_CEO: ROLE_CEO,
}
NODE_LABEL: dict[str, str] = {
    NODE_REVIEW: "总裁办运营初审",
    NODE_EMT: "EMT 审批",
    NODE_COO: "COO 审批",
    NODE_CEO: "CEO 审批",
}
# 审批节点 → 该节点唯一可写的逐条意见列（其他列由服务端拒绝，防越权改写他人意见）
NODE_OPINION_FIELD: dict[str, str] = {
    NODE_REVIEW: "review_opinion",
    NODE_EMT: "emt_opinion",
    NODE_COO: "coo_opinion",
    NODE_CEO: "ceo_opinion",
}

# ==================== 签约状态 ====================
SIGN_UNSIGNED = "unsigned"
SIGN_INITIATED = "sign_initiated"
SIGN_PARTY_B = "party_b_signed"
SIGN_BOTH = "both_signed"
SIGN_STATUSES = frozenset({SIGN_UNSIGNED, SIGN_INITIATED, SIGN_PARTY_B, SIGN_BOTH})

# ==================== 目标来源 ====================
SOURCE_STRATEGY = "strategy"
SOURCE_LIBRARY = "library"
SOURCE_AI = "ai"
SOURCE_MANUAL = "manual"
TARGET_SOURCES = frozenset({SOURCE_STRATEGY, SOURCE_LIBRARY, SOURCE_AI, SOURCE_MANUAL})

# 审批/签约流水节点
NODE_SUBMIT = "submit"
NODE_SIGN = "sign"
ACTION_SIGN_B = "sign_b"
ACTION_SIGN_A = "sign_a"

# 权重不变式：合计必须 100，容差 0.01（与源系统 `Math.abs(total - 100) > 0.01` 一致）
WEIGHT_TARGET = Decimal("100")
WEIGHT_TOLERANCE = Decimal("0.01")
DEFAULT_CAP_SCORE = Decimal("100")


def _same_text(left: str | None, right: str | None) -> bool:
    """文本字段比较：空值与空串等价，忽略首尾空白。"""
    return (left or "").strip() == (right or "").strip()


def _weight_total(weights: list[Decimal | None]) -> Decimal:
    return sum((weight for weight in weights if weight is not None), Decimal("0"))


def _sum_optional(values: list[Decimal | None]) -> Decimal | None:
    """可空数值列求和：全部未填时返回 None（与 SQL `SUM` 一致），避免把「未填」显示成 0。"""
    present = [value for value in values if value is not None]
    return sum(present, Decimal("0")) if present else None


class ContractService:
    """经营合约服务：目标矩阵、提交、4 级审批、双签。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    # ==================== 查询：列表 / 详情 / 选项 ====================

    async def page(self, page_no: int, page_size: int, search: ContractQueryParam) -> PageResultSchema[ContractOutSchema]:
        """合约分页列表（总表、我的合约、审批页左栏共用同一套行结构）。"""
        conditions = await self._build_conditions(search)
        conditions.append(self._scope_condition(await self._scope()))
        return await self._page(page_no=page_no, page_size=page_size, conditions=conditions)

    async def my(self, page_no: int, page_size: int, search: ContractQueryParam) -> PageResultSchema[ContractOutSchema]:
        """我的合约：可管理部门 ∪ 本人是甲方/乙方的合约。

        `_build_conditions` 不含部门范围，这里单独拼：超管/全量角色不加范围条件。
        """
        user_id = self._user_id()
        conditions = await self._build_conditions(search)
        scope = await self._scope()
        personal = or_(ContractModel.party_a_id == user_id, ContractModel.party_b_id == user_id)
        if scope is None:
            conditions.append(ContractModel.id > 0)
        elif not scope:
            conditions.append(personal)
        else:
            conditions.append(or_(personal, ContractModel.dept_id.in_(scope)))
        return await self._page(page_no=page_no, page_size=page_size, conditions=conditions)

    async def pending_approval(self, page_no: int, page_size: int, search: ContractQueryParam) -> PageResultSchema[ContractOutSchema]:
        """待审批列表：只返回审批中的 4 个状态，默认全部，可按状态子集筛选。"""
        statuses = self._split_statuses(search.approval_status)
        statuses = [status for status in statuses if status in IN_APPROVAL_STATUSES] if statuses else list(PENDING_STATUSES)
        conditions = await self._build_conditions(search, statuses=statuses)
        conditions.append(self._scope_condition(await self._scope()))
        return await self._page(page_no=page_no, page_size=page_size, conditions=conditions)

    async def pending_sign(self, page_no: int, page_size: int, search: ContractPendingSignQueryParam) -> PageResultSchema[ContractOutSchema]:
        """待签约列表：按页签区分「待乙方签」与「待甲方签」。"""
        conditions: list[Any] = [ContractModel.is_deleted.is_(False)]
        if search.tab == "pending_b":
            conditions.append(ContractModel.sign_status == SIGN_INITIATED)
        elif search.tab == "pending_a":
            conditions.append(ContractModel.sign_status == SIGN_PARTY_B)
        else:
            conditions.append(ContractModel.sign_status.in_((SIGN_INITIATED, SIGN_PARTY_B)))
        if search.period_id is not None or search.period_code:
            period_id = await self._resolve_period_id(period_id=search.period_id, period_code=search.period_code)
            conditions.append(ContractModel.period_id == period_id if period_id is not None else ContractModel.id < 0)
        if search.keyword:
            conditions.append(self._keyword_condition(search.keyword))
        conditions.append(self._scope_condition(await self._scope()))
        return await self._page(page_no=page_no, page_size=page_size, conditions=conditions)

    async def stats(self, search: ContractQueryParam) -> ContractStatsOutSchema:
        """统计卡片：总数 / 已提交 / 审批中 / 已通过 / 已签约 / 已驳回。"""
        conditions = await self._build_conditions(search)
        conditions.append(self._scope_condition(await self._scope()))
        stmt = select(ContractModel.approval_status, ContractModel.sign_status, ContractModel.submitted_time).where(*conditions)
        rows = (await self.db.execute(stmt)).all()
        result = ContractStatsOutSchema(total=len(rows))
        for approval_status, sign_status, submitted_time in rows:
            if submitted_time is not None:
                result.submitted += 1
            if approval_status in IN_APPROVAL_STATUSES:
                result.in_approval += 1
            if approval_status == STATUS_CEO_APPROVED:
                result.approved += 1
            if approval_status == STATUS_REJECTED:
                result.rejected += 1
            if sign_status == SIGN_BOTH:
                result.signed += 1
        return result

    async def detail(self, id: int) -> ContractDetailOutSchema:
        """合约详情（含目标与审批时间轴），记录级数据范围校验。"""
        contract = await self._get_contract(id)
        await self._assert_visible(contract)
        return await self._to_detail(contract)

    async def options(self) -> ContractOptionsOutSchema:
        """目标制定页选项：全部周期 + 当前用户可写的考核部门。"""
        period_rows = (await self.db.execute(select(PeriodModel).order_by(PeriodModel.period_code.asc()))).scalars().all()
        periods = [self._period_option(period) for period in period_rows]
        return ContractOptionsOutSchema(periods=periods, depts=await self._dept_options())

    async def strategy_options(self, dept_id: int) -> list[ContractStrategyOptionSchema]:
        """战略承接选项：部门对应的 active 二级策略（旧库 dept_id 全空，按展示名称精确匹配）。"""
        dept = await self._get_dept(dept_id)
        await self._assert_dept_readable(dept.id)
        stmt = (
            select(StrategyL2Model, StrategyL1Model.name)
            .join(StrategyL1Model, StrategyL1Model.id == StrategyL2Model.level1_id)
            .where(
                StrategyL2Model.is_deleted.is_(False),
                StrategyL2Model.status == "active",
                or_(StrategyL2Model.dept_id == dept.id, StrategyL2Model.dept_name == dept.name),
            )
            .order_by(StrategyL2Model.sort_order.asc(), StrategyL2Model.id.asc())
        )
        rows = (await self.db.execute(stmt)).all()
        return [
            ContractStrategyOptionSchema(id=strategy.id, strategy_name=level1_name or "", index_name=strategy.name, measure_dimension=strategy.measurement_dimension)
            for strategy, level1_name in rows
        ]

    async def library_options(self, dept_id: int | None, index_type: str | None, keyword: str | None) -> list[ContractLibraryOptionSchema]:
        """指标库选项：复用指标库服务（同一事务、同一套启停/分类口径），不复制查询逻辑。"""
        if dept_id is not None:
            await self._assert_dept_readable(dept_id)
        page = await IndexLibraryService(self.auth, self.db).page(
            page_no=1,
            page_size=200,
            search=IndexQueryParam(name=keyword, index_type=index_type, status=0),
        )
        return [
            ContractLibraryOptionSchema(
                id=item.id or 0,
                name=item.name,
                index_type=item.index_type,
                category=item.category,
                definition=item.definition,
                target_ref=item.target_ref,
                dept_names=item.dept_names,
            )
            for item in page.items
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

        dept = await self._get_dept(dept_id)
        period = await self._get_period(period_id)
        if contract is None:
            contract = await self._find_contract(dept_id=dept_id, period_id=period_id)
        if contract is not None:
            detail = await self._to_detail(contract)
            return ContractTargetSheetOutSchema(
                contract=detail,
                targets=detail.targets,
                dept=await self._dept_option(dept_id),
                period=self._period_option(period),
            )
        return ContractTargetSheetOutSchema(
            contract=None,
            targets=[],
            dept=await self._dept_option(dept.id),
            period=self._period_option(period),
        )

    # ==================== 写：目标整表保存 ====================

    async def save_targets(self, data: ContractTargetSaveSchema) -> ContractDetailOutSchema:
        """保存目标草稿（不存在则创建合约）。

        G6 第一道闸：所有目标都已填权重时，合计必须 = 100；存在未填权重则允许存草稿，
        保留「未填」语义（前端也是按这个口径提示）。
        """
        dept = await self._get_dept(data.dept_id)
        period = await self._get_period(data.period_id)
        await self._assert_dept_writable(dept.id, period.id)

        contract = await self._find_contract(dept_id=dept.id, period_id=period.id)
        if data.contract_id is not None and (contract is None or contract.id != data.contract_id):
            raise CustomException(msg="合约不存在", code=RET.NOT_FOUND.code)
        if contract is None:
            contract = await self._create_contract(dept=dept, period=period)
        else:
            if contract.approval_status not in EDITABLE_STATUSES:
                raise CustomException(msg="仅草稿或已驳回状态的合约可编辑", code=RET.CONFLICT.code)
            contract.updated_id = self._user_id()

        await self._sync_targets(contract=contract, items=data.targets)
        await self.db.flush()
        await self.db.refresh(contract)
        return await self._to_detail(contract)

    # ==================== 写：提交 / 重提 ====================

    async def submit(self, data: ContractSubmitSchema) -> ContractDetailOutSchema:
        """提交审批：`draft` / `rejected` → `pending_review`，驳回后重提轮次 +1。"""
        contract = await self._get_contract(data.contract_id)
        await self._assert_dept_writable(contract.dept_id, contract.period_id)
        if contract.approval_status not in EDITABLE_STATUSES:
            raise CustomException(msg="仅草稿或已驳回状态的合约可提交", code=RET.CONFLICT.code)

        targets = await self._targets(contract.id)
        if not targets:
            raise CustomException(msg="至少需要 1 个指标才能提交", code=RET.PARAMERR.code)
        if not contract.emt_id:
            await self._fill_parties_from_profile(contract)
        if not contract.emt_id:
            raise CustomException(msg="分管 EMT 不能为空", code=RET.PARAMERR.code)

        # G6 第二道闸：提交时权重必须齐备且合计 = 100
        self._check_weight_total([target.weight for target in targets], require_complete=True)

        return await self._transition(
            contract=contract,
            from_status=contract.approval_status,
            values={
                "approval_status": STATUS_PENDING_REVIEW,
                "submitted_time": datetime.now(UTC),
                "submit_count": contract.submit_count + (1 if contract.approval_status == STATUS_REJECTED else 0),
                "reject_reason": None,
            },
            node=NODE_SUBMIT,
            action=ACTION_RESUBMIT if contract.approval_status == STATUS_REJECTED else ACTION_SUBMIT,
            comment=data.comment or ("重新提交审批" if contract.approval_status == STATUS_REJECTED else "提交审批"),
        )

    # ==================== 写：审批通过 / 驳回 ====================

    async def approve(self, data: ContractApproveSchema) -> ContractDetailOutSchema:
        """当前节点审批通过。

        - 初审节点：可携带目标调整；**无论是否调整**都重新校验权重合计 = 100（G6）；
        - CEO 节点通过后自动发起签约（`sign_initiated`）。
        """
        contract = await self._get_contract(data.contract_id)
        await self._assert_visible(contract)
        node = STATUS_NODE.get(contract.approval_status)
        if node is None:
            raise CustomException(msg="当前状态不可审批", code=RET.CONFLICT.code)
        await self._assert_node_role(contract=contract, node=node)

        await self._apply_opinions(contract=contract, node=node, items=data.opinions or [])
        adjustments = await self._apply_adjustments(contract=contract, node=node, items=data.adjustments or [])
        if node == NODE_REVIEW and not adjustments:
            targets = await self._targets(contract.id)
            self._check_weight_total([target.weight for target in targets], require_complete=True)

        values: dict[str, Any] = {"approval_status": NODE_NEXT_STATUS[node]}
        if node == NODE_CEO:
            values["sign_status"] = SIGN_INITIATED
        return await self._transition(
            contract=contract,
            from_status=contract.approval_status,
            values=values,
            node=node,
            action=ACTION_APPROVE,
            comment=data.comment or f"{NODE_LABEL[node]}通过",
            adjustments=adjustments or None,
        )

    async def reject(self, data: ContractRejectSchema) -> ContractDetailOutSchema:
        """驳回：任一级 → `rejected`，原因写入 `reject_reason` 供目标页展示。"""
        contract = await self._get_contract(data.contract_id)
        await self._assert_visible(contract)
        node = STATUS_NODE.get(contract.approval_status)
        if node is None:
            raise CustomException(msg="当前状态不可驳回", code=RET.CONFLICT.code)
        await self._assert_node_role(contract=contract, node=node)
        return await self._transition(
            contract=contract,
            from_status=contract.approval_status,
            values={"approval_status": STATUS_REJECTED, "reject_reason": data.comment},
            node=node,
            action=ACTION_REJECT,
            comment=data.comment,
        )

    # ==================== 写：双签 ====================

    async def sign(self, data: ContractSignSchema) -> ContractDetailOutSchema:
        """签署：乙方先签（`party_b_signed`），甲方后签（`both_signed` 并落 `signed_time`）。

        超管/system_admin 可代签（源系统通过「模拟身份」实现同一能力），代签同样留痕。
        """
        contract = await self._get_contract(data.contract_id)
        await self._assert_visible(contract)
        user_id = self._user_id()
        is_admin = await self._is_admin()
        now = datetime.now(UTC)

        if data.party == "b":
            if contract.sign_status != SIGN_INITIATED:
                raise CustomException(msg="当前签约状态不可由乙方签署", code=RET.CONFLICT.code)
            if not is_admin and contract.party_b_id != user_id:
                raise CustomException(msg="仅被考核人本人可签署乙方", code=RET.FORBIDDEN.code)
            values: dict[str, Any] = {"sign_status": SIGN_PARTY_B, "party_b_signed_time": now}
            action = ACTION_SIGN_B
        else:
            if contract.sign_status != SIGN_PARTY_B:
                raise CustomException(msg="当前签约状态不可由甲方签署", code=RET.CONFLICT.code)
            if not is_admin and contract.party_a_id != user_id:
                raise CustomException(msg="仅甲方本人可签署甲方", code=RET.FORBIDDEN.code)
            values = {"sign_status": SIGN_BOTH, "party_a_signed_time": now, "signed_time": now}
            action = ACTION_SIGN_A

        return await self._transition(
            contract=contract,
            from_status=contract.approval_status,
            values=values,
            node=NODE_SIGN,
            action=action,
            comment="乙方签署" if data.party == "b" else "甲方签署，合约生效",
            sign_from=contract.sign_status,
        )

    # ==================== 目标同步与校验 ====================

    async def _create_contract(self, *, dept: DeptModel, period: PeriodModel) -> ContractModel:
        """新建草稿合约：从部门画像带出甲方（EMT）与乙方（负责人）快照。"""
        profile = await self._profile(dept.id)
        user_id = self._user_id()
        contract = ContractModel(
            period_id=period.id,
            dept_id=dept.id,
            dept_name=dept.name,
            dept_type=profile.dept_type if profile else "",
            owner_name=profile.head_name if profile else "",
            emt_id=profile.party_a_id if profile else None,
            emt_name=profile.party_a_name if profile else "",
            party_a_id=profile.party_a_id if profile else None,
            party_a_name=profile.party_a_name if profile else "",
            party_b_id=profile.head_id if profile else None,
            party_b_name=profile.head_name if profile else "",
            approval_status=STATUS_DRAFT,
            sign_status=SIGN_UNSIGNED,
            submit_count=0,
            created_id=user_id,
            updated_id=user_id,
        )
        self.db.add(contract)
        await self.db.flush()
        return contract

    async def _sync_targets(self, *, contract: ContractModel, items: list[ContractTargetInSchema]) -> None:
        """整表同步目标行：按 id 更新、无 id 新增、缺失删除；并执行来源锁定与权重校验。"""
        existing_rows = await self._targets(contract.id)
        existing = {row.id: row for row in existing_rows}
        seen: set[int] = set()
        final_weights: list[Decimal | None] = []

        for seq, item in enumerate(items, start=1):
            if item.id is not None:
                row = existing.get(item.id)
                if row is None:
                    raise CustomException(msg="目标不存在或不属于该合约", code=RET.PARAMERR.code)
                if row.id in seen:
                    raise CustomException(msg="目标行重复提交", code=RET.PARAMERR.code)
                seen.add(row.id)
                self._assert_target_mutable(row=row, item=item)
                self._assign_target(row=row, item=item, seq=seq)
                final_weights.append(row.weight)
                continue

            row = await self._build_new_target(contract=contract, item=item, seq=seq)
            self.db.add(row)
            final_weights.append(row.weight)

        for row in existing_rows:
            if row.id in seen:
                continue
            if row.source == SOURCE_STRATEGY:
                raise CustomException(msg="战略指标由系统按部门战略承接带入，不支持删除", code=RET.PARAMERR.code)
            await self.db.delete(row)

        # G6 第一道闸：权重齐备时必须 = 100
        self._check_weight_total(final_weights, require_complete=False)

    async def _build_new_target(self, *, contract: ContractModel, item: ContractTargetInSchema, seq: int) -> ContractTargetModel:
        """新增目标：字段取自真实上游数据，不信任客户端伪造的名称/类型/衡量维度。

        - `manual`：名称/类型/衡量维度/目标值/权重均由用户填写；
        - `strategy`：按 `strategy_level2_id` 查部门承接的二级策略，权重锁定为 0（源系统同口径）；
        - `library`：按 `index_library_id` 查启用指标，名称/类型/衡量维度取自指标库，权重/目标值可填；
        - `ai`：AI 建议通道（P6）未接入，拒绝手工新增。
        """
        common: dict[str, Any] = {
            "contract_id": contract.id,
            "seq": seq,
            "cap_score": DEFAULT_CAP_SCORE,
            "created_id": self._user_id(),
            "updated_id": self._user_id(),
        }
        if item.source == SOURCE_MANUAL:
            if not (item.index_name or "").strip():
                raise CustomException(msg="指标名称不能为空", code=RET.PARAMERR.code)
            weight = parse_decimal(item.weight, "权重")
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
            strategy = await self._load_strategy_source(dept_id=contract.dept_id, raw_id=item.strategy_level2_id)
            level1_name = await self.db.scalar(select(StrategyL1Model.name).where(StrategyL1Model.id == strategy.level1_id))
            return ContractTargetModel(
                **common,
                source=SOURCE_STRATEGY,
                strategy_name=level1_name or item.strategy_name,
                index_name=strategy.name,
                index_type="战略指标",
                measure_dimension=strategy.measurement_dimension,
                weight=Decimal("0"),
                strategy_level2_id=str(strategy.id),
            )
        if item.source == SOURCE_LIBRARY:
            library = await self._load_library_source(raw_id=item.index_library_id)
            weight = parse_decimal(item.weight, "权重")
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
            )
        raise CustomException(msg="AI 建议通道尚未接入，暂不支持手工新增 AI 目标", code=RET.PARAMERR.code)

    async def _load_strategy_source(self, *, dept_id: int, raw_id: str | None) -> StrategyL2Model:
        """校验二级策略存在且属于该部门（旧库 dept_id 全空，按 dept_name 精确匹配）。"""
        strategy_id = self._parse_source_id(raw_id, "二级战略ID")
        dept = await self._get_dept(dept_id)
        stmt = select(StrategyL2Model).where(
            StrategyL2Model.id == strategy_id,
            StrategyL2Model.is_deleted.is_(False),
            StrategyL2Model.status == "active",
            or_(StrategyL2Model.dept_id == dept.id, StrategyL2Model.dept_name == dept.name),
        )
        strategy = (await self.db.execute(stmt)).scalars().first()
        if strategy is None:
            raise CustomException(msg="战略承接不存在或不属于该部门", code=RET.PARAMERR.code)
        return strategy

    async def _load_library_source(self, *, raw_id: str | None) -> IndexLibraryModel:
        """校验指标库指标存在且启用。"""
        library_id = self._parse_source_id(raw_id, "指标库ID")
        library = await self.db.get(IndexLibraryModel, library_id)
        if library is None or library.is_deleted or library.status != 0:
            raise CustomException(msg="指标库指标不存在或已停用", code=RET.PARAMERR.code)
        return library

    @staticmethod
    def _parse_source_id(raw_id: str | None, label: str) -> int:
        try:
            return int(str(raw_id))
        except (TypeError, ValueError) as exc:
            raise CustomException(msg=f"{label}无效", code=RET.PARAMERR.code) from exc

    def _assert_target_mutable(self, *, row: ContractTargetModel, item: ContractTargetInSchema) -> None:
        """服务端锁定矩阵：前端逐格置灰之外，再拒绝伪造的锁定字段修改。"""
        if item.source != row.source:
            raise CustomException(msg="目标来源不可修改", code=RET.PARAMERR.code)
        if row.source == SOURCE_MANUAL:
            return

        locked_text = [("index_name", item.index_name, row.index_name, "指标名称"), ("index_type", item.index_type, row.index_type, "指标类型"), ("measure_dimension", item.measure_dimension, row.measure_dimension, "衡量维度")]
        if row.source == SOURCE_STRATEGY:
            locked_text.append(("annual_target", item.annual_target, row.annual_target, "年度目标值"))
        for _field, incoming, current, label in locked_text:
            if not _same_text(incoming, current):
                raise CustomException(msg=f"{label}由目标来源锁定，不允许修改", code=RET.PARAMERR.code)
        if row.source == SOURCE_STRATEGY and parse_decimal(item.weight, "权重") != row.weight:
            raise CustomException(msg="战略指标权重已锁定，不允许修改", code=RET.PARAMERR.code)

    def _assign_target(self, *, row: ContractTargetModel, item: ContractTargetInSchema, seq: int) -> None:
        """按来源写入可编辑字段；`cap_score` 在目标页只读，一律保留库中值。

        四列审批意见不属于目标制定页的编辑范围：只由审批节点写入，目标保存不得覆盖。
        """
        row.seq = seq
        row.strategy_name = item.strategy_name
        row.updated_id = self._user_id()
        if row.source in (SOURCE_LIBRARY, SOURCE_AI, SOURCE_STRATEGY):
            if row.source != SOURCE_STRATEGY:
                row.annual_target = item.annual_target
                row.weight = parse_decimal(item.weight, "权重")
            self._assert_weight_range(row.weight)
            return
        if not (item.index_name or "").strip():
            raise CustomException(msg="指标名称不能为空", code=RET.PARAMERR.code)
        row.index_name = item.index_name.strip()
        row.index_type = item.index_type
        row.measure_dimension = item.measure_dimension
        row.annual_target = item.annual_target
        row.weight = parse_decimal(item.weight, "权重")
        self._assert_weight_range(row.weight)

    @staticmethod
    def _assert_weight_range(weight: Decimal | None) -> None:
        if weight is not None and (weight < 0 or weight > WEIGHT_TARGET):
            raise CustomException(msg="权重必须在 0 ~ 100 之间", code=RET.PARAMERR.code)

    @staticmethod
    def _check_weight_total(weights: list[Decimal | None], *, require_complete: bool) -> None:
        """权重合计校验（G6）。

        - 提交（`require_complete=True`）：每条目标都必须有权重，且合计 = 100；
        - 保存草稿：允许未填权重，也允许「全为 0」的未开始草稿（战略行权重锁定为 0）；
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

    # ==================== 审批：角色与调整 ====================

    async def _assert_node_role(self, *, contract: ContractModel, node: str) -> None:
        if await self._is_admin():
            return
        role_codes = await get_user_role_codes(self.auth, self.db)
        role = NODE_ROLE[node]
        if role not in role_codes:
            raise CustomException(msg=f"需要{NODE_LABEL[node]}角色权限", code=RET.FORBIDDEN.code)
        # EMT 只能审批自己分管的部门（源系统 assertEmtApprovalPermission 口径）
        if node == NODE_EMT and contract.emt_id != self._user_id():
            raise CustomException(msg="仅该合约的分管 EMT 可审批", code=RET.FORBIDDEN.code)

    async def _apply_adjustments(self, *, contract: ContractModel, node: str, items: list[ContractTargetAdjustmentSchema]) -> list[dict[str, Any]]:
        """初审目标调整：在现值上叠加增量，随后校验权重合计 = 100（G6 修复点）。"""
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
            new_weight = (target.weight or Decimal("0")) + weight_delta
            if new_weight < 0 or new_weight > WEIGHT_TARGET:
                raise CustomException(msg="权重调整后必须在 0 ~ 100 之间", code=RET.PARAMERR.code)
            target.weight = new_weight
            target.cap_score = (target.cap_score or DEFAULT_CAP_SCORE) + cap_delta
            target.updated_id = self._user_id()
            applied.append(
                {
                    "target_id": target.id,
                    "index_name": target.index_name,
                    "weight_delta": decimal_to_str(weight_delta),
                    "cap_score_delta": decimal_to_str(cap_delta),
                }
            )
        self._check_weight_total([target.weight for target in targets], require_complete=True)
        return applied

    async def _apply_opinions(self, *, contract: ContractModel, node: str, items: list[ContractTargetOpinionSchema]) -> None:
        """写入当前节点的逐条意见（四列互不覆盖）。

        - 只有当前节点对应的那一列可写，其余三列出现在入参里直接 403（越权改他人意见）；
        - `null` / 不传 = 不改动该列，空串 = 清空该列，其余原文写入；
        - 同一 `target_id` 重复出现直接 400，避免同一请求内互相覆盖。
        """
        if not items:
            return
        field = NODE_OPINION_FIELD[node]
        targets = {target.id: target for target in await self._targets(contract.id)}
        seen: set[int] = set()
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
            setattr(target, field, getattr(item, field) or None)
            target.updated_id = self._user_id()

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
        adjustments: list[dict[str, Any]] | None = None,
        sign_from: str | None = None,
    ) -> ContractDetailOutSchema:
        """统一状态流转：`UPDATE ... WHERE 状态 = 期望值` 防并发，成功后补一条流水。"""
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
        await self.db.flush()
        return await self._to_detail(contract)

    # ==================== 数据范围与权限 ====================

    async def _scope(self, period_id: int | None = None) -> list[int] | None:
        return await resolve_scope_dept_ids(self.auth, self.db, MODULE_CONTRACT, period_id)

    async def _is_admin(self) -> bool:
        if self.auth.user.is_superuser:
            return True
        return ROLE_SYSTEM_ADMIN in await get_user_role_codes(self.auth, self.db)

    async def _assert_dept_readable(self, dept_id: int, period_id: int | None = None) -> None:
        scope = await self._scope(period_id)
        if scope is None or dept_id in scope:
            return
        raise CustomException(msg="无权访问该部门数据", code=RET.FORBIDDEN.code)

    async def _assert_dept_writable(self, dept_id: int, period_id: int | None = None) -> None:
        scope = await self._scope(period_id)
        if scope is None or dept_id in scope:
            return
        raise CustomException(msg="无权操作该部门合约", code=RET.FORBIDDEN.code)

    async def _assert_visible(self, contract: ContractModel) -> None:
        """记录级校验：部门在范围内，或本人是甲方/乙方。

        部门范围按**合约所属周期**解析：责任人换岗后不得凭旧周期的授予读写新周期合约。
        甲方/乙方是合约上的身份快照，与周期无关，故仍直接放行。
        """
        user_id = self._user_id()
        if user_id in (contract.party_a_id, contract.party_b_id):
            return
        await self._assert_dept_readable(contract.dept_id, contract.period_id)

    @staticmethod
    def _scope_condition(scope: list[int] | None):
        """把部门范围套到查询上；空列表用恒假条件表达「无权限」。"""
        if scope is None:
            return ContractModel.id > 0
        if not scope:
            return ContractModel.id < 0
        return ContractModel.dept_id.in_(scope)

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
        if statuses is not None:
            conditions.append(ContractModel.approval_status.in_(statuses) if statuses else ContractModel.id < 0)
        elif search.approval_status:
            selected = self._split_statuses(search.approval_status)
            conditions.append(ContractModel.approval_status.in_(selected) if selected else ContractModel.id < 0)
        if search.sign_status:
            selected = self._split_statuses(search.sign_status)
            conditions.append(ContractModel.sign_status.in_(selected) if selected else ContractModel.id < 0)
        if search.keyword:
            conditions.append(self._keyword_condition(search.keyword))
        return conditions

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
        rows = (
            (await self.db.execute(base.order_by(ContractModel.updated_time.desc(), ContractModel.id.desc()).offset((page_no - 1) * page_size).limit(page_size)))
            .scalars()
            .all()
        )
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
        periods = {period.id: period for period in (await self.db.execute(select(PeriodModel))).scalars().all()}
        ids = [row.id for row in rows]
        agg_stmt = (
            select(
                ContractTargetModel.contract_id,
                func.count(ContractTargetModel.id),
                func.sum(ContractTargetModel.weight),
                func.sum(ContractTargetModel.cap_score),
            )
            .where(ContractTargetModel.contract_id.in_(ids), ContractTargetModel.is_deleted.is_(False))
            .group_by(ContractTargetModel.contract_id)
        )
        agg = {contract_id: (count, weight, cap) for contract_id, count, weight, cap in (await self.db.execute(agg_stmt)).all()}
        return [self._to_out(row=row, period=periods.get(row.period_id), agg=agg.get(row.id)) for row in rows]

    def _to_out(self, *, row: ContractModel, period: PeriodModel | None, agg: tuple[int, Decimal | None, Decimal | None] | None) -> ContractOutSchema:
        out = ContractOutSchema.model_validate(row)
        if period is not None:
            out.period_code = period.period_code
            out.period_name = period.name
        if agg is not None:
            out.target_count = int(agg[0] or 0)
            out.weight_total = decimal_to_str(agg[1])
            out.cap_score_total = decimal_to_str(agg[2])
        return out

    async def _to_detail(self, contract: ContractModel) -> ContractDetailOutSchema:
        targets = await self._targets(contract.id)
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
        base = self._to_out(row=contract, period=period, agg=(len(targets), _sum_optional([target.weight for target in targets]), _sum_optional([target.cap_score for target in targets])))
        detail = ContractDetailOutSchema(**base.model_dump())
        detail.targets = [ContractTargetOutSchema.model_validate(target) for target in targets]
        detail.approval_records = [ContractApprovalOutSchema.model_validate(record) for record in records]
        return detail

    async def _targets(self, contract_id: int) -> list[ContractTargetModel]:
        stmt = (
            select(ContractTargetModel)
            .where(ContractTargetModel.contract_id == contract_id, ContractTargetModel.is_deleted.is_(False))
            .order_by(ContractTargetModel.seq.asc(), ContractTargetModel.id.asc())
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def _get_contract(self, id: int) -> ContractModel:
        stmt = select(ContractModel).where(ContractModel.id == id, ContractModel.is_deleted.is_(False))
        contract = (await self.db.execute(stmt)).scalars().first()
        if contract is None:
            raise CustomException(msg="合约不存在", code=RET.NOT_FOUND.code)
        return contract

    async def _find_contract(self, *, dept_id: int, period_id: int) -> ContractModel | None:
        stmt = select(ContractModel).where(
            ContractModel.dept_id == dept_id,
            ContractModel.period_id == period_id,
            ContractModel.is_deleted.is_(False),
        )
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

    async def _resolve_period_id(self, *, period_id: int | None, period_code: str | None) -> int | None:
        if period_id is not None:
            return period_id
        if not period_code:
            return None
        return await self.db.scalar(select(PeriodModel.id).where(PeriodModel.period_code == period_code))

    async def _profile(self, dept_id: int) -> DeptProfileModel | None:
        stmt = select(DeptProfileModel).where(DeptProfileModel.dept_id == dept_id, DeptProfileModel.is_deleted.is_(False))
        return (await self.db.execute(stmt)).scalars().first()

    async def _dept_options(self) -> list[ContractDeptOptionSchema]:
        """可写部门 = 数据范围内的考核部门（有 `biz_dept_profile` 的启用部门）。"""
        scope = await self._scope()
        stmt = (
            select(DeptModel, DeptProfileModel)
            .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
            .where(DeptModel.is_deleted.is_(False), DeptModel.status == 0, DeptProfileModel.is_deleted.is_(False))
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
                dept_type=profile.dept_type,
                party_a_id=profile.party_a_id,
                party_a_name=profile.party_a_name,
                party_b_id=profile.head_id,
                party_b_name=profile.head_name,
            )
            for dept, profile in rows
        ]

    async def _dept_option(self, dept_id: int) -> ContractDeptOptionSchema | None:
        stmt = (
            select(DeptModel, DeptProfileModel)
            .outerjoin(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
            .where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))
        )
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

    async def _fill_parties_from_profile(self, contract: ContractModel) -> None:
        """提交前补齐甲方（EMT）/乙方，口径与源系统一致：甲方 = 部门画像 party_a，乙方 = head。"""
        profile = await self._profile(contract.dept_id)
        if profile is None:
            return
        if not contract.emt_id and profile.party_a_id:
            contract.emt_id = profile.party_a_id
            contract.emt_name = profile.party_a_name
        if contract.party_a_id is None and profile.party_a_id:
            contract.party_a_id = profile.party_a_id
            contract.party_a_name = profile.party_a_name
        if contract.party_b_id is None and profile.head_id:
            contract.party_b_id = profile.head_id
            contract.party_b_name = profile.head_name
        await self.db.flush()
