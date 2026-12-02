"""绩效业务 · 经营合约评价域服务。

三个口径函数**逐字复刻**妙搭 `review.service.ts`，不得"优化"：
- `trimmed_average`：空→0；≤2 个取算术平均；否则去掉一个最高分与一个最低分后平均。
- `calculate_weighted_score`：`Σ((base + adjust) × weight) / 100`；权重合计为 0 返回 0。
- `score_to_grade`：≥105 exceeded；≥95 completed；≥80 final_stage；≥60 steady_progress；
  ≥30 mid_execution；>0 planning；否则 not_started。

事务边界在 HTTP 层（`db_getter` 已开启请求级事务），本层只 `flush` 不 `commit`。
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import (
    AUDIT_MODULE_REVIEW,
    AUDIT_MODULE_SUMMARY,
    AUDIT_TYPE_APPROVE,
    AUDIT_TYPE_CREATE,
    AUDIT_TYPE_REJECT,
    AUDIT_TYPE_SUBMIT,
    AUDIT_TYPE_UPDATE,
    ROLE_CEO,
    ROLE_COO,
    ROLE_DATA_PROVIDER,
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
    ROLE_EMT,
    ROLE_PRESIDENT_OFFICE_OPS,
    ROLE_SYSTEM_ADMIN,
)
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import get_user_role_codes, resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

from .model import CrossReviewModel, PerfSummaryModel, PresentationScoreModel, ScoreReviewModel, SelfEvalModel
from .schema import (
    SELF_EVAL_EDITABLE_STATUSES,
    CrossDimensionScoreSchema,
    CrossReviewDeptSchema,
    CrossReviewDimensionSchema,
    CrossReviewSubmissionSchema,
    InitialReviewGroupSchema,
    InitialReviewItemSchema,
    PresentationJudgeScoreSchema,
    PresentationScoreItemSchema,
    ReviewDeptOptionSchema,
    ReviewPeriodOptionSchema,
    ScoreAdjustPairSchema,
    ScoreIndicatorDetailSchema,
    ScoreReviewItemSchema,
    SelfEvalGroupSchema,
    SelfEvalListOutSchema,
    SelfEvalOutSchema,
    SummaryItemSchema,
    SummaryPbcDistributionSchema,
    SummaryRadarSchema,
    SummaryScoreDistributionSchema,
    SummaryStatsSchema,
)

# ==================== 口径常量 ====================

# 自评进度档位 → 换算分（妙搭 review.service.ts:62-70，逐字复刻；与战略的 15/35/60 不是一套）
PROGRESS_GRADE_SCORE: dict[str, Decimal] = {
    "not_started": Decimal("0"),
    "planning": Decimal("15"),
    "mid_execution": Decimal("40"),
    "steady_progress": Decimal("65"),
    "final_stage": Decimal("85"),
    "completed": Decimal("100"),
    "exceeded": Decimal("110"),
}
ALL_PROGRESS_GRADES: frozenset[str] = frozenset(PROGRESS_GRADE_SCORE)

# 自评整表状态优先级：finalized > approved > rejected > reviewing > submitted > draft
SELF_EVAL_STATUS_WEIGHT: dict[str, int] = {
    "draft": 0,
    "submitted": 1,
    "reviewing": 2,
    "rejected": 3,
    "approved": 4,
    "finalized": 5,
}

# 得分评审可编辑角色（妙搭 review.service.ts:57）
SCORE_REVIEW_EDIT_ROLES: frozenset[str] = frozenset(
    {ROLE_EMT, ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS, ROLE_SYSTEM_ADMIN}
)
# 述职打分可打分角色（妙搭 review.service.ts:59）
PRESENTATION_SCORING_ROLES: frozenset[str] = frozenset(
    {ROLE_EMT, ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS}
)
# 绩效汇总可见/可算角色（妙搭 summary.service.ts:61-80）
SUMMARY_VIEW_ROLES: frozenset[str] = frozenset({ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS, ROLE_SYSTEM_ADMIN})
SUMMARY_CALC_ROLES: frozenset[str] = frozenset({ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS})
SUMMARY_ARCHIVE_ROLES: frozenset[str] = frozenset({ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS})

# 跨部门互评四维模板（妙搭 summary.service.ts:1373-1378，逐字复刻）
CROSS_REVIEW_DIMENSIONS: tuple[CrossReviewDimensionSchema, ...] = (
    CrossReviewDimensionSchema(code="delivery_quality", name="交付质量", description="工作输出的质量与专业度", weight=30),
    CrossReviewDimensionSchema(code="delivery_timeliness", name="交付及时度", description="需求响应与交付时效", weight=30),
    CrossReviewDimensionSchema(code="collaboration_smoothness", name="协作流畅度", description="沟通协作顺畅程度", weight=20),
    CrossReviewDimensionSchema(code="cooperation", name="配合度", description="跨部门配合支持力度", weight=20),
)
CROSS_DIMENSION_MAP = {item.code: item for item in CROSS_REVIEW_DIMENSIONS}

# 绩效汇总维度（雷达图）
SUMMARY_RADAR_DIMENSIONS: tuple[tuple[str, str], ...] = (
    ("contract_final_score", "合约得分"),
    ("goal_score", "目标得分"),
    ("team_score", "团队建设"),
    ("ai_score", "AI建设"),
    ("final_score", "最终得分"),
)

# 汇总重算时排除的测试部门关键词（方案 §7.8 的测试部门不进业务页面）
TEST_DEPT_KEYWORDS: tuple[str, ...] = ("测试",)


def is_test_dept(name: str | None) -> bool:
    """测试/验证部门不进业务页面与汇总重算（方案 §7.8）。"""
    return any(keyword in (name or "") for keyword in TEST_DEPT_KEYWORDS)

ZERO = Decimal("0")
HUNDRED = Decimal("100")
Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")


# ==================== 口径函数（纯函数，供单测直接调用） ====================


def to_decimal(value: Any, default: Decimal = ZERO) -> Decimal:
    """把入参安全转成 Decimal；None/空串/非法值回落默认值。"""
    if value is None or value == "":
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError):
        return default


def quantize(value: Decimal, places: Decimal = Q2) -> Decimal:
    """按精度四舍五入（得分 0.01、系数 0.0001）。"""
    return value.quantize(places, rounding=ROUND_HALF_UP)


def trimmed_average(scores: Iterable[Any]) -> Decimal:
    """去极值平均：空→0；≤2 个算术平均；否则去掉一个最高分和一个最低分后平均。"""
    values = [to_decimal(score) for score in scores]
    if not values:
        return ZERO
    if len(values) <= 2:
        return sum(values, ZERO) / Decimal(len(values))
    ordered = sorted(values)
    trimmed = ordered[1:-1]
    return sum(trimmed, ZERO) / Decimal(len(trimmed))


def calculate_weighted_score(indicators: Iterable[ScoreIndicatorDetailSchema]) -> Decimal:
    """指标加权总分：`Σ((baseScore + adjustScore) × weight) / 100`；权重合计为 0 返回 0。"""
    items = list(indicators)
    total_weight = sum((item.weight for item in items), ZERO)
    if total_weight == 0:
        return ZERO
    weighted_sum = sum(((item.base_score + item.adjust_score) * item.weight for item in items), ZERO)
    return weighted_sum / HUNDRED


def score_to_grade(score: Any) -> str:
    """分数 → 进度档位（阈值逐字复刻，不许改）。"""
    value = to_decimal(score)
    if value >= Decimal("105"):
        return "exceeded"
    if value >= Decimal("95"):
        return "completed"
    if value >= Decimal("80"):
        return "final_stage"
    if value >= Decimal("60"):
        return "steady_progress"
    if value >= Decimal("30"):
        return "mid_execution"
    if value > 0:
        return "planning"
    return "not_started"


def progress_grade_score(grade: str) -> Decimal:
    """进度档位 → 换算分；未知档位按 0。"""
    return PROGRESS_GRADE_SCORE.get(grade, ZERO)


def _jsonable(value: Any) -> Any:
    """审计快照落 JSONB 前把 Decimal/datetime 转字符串，避免 JSON 序列化失败。"""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _parse_indicator_details(raw: Any) -> list[ScoreIndicatorDetailSchema]:
    """解析指标快照 JSONB；兼容旧数据 camelCase 与 null。"""
    if not isinstance(raw, list):
        return []
    result: list[ScoreIndicatorDetailSchema] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        result.append(
            ScoreIndicatorDetailSchema(
                name=str(item.get("name") or item.get("index_name") or ""),
                type=str(item.get("type") or item.get("index_category") or ""),
                weight=to_decimal(item.get("weight")),
                base_score=to_decimal(item.get("base_score", item.get("baseScore"))),
                adjust_score=to_decimal(item.get("adjust_score", item.get("adjustScore"))),
                adjust_reason=str(item.get("adjust_reason", item.get("adjustReason")) or ""),
            )
        )
    return result


def _parse_judge_scores(raw: Any) -> list[PresentationJudgeScoreSchema]:
    """解析述职评委打分 JSONB；兼容 null 与字符串分数。"""
    if not isinstance(raw, list):
        return []
    result: list[PresentationJudgeScoreSchema] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        result.append(
            PresentationJudgeScoreSchema(
                judge_id=item.get("judge_id") or item.get("judgeId") or None,
                judge_name=str(item.get("judge_name") or item.get("judgeName") or ""),
                score1=to_decimal(item.get("score1")),
                score2=to_decimal(item.get("score2")),
                score3=to_decimal(item.get("score3")),
                comment=str(item.get("comment") or ""),
            )
        )
    return result


def _parse_dimension_scores(raw: Any) -> list[CrossDimensionScoreSchema]:
    """解析互评维度评分 JSONB；兼容 `dimensionId/dimensionName/grade` 旧结构。"""
    if not isinstance(raw, list):
        return []
    result: list[CrossDimensionScoreSchema] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or item.get("dimensionId") or "")
        if not code:
            continue
        level = str(item.get("level") or item.get("grade") or "qualified")
        result.append(
            CrossDimensionScoreSchema(
                code=code,
                name=str(item.get("name") or item.get("dimensionName") or CROSS_DIMENSION_MAP.get(code, CrossReviewDimensionSchema(code=code, name=code)).name),
                level=level if level in {"excellent", "good", "qualified", "needs_improvement"} else "qualified",
            )
        )
    return result


class ReviewService:
    """指标自评 / 初审 / 得分评审 / 述职打分 / 跨部门互评。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    # ==================== 通用权限与查询 ====================

    @property
    def _user_id(self) -> int | None:
        return self.auth.user.id if self.auth.user else None

    @property
    def _user_name(self) -> str:
        return (self.auth.user.name or "") if self.auth.user else ""

    async def _role_codes(self) -> set[str]:
        return await get_user_role_codes(self.auth, self.db)

    async def _ensure_roles(self, allowed: frozenset[str] | set[str], msg: str = "无权限执行该操作") -> set[str]:
        """校验业务角色；超级管理员与 system_admin 放行。"""
        codes = await self._role_codes()
        if (self.auth.user and self.auth.user.is_superuser) or ROLE_SYSTEM_ADMIN in codes:
            return codes
        if not codes & set(allowed):
            raise CustomException(msg=msg, code=RET.FORBIDDEN.code)
        return codes

    def _admin_override(self, codes: set[str]) -> bool:
        """管理员/总裁办运营可跨阶段操作（妙搭 `system_admin || president_office_ops`）。"""
        return bool(self.auth.user and self.auth.user.is_superuser) or ROLE_SYSTEM_ADMIN in codes or ROLE_PRESIDENT_OFFICE_OPS in codes

    async def _scope_dept_ids(self, module: str | None = None, period_id: int | None = None) -> list[int] | None:
        """当前用户可访问的部门集合（None=全部）。

        统一走 `org/scope.py`，本服务不再另拼部门集合：此前这里额外并入本人在
        `biz_user_role_dept` 的**全部**行且不分角色，会把 data_provider 等按「本人负责」
        取数的角色的部门授予放大成评审可见范围，也绕开了周期映射。EMT 的管辖范围
        解析器已按 role_id 精确覆盖，无需在此补。
        """
        return await resolve_scope_dept_ids(self.auth, self.db, module, period_id)

    async def _assert_self_eval_write(self, dept_id: int) -> None:
        """自评写权限：部门负责人 / 编制人（模块 self_evaluation）/ 运营 / 管理员。"""
        codes = await self._ensure_roles(
            frozenset({ROLE_DEPT_HEAD, ROLE_EDITOR, ROLE_PRESIDENT_OFFICE_OPS}),
            msg="无权限操作该部门的自评",
        )
        if (self.auth.user and self.auth.user.is_superuser) or ROLE_SYSTEM_ADMIN in codes or ROLE_PRESIDENT_OFFICE_OPS in codes:
            return
        scope = await self._scope_dept_ids(module="self_evaluation")
        if scope is None or dept_id in scope:
            return
        raise CustomException(msg="无权限操作该部门的自评", code=RET.FORBIDDEN.code)

    async def _assert_dept_head(self, dept_id: int) -> None:
        """提交自评仅限被考核人本人；运营/管理员可代办。"""
        codes = await self._role_codes()
        if (self.auth.user and self.auth.user.is_superuser) or ROLE_SYSTEM_ADMIN in codes or ROLE_PRESIDENT_OFFICE_OPS in codes:
            return
        if ROLE_DEPT_HEAD not in codes or not self.auth.user:
            raise CustomException(msg="仅被考核人本人可以提交自评", code=RET.FORBIDDEN.code)
        stmt = select(DeptProfileModel.id).where(DeptProfileModel.dept_id == dept_id, DeptProfileModel.head_id == self.auth.user.id)
        if (await self.db.execute(stmt)).scalars().first() is None:
            raise CustomException(msg="仅被考核人本人可以提交自评", code=RET.FORBIDDEN.code)

    async def _get_period(self, period_code: str | None, required: bool = True) -> PeriodModel | None:
        """按编码取周期；`required=False` 时缺失返回 None。"""
        if not period_code:
            if required:
                raise CustomException(msg="考核周期不能为空", code=RET.PARAMERR.code)
            return None
        stmt = select(PeriodModel).where(PeriodModel.period_code == period_code, PeriodModel.is_deleted.is_(False))
        period = (await self.db.execute(stmt)).scalars().first()
        if period is None and required:
            raise CustomException(msg=f"考核周期不存在：{period_code}", code=RET.NOT_FOUND.code)
        return period

    async def _get_business_dept(self, dept_id: int) -> tuple[DeptModel, DeptProfileModel | None]:
        """取考核部门（带业务画像），不存在抛 404。"""
        stmt = select(DeptModel).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))
        dept = (await self.db.execute(stmt)).scalars().first()
        if dept is None:
            raise CustomException(msg="考核部门不存在", code=RET.NOT_FOUND.code)
        profile = (
            await self.db.execute(select(DeptProfileModel).where(DeptProfileModel.dept_id == dept_id))
        ).scalars().first()
        return dept, profile

    async def _business_depts(self) -> list[tuple[DeptModel, DeptProfileModel | None]]:
        """全部启用的考核部门（有业务画像、非测试部门）。"""
        stmt = (
            select(DeptModel, DeptProfileModel)
            .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
            .where(DeptModel.is_deleted.is_(False), DeptModel.status == 0, DeptModel.code.like("D%"))
            .order_by(DeptModel.order.asc(), DeptModel.id.asc())
        )
        rows = (await self.db.execute(stmt)).all()
        return [(dept, profile) for dept, profile in rows if not is_test_dept(dept.name)]

    async def _audit(
        self,
        operation_type: str,
        operation_module: str,
        target_type: str,
        target_id: int | str | None,
        target_name: str,
        change_summary: str,
        before_data: dict[str, Any] | None = None,
        after_data: dict[str, Any] | None = None,
    ) -> None:
        """写业务审计（与业务变更同事务）。"""
        await record_audit_log(
            self.db,
            operator_id=self._user_id,
            operator_name=self._user_name,
            operation_module=operation_module,
            operation_type=operation_type,
            target_type=target_type,
            target_id=target_id,
            target_name=target_name,
            change_summary=change_summary,
            before_data=_jsonable(before_data) if before_data is not None else None,
            after_data=_jsonable(after_data) if after_data is not None else None,
        )

    # ==================== 下拉选项 ====================

    async def options(self) -> tuple[list[ReviewPeriodOptionSchema], list[ReviewDeptOptionSchema]]:
        """评价页周期与部门选项：周期全量，部门按当前用户数据范围裁剪。"""
        period_rows = (
            await self.db.execute(
                select(PeriodModel)
                .where(PeriodModel.is_deleted.is_(False), PeriodModel.status == 0)
                .order_by(PeriodModel.period_code.asc())
            )
        ).scalars().all()
        periods = [ReviewPeriodOptionSchema.model_validate(item) for item in period_rows]

        depts = await self._business_depts()
        scope = await self._scope_dept_ids()
        if scope is not None:
            depts = [(dept, profile) for dept, profile in depts if dept.id in scope]
        dept_options = [ReviewDeptOptionSchema(id=dept.id, name=dept.name, dept_type=(profile.dept_type if profile else "")) for dept, profile in depts]
        return periods, dept_options

    # ==================== 1. 指标自评 ====================

    async def _contract_targets(self, dept_id: int, period_id: int) -> list[ContractTargetModel]:
        """取已签约（或 COO/CEO 已批）合约的指标快照。

        与妙搭 `getSelfEvaluations` 一致：自评页的指标来源是合约目标，缺失的自评行以占位草稿展示，
        首次保存时再落 `biz_self_eval`。这里只读合约目标，不建外键（方案 §7.3 要点）。
        """
        stmt = (
            select(ContractTargetModel)
            .join(ContractModel, ContractModel.id == ContractTargetModel.contract_id)
            .where(
                ContractModel.dept_id == dept_id,
                ContractModel.period_id == period_id,
                ContractModel.is_deleted.is_(False),
                ContractTargetModel.is_deleted.is_(False),
                (ContractModel.sign_status.in_(("both_signed", "party_b_signed")) | ContractModel.approval_status.in_(("coo_approved", "ceo_approved"))),
                ContractTargetModel.index_name.is_not(None),
                ContractTargetModel.index_name != "",
            )
            .order_by(ContractTargetModel.seq.asc(), ContractTargetModel.id.asc())
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def list_self_eval(self, period_code: str | None, dept_id: int | None) -> SelfEvalListOutSchema:
        """自评列表（按指标类别分组）。未指定部门时取当前用户可访问的第一个部门。

        已保存的自评行优先；合约里存在但尚未保存的指标以 `status='draft'` 占位返回。
        """
        period = await self._get_period(period_code, required=False)
        if period is None:
            return SelfEvalListOutSchema()

        depts = await self._business_depts()
        scope = await self._scope_dept_ids()
        if scope is not None:
            depts = [(dept, profile) for dept, profile in depts if dept.id in scope]
        if dept_id is not None:
            depts = [(dept, profile) for dept, profile in depts if dept.id == dept_id]
            if not depts:
                raise CustomException(msg="无权查看该部门的自评", code=RET.FORBIDDEN.code)
        if not depts:
            return SelfEvalListOutSchema()
        target_dept = depts[0][0]

        stmt = (
            select(SelfEvalModel)
            .where(
                SelfEvalModel.period_id == period.id,
                SelfEvalModel.dept_id == target_dept.id,
                SelfEvalModel.is_deleted.is_(False),
            )
            .order_by(SelfEvalModel.sort_order.asc(), SelfEvalModel.id.asc())
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        existing = {row.index_name: row for row in rows}

        items: list[SelfEvalOutSchema] = []
        for target in await self._contract_targets(target_dept.id, period.id):
            row = existing.pop(target.index_name, None)
            if row is not None:
                items.append(SelfEvalOutSchema.model_validate(row))
                continue
            items.append(
                SelfEvalOutSchema(
                    period_id=period.id,
                    dept_id=target_dept.id,
                    dept_name=target_dept.name,
                    index_name=target.index_name or "",
                    index_category=target.index_type or "",
                    annual_target=target.annual_target or "",
                    weight=target.weight or ZERO,
                    sort_order=target.seq,
                    status="draft",
                )
            )
        items.extend(SelfEvalOutSchema.model_validate(row) for row in existing.values())

        overall_status = max(
            (item.status for item in items),
            key=lambda status: SELF_EVAL_STATUS_WEIGHT.get(status, 0),
            default="draft",
        )

        groups: dict[str, list[SelfEvalOutSchema]] = {}
        for item in items:
            groups.setdefault(item.index_category or "未分类", []).append(item)
        return SelfEvalListOutSchema(
            dept_id=target_dept.id,
            dept_name=target_dept.name,
            period_code=period.period_code,
            overall_status=overall_status,
            groups=[SelfEvalGroupSchema(category=category, items=group_items) for category, group_items in groups.items()],
        )

    async def _save_self_eval(self, data) -> int:
        """逐行 upsert 自评可写字段；非 draft/rejected 行按妙搭行为跳过。"""
        await self._assert_self_eval_write(data.dept_id)
        period = await self._get_period(data.period_code)
        dept, _profile = await self._get_business_dept(data.dept_id)
        assert period is not None

        names = [item.index_name for item in data.items]
        stmt = select(SelfEvalModel).where(
            SelfEvalModel.period_id == period.id,
            SelfEvalModel.dept_id == dept.id,
            SelfEvalModel.index_name.in_(names),
            SelfEvalModel.is_deleted.is_(False),
        )
        rows = {row.index_name: row for row in (await self.db.execute(stmt)).scalars().all()}
        targets = {target.index_name: target for target in await self._contract_targets(dept.id, period.id) if target.index_name}
        missing = [name for name in names if name not in rows and name not in targets]
        if missing:
            raise CustomException(msg=f"指标不存在或不属于该部门：{'、'.join(missing)}", code=RET.NOT_FOUND.code)

        saved = 0
        for item in data.items:
            row = rows.get(item.index_name)
            if row is None:
                # 首次保存：按合约目标快照落库（方案 §7.3「评价记录自带指标快照」）
                target = targets[item.index_name]
                row = SelfEvalModel(
                    period_id=period.id,
                    dept_id=dept.id,
                    dept_name=dept.name,
                    index_name=target.index_name or "",
                    index_category=target.index_type or "",
                    annual_target=target.annual_target or "",
                    weight=target.weight or ZERO,
                    sort_order=target.seq,
                    status="draft",
                    created_id=self._user_id,
                    updated_id=self._user_id,
                )
                self.db.add(row)
                rows[item.index_name] = row
            if row.status not in SELF_EVAL_EDITABLE_STATUSES:
                continue
            row.progress_grade = item.progress_grade
            row.self_score = quantize(progress_grade_score(item.progress_grade))
            row.completion_description = item.completion_description
            row.next_quarter_plan = item.next_quarter_plan
            row.updated_id = self._user_id
            saved += 1
        await self.db.flush()
        if saved:
            await self._audit(
                AUDIT_TYPE_UPDATE,
                AUDIT_MODULE_REVIEW,
                "self_eval",
                dept.id,
                f"{dept.name}-{period.period_code} 自评草稿",
                f"保存 {saved} 条自评草稿",
                after_data={"saved_count": saved, "period_code": period.period_code, "dept_id": dept.id},
            )
        return saved

    async def save_self_eval(self, data) -> dict[str, int]:
        """保存自评草稿。"""
        return {"saved_count": await self._save_self_eval(data)}

    async def submit_self_eval(self, data) -> dict[str, int]:
        """提交自评：校验完成情况说明非空，状态置 submitted。"""
        await self._assert_dept_head(data.dept_id)
        await self._save_self_eval(data)
        period = await self._get_period(data.period_code)
        dept, _profile = await self._get_business_dept(data.dept_id)
        assert period is not None

        rows = (
            await self.db.execute(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id == dept.id,
                    SelfEvalModel.index_name.in_([item.index_name for item in data.items]),
                    SelfEvalModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        if any(not (row.completion_description or "").strip() for row in rows):
            raise CustomException(msg="所有指标都必须填写完成情况说明", code=RET.PARAMERR.code)

        now = datetime.now(UTC)
        submitted = 0
        for row in rows:
            if row.status not in SELF_EVAL_EDITABLE_STATUSES:
                continue
            row.status = "submitted"
            row.submitted_at = now
            row.submit_count += 1
            row.reject_reason = None
            row.updated_id = self._user_id
            submitted += 1
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_SUBMIT,
            AUDIT_MODULE_REVIEW,
            "self_eval",
            dept.id,
            f"{dept.name}-{period.period_code} 自评提交",
            f"提交 {submitted} 条自评",
            before_data={"status": "draft"},
            after_data={"status": "submitted", "submitted_count": submitted},
        )
        return {"submitted_count": submitted}

    async def launch_review(self, data) -> dict[str, int]:
        """发起评审：与提交同语义，审计动作单独留痕。"""
        result = await self.submit_self_eval(data)
        period = await self._get_period(data.period_code)
        dept, _profile = await self._get_business_dept(data.dept_id)
        assert period is not None
        await self._audit(
            AUDIT_TYPE_SUBMIT,
            AUDIT_MODULE_REVIEW,
            "self_eval",
            dept.id,
            f"{dept.name}-{period.period_code} 发起评审",
            "发起指标评审，通知运营初审",
            after_data={"submitted_count": result["submitted_count"]},
        )
        return result

    # ==================== 2. 指标初评 ====================

    async def list_initial_review(self, period_code: str | None) -> list[InitialReviewGroupSchema]:
        """待初审列表：只取 status=submitted 的自评，按部门聚合。"""
        period = await self._get_period(period_code, required=False)
        if period is None:
            return []
        stmt = select(SelfEvalModel).where(
            SelfEvalModel.period_id == period.id,
            SelfEvalModel.status == "submitted",
            SelfEvalModel.is_deleted.is_(False),
        )
        scope = await self._scope_dept_ids()
        if scope is not None:
            stmt = stmt.where(SelfEvalModel.dept_id.in_(scope))
        rows = (await self.db.execute(stmt.order_by(SelfEvalModel.dept_id.asc(), SelfEvalModel.sort_order.asc()))).scalars().all()
        if not rows:
            return []

        dept_ids = sorted({row.dept_id for row in rows})
        dept_map = {
            dept.id: dept.name for dept in (await self.db.execute(select(DeptModel).where(DeptModel.id.in_(dept_ids)))).scalars().all()
        }
        # 已存在的得分评审指标明细用于回显初审打分
        score_rows = (
            await self.db.execute(
                select(ScoreReviewModel).where(
                    ScoreReviewModel.period_id == period.id,
                    ScoreReviewModel.dept_id.in_(dept_ids),
                    ScoreReviewModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        detail_by_dept = {row.dept_id: {detail.name: detail for detail in _parse_indicator_details(row.indicator_details)} for row in score_rows}

        grouped: dict[int, list[SelfEvalModel]] = {}
        for row in rows:
            grouped.setdefault(row.dept_id, []).append(row)

        result: list[InitialReviewGroupSchema] = []
        for dept_group_id, dept_rows in grouped.items():
            details = detail_by_dept.get(dept_group_id, {})
            items: list[InitialReviewItemSchema] = []
            total_weight = ZERO
            weighted_sum = ZERO
            for row in dept_rows:
                detail = details.get(row.index_name)
                items.append(
                    InitialReviewItemSchema(
                        self_eval_id=row.id,
                        index_name=row.index_name,
                        index_category=row.index_category,
                        weight=row.weight,
                        progress_grade=row.progress_grade,
                        self_score=row.self_score,
                        completion_description=row.completion_description,
                        next_quarter_plan=row.next_quarter_plan,
                        review_score=detail.base_score if detail else ZERO,
                        review_note=detail.adjust_reason if detail else "",
                    )
                )
                total_weight += row.weight
                weighted_sum += row.self_score * row.weight
            weighted = weighted_sum / total_weight if total_weight > 0 else ZERO
            submit_times = [row.submitted_at for row in dept_rows if row.submitted_at]
            result.append(
                InitialReviewGroupSchema(
                    dept_id=dept_group_id,
                    dept_name=dept_map.get(dept_group_id, dept_rows[0].dept_name),
                    period_code=period.period_code,
                    submit_time=max(submit_times).isoformat() if submit_times else None,
                    items=items,
                    weighted_score=quantize(weighted),
                )
            )
        return result

    async def approve_initial_review(self, data) -> dict[str, bool]:
        """初审通过：自评置 approved，按单项分生成/更新得分评审记录。"""
        await self._ensure_roles(frozenset({ROLE_PRESIDENT_OFFICE_OPS}), msg="仅总裁办运营可执行初审通过")
        period = await self._get_period(data.period_code)
        dept, _profile = await self._get_business_dept(data.dept_id)
        assert period is not None

        rows = (
            await self.db.execute(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id == dept.id,
                    SelfEvalModel.status == "submitted",
                    SelfEvalModel.is_deleted.is_(False),
                ).order_by(SelfEvalModel.sort_order.asc(), SelfEvalModel.id.asc())
            )
        ).scalars().all()
        if not rows:
            raise CustomException(msg="未找到待初审的自评记录", code=RET.NOT_FOUND.code)

        score_map = {item.index_name: item for item in data.scores}
        indicators: list[ScoreIndicatorDetailSchema] = []
        for row in rows:
            score_item = score_map.get(row.index_name)
            indicators.append(
                ScoreIndicatorDetailSchema(
                    name=row.index_name,
                    type=row.index_category,
                    weight=row.weight,
                    base_score=score_item.review_score if score_item else row.self_score,
                    adjust_score=ZERO,
                    adjust_reason=score_item.review_note if score_item else "",
                )
            )
            row.status = "approved"
            row.updated_id = self._user_id
        final_score = quantize(calculate_weighted_score(indicators))

        existing = (
            await self.db.execute(
                select(ScoreReviewModel).where(
                    ScoreReviewModel.period_id == period.id,
                    ScoreReviewModel.dept_id == dept.id,
                    ScoreReviewModel.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        detail_payload = [item.model_dump(mode="json") for item in indicators]
        if existing is None:
            existing = ScoreReviewModel(
                self_eval_id=rows[0].id,
                period_id=period.id,
                dept_id=dept.id,
                dept_name=dept.name,
                status="pending_emt",
                review_stage="emt",
                final_score=final_score,
                indicator_details=detail_payload,
                created_id=self._user_id,
                updated_id=self._user_id,
            )
            self.db.add(existing)
        else:
            existing.self_eval_id = rows[0].id
            existing.indicator_details = detail_payload
            existing.final_score = final_score
            existing.review_stage = "emt"
            existing.status = "pending_emt"
            existing.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_APPROVE,
            AUDIT_MODULE_REVIEW,
            "self_eval",
            dept.id,
            f"{dept.name}-{period.period_code} 初审通过",
            f"初审通过，生成得分评审记录（初始分 {final_score}）",
            before_data={"status": "submitted"},
            after_data={"status": "approved", "score_review_id": existing.id, "final_score": final_score},
        )
        return {"success": True}

    async def reject_initial_review(self, data) -> dict[str, int]:
        """初审驳回：自评置 rejected 并记录驳回原因。"""
        await self._ensure_roles(frozenset({ROLE_PRESIDENT_OFFICE_OPS}), msg="仅总裁办运营可执行初审驳回")
        period = await self._get_period(data.period_code)
        dept, _profile = await self._get_business_dept(data.dept_id)
        assert period is not None
        rows = (
            await self.db.execute(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id == dept.id,
                    SelfEvalModel.status == "submitted",
                    SelfEvalModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        if not rows:
            raise CustomException(msg="未找到待初审的自评记录", code=RET.NOT_FOUND.code)
        for row in rows:
            row.status = "rejected"
            row.reject_reason = data.reason
            row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_REJECT,
            AUDIT_MODULE_REVIEW,
            "self_eval",
            dept.id,
            f"{dept.name}-{period.period_code} 初审驳回",
            f"驳回 {len(rows)} 条自评，原因：{data.reason}",
            before_data={"status": "submitted"},
            after_data={"status": "rejected", "rejected_count": len(rows), "reason": data.reason},
        )
        return {"rejected_count": len(rows)}

    # ==================== 3. 得分评审 ====================

    async def _score_review_query(self, search):
        """得分评审列表查询（角色 + 部门范围 + 筛选）。"""
        await self._ensure_roles(
            frozenset({ROLE_EMT, ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS, ROLE_DEPT_HEAD}),
            msg="无权限查看得分评审",
        )
        stmt = select(ScoreReviewModel, PeriodModel.period_code).join(PeriodModel, PeriodModel.id == ScoreReviewModel.period_id).where(
            ScoreReviewModel.is_deleted.is_(False)
        )
        if search.period_code:
            stmt = stmt.where(PeriodModel.period_code == search.period_code)
        if search.dept_id:
            stmt = stmt.where(ScoreReviewModel.dept_id == search.dept_id)
        if search.stage:
            stages = [item.strip() for item in search.stage.split(",") if item.strip()]
            if stages:
                stmt = stmt.where(ScoreReviewModel.status.in_(stages))
        if search.keyword:
            stmt = stmt.where(ScoreReviewModel.dept_name.ilike(f"%{search.keyword}%"))
        scope = await self._scope_dept_ids()
        if scope is not None:
            stmt = stmt.where(ScoreReviewModel.dept_id.in_(scope))
        return stmt

    async def page_score_review(self, page_no: int, page_size: int, search) -> PageResultSchema[ScoreReviewItemSchema]:
        """得分评审分页列表。"""
        stmt = await self._score_review_query(search)
        total = (await self.db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
        rows = (
            await self.db.execute(
                stmt.order_by(ScoreReviewModel.updated_time.desc(), ScoreReviewModel.id.desc())
                .offset((page_no - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        name_map = await self._reviewer_name_map(rows)
        items = [self._score_review_out(row, period_code, name_map) for row, period_code in rows]
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=items,
        )

    async def _reviewer_name_map(self, rows: Iterable[tuple[ScoreReviewModel, str]]) -> dict[int, str]:
        """批量取评审人姓名，供列表/详情回填（旧数据未迁移用户时为空）。"""
        ids = {reviewer_id for row, _ in rows for reviewer_id in (row.emt_reviewer_id, row.coo_reviewer_id) if reviewer_id}
        if not ids:
            return {}
        users = (await self.db.execute(select(UserModel.id, UserModel.name).where(UserModel.id.in_(ids)))).all()
        return dict(users)

    async def get_score_review(self, id: int) -> ScoreReviewItemSchema:
        """得分评审详情（dept_head 只读可见，写入仍按阶段校验）。"""
        await self._ensure_roles(
            frozenset({ROLE_EMT, ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS, ROLE_DEPT_HEAD}),
            msg="无权限查看得分评审",
        )
        row = (
            await self.db.execute(
                select(ScoreReviewModel, PeriodModel.period_code)
                .join(PeriodModel, PeriodModel.id == ScoreReviewModel.period_id)
                .where(ScoreReviewModel.id == id, ScoreReviewModel.is_deleted.is_(False))
            )
        ).first()
        if row is None:
            raise CustomException(msg="得分评审记录不存在", code=RET.NOT_FOUND.code)
        # 详情按 ID 直连必须与列表同口径校验数据范围，否则任一 dept_head 可越权读取他部门明细。
        # 无权限与不存在同一文案，避免泄露资源存在性。
        scope = await self._scope_dept_ids()
        if scope is not None and row[0].dept_id not in scope:
            raise CustomException(msg="得分评审记录不存在", code=RET.NOT_FOUND.code)
        name_map = await self._reviewer_name_map([row])
        return self._score_review_out(row[0], row[1], name_map)

    async def _get_score_review_row(self, id: int) -> tuple[ScoreReviewModel, str]:
        row = (
            await self.db.execute(
                select(ScoreReviewModel, PeriodModel.period_code)
                .join(PeriodModel, PeriodModel.id == ScoreReviewModel.period_id)
                .where(ScoreReviewModel.id == id, ScoreReviewModel.is_deleted.is_(False))
            )
        ).first()
        if row is None:
            raise CustomException(msg="得分评审记录不存在", code=RET.NOT_FOUND.code)
        return row[0], row[1]

    def _score_review_out(self, row: ScoreReviewModel, period_code: str, name_map: dict[int, str]) -> ScoreReviewItemSchema:
        """组装得分评审响应（JSONB 快照 → Schema，评审人姓名按主键回填）。"""
        out = ScoreReviewItemSchema.model_validate(row)
        out.period_code = period_code
        out.indicator_details = _parse_indicator_details(row.indicator_details)
        out.emt_adjust = ScoreAdjustPairSchema(value=row.emt_adjust_value, reason=row.emt_adjust_reason or "")
        out.team_adjust = ScoreAdjustPairSchema(value=row.team_adjust_value, reason=row.team_adjust_reason or "")
        out.ai_adjust = ScoreAdjustPairSchema(value=row.ai_adjust_value, reason=row.ai_adjust_reason or "")
        out.ceo_adjust = ScoreAdjustPairSchema(value=row.ceo_adjust_value, reason=row.ceo_adjust_reason or "")
        out.emt_reviewer_name = name_map.get(row.emt_reviewer_id) if row.emt_reviewer_id else None
        out.coo_reviewer_name = name_map.get(row.coo_reviewer_id) if row.coo_reviewer_id else None
        return out

    async def update_score_review(self, id: int, data) -> ScoreReviewItemSchema:
        """保存得分校正：细项加权 + 四类总体调整 = 最终分（后端直出）。"""
        codes = await self._ensure_roles(SCORE_REVIEW_EDIT_ROLES, msg="无权限编辑得分评审")
        row, period_code = await self._get_score_review_row(id)
        stage = row.review_stage
        if stage not in {"emt", "coo"} or not self._admin_override(codes) and (
            (stage == "emt" and ROLE_EMT not in codes) or (stage == "coo" and ROLE_COO not in codes)
        ):
            raise CustomException(msg=f"当前评审阶段为 {stage}，您无权编辑", code=RET.FORBIDDEN.code)

        indicators = data.indicator_details
        base_weighted = calculate_weighted_score(indicators)
        final_score = quantize(
            base_weighted + data.emt_adjust.value + data.team_adjust.value + data.ai_adjust.value + data.ceo_adjust.value
        )
        before_score = row.final_score
        row.indicator_details = [item.model_dump(mode="json") for item in indicators]
        row.emt_adjust_value = data.emt_adjust.value
        row.emt_adjust_reason = data.emt_adjust.reason
        row.team_adjust_value = data.team_adjust.value
        row.team_adjust_reason = data.team_adjust.reason
        row.ai_adjust_value = data.ai_adjust.value
        row.ai_adjust_reason = data.ai_adjust.reason
        row.ceo_adjust_value = data.ceo_adjust.value
        row.ceo_adjust_reason = data.ceo_adjust.reason
        row.final_score = final_score
        if stage == "emt":
            row.emt_score = final_score
        elif stage == "coo":
            row.coo_score = final_score
        row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            AUDIT_MODULE_REVIEW,
            "score_review",
            row.id,
            f"{row.dept_name}-{period_code} 得分校正",
            f"更新得分评审，阶段 {stage}，最终分 {final_score}",
            before_data={"final_score": before_score},
            after_data={"final_score": final_score, "review_stage": stage},
        )
        return await self.get_score_review(id)

    async def approve_score_review(self, id: int) -> ScoreReviewItemSchema:
        """通过当前阶段：EMT → COO → finalized。"""
        codes = await self._ensure_roles(SCORE_REVIEW_EDIT_ROLES, msg="无权限通过得分评审")
        row, period_code = await self._get_score_review_row(id)
        now = datetime.now(UTC)
        if row.review_stage == "emt":
            if not self._admin_override(codes) and ROLE_EMT not in codes:
                raise CustomException(msg="仅 EMT 可通过此阶段评审", code=RET.FORBIDDEN.code)
            row.review_stage = "coo"
            row.status = "pending_coo"
            row.emt_reviewed_at = now
            row.emt_reviewer_id = self._user_id
            row.emt_score = row.final_score
            summary = "得分评审通过：emt → coo"
        elif row.review_stage == "coo":
            if not self._admin_override(codes) and ROLE_COO not in codes:
                raise CustomException(msg="仅 COO 可通过此阶段评审", code=RET.FORBIDDEN.code)
            row.review_stage = "finalized"
            row.status = "finalized"
            row.coo_reviewed_at = now
            row.coo_reviewer_id = self._user_id
            row.coo_score = row.final_score
            summary = "得分评审通过：coo → finalized"
        elif row.review_stage == "finalized":
            raise CustomException(msg="评审已完成，无需再次通过", code=RET.PARAMERR.code)
        else:
            raise CustomException(msg=f"未知评审阶段：{row.review_stage}", code=RET.PARAMERR.code)
        row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_APPROVE,
            AUDIT_MODULE_REVIEW,
            "score_review",
            row.id,
            f"{row.dept_name}-{period_code} 得分评审通过",
            summary,
            after_data={"review_stage": row.review_stage, "status": row.status},
        )
        return await self.get_score_review(id)

    async def reject_score_review(self, id: int, reason: str) -> ScoreReviewItemSchema:
        """驳回当前阶段：EMT 驳回留在 EMT（rejected）；COO 驳回退回 EMT。"""
        codes = await self._ensure_roles(SCORE_REVIEW_EDIT_ROLES, msg="无权限驳回得分评审")
        row, period_code = await self._get_score_review_row(id)
        stage = row.review_stage
        if stage == "emt":
            if not self._admin_override(codes) and ROLE_EMT not in codes:
                raise CustomException(msg="仅 EMT 可驳回此阶段评审", code=RET.FORBIDDEN.code)
            row.review_stage = "emt"
            row.status = "rejected"
        elif stage == "coo":
            if not self._admin_override(codes) and ROLE_COO not in codes:
                raise CustomException(msg="仅 COO 可驳回此阶段评审", code=RET.FORBIDDEN.code)
            row.review_stage = "emt"
            row.status = "rejected"
        else:
            raise CustomException(msg=f"当前阶段 {stage} 无法驳回", code=RET.PARAMERR.code)
        row.adjustment_reason = reason
        row.updated_id = self._user_id

        # 需求（三次修改#5）：得分评审任一轮驳回后，被考核人要能回到【指标自评】重新编辑并重发。
        # 否则自评停在 approved（不可编辑集合只有 draft/rejected），链路在得分评审处断死。
        evals = (
            await self.db.execute(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == row.period_id,
                    SelfEvalModel.dept_id == row.dept_id,
                    SelfEvalModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for item in evals:
            item.status = "rejected"
            item.reject_reason = reason
            item.updated_id = self._user_id

        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_REJECT,
            AUDIT_MODULE_REVIEW,
            "score_review",
            row.id,
            f"{row.dept_name}-{period_code} 得分评审驳回",
            f"得分评审驳回：{stage} → {row.review_stage}，原因：{reason}",
            before_data={"review_stage": stage},
            after_data={"review_stage": row.review_stage, "status": row.status, "reason": reason},
        )
        return await self.get_score_review(id)

    # ==================== 4. 述职打分 ====================

    async def list_presentation_scores(self, period_code: str | None, dept_id: int | None) -> list[PresentationScoreItemSchema]:
        """述职打分列表；无全局范围的角色只看可管理（授权）部门。"""
        await self._ensure_roles(
            frozenset({ROLE_EMT, ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS, ROLE_DEPT_HEAD, ROLE_EDITOR, ROLE_DATA_PROVIDER}),
            msg="无权限查看述职打分",
        )
        period = await self._get_period(period_code, required=False)
        if period is None:
            return []
        stmt = (
            select(PresentationScoreModel, PeriodModel.period_code)
            .join(PeriodModel, PeriodModel.id == PresentationScoreModel.period_id)
            .where(PresentationScoreModel.period_id == period.id, PresentationScoreModel.is_deleted.is_(False))
        )
        if dept_id:
            stmt = stmt.where(PresentationScoreModel.dept_id == dept_id)
        scope = await self._scope_dept_ids()
        if scope is not None:
            stmt = stmt.where(PresentationScoreModel.dept_id.in_(scope))
        rows = (await self.db.execute(stmt.order_by(PresentationScoreModel.dept_id.asc()))).all()
        return [self._presentation_out(row, period_code_value) for row, period_code_value in rows]

    def _presentation_out(self, row: PresentationScoreModel, period_code: str) -> PresentationScoreItemSchema:
        out = PresentationScoreItemSchema.model_validate(row)
        out.period_code = period_code
        out.judge_scores = _parse_judge_scores(row.judge_scores)
        return out

    async def save_presentation_score(self, data) -> PresentationScoreItemSchema:
        """保存述职打分：按 dept + period upsert，去极值与综合分由后端计算。"""
        await self._ensure_roles(PRESENTATION_SCORING_ROLES, msg="仅 EMT/COO/CEO/运营可进行述职打分")
        period = await self._get_period(data.period_code)
        dept, profile = await self._get_business_dept(data.dept_id)
        assert period is not None

        goal = trimmed_average(item.score1 for item in data.judge_scores)
        team = trimmed_average(item.score2 for item in data.judge_scores)
        ai = trimmed_average(item.score3 for item in data.judge_scores)
        final_score = quantize((goal + team + ai) / Decimal("3"))

        existing = (
            await self.db.execute(
                select(PresentationScoreModel).where(
                    PresentationScoreModel.period_id == period.id,
                    PresentationScoreModel.dept_id == dept.id,
                    PresentationScoreModel.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        judge_payload = [
            {
                "judge_id": item.judge_id,
                "judge_name": item.judge_name,
                "score1": str(item.score1),
                "score2": str(item.score2),
                "score3": str(item.score3),
                "comment": item.comment,
            }
            for item in data.judge_scores
        ]
        if existing is None:
            existing = PresentationScoreModel(
                period_id=period.id,
                dept_id=dept.id,
                dept_name=dept.name,
                presenter_id=profile.head_id if profile else None,
                presenter_name=profile.head_name if profile else "",
                org_type=profile.dept_type if profile else "",
                judge_scores=judge_payload,
                goal_trimmed_score=quantize(goal),
                team_trimmed_score=quantize(team),
                ai_trimmed_score=quantize(ai),
                final_score=final_score,
                overall_comment=data.overall_comment,
                status="submitted",
                created_id=self._user_id,
                updated_id=self._user_id,
            )
            self.db.add(existing)
        else:
            existing.judge_scores = judge_payload
            existing.goal_trimmed_score = quantize(goal)
            existing.team_trimmed_score = quantize(team)
            existing.ai_trimmed_score = quantize(ai)
            existing.final_score = final_score
            existing.overall_comment = data.overall_comment
            existing.status = "submitted"
            existing.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            AUDIT_MODULE_REVIEW,
            "presentation_score",
            existing.id,
            f"{dept.name}-{period.period_code} 述职打分",
            f"保存述职打分，{len(data.judge_scores)} 位评委，综合得分 {final_score}",
            after_data={
                "final_score": final_score,
                "goal_trimmed_score": goal,
                "team_trimmed_score": team,
                "ai_trimmed_score": ai,
                "judge_count": len(data.judge_scores),
            },
        )
        return self._presentation_out(existing, period.period_code)

    # ==================== 5. 跨部门互评 ====================

    async def cross_review_template(self) -> list[CrossReviewDimensionSchema]:
        """互评维度模板（全公司同一套）。"""
        return list(CROSS_REVIEW_DIMENSIONS)

    async def list_cross_review_depts(self, period_code: str | None, dept_type: str | None, keyword: str | None) -> list[CrossReviewDeptSchema]:
        """按部门类型 Tab 返回可互评部门卡片，并标记当前用户是否已评价。"""
        period = await self._get_period(period_code, required=False)
        if period is None:
            return []
        depts = await self._business_depts()
        if dept_type:
            depts = [(dept, profile) for dept, profile in depts if (profile.dept_type if profile else "") == dept_type]
        if keyword:
            depts = [(dept, profile) for dept, profile in depts if keyword in dept.name]
        reviewed = await self._my_cross_review_map(period.id)
        return [
            CrossReviewDeptSchema(
                dept_id=dept.id,
                dept_name=dept.name,
                dept_type=profile.dept_type if profile else "",
                head_name=profile.head_name if profile else "",
                reviewed=dept.id in reviewed,
                reviewed_time=reviewed.get(dept.id),
            )
            for dept, profile in depts
        ]

    async def _my_cross_review_map(self, period_id: int) -> dict[int, str]:
        """当前用户本周期已提交的部门 → 提交时间。"""
        if not self._user_id:
            return {}
        rows = (
            await self.db.execute(
                select(CrossReviewModel).where(
                    CrossReviewModel.period_id == period_id,
                    CrossReviewModel.reviewer_id == self._user_id,
                    CrossReviewModel.dept_id.is_not(None),
                    CrossReviewModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        return {row.dept_id: row.created_time.isoformat() for row in rows if row.dept_id}

    async def list_cross_review_submissions(self, period_code: str | None) -> list[CrossReviewSubmissionSchema]:
        """当前用户本周期提交记录（旧测试账号提交且未迁移用户的记录不返回）。"""
        period = await self._get_period(period_code, required=False)
        if period is None or not self._user_id:
            return []
        rows = (
            await self.db.execute(
                select(CrossReviewModel, PeriodModel.period_code)
                .join(PeriodModel, PeriodModel.id == CrossReviewModel.period_id)
                .where(
                    CrossReviewModel.period_id == period.id,
                    CrossReviewModel.reviewer_id == self._user_id,
                    CrossReviewModel.is_deleted.is_(False),
                )
                .order_by(CrossReviewModel.created_time.desc())
            )
        ).all()
        result: list[CrossReviewSubmissionSchema] = []
        for row, code in rows:
            item = CrossReviewSubmissionSchema.model_validate(row)
            item.period_code = code
            item.dimension_scores = _parse_dimension_scores(row.dimension_scores)
            item.remark = row.comment
            item.reviewed_time = row.created_time.isoformat()
            result.append(item)
        return result

    async def submit_cross_review(self, data) -> dict[str, Any]:
        """提交互评：同一评价人对同一部门同一周期只能提交一次。"""
        period = await self._get_period(data.period_code)
        dept, _profile = await self._get_business_dept(data.dept_id)
        assert period is not None
        if not self._user_id:
            raise CustomException(msg="请先登录", code=RET.FORBIDDEN.code)

        existing = (
            await self.db.execute(
                select(CrossReviewModel.id).where(
                    CrossReviewModel.period_id == period.id,
                    CrossReviewModel.dept_id == dept.id,
                    CrossReviewModel.reviewer_id == self._user_id,
                    CrossReviewModel.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        if existing is not None:
            raise CustomException(msg="您已对该部门提交过本周期的评价，不可重复提交", code=RET.DATAEXIST.code)

        unknown = [item.code for item in data.dimension_scores if item.code not in CROSS_DIMENSION_MAP]
        if unknown:
            raise CustomException(msg=f"未知的互评维度：{'、'.join(unknown)}", code=RET.PARAMERR.code)
        payload = [
            {
                "dimensionId": item.code,
                "dimensionName": CROSS_DIMENSION_MAP[item.code].name,
                "grade": item.level,
            }
            for item in data.dimension_scores
        ]
        row = CrossReviewModel(
            period_id=period.id,
            dept_id=dept.id,
            dept_name=dept.name,
            reviewer_id=self._user_id,
            reviewer_name=self._user_name,
            dimension_scores=payload,
            comment=data.remark,
            created_id=self._user_id,
            updated_id=self._user_id,
        )
        self.db.add(row)
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_CREATE,
            AUDIT_MODULE_REVIEW,
            "cross_review",
            row.id,
            f"{dept.name}-{period.period_code} 跨部门互评",
            f"提交跨部门互评：{dept.name}",
            after_data={"dept_id": dept.id, "dimension_count": len(payload)},
        )
        return {"success": True, "id": row.id}


class SummaryService:
    """绩效汇总：列表 / 统计 / 重算 / 校准 / 存档。

    计算链依据方案 §7.7（字段名 + adjustment_records 反推，`【推断】` 待业务确认）：
    `comprehensive → performance_leveling → accelerated → +emt/team/ai → coo_capped → +ceo → final`，
    再按 `org_type` 组内排名比例分 PBC 档。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @property
    def _user_id(self) -> int | None:
        return self.auth.user.id if self.auth.user else None

    @property
    def _user_name(self) -> str:
        return (self.auth.user.name or "") if self.auth.user else ""

    async def _role_codes(self) -> set[str]:
        return await get_user_role_codes(self.auth, self.db)

    async def _ensure_roles(self, allowed: frozenset[str], msg: str) -> set[str]:
        codes = await self._role_codes()
        if (self.auth.user and self.auth.user.is_superuser) or ROLE_SYSTEM_ADMIN in codes:
            return codes
        if not codes & set(allowed):
            raise CustomException(msg=msg, code=RET.FORBIDDEN.code)
        return codes

    async def _get_period(self, period_code: str | None) -> PeriodModel:
        if not period_code:
            stmt = select(PeriodModel).where(PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False))
            period = (await self.db.execute(stmt)).scalars().first()
            if period is None:
                raise CustomException(msg="请先设置当前考核周期", code=RET.NOT_FOUND.code)
            return period
        stmt = select(PeriodModel).where(PeriodModel.period_code == period_code, PeriodModel.is_deleted.is_(False))
        period = (await self.db.execute(stmt)).scalars().first()
        if period is None:
            raise CustomException(msg=f"考核周期不存在：{period_code}", code=RET.NOT_FOUND.code)
        return period

    async def _audit(self, operation_type: str, target_type: str, target_id: int | str | None, target_name: str, change_summary: str, before_data=None, after_data=None) -> None:
        await record_audit_log(
            self.db,
            operator_id=self._user_id,
            operator_name=self._user_name,
            operation_module=AUDIT_MODULE_SUMMARY,
            operation_type=operation_type,
            target_type=target_type,
            target_id=target_id,
            target_name=target_name,
            change_summary=change_summary,
            before_data=_jsonable(before_data) if before_data is not None else None,
            after_data=_jsonable(after_data) if after_data is not None else None,
        )

    async def _summary_rows(self, period_id: int, dept_type: str | None):
        stmt = select(PerfSummaryModel).where(PerfSummaryModel.period_id == period_id, PerfSummaryModel.is_deleted.is_(False))
        if dept_type:
            stmt = stmt.where(PerfSummaryModel.org_type == dept_type)
        return (await self.db.execute(stmt.order_by(PerfSummaryModel.final_score.desc(), PerfSummaryModel.id.asc()))).scalars().all()

    async def page(self, page_no: int, page_size: int, search) -> PageResultSchema[SummaryItemSchema]:
        """绩效汇总分页列表。"""
        await self._ensure_roles(SUMMARY_VIEW_ROLES, msg="无权限查看绩效汇总")
        period = await self._get_period(search.period_code)
        stmt = select(PerfSummaryModel).where(PerfSummaryModel.period_id == period.id, PerfSummaryModel.is_deleted.is_(False))
        if search.dept_type:
            stmt = stmt.where(PerfSummaryModel.org_type == search.dept_type)
        total = (await self.db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
        rows = (
            await self.db.execute(
                stmt.order_by(PerfSummaryModel.rank.asc().nullslast(), PerfSummaryModel.final_score.desc())
                .offset((page_no - 1) * page_size)
                .limit(page_size)
            )
        ).scalars().all()
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[self._summary_out(row, period.period_code) for row in rows],
        )

    def _summary_out(self, row: PerfSummaryModel, period_code: str) -> SummaryItemSchema:
        out = SummaryItemSchema.model_validate(row)
        out.period_code = period_code
        out.archived = row.status == "archived"
        out.evaluated = row.status in ("calibrated", "archived")
        return out

    async def stats(self, search) -> SummaryStatsSchema:
        """PBC 分布 / 得分分布 / 组织类型雷达（复用列表数据，不另写聚合 SQL）。"""
        await self._ensure_roles(SUMMARY_VIEW_ROLES, msg="无权限查看绩效汇总")
        period = await self._get_period(search.period_code)
        # 分布只统计已评价（calibrated/archived）部门；未/待评价部门不计入 PBC/得分/雷达，避免假分拉低均值。
        rows = [row for row in await self._summary_rows(period.id, search.dept_type) if row.status in ("calibrated", "archived")]
        total = len(rows)

        grade_order = ["A", "B+", "B", "C"]
        grade_count = {grade: sum(1 for row in rows if (row.pbc_grade or "B") == grade) for grade in grade_order}
        pbc_distribution = [
            SummaryPbcDistributionSchema(
                grade=grade,
                count=grade_count[grade],
                percent=quantize(Decimal(grade_count[grade]) * HUNDRED / Decimal(total)) if total else ZERO,
            )
            for grade in grade_order
        ]

        score_ranges = [("<60", None, Decimal("60")), ("60-70", Decimal("60"), Decimal("70")), ("70-80", Decimal("70"), Decimal("80")), ("80-90", Decimal("80"), Decimal("90")), ("90-100", Decimal("90"), Decimal("100")), (">100", Decimal("100"), None)]
        score_distribution = []
        for label, lower, upper in score_ranges:
            count = sum(
                1
                for row in rows
                if (lower is None or row.comprehensive_score >= lower) and (upper is None or row.comprehensive_score < upper)
            )
            score_distribution.append(SummaryScoreDistributionSchema(range=label, count=count))

        groups: dict[str, list[PerfSummaryModel]] = {}
        for row in rows:
            groups.setdefault(row.org_type or "未分类", []).append(row)
        radar: list[SummaryRadarSchema] = []
        for org_type, group_rows in groups.items():
            for field, label in SUMMARY_RADAR_DIMENSIONS:
                values = [to_decimal(getattr(row, field)) for row in group_rows]
                avg = sum(values, ZERO) / Decimal(len(values)) if values else ZERO
                radar.append(SummaryRadarSchema(dimension=label, org_type=org_type, score=quantize(avg)))
        return SummaryStatsSchema(total_count=total, pbc_distribution=pbc_distribution, score_distribution=score_distribution, radar_data=radar)

    @staticmethod
    def _acceleration_factor(org_type: str) -> Decimal:
        """组织类型加速系数（妙搭 summary.service.ts:157-162）。"""
        if "经营体" in org_type:
            return Decimal("1.03")
        if "有战略" in org_type or "一级" in org_type:
            return Decimal("1.015")
        return Decimal("1")

    @staticmethod
    def _cap_limit(org_type: str) -> Decimal:
        """组织类型封顶值（妙搭 summary.service.ts:165-171）。"""
        if "经营体" in org_type:
            return Decimal("1.3")
        if "有战略" in org_type:
            return Decimal("1.2")
        return Decimal("1.1")

    @staticmethod
    def _pbc_grade(index: int, total: int) -> str:
        """组内第 index（0 起）名分档：前 10% A / 前 55% B+ / 前 95% B / 其余 C。"""
        a_count = max(1, int(total * 0.1))
        b_plus_count = max(1, int(total * 0.55) - a_count)
        b_count = max(1, int(total * 0.95) - a_count - b_plus_count)
        if index < a_count:
            return "A"
        if index < a_count + b_plus_count:
            return "B+"
        if index < a_count + b_plus_count + b_count:
            return "B"
        return "C"

    @classmethod
    def _rank_and_pbc(cls, group_rows: list[PerfSummaryModel]) -> list[tuple[PerfSummaryModel, str, int]]:
        """组内按最终系数排名并分 PBC 档。"""
        ordered = sorted(group_rows, key=lambda row: to_decimal(row.final_score), reverse=True)
        return [(row, cls._pbc_grade(index, len(ordered)), index + 1) for index, row in enumerate(ordered)]

    async def _latest_review_inputs(self, period_id: int, dept_id: int) -> tuple[Decimal | None, PresentationScoreModel | None, bool]:
        """取该部门本周期的得分评审与述职打分（真实数据源）。

        只有 `finalized`（已完成）评审才提供真实合约得分；未完成评审视为「待评价」、
        无评审视为「未评价」，两者都不参与重算计分。返回 (已完成评审分或 None, 述职打分, 是否存在评审)。
        """
        score_row = (
            await self.db.execute(
                select(ScoreReviewModel)
                .where(
                    ScoreReviewModel.period_id == period_id,
                    ScoreReviewModel.dept_id == dept_id,
                    ScoreReviewModel.is_deleted.is_(False),
                )
                .order_by(ScoreReviewModel.updated_time.desc())
            )
        ).scalars().first()
        presentation_row = (
            await self.db.execute(
                select(PresentationScoreModel).where(
                    PresentationScoreModel.period_id == period_id,
                    PresentationScoreModel.dept_id == dept_id,
                    PresentationScoreModel.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        finalized_score = score_row.final_score if score_row and score_row.status == "finalized" else None
        return finalized_score, presentation_row, score_row is not None

    async def recalculate(self, period_code: str) -> dict[str, Any]:
        """按方案 §7.7 计算链重算整周期；已存档记录保持冻结。"""
        await self._ensure_roles(SUMMARY_CALC_ROLES, msg="无权限重新计算绩效汇总")
        period = await self._get_period(period_code)
        dept_stmt = (
            select(DeptModel, DeptProfileModel)
            .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
            .where(DeptModel.is_deleted.is_(False), DeptModel.status == 0, DeptModel.code.like("D%"))
            .order_by(DeptModel.order.asc(), DeptModel.id.asc())
        )
        depts = [
            (dept, profile)
            for dept, profile in (await self.db.execute(dept_stmt)).all()
            if not is_test_dept(dept.name)
        ]
        if not depts:
            raise CustomException(msg="没有找到可用部门", code=RET.NOT_FOUND.code)

        existing_rows = (
            await self.db.execute(
                select(PerfSummaryModel).where(PerfSummaryModel.period_id == period.id, PerfSummaryModel.is_deleted.is_(False))
            )
        ).scalars().all()
        existing_by_dept = {row.dept_id: row for row in existing_rows}

        # 1) 只把「已完成评审(finalized)」的部门计入真实得分；未评价/待评价部门不臆造分数、不参与排名与拉平。
        calcs: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        for dept, profile in depts:
            existing = existing_by_dept.get(dept.id)
            if existing is not None and existing.status == "archived":
                continue
            contract_score, presentation, has_review = await self._latest_review_inputs(period.id, dept.id)
            if contract_score is None:
                # 无评审=未评价，有未完成评审=待评价；零分占位但不计分，前端按状态显示「—」。
                pending.append(
                    {
                        "dept": dept,
                        "profile": profile,
                        "existing": existing,
                        "contract": ZERO, "goal": ZERO, "team": ZERO, "ai": ZERO, "comprehensive": ZERO,
                        "emt": ZERO, "team_adjust": ZERO, "ai_adjust": ZERO, "ceo": ZERO,
                        "leveling": ZERO, "accelerated": ZERO, "coo_capped": ZERO, "final": ZERO,
                        "pbc": None, "rank": None,
                        "status": "pending_evaluation" if has_review else "not_evaluated",
                    }
                )
                continue
            goal = presentation.goal_trimmed_score if presentation else ZERO
            team = presentation.team_trimmed_score if presentation else ZERO
            ai = presentation.ai_trimmed_score if presentation else ZERO
            comprehensive = quantize(contract_score * Decimal("0.6") + goal * Decimal("0.2") + team * Decimal("0.1") + ai * Decimal("0.1"))
            calcs.append(
                {
                    "dept": dept,
                    "profile": profile,
                    "existing": existing,
                    "contract": contract_score,
                    "goal": goal,
                    "team": team,
                    "ai": ai,
                    "comprehensive": comprehensive,
                    "emt": existing.emt_adjust if existing else ZERO,
                    "team_adjust": existing.team_adjust if existing else ZERO,
                    "ai_adjust": existing.ai_adjust if existing else ZERO,
                    "ceo": existing.ceo_adjust if existing else ZERO,
                    "status": "calibrated",
                }
            )

        # 2) 组织类型组内拉平 + 加速 + 封顶 + 最终系数
        groups: dict[str, list[dict[str, Any]]] = {}
        for calc in calcs:
            groups.setdefault(calc["profile"].dept_type or "未分类", []).append(calc)
        for org_type, group in groups.items():
            group_avg = sum((item["comprehensive"] for item in group), ZERO) / Decimal(len(group))
            factor = self._acceleration_factor(org_type)
            cap = self._cap_limit(org_type)
            for item in group:
                leveling = quantize(item["comprehensive"] / group_avg, Q4) if group_avg > 0 else Decimal("1")
                accelerated = leveling * factor
                coo_capped = min(accelerated + item["emt"] + item["team_adjust"] + item["ai_adjust"], cap)
                item["leveling"] = leveling
                item["accelerated"] = quantize(accelerated, Q4)
                item["coo_capped"] = quantize(coo_capped, Q4)
                item["final"] = quantize(coo_capped + item["ceo"], Q4)

        # 3) 按 org_type 组排名 + PBC
        for _org_type, group in groups.items():
            ordered = sorted(group, key=lambda item: item["final"], reverse=True)
            for index, item in enumerate(ordered):
                item["pbc"] = self._pbc_grade(index, len(ordered))
                item["rank"] = index + 1

        # 4) upsert：已评价部门写真实计分；未/待评价部门写状态标记与零分（前端按状态显示「—」）。
        for calc in [*calcs, *pending]:
            dept: DeptModel = calc["dept"]
            profile: DeptProfileModel = calc["profile"]
            existing: PerfSummaryModel | None = calc["existing"]
            values = {
                "dept_name": dept.name,
                "head_id": profile.head_id,
                "head_name": profile.head_name,
                "org_type": profile.dept_type,
                "contract_final_score": quantize(calc["contract"]),
                "goal_score": quantize(calc["goal"]),
                "team_score": quantize(calc["team"]),
                "ai_score": quantize(calc["ai"]),
                "comprehensive_score": quantize(calc["comprehensive"]),
                "performance_leveling": calc["leveling"],
                "accelerated_score": calc["accelerated"],
                "emt_adjust": calc["emt"],
                "team_adjust": calc["team_adjust"],
                "ai_adjust": calc["ai_adjust"],
                "coo_capped_score": calc["coo_capped"],
                "ceo_adjust": calc["ceo"],
                "final_score": calc["final"],
                "pbc_grade": calc["pbc"],
                "rank": calc["rank"],
                "status": calc["status"],
                "updated_id": self._user_id,
            }
            if existing is None:
                self.db.add(PerfSummaryModel(period_id=period.id, dept_id=dept.id, created_id=self._user_id, **values))
            else:
                for field, value in values.items():
                    setattr(existing, field, value)
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            "period",
            period.id,
            period.period_code,
            f"重新计算 {period.period_code} 绩效汇总：{len(calcs)} 个已评价部门计分，{len(pending)} 个未/待评价部门不计分",
            after_data={"period_code": period.period_code, "dept_count": len(calcs), "pending_count": len(pending)},
        )
        return {"period_code": period.period_code, "dept_count": len(calcs)}

    async def _get_summary_row(self, id: int) -> tuple[PerfSummaryModel, str]:
        row = (
            await self.db.execute(
                select(PerfSummaryModel, PeriodModel.period_code)
                .join(PeriodModel, PeriodModel.id == PerfSummaryModel.period_id)
                .where(PerfSummaryModel.id == id, PerfSummaryModel.is_deleted.is_(False))
            )
        ).first()
        if row is None:
            raise CustomException(msg="绩效汇总记录不存在", code=RET.NOT_FOUND.code)
        return row[0], row[1]

    async def calibrate(self, id: int, data) -> SummaryItemSchema:
        """单行校准：只改四类调整与特殊说明，重算本行系数并刷新同组排名/PBC。"""
        await self._ensure_roles(SUMMARY_CALC_ROLES, msg="无权限校准绩效汇总")
        row, period_code = await self._get_summary_row(id)
        if row.status == "archived":
            raise CustomException(msg="已存档记录不可校准", code=RET.PARAMERR.code)

        # 同 org_type 组综合分均值用于拉平（方案 §7.7）
        group_rows = (
            await self.db.execute(
                select(PerfSummaryModel).where(
                    PerfSummaryModel.period_id == row.period_id,
                    PerfSummaryModel.org_type == row.org_type,
                    PerfSummaryModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        group_avg = sum((item.comprehensive_score for item in group_rows), ZERO) / Decimal(len(group_rows)) if group_rows else row.comprehensive_score
        leveling = quantize(row.comprehensive_score / group_avg, Q4) if group_avg > 0 else Decimal("1")
        accelerated = leveling * self._acceleration_factor(row.org_type)
        coo_capped = min(
            accelerated + data.emt_adjust + data.team_adjust + data.ai_adjust,
            self._cap_limit(row.org_type),
        )
        final_score = quantize(coo_capped + data.ceo_adjust, Q4)
        records = {
            "emtAdjust": {"value": str(data.emt_adjust), "reason": data.emt_adjust_reason},
            "teamAdjust": {"value": str(data.team_adjust), "reason": data.team_adjust_reason},
            "aiAdjust": {"value": str(data.ai_adjust), "reason": data.ai_adjust_reason},
            "ceoAdjust": {"value": str(data.ceo_adjust), "reason": data.ceo_adjust_reason},
            "specialNote": data.special_note,
        }
        before = {"emt_adjust": row.emt_adjust, "team_adjust": row.team_adjust, "ai_adjust": row.ai_adjust, "ceo_adjust": row.ceo_adjust, "final_score": row.final_score}
        row.emt_adjust = data.emt_adjust
        row.team_adjust = data.team_adjust
        row.ai_adjust = data.ai_adjust
        row.ceo_adjust = data.ceo_adjust
        row.special_note = data.special_note
        row.performance_leveling = leveling
        row.accelerated_score = quantize(accelerated, Q4)
        row.coo_capped_score = quantize(coo_capped, Q4)
        row.final_score = final_score
        row.adjustment_records = records
        row.status = "calibrated"
        row.updated_id = self._user_id
        await self.db.flush()

        # 刷新同组排名与 PBC。
        # 已存档行是历史考核结果，必须冻结：既不参与重新分档，也不允许被改写名次。
        # 否则一次校准就会悄悄改掉已归档部门的 rank/pbc，违反"考核结果不可逆"。
        group_rows = (
            await self.db.execute(
                select(PerfSummaryModel).where(
                    PerfSummaryModel.period_id == row.period_id,
                    PerfSummaryModel.org_type == row.org_type,
                    PerfSummaryModel.status != "archived",
                    PerfSummaryModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for ranked_row, grade, rank in self._rank_and_pbc(list(group_rows)):
            ranked_row.pbc_grade = grade
            ranked_row.rank = rank
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            "perf_summary",
            row.id,
            row.dept_name,
            f"校准 {row.dept_name} 绩效得分",
            before_data=before,
            after_data={"final_score": final_score, "adjustment_records": records},
        )
        return self._summary_out(row, period_code)

    async def archive(self, period_code: str) -> dict[str, int]:
        """整周期存档：状态置 archived，之后不可校准/重算。"""
        await self._ensure_roles(SUMMARY_ARCHIVE_ROLES, msg="无权限存档绩效汇总")
        period = await self._get_period(period_code)
        rows = (
            await self.db.execute(
                select(PerfSummaryModel).where(
                    PerfSummaryModel.period_id == period.id,
                    PerfSummaryModel.status != "archived",
                    PerfSummaryModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for row in rows:
            row.status = "archived"
            row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            "period",
            period.id,
            period.period_code,
            f"存档 {period.period_code} 绩效汇总，共 {len(rows)} 条记录",
            after_data={"archived_count": len(rows)},
        )
        return {"archived_count": len(rows)}
