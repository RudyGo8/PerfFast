"""绩效业务 · 经营合约评价域服务。

三个口径函数**逐字复刻**妙搭 `review.service.ts`，不得"优化"：
- `trimmed_average`：空→0；≤2 个取算术平均；否则去掉一个最高分与一个最低分后平均。
- `calculate_weighted_score`：`Σ((base + adjust) × weight) / 100`；权重合计为 0 返回 0。
- `score_to_grade`：≥105 exceeded；≥95 completed；≥80 final_stage；≥60 steady_progress；
  ≥30 mid_execution；>0 planning；否则 not_started。

事务边界在 HTTP 层（`db_getter` 已开启请求级事务），本层只 `flush` 不 `commit`。
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.common.file.service import FileService
from app.modules.perf.approval.workflow_constants import ACTION_APPROVE, ACTION_REJECT
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.constants import (
    ATTRIBUTE_WEIGHT,
    AUDIT_MODULE_REVIEW,
    AUDIT_MODULE_SUMMARY,
    AUDIT_TYPE_APPROVE,
    AUDIT_TYPE_CREATE,
    AUDIT_TYPE_EXPORT,
    AUDIT_TYPE_REJECT,
    AUDIT_TYPE_SUBMIT,
    AUDIT_TYPE_UPDATE,
    FULL_INDEX_WRITE_ROLES,
    INDEX_TYPE_FINANCE,
    MODULE_DATA_COLLECTION,
    OBJECT_DATA_COLLECTION,
    OBJECT_PERF_SUMMARY,
    OBJECT_SCORE_REVIEW,
    OBJECT_SELF_EVALUATION,
    RESTRICTED_INDEX_WRITE_ROLES,
    ROLE_CEO,
    ROLE_CONTRACT_PARTY_A,
    ROLE_COO,
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
    ROLE_EMT,
    ROLE_FINANCE,
    ROLE_HRBP,
    ROLE_PRESIDENT_OFFICE_OPS,
    TEAM_INDEX_TYPES,
)
from app.modules.perf.contract.model import ContractModel, ContractTargetModel, ContractVersionModel
from app.modules.perf.demand.demand_service import DataDemandService
from app.modules.perf.org.field_perm_service import assert_editable_fields, effective_field_permissions, mask_hidden_fields
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import (
    department_authorization,
    get_user_role_codes,
    period_accessible,
    period_dept_scope_filter,
    resolve_scope_dept_ids,
    role_dept_grants,
    roles_for_department,
    writable_index_types,
)
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel
from app.utils.excel_util import ExcelUtil

from .model import (
    CrossReviewConfigModel,
    CrossReviewModel,
    PerfSummaryModel,
    PerfSummaryRuleModel,
    PresentationScoreModel,
    ScoreReviewModel,
    SelfEvalModel,
    SelfEvalRecordModel,
)
from .schema import (
    EVALUATION_RESULT_CONTRACT_VERSION,
    SELF_EVAL_EDITABLE_STATUSES,
    CalibrationIndicatorSchema,
    CalibrationItemSchema,
    CalibrationUpdateSchema,
    CrossDimensionScoreSchema,
    CrossReviewConfigDeptSchema,
    CrossReviewConfigOutSchema,
    CrossReviewConfigUpdateSchema,
    CrossReviewDimensionSchema,
    CrossReviewMatrixRowSchema,
    CrossReviewResultDetailSchema,
    CrossReviewResultDimensionSchema,
    CrossReviewResultSchema,
    CrossReviewStatsSchema,
    CrossReviewSubmitSchema,
    CrossReviewTargetSchema,
    CrossReviewTaskSchema,
    CrossReviewWorkspaceSchema,
    EvaluationContractVersionSchema,
    EvaluationDeptResultSchema,
    EvaluationPresentationSchema,
    EvaluationResultItemSchema,
    EvaluationResultSchema,
    EvaluationScoreReviewSchema,
    InitialReviewGroupSchema,
    InitialReviewItemSchema,
    InitialReviewModifySchema,
    InitialReviewStatsSchema,
    InitialReviewSubmitCalibrationSchema,
    PresentationImportResultSchema,
    PresentationJudgeScoreSchema,
    PresentationSaveSchema,
    PresentationScoreItemSchema,
    PresentationStatsSchema,
    ReviewDeptOptionSchema,
    ReviewPeriodOptionSchema,
    ScoreAdjustPairSchema,
    ScoreIndicatorDetailSchema,
    ScoreReviewItemSchema,
    SelfEvalAttachmentSchema,
    SelfEvalGroupSchema,
    SelfEvalHistorySchema,
    SelfEvalListOutSchema,
    SelfEvalOutSchema,
    SelfEvalProgressSchema,
    SelfEvalUploadSchema,
    SummaryCeoReviewSchema,
    SummaryItemSchema,
    SummaryPbcDistributionSchema,
    SummaryRadarSchema,
    SummaryRuleConfigSchema,
    SummaryRuleOutSchema,
    SummaryScoreDistributionSchema,
    SummaryStatsSchema,
)
from .workflow import (
    act_review_initial,
    ensure_review_instance,
    has_review_task,
    pending_review_instance,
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

SELF_EVAL_FIELDS = {
    "indexName": ("index_name",),
    "actualValue": ("actual_value",),
    "progressGrade": ("progress_grade",),
    "selfEvalDesc": ("completion_description", "next_quarter_plan", "supporting_materials"),
    "attachments": ("attachments",),
    "itemScore": ("self_score",),
    "weightedScore": ("review_weighted_score", "weighted_score", "no_team_score"),
}
# 初审/校准回显字段沿用得分评审对象的字段权限，避免自评页成为绕过评审字段权限的旁路。
SELF_EVAL_REVIEW_FIELDS = {
    "initialScore": ("review_score",),
    "finalScore": ("review_adjust_score", "review_final_score", "review_weighted_score"),
    "reviewComment": ("review_comment",),
}
# P6 证据包按数据合集字段权限二次裁剪（合同只保证字段存在，不绕过页面权限）。
EVIDENCE_FIELDS = {
    "demandDesc": ("demand_content", "data_source"),
    "provideDept": ("provider_dept_name",),
    "owner": ("owner_name",),
    "status": ("status", "is_overdue"),
    "updateNotes": ("update_note",),
    "dataAttachments": ("attachments",),
    "dataLinks": ("data_links",),
}
SCORE_FIELDS = {
    "initialScore": ("total_score", "no_team_score"),
    "finalScore": ("final_score", "emt_score", "coo_score", "emt_adjust", "team_adjust", "ai_adjust", "ceo_adjust"),
    "reviewComment": ("emt_comment", "coo_comment", "adjustment_reason", "emt_adjust", "team_adjust", "ai_adjust", "ceo_adjust"),
}
SCORE_INDICATOR_FIELDS = {
    "indexName": ("name",),
    "initialScore": ("base_score", "initial_comment"),
    "finalScore": ("adjust_score",),
    "reviewComment": ("adjust_reason",),
}
SUMMARY_FIELDS = {
    "deptName": ("dept_name",),
    "deptHead": ("head_name", "head_id"),
    "compositeScore": ("comprehensive_score",),
    "finalScore": ("final_score", "coo_final_score", "coo_final_adjusted", "org_calibrated_score", "org_direct_score", "ceo_adjust"),
    "ranking": ("rank", "initial_rank", "no_team_rank", "goal_rank", "team_rank", "ai_rank", "overall_avg_rank"),
    "specialNote": ("special_note", "adjustment_records"),
}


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
    {ROLE_EMT, ROLE_COO}
)
# 述职打分可打分角色（妙搭 review.service.ts:59）
PRESENTATION_SCORING_ROLES: frozenset[str] = frozenset(
    {ROLE_EMT, ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS}
)
# 绩效汇总可见/可算角色（妙搭 summary.service.ts:61-80）
SUMMARY_VIEW_ROLES: frozenset[str] = frozenset({ROLE_COO, ROLE_CEO})
SUMMARY_CALC_ROLES: frozenset[str] = frozenset({ROLE_COO, ROLE_CEO})
SUMMARY_ARCHIVE_ROLES: frozenset[str] = frozenset({ROLE_CEO})
# 有真实计分结果的汇总状态：calculating 已按规则算出系数（待核定），rule_missing 只有原始分不算
EVALUATED_SUMMARY_STATUSES: frozenset[str] = frozenset({"calculating", "coo_reviewed", "ceo_reviewed", "calibrated", "archived"})
# 跨部门互评：可查看全部结果的角色；评价部门（被考核人/乙方）只看自己的任务与本部门结果
CROSS_REVIEW_VIEW_ALL_ROLES: frozenset[str] = frozenset({ROLE_COO, ROLE_CEO})

# 跨部门互评默认维度模板（1210 原型，权重合计 100%）
ORG_TYPE_ALIASES = {
    "非经营体-有战略指标": "有战略指标-非经营体",
    "非经营体-无战略指标": "无战略指标-非经营体",
    "有战略指标-非经营体": "非经营体-有战略指标",
    "无战略指标-非经营体": "非经营体-无战略指标",
}


def _org_type_variants(value: str) -> list[str]:
    """兼容历史库「有战略指标-非经营体」与 1210 文档「非经营体-有战略指标」两种写法。"""
    alias = ORG_TYPE_ALIASES.get(value)
    return [value, alias] if alias else [value]


CROSS_REVIEW_DIMENSIONS: tuple[CrossReviewDimensionSchema, ...] = (
    CrossReviewDimensionSchema(
        code="delivery_timeliness",
        name="需求响应时效",
        description="跨部门工单与协同请求的响应速度与守时度",
        weight=25,
    ),
    CrossReviewDimensionSchema(
        code="delivery_quality",
        name="交付成果质量",
        description="交付物一次性验收通过率与业务契合度",
        weight=35,
    ),
    CrossReviewDimensionSchema(
        code="collaboration_smoothness",
        name="跨部门协作主动性",
        description="面对边界问题主动补位与共担目标的意愿",
        weight=20,
    ),
    CrossReviewDimensionSchema(
        code="cooperation",
        name="流程规范与透明度",
        description="关键节点同步、文档沉淀与合规配合度",
        weight=20,
    ),
)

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


# 团队管理指标的类型取值（H1 旧名含「个人成长」，H2 起简称「团队管理指标」，两种都要识别）
TEAM_INDICATOR_KEYWORDS: tuple[str, ...] = ("团队管理", "团队建设", "个人成长")


def is_team_indicator(index_type: str | None) -> bool:
    """是否团队管理指标；用于「不含团队管理指标得分」口径（总体架构 §11.3-4）。"""
    return any(keyword in (index_type or "") for keyword in TEAM_INDICATOR_KEYWORDS)


def calculate_normalized_total(items: Iterable[tuple[Decimal, Decimal]]) -> Decimal:
    """按（得分, 权重）序列计算归一化总分：`Σ(得分×权重)/Σ权重`。

    权重合计为 100 时等价于 `Σ(得分×权重)/100`；某指标无实际考核内容被去掉权重后，
    其余权重「同比还原回 100%」正是这个归一化（总体架构 §11.3-4），不再手工补权重。
    """
    pairs = [(score, weight) for score, weight in items if weight > 0]
    total_weight = sum((weight for _, weight in pairs), ZERO)
    if total_weight == 0:
        return ZERO
    return sum((score * weight for score, weight in pairs), ZERO) / total_weight


def calculate_no_team_total(items: Iterable[tuple[Decimal, Decimal, str | None]]) -> Decimal:
    """不含团队管理指标得分：剔除团队类指标后按剩余权重同比还原。"""
    return calculate_normalized_total((score, weight) for score, weight, index_type in items if not is_team_indicator(index_type))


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


def _latest_time(values: Iterable[datetime | None]) -> datetime | None:
    """取最近时间；兼容 SQLite/MySQL 返回 naive、业务写入 aware 的混合情况。"""
    items = [value for value in values if value is not None]
    if not items:
        return None
    return max(items, key=lambda value: value if value.tzinfo else value.replace(tzinfo=UTC))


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


def _has_initial_scores(record: ScoreReviewModel) -> bool:
    """初审整批通过后才有人工评分，待审和驳回快照中的零只是占位值。"""
    return record.audit_status in {"audit_passed_pending_submit", "submitted_calibration"}


def _initial_item_score(score: Decimal, weight: Decimal, attribute: str) -> Decimal:
    """旧快照未记录指标属性时，沿用权重计分。"""
    return quantize(score * weight / HUNDRED if not attribute or attribute == ATTRIBUTE_WEIGHT else score)


def _parse_indicator_details(raw: Any) -> list[ScoreIndicatorDetailSchema]:
    """解析指标快照 JSONB；兼容旧数据 camelCase 与 null。"""
    if not isinstance(raw, list):
        return []
    result: list[ScoreIndicatorDetailSchema] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        calculated = item.get("calculated_score", item.get("calculatedScore"))
        cap = item.get("cap_score", item.get("capScore"))
        result.append(
            ScoreIndicatorDetailSchema(
                target_id=item.get("target_id") or item.get("targetId") or None,
                name=str(item.get("name") or item.get("index_name") or ""),
                type=str(item.get("type") or item.get("index_category") or ""),
                weight=to_decimal(item.get("weight")),
                index_code=str(item.get("index_code") or item.get("indexCode") or ""),
                attribute=str(item.get("attribute") or ""),
                annual_target=str(item.get("annual_target") or item.get("annualTarget") or ""),
                actual_value=str(item.get("actual_value") or item.get("actualValue") or ""),
                self_comment=str(item.get("self_comment") or item.get("selfComment") or item.get("completion_description") or ""),
                attachments=item.get("attachments") or [],
                calculated_score=to_decimal(calculated) if calculated not in (None, "") else None,
                cap_score=to_decimal(cap) if cap not in (None, "") else None,
                base_score=to_decimal(item.get("base_score", item.get("baseScore"))),
                adjust_score=to_decimal(item.get("adjust_score", item.get("adjustScore"))),
                adjust_reason=str(item.get("adjust_reason", item.get("adjustReason")) or ""),
                initial_comment=str(item.get("initial_comment", item.get("initialComment")) or ""),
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


def _cross_scores(raw: Any) -> dict[str, float]:
    """解析维度评分 JSONB，只取百分制得分；历史等级记录返回空。"""
    if not isinstance(raw, list):
        return {}
    scores: dict[str, float] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or item.get("dimensionId") or "")
        score = item.get("score")
        if code and isinstance(score, (int, float)) and not isinstance(score, bool):
            scores[code] = float(score)
    return scores


def _cross_weighted_total(scores: dict[str, float], dimensions: list[CrossReviewDimensionSchema]) -> float | None:
    """按维度权重求加权总分；任一维度缺分则不计入。"""
    if not dimensions or any(item.code not in scores for item in dimensions):
        return None
    return sum(scores[item.code] * item.weight for item in dimensions) / 100


def _cross_aggregate(
    scores_list: list[dict[str, float]], dimensions: list[CrossReviewDimensionSchema], trim_extremes: bool
) -> tuple[float | None, dict[str, float], bool]:
    """评价方均分；评价方 ≥ 5 且开启去极值时，去掉总分最高与最低的评价方后取算术平均。"""
    scored = [scores for scores in scores_list if _cross_weighted_total(scores, dimensions) is not None]
    if not scored:
        return None, {}, False
    applied = trim_extremes and len(scored) >= 5
    if applied:
        scored = sorted(scored, key=lambda scores: _cross_weighted_total(scores, dimensions) or 0)[1:-1]
    averages = {
        item.code: sum(scores[item.code] for scores in scored) / len(scored)
        for item in dimensions
    }
    total = sum(averages[item.code] * item.weight for item in dimensions) / 100
    return round(total, 2), {code: round(value, 2) for code, value in averages.items()}, applied


SUMMARY_RULE_WEIGHT_FIELDS = ("contract_weight", "goal_weight", "team_weight", "ai_weight")


async def _load_summary_rule(db: AsyncSession, period_id: int) -> PerfSummaryRuleModel | None:
    """取本周期汇总规则；缺失时回落全局默认规则（`period_id` 为空）。"""
    stmt = select(PerfSummaryRuleModel).where(
        PerfSummaryRuleModel.period_id == period_id,
        PerfSummaryRuleModel.is_deleted.is_(False),  # noqa: E712
    )
    rule = (await db.execute(stmt)).scalars().first()
    if rule is not None:
        return rule
    stmt = select(PerfSummaryRuleModel).where(
        PerfSummaryRuleModel.period_id.is_(None),
        PerfSummaryRuleModel.is_deleted.is_(False),  # noqa: E712
    )
    return (await db.execute(stmt)).scalars().first()


def _summary_rule_weight_total(rule: PerfSummaryRuleModel | None) -> Decimal:
    """规则里合约与述职三项权重之和。"""
    if rule is None:
        return ZERO
    return sum((to_decimal(getattr(rule, name, None)) for name in SUMMARY_RULE_WEIGHT_FIELDS), ZERO)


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

    async def _ensure_roles(
        self, allowed: frozenset[str] | set[str], msg: str = "无权限执行该操作", *, allow_superuser: bool = True,
    ) -> set[str]:
        """校验业务角色；只有非审批类操作允许超级管理员放行。"""
        codes = await self._role_codes()
        if allow_superuser and has_admin_privilege(self.auth):
            return codes
        if not codes & set(allowed):
            raise CustomException(msg=msg, code=RET.FORBIDDEN.code)
        return codes

    def _admin_override(self) -> bool:
        """超级管理员可跨阶段执行非审批类业务操作；审批资格另行校验。"""
        return has_admin_privilege(self.auth)

    async def _assert_review_dept_scope(self, dept_id: int, period_id: int, msg: str) -> None:
        """非全局角色（分管 EMT 等）只能操作本人数据范围内的部门。

        仅校验角色码是不够的：任一 EMT 都能改到其他 EMT 分管的部门，属于跨部门越权。
        """
        if self._admin_override():
            return
        scope = await self._scope_dept_ids(period_id=period_id)
        if scope is not None and dept_id not in scope:
            raise CustomException(msg=msg, code=RET.FORBIDDEN.code)

    async def _scope_dept_ids(self, module: str | None = None, period_id: int | None = None) -> list[int] | None:
        """当前用户可访问的部门集合（None=全部）。

        统一走 `org/scope.py`，本服务不再另拼部门集合：此前这里额外并入本人在
        `biz_user_role_dept` 的**全部**行且不分角色，会把 data_provider 等按「本人负责」
        取数的角色的部门授予放大成评审可见范围，也绕开了周期映射。EMT 的管辖范围
        解析器已按 role_id 精确覆盖，无需在此补。
        """
        return await resolve_scope_dept_ids(self.auth, self.db, module, period_id)

    async def _assert_self_eval_write(self, dept_id: int, period_id: int) -> set[str]:
        """自评写权限：被考核人 / 编制人 / 运营 / 财务 / 人力BP / 管理员。

        返回当前身份角色码，供调用方进一步按指标类型裁剪（财务只写财务指标、
        人力BP 只写团队管理指标）；部门范围仍由统一解析器决定。
        """
        codes = await roles_for_department(self.auth, self.db, dept_id, period_id, "self_evaluation")
        if not (has_admin_privilege(self.auth) or codes & {
            ROLE_DEPT_HEAD, ROLE_EDITOR, ROLE_PRESIDENT_OFFICE_OPS, ROLE_FINANCE, ROLE_HRBP,
        }):
            raise CustomException(msg="无权限操作该部门的自评", code=RET.FORBIDDEN.code)
        if not await self._evaluation_launched(dept_id, period_id):
            raise CustomException(
                msg="该部门本期考核尚未发起，请先在合约总表发起考核", code=RET.FORBIDDEN.code
            )
        return codes

    async def _assert_dept_head(self, dept_id: int, period_id: int) -> None:
        if not await self._can_submit_self_eval(dept_id, period_id):
            raise CustomException(msg="仅被考核人本人可以提交自评", code=RET.FORBIDDEN.code)

    async def _can_submit_self_eval(self, dept_id: int, period_id: int) -> bool:
        """提交由被考核人/乙方办理（1210 评审：运营/管理员只能保存草稿）。"""
        if not await self._evaluation_launched(dept_id, period_id):
            return False
        codes = await roles_for_department(self.auth, self.db, dept_id, period_id, "self_evaluation")
        return ROLE_DEPT_HEAD in codes

    async def _signed_contract(self, dept_id: int, period_id: int) -> ContractModel | None:
        """取该部门本周期最新一份双签合约。"""
        return (
            await self.db.execute(
                select(ContractModel)
                .where(
                    ContractModel.dept_id == dept_id,
                    ContractModel.period_id == period_id,
                    ContractModel.is_deleted.is_(False),  # noqa: E712
                    ContractModel.sign_status == "both_signed",
                )
                .order_by(ContractModel.id.desc())
                .limit(1)
            )
        ).scalars().first()

    async def _evaluation_launched(self, dept_id: int, period_id: int) -> bool:
        """该部门本期是否已由运营/管理员「发起考核」（合约总表）。"""
        contract = await self._signed_contract(dept_id, period_id)
        return contract is not None and contract.evaluation_launched_at is not None

    async def _self_eval_record(self, period_id: int, dept_id: int, *, create: bool = False) -> SelfEvalRecordModel | None:
        """取自评主记录；按需创建（保存/上传时）。"""
        row = (
            await self.db.execute(
                select(SelfEvalRecordModel).where(
                    SelfEvalRecordModel.period_id == period_id,
                    SelfEvalRecordModel.dept_id == dept_id,
                    SelfEvalRecordModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().first()
        if row is None and create:
            contract = await self._signed_contract(dept_id, period_id)
            row = SelfEvalRecordModel(
                period_id=period_id,
                dept_id=dept_id,
                contract_id=contract.id if contract is not None else None,
                status="self_evaluating",
                created_id=self._user_id,
                updated_id=self._user_id,
            )
            self.db.add(row)
            await self.db.flush()
        return row

    @staticmethod
    def _self_eval_record_status(contract: ContractModel | None, record: SelfEvalRecordModel | None) -> str:
        """整体状态：合约未发起=locked，归档=archived，否则以主记录为准。"""
        if contract is None or contract.evaluation_launched_at is None:
            return "locked"
        if contract.archived_at is not None:
            return "archived"
        return (record.status if record is not None else None) or "self_evaluating"

    @staticmethod
    def _self_eval_status_label(status: str) -> str:
        return {
            "locked": "未发起考核锁定",
            "self_evaluating": "并行自评中",
            "submitted": "已提交初审",
            "rejected": "初审驳回待修改",
            "archived": "历史已归档",
        }.get(status, status)

    async def _self_eval_role_context(self, dept_id: int, period_id: int) -> dict[str, Any]:
        """自评页的角色上下文：可见/可写指标类型、可保存/提交、可上传维度。"""
        codes = await roles_for_department(self.auth, self.db, dept_id, period_id, "self_evaluation")
        admin = has_admin_privilege(self.auth)
        full = admin or bool(codes & FULL_INDEX_WRITE_ROLES)
        restricted = codes & {ROLE_FINANCE, ROLE_HRBP}
        visible_types = None
        if not full and restricted:
            visible_types = frozenset().union(*(RESTRICTED_INDEX_WRITE_ROLES[code] for code in restricted))
        upload_types: list[str] = []
        if ROLE_FINANCE in codes:
            upload_types.append("finance")
        if ROLE_HRBP in codes:
            upload_types.append("hrbp")
        if ROLE_EDITOR in codes:
            upload_types.append("assistant")
        return {
            "codes": codes,
            "is_admin": admin,
            "visible_types": visible_types,
            "write_types": None if full else writable_index_types(codes),
            "can_save": admin or full or bool(codes & {ROLE_FINANCE, ROLE_HRBP}),
            "can_submit": bool(codes & {ROLE_DEPT_HEAD}),
            "upload_types": upload_types,
        }

    @staticmethod
    def _self_eval_item_types(upload_type: str) -> frozenset[str]:
        if upload_type == "finance":
            return frozenset({INDEX_TYPE_FINANCE})
        if upload_type == "hrbp":
            return frozenset(TEAM_INDEX_TYPES)
        return frozenset({"业务指标", "战略指标"})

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
        if period is not None and not await period_accessible(self.auth, self.db, period.id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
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
        dept_options = [
            ReviewDeptOptionSchema(
                id=dept.id,
                name=dept.name,
                dept_type=(profile.dept_type if profile else ""),
                head_name=(profile.head_name if profile else ""),
            )
            for dept, profile in depts
        ]
        return periods, dept_options

    # ==================== 1. 指标自评 ====================

    async def _contract_targets(self, dept_id: int, period_id: int) -> list[ContractTargetModel]:
        """取双方签署完成合约的指标，签约后只读冻结快照。

        自评 / 评分必须在合约生效后进行：只认 `sign_status=both_signed`，并优先读取
        `biz_contract_version` 最新快照（历史版本只追加不修改），避免继续依赖可变的实时
        目标行。快照上线前签约的历史合约没有版本行，回落实时目标行，由
        `scripts.backfill_contract_versions` 逐步补齐。
        """
        contracts = (
            await self.db.execute(
                select(ContractModel)
                .where(
                    ContractModel.dept_id == dept_id,
                    ContractModel.period_id == period_id,
                    ContractModel.is_deleted.is_(False),  # noqa: E712
                    ContractModel.sign_status == "both_signed",
                )
                .order_by(ContractModel.id)
            )
        ).scalars().all()
        if not contracts:
            return []
        contract_ids = [contract.id for contract in contracts]
        versions = (
            await self.db.execute(
                select(ContractVersionModel)
                .where(
                    ContractVersionModel.contract_id.in_(contract_ids),
                    ContractVersionModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(ContractVersionModel.contract_id.asc(), ContractVersionModel.version_no.desc())
            )
        ).scalars().all()
        latest: dict[int, ContractVersionModel] = {}
        for version in versions:
            latest.setdefault(version.contract_id, version)
        rows: list[ContractTargetModel] = []
        for contract in contracts:
            version = latest.get(contract.id)
            if version is not None:
                rows.extend(self._snapshot_targets(contract.id, version.snapshot))
        fallback_ids = [contract.id for contract in contracts if contract.id not in latest]
        if fallback_ids:
            live = (
                await self.db.execute(
                    select(ContractTargetModel).where(
                        ContractTargetModel.contract_id.in_(fallback_ids),
                        ContractTargetModel.is_deleted.is_(False),  # noqa: E712
                        ContractTargetModel.index_name.is_not(None),
                        ContractTargetModel.index_name != "",
                    )
                )
            ).scalars().all()
            rows.extend(live)
        rows.sort(key=lambda row: (row.seq or 0, row.id or 0))
        return [row for row in rows if (row.index_name or "").strip()]

    @staticmethod
    def _snapshot_targets(contract_id: int, snapshot: dict[str, Any]) -> list[ContractTargetModel]:
        """把冻结快照还原成只读目标行；保留签约时的 id/uuid 供自评关联。"""
        rows: list[ContractTargetModel] = []
        for item in snapshot.get("targets") or []:
            if not isinstance(item, dict) or not (item.get("index_name") or "").strip():
                continue
            weight = item.get("weight")
            cap_score = item.get("cap_score")
            rows.append(
                ContractTargetModel(
                    id=item.get("id"),
                    uuid=item.get("uuid"),
                    contract_id=contract_id,
                    seq=item.get("seq") or 0,
                    source=item.get("source") or "manual",
                    strategy_name=item.get("strategy_name"),
                    index_name=item.get("index_name"),
                    index_type=item.get("index_type"),
                    attribute=item.get("attribute") or ATTRIBUTE_WEIGHT,
                    measure_dimension=item.get("measure_dimension"),
                    annual_target=item.get("annual_target"),
                    weight=Decimal(str(weight)) if weight not in (None, "") else None,
                    cap_score=Decimal(str(cap_score)) if cap_score not in (None, "") else None,
                    strategy_level2_id=item.get("strategy_level2_id"),
                    index_library_uuid=item.get("index_library_uuid"),
                    index_snapshot=item.get("index_snapshot"),
                )
            )
        return rows

    async def _score_review_details(
        self, period_id: int, dept_id: int
    ) -> tuple[dict[int, ScoreIndicatorDetailSchema], dict[str, ScoreIndicatorDetailSchema]]:
        """取本部门得分评审的逐项明细；初审与校准共用同一事实来源。"""
        row = (
            await self.db.execute(
                select(ScoreReviewModel).where(
                    ScoreReviewModel.period_id == period_id,
                    ScoreReviewModel.dept_id == dept_id,
                    ScoreReviewModel.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        if row is None or not _has_initial_scores(row):
            return {}, {}
        details = _parse_indicator_details(row.indicator_details)
        by_target = {detail.target_id: detail for detail in details if detail.target_id}
        by_name = {detail.name: detail for detail in details if detail.name}
        return by_target, by_name

    async def _self_eval_evidence(
        self, period: PeriodModel, dept_id: int
    ) -> tuple[dict[str, list], dict[str, list], str]:
        """调用 P6 `data-collection-evidence/v1`，按指标 UUID/名称建立证据索引。

        证据访问仍受数据合集部门范围约束；当前身份无该部门范围时返回空证据，不阻断自评页。
        """
        scope = await self._scope_dept_ids(module=MODULE_DATA_COLLECTION, period_id=period.id)
        if scope is not None and dept_id not in scope:
            return {}, {}, "data-collection-evidence/v1"
        try:
            result = await DataDemandService(self.auth, self.db).evidence(
                period_code=period.period_code, dept_id=dept_id
            )
        except CustomException as exc:
            if exc.code == RET.FORBIDDEN.code:
                return {}, {}, "data-collection-evidence/v1"
            raise
        dc_levels = await effective_field_permissions(self.db, self.auth, OBJECT_DATA_COLLECTION)
        by_uuid: dict[str, list] = {}
        by_name: dict[str, list] = {}
        for evidence in result.items:
            masked = mask_hidden_fields(evidence, dc_levels, EVIDENCE_FIELDS)
            for ref in evidence.supporting_indexes:
                if ref.index_uuid:
                    by_uuid.setdefault(ref.index_uuid, []).append(masked)
                if ref.index_name:
                    by_name.setdefault(ref.index_name, []).append(masked)
        return by_uuid, by_name, result.contract_version

    def _apply_self_eval_review(
        self,
        items: list[SelfEvalOutSchema],
        details: tuple[dict[int, ScoreIndicatorDetailSchema], dict[str, ScoreIndicatorDetailSchema]],
        evidence: tuple[dict[str, list], dict[str, list], str],
    ) -> str:
        """把初审/校准结果与 P6 证据贴到自评行，未评审的指标保持空值。"""
        by_target, by_name = details
        by_uuid, name_evidence, contract_version = evidence
        for item in items:
            detail = by_target.get(item.contract_target_id) if item.contract_target_id else None
            if detail is None:
                detail = by_name.get(item.index_name)
            if detail is not None:
                item.review_score = detail.base_score
                item.review_adjust_score = detail.adjust_score
                item.review_final_score = quantize(detail.base_score + detail.adjust_score)
                item.review_weighted_score = quantize(item.review_final_score * item.weight / HUNDRED)
                item.review_comment = detail.adjust_reason or ""
                item.review_initial_comment = detail.initial_comment or ""
            item.evidence = (
                by_uuid.get(item.index_library_uuid or "", [])
                or name_evidence.get(item.index_name, [])
            )
        return contract_version

    async def list_self_eval(self, period_code: str | None, dept_id: int | None) -> SelfEvalListOutSchema:
        """自评列表（按指标类别分组）。未指定部门时优先选择已发起考核的可访问部门。

        已保存的自评行优先；合约里存在但尚未保存的指标以 `status='draft'` 占位返回。
        """
        period = await self._get_period(period_code, required=False)
        if period is None:
            return SelfEvalListOutSchema()

        depts = await self._business_depts()
        scope = await self._scope_dept_ids(module="self_evaluation", period_id=period.id)
        if scope is not None:
            depts = [(dept, profile) for dept, profile in depts if dept.id in scope]
        if dept_id is not None:
            depts = [(dept, profile) for dept, profile in depts if dept.id == dept_id]
            if not depts:
                raise CustomException(msg="无权查看该部门的自评", code=RET.FORBIDDEN.code)
        if not depts:
            return SelfEvalListOutSchema()
        target_dept = depts[0][0]
        if dept_id is None and len(depts) > 1:
            launched = set(await self.db.scalars(
                select(ContractModel.dept_id).where(
                    ContractModel.period_id == period.id,
                    ContractModel.dept_id.in_([dept.id for dept, _ in depts]),
                    ContractModel.sign_status == "both_signed",
                    ContractModel.evaluation_launched_at.is_not(None),
                    ContractModel.archived_at.is_(None),
                    ContractModel.is_deleted.is_(False),
                )
            ))
            target_dept = next((dept for dept, _ in depts if dept.id in launched), target_dept)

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
        # 稳定 ID 优先；迁移来的旧行可能没有 target_id，按名称兜底匹配一次。
        by_target = {row.contract_target_id: row for row in rows if row.contract_target_id}
        by_name = {row.index_name: row for row in rows if not row.contract_target_id}

        items: list[SelfEvalOutSchema] = []
        used_ids: set[int] = set()
        for target in await self._contract_targets(target_dept.id, period.id):
            row = by_target.get(target.id)
            if row is None and target.index_name:
                row = by_name.pop(target.index_name, None)
            index_code = (target.index_snapshot or {}).get("code") or target.index_library_uuid or ""
            if row is not None:
                used_ids.add(row.id)
                item = SelfEvalOutSchema.model_validate(row)
                item.contract_target_id = target.id
                item.index_code = index_code
                item.index_category = target.index_type or row.index_category
                item.attribute = target.attribute or ATTRIBUTE_WEIGHT
                item.annual_target = target.annual_target or item.annual_target
                item.weight = target.weight if target.weight is not None else item.weight
                item.cap_score = target.cap_score
                items.append(item)
                continue
            items.append(
                SelfEvalOutSchema(
                    period_id=period.id,
                    dept_id=target_dept.id,
                    dept_name=target_dept.name,
                    contract_target_id=target.id,
                    index_library_uuid=target.index_library_uuid,
                    index_code=index_code,
                    index_name=target.index_name or "",
                    index_category=target.index_type or "",
                    attribute=target.attribute or ATTRIBUTE_WEIGHT,
                    annual_target=target.annual_target or "",
                    weight=target.weight or ZERO,
                    cap_score=target.cap_score,
                    sort_order=target.seq,
                    status="draft",
                )
            )
        # 合约里已删除、但历史上已保存的自评行仍要展示（不能被静默吞掉）
        for row in rows:
            if row.id in used_ids:
                continue
            item = SelfEvalOutSchema.model_validate(row)
            item.index_code = item.index_code or row.index_library_uuid or ""
            item.attribute = item.attribute or ATTRIBUTE_WEIGHT
            items.append(item)

        contract = await self._signed_contract(target_dept.id, period.id)
        record = await self._self_eval_record(period.id, target_dept.id)
        overall_status = self._self_eval_record_status(contract, record)
        role_ctx = await self._self_eval_role_context(target_dept.id, period.id)
        if not has_admin_privilege(self.auth) and not (
            role_ctx["codes"]
            & {
                ROLE_DEPT_HEAD,
                ROLE_EDITOR,
                ROLE_FINANCE,
                ROLE_HRBP,
                ROLE_PRESIDENT_OFFICE_OPS,
                ROLE_CEO,
                ROLE_COO,
                ROLE_EMT,
                ROLE_CONTRACT_PARTY_A,
            }
        ):
            raise CustomException(msg="当前身份无权查看完成情况录入", code=RET.FORBIDDEN.code)
        editable_status = overall_status in {"self_evaluating", "rejected"}

        def progress_count(categories: frozenset[str]) -> tuple[int, int]:
            rows_in_category = [item for item in items if (item.index_category or "") in categories]
            return len(rows_in_category), sum(1 for item in rows_in_category if (item.actual_value or "").strip())

        finance_total, finance_completed = progress_count(frozenset({INDEX_TYPE_FINANCE}))
        team_total, team_completed = progress_count(frozenset(TEAM_INDEX_TYPES))
        business_total, business_completed = progress_count(frozenset({"业务指标", "战略指标"}))
        progress = SelfEvalProgressSchema(
            finance_total=finance_total,
            finance_completed=finance_completed,
            team_total=team_total,
            team_completed=team_completed,
            business_total=business_total,
            business_completed=business_completed,
        )
        visible_types = role_ctx["visible_types"]
        if visible_types is not None:
            items = [item for item in items if (item.index_category or "") in visible_types]

        target_auth = await department_authorization(
            self.auth, self.db, target_dept.id, period.id, "self_evaluation"
        )
        levels = await effective_field_permissions(self.db, target_auth, OBJECT_SELF_EVALUATION)
        score_levels = await effective_field_permissions(self.db, target_auth, OBJECT_SCORE_REVIEW)
        details = await self._score_review_details(period.id, target_dept.id)
        evidence = await self._self_eval_evidence(period, target_dept.id) if items else ({}, {}, "data-collection-evidence/v1")
        evidence_version = self._apply_self_eval_review(items, details, evidence)
        write_types = role_ctx["write_types"]
        groups: dict[str, list[SelfEvalOutSchema]] = {}
        for item in items:
            masked = mask_hidden_fields(item, levels, SELF_EVAL_FIELDS)
            groups.setdefault(item.index_category or "未分类", []).append(
                mask_hidden_fields(masked, score_levels, SELF_EVAL_REVIEW_FIELDS)
            )
        return SelfEvalListOutSchema(
            dept_id=target_dept.id,
            dept_name=target_dept.name,
            period_code=period.period_code,
            record_id=record.id if record is not None else None,
            overall_status=overall_status,
            contract_no=(contract.uuid or f"HT-{contract.id}") if contract is not None else "",
            contract_status=self._self_eval_status_label(overall_status),
            party_b_name=(contract.party_b_name or contract.owner_name) if contract is not None else "",
            emt_name=contract.emt_name if contract is not None else "",
            finance_uploaded=bool(record and record.finance_uploaded),
            hrbp_uploaded=bool(record and record.hrbp_uploaded),
            assistant_uploaded=bool(record and record.assistant_uploaded),
            can_save=role_ctx["can_save"] and editable_status,
            can_submit=role_ctx["can_submit"] and editable_status,
            role_codes=sorted(role_ctx["codes"]),
            is_admin=bool(role_ctx["is_admin"]),
            upload_types=list(role_ctx["upload_types"]) if editable_status else [],
            index_write_types=sorted(write_types) if write_types is not None else None,
            visible_types=sorted(visible_types) if visible_types is not None else None,
            evaluation_launched=contract is not None and contract.evaluation_launched_at is not None,
            evidence_contract_version=evidence_version,
            progress=progress,
            groups=[SelfEvalGroupSchema(category=category, items=group_items) for category, group_items in groups.items()],
        )

    @staticmethod
    def _assert_self_eval_untouched(*, row: SelfEvalModel | None, item) -> None:
        """受限角色回传非本角色指标类型时，只允许原样带回，任何改动都拒绝。"""
        if row is None:
            if (
                item.actual_value
                or item.progress_grade is not None
                or item.completion_description
                or item.next_quarter_plan
                or item.attachments
            ):
                raise CustomException(msg="当前身份不能修改其他类型指标", code=RET.FORBIDDEN.code)
            return
        if item.progress_grade is not None and item.progress_grade != row.progress_grade:
            raise CustomException(msg="当前身份不能修改其他类型指标的完成进度", code=RET.FORBIDDEN.code)
        for field in ("actual_value", "completion_description", "next_quarter_plan"):
            if field not in item.model_fields_set:
                continue
            value = getattr(item, field)
            if field == "actual_value" and value is None:
                continue
            if value != getattr(row, field):
                raise CustomException(msg="当前身份不能修改其他类型指标的完成情况", code=RET.FORBIDDEN.code)
        if "attachments" in item.model_fields_set and item.attachments is not None:
            if [ref.model_dump(mode="json") for ref in item.attachments] != (row.attachments or []):
                raise CustomException(msg="当前身份不能修改其他类型指标的附件", code=RET.FORBIDDEN.code)

    async def _save_self_eval(self, data) -> int:
        """逐行 upsert 自评可写字段；非 draft/rejected 行按妙搭行为跳过。"""
        period = await self._get_period(data.period_code)
        assert period is not None
        codes = await self._assert_self_eval_write(data.dept_id, period.id)
        contract = await self._signed_contract(data.dept_id, period.id)
        record = await self._self_eval_record(period.id, data.dept_id, create=True)
        overall_status = self._self_eval_record_status(contract, record)
        if overall_status not in {"self_evaluating", "rejected"}:
            raise CustomException(msg=f"当前状态为「{self._self_eval_status_label(overall_status)}」，不可编辑", code=RET.CONFLICT.code)
        if record is not None and record.status == "locked":
            record.status = "self_evaluating"
        target_auth = await department_authorization(
            self.auth, self.db, data.dept_id, period.id, "self_evaluation"
        )
        levels = await effective_field_permissions(self.db, target_auth, OBJECT_SELF_EVALUATION)
        # 财务只写财务指标、人力BP 只写团队管理指标；其他类型必须原样保留。
        write_types = None if has_admin_privilege(self.auth) else writable_index_types(codes)
        dept, _profile = await self._get_business_dept(data.dept_id)

        rows = (
            await self.db.execute(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id == dept.id,
                    SelfEvalModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        by_target = {row.contract_target_id: row for row in rows if row.contract_target_id}
        by_name = {row.index_name: row for row in rows if not row.contract_target_id}
        targets = await self._contract_targets(dept.id, period.id)
        target_by_id = {target.id: target for target in targets}
        target_by_name = {target.index_name: target for target in targets if target.index_name}
        missing = [
            item.contract_target_id or item.index_name
            for item in data.items
            if not (item.contract_target_id and item.contract_target_id in target_by_id)
            and not (item.index_name and item.index_name in target_by_name)
        ]
        if missing:
            raise CustomException(msg=f"指标不存在或不属于该部门：{'、'.join(str(m) for m in missing)}", code=RET.NOT_FOUND.code)

        saved = 0
        changed_types: set[str] = set()
        for item in data.items:
            target = target_by_id.get(item.contract_target_id) if item.contract_target_id else None
            if target is None:
                target = target_by_name[item.index_name]
            row = by_target.get(target.id) or by_name.get(target.index_name or "")
            if write_types is not None and (target.index_type or "") not in write_types:
                self._assert_self_eval_untouched(row=row, item=item)
                continue
            if row is None:
                # 首次保存：按合约目标快照落库（方案 §7.3「评价记录自带指标快照」）
                row = SelfEvalModel(
                    period_id=period.id,
                    dept_id=dept.id,
                    dept_name=dept.name,
                    contract_target_id=target.id,
                    index_library_uuid=target.index_library_uuid,
                    index_name=target.index_name or "",
                    index_category=target.index_type or "",
                    annual_target=target.annual_target or "",
                    weight=target.weight or ZERO,
                    cap_score=target.cap_score,
                    sort_order=target.seq,
                    status="draft",
                    created_id=self._user_id,
                    updated_id=self._user_id,
                )
                self.db.add(row)
                by_target[target.id] = row
            if row.status not in SELF_EVAL_EDITABLE_STATUSES:
                continue
            # 合约快照在签约后冻结；草稿阶段允许随目标微调同步，避免权重/上限停在旧值
            row.contract_target_id = target.id
            row.index_library_uuid = target.index_library_uuid
            row.index_name = target.index_name or row.index_name
            row.index_category = target.index_type or row.index_category
            row.annual_target = target.annual_target or row.annual_target
            row.weight = target.weight if target.weight is not None else row.weight
            row.cap_score = target.cap_score
            changed = set()
            if item.actual_value is not None and item.actual_value != row.actual_value:
                changed.add("actualValue")
            if item.progress_grade is not None and item.progress_grade != row.progress_grade:
                changed.add("progressGrade")
            note_fields = {"completion_description", "next_quarter_plan"} & item.model_fields_set
            if any(getattr(item, field) != getattr(row, field) for field in note_fields):
                changed.add("selfEvalDesc")
            attachment_payload = None
            if "attachments" in item.model_fields_set:
                attachment_payload = [ref.model_dump(mode="json") for ref in (item.attachments or [])]
                if attachment_payload != (row.attachments or []):
                    changed.add("attachments")
            assert_editable_fields(levels, changed)
            if item.actual_value is not None:
                row.actual_value = item.actual_value
            if item.progress_grade is not None:
                row.progress_grade = item.progress_grade
                row.self_score = quantize(progress_grade_score(item.progress_grade))
            for field in note_fields:
                setattr(row, field, getattr(item, field))
            if attachment_payload is not None:
                row.attachments = attachment_payload
            row.updated_id = self._user_id
            saved += 1
            if changed:
                changed_types.add(target.index_type or "")
        if record is not None and changed_types:
            if INDEX_TYPE_FINANCE in changed_types:
                record.finance_uploaded = False
            if changed_types & set(TEAM_INDEX_TYPES):
                record.hrbp_uploaded = False
            if changed_types & {"业务指标", "战略指标"}:
                record.assistant_uploaded = False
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

    async def upload_self_eval_attachment(
        self, period_code: str, dept_id: int, contract_target_id: int, file: UploadFile
    ) -> SelfEvalAttachmentSchema:
        """只允许为当前身份可编辑的签约指标上传佐证，保存自评时再绑定引用。"""
        period = await self._get_period(period_code)
        assert period is not None
        codes = await self._assert_self_eval_write(dept_id, period.id)
        contract = await self._signed_contract(dept_id, period.id)
        record = await self._self_eval_record(period.id, dept_id)
        if self._self_eval_record_status(contract, record) not in {"self_evaluating", "rejected"}:
            raise CustomException(msg="当前自评状态不可上传佐证", code=RET.CONFLICT.code)
        targets = await self._contract_targets(dept_id, period.id)
        target = next((item for item in targets if item.id == contract_target_id), None)
        if target is None:
            raise CustomException(msg="指标不存在或不属于该部门", code=RET.NOT_FOUND.code)
        types = None if has_admin_privilege(self.auth) else writable_index_types(codes)
        if types is not None and target.index_type not in types:
            raise CustomException(msg="无权限上传该指标佐证", code=RET.FORBIDDEN.code)
        auth = await department_authorization(self.auth, self.db, dept_id, period.id, "self_evaluation")
        levels = await effective_field_permissions(self.db, auth, OBJECT_SELF_EVALUATION)
        assert_editable_fields(levels, {"attachments"})
        status = await self.db.scalar(
            select(SelfEvalModel.status).where(
                SelfEvalModel.period_id == period.id,
                SelfEvalModel.dept_id == dept_id,
                SelfEvalModel.contract_target_id == contract_target_id,
                SelfEvalModel.is_deleted.is_(False),
            )
        )
        if status is not None and status not in SELF_EVAL_EDITABLE_STATUSES:
            raise CustomException(msg="该指标已提交，不可上传佐证", code=RET.CONFLICT.code)
        uploaded = await FileService.upload_service(base_url=settings.ROOT_PATH.rstrip("/") + "/", file=file)
        return SelfEvalAttachmentSchema(
            name=uploaded.origin_name or "", url=uploaded.file_url or "", size=file.size, type=file.content_type,
        )

    async def upload_self_eval(self, data: SelfEvalUploadSchema) -> dict[str, int]:
        """上传：保存当前填报并按角色标记财务/人力BP/辅助编辑维度已上传。"""
        period = await self._get_period(data.period_code)
        assert period is not None
        codes = await self._assert_self_eval_write(data.dept_id, period.id)
        record = await self._self_eval_record(period.id, data.dept_id, create=True)
        overall_status = self._self_eval_record_status(await self._signed_contract(data.dept_id, period.id), record)
        if overall_status not in {"self_evaluating", "rejected"}:
            raise CustomException(msg=f"当前状态为「{self._self_eval_status_label(overall_status)}」，不可上传", code=RET.CONFLICT.code)
        allowed = {
            "finance": ROLE_FINANCE,
            "hrbp": ROLE_HRBP,
            "assistant": ROLE_EDITOR,
        }[data.upload_type]
        if allowed not in codes:
            raise CustomException(msg="当前身份不能执行该上传", code=RET.FORBIDDEN.code)
        await self._save_self_eval(data)
        dept, _profile = await self._get_business_dept(data.dept_id)
        types = self._self_eval_item_types(data.upload_type)
        rows = [
            row
            for row in (
                await self.db.execute(
                    select(SelfEvalModel).where(
                        SelfEvalModel.period_id == period.id,
                        SelfEvalModel.dept_id == dept.id,
                        SelfEvalModel.is_deleted.is_(False),  # noqa: E712
                    )
                )
            ).scalars().all()
            if (row.index_category or "") in types
        ]
        if not rows:
            raise CustomException(msg="本部门没有对应类型的指标", code=RET.PARAMERR.code)
        missing = [
            row.index_name
            for row in rows
            if not (row.actual_value or "").strip() or (not (row.completion_description or "").strip() and not (row.attachments or []))
        ]
        if missing:
            raise CustomException(msg=f"请先完成对应指标的实际完成情况与佐证材料：{'、'.join(missing)}", code=RET.PARAMERR.code)
        if record is not None:
            setattr(record, f"{data.upload_type}_uploaded", True)
            record.updated_id = self._user_id
            if record.status == "locked":
                record.status = "self_evaluating"
        await self.db.flush()
        label = {"finance": "财务指标", "hrbp": "团队管理指标", "assistant": "业务/战略指标"}[data.upload_type]
        await self._audit(
            AUDIT_TYPE_SUBMIT,
            AUDIT_MODULE_REVIEW,
            "self_eval",
            dept.id,
            f"{dept.name}-{period.period_code} {label}上传",
            f"上传 {len(rows)} 条{label}",
            after_data={"upload_type": data.upload_type, "uploaded_count": len(rows)},
        )
        return {"uploaded_count": len(rows)}

    async def submit_self_eval(self, data) -> dict[str, int]:
        """提交自评：校验完成情况说明非空，状态置 submitted。"""
        period = await self._get_period(data.period_code)
        assert period is not None
        await self._assert_dept_head(data.dept_id, period.id)
        await self._save_self_eval(data)
        dept, _profile = await self._get_business_dept(data.dept_id)

        rows = [
            row
            for row in (
                await self.db.execute(
                    select(SelfEvalModel).where(
                        SelfEvalModel.period_id == period.id,
                        SelfEvalModel.dept_id == dept.id,
                        SelfEvalModel.is_deleted.is_(False),
                    )
                )
            ).scalars().all()
            if row.status in SELF_EVAL_EDITABLE_STATUSES
        ]
        if not rows:
            raise CustomException(msg="未找到可提交的自评记录", code=RET.NOT_FOUND.code)
        missing_completion = [
            row.index_name
            for row in rows
            if not (row.actual_value or "").strip() or (not (row.completion_description or "").strip() and not (row.attachments or []))
        ]
        if missing_completion:
            raise CustomException(
                msg=f"请先填写全部指标的实际完成情况与佐证材料：{'、'.join(missing_completion)}",
                code=RET.PARAMERR.code,
            )
        record = await self._self_eval_record(period.id, dept.id)
        row_types = {row.index_category or "" for row in rows}
        if INDEX_TYPE_FINANCE in row_types and not (record and record.finance_uploaded):
            raise CustomException(msg="财务指标尚未上传，不能提交初审", code=RET.PARAMERR.code)
        if row_types & set(TEAM_INDEX_TYPES) and not (record and record.hrbp_uploaded):
            raise CustomException(msg="团队管理指标尚未上传，不能提交初审", code=RET.PARAMERR.code)

        now = datetime.now(UTC)
        submitted = 0
        for row in rows:
            row.status = "submitted"
            row.submitted_at = now
            row.submit_count += 1
            row.reject_reason = None
            row.updated_id = self._user_id
            submitted += 1
        if record is not None:
            record.status = "submitted"
            record.submitted_by = self._user_id
            record.submitted_at = now
            record.reject_reason = None
            record.updated_id = self._user_id
        await self.db.flush()
        # 整批全部提交才发起初审流程：对照图 3.1.2「乙方提交审批 → 总裁办运营初审」
        if submitted:
            remaining = (
                await self.db.execute(
                    select(SelfEvalModel.id).where(
                        SelfEvalModel.period_id == period.id,
                        SelfEvalModel.dept_id == dept.id,
                        SelfEvalModel.status != "submitted",
                        SelfEvalModel.is_deleted.is_(False),  # noqa: E712
                    )
                )
            ).first()
            if remaining is None:
                # 初审记录与自评同事务生成；驳回重提会重置初审打分为待初审。
                await self._sync_audit_record(period, dept.id, rows, reset_scores=True)
                # 驳回后的重提沿用同一实例开新一轮；首次提交才创建实例。
                await ensure_review_instance(
                    self.db,
                    self.auth,
                    period_id=period.id,
                    dept_id=dept.id,
                    dept_name=dept.name,
                )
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

    async def self_eval_history(self, period_code: str, dept_id: int) -> list[SelfEvalHistorySchema]:
        """自评操作历史（草稿保存、提交、发起评审、初审通过/驳回）。

        复用业务审计（只追加），不另建历史表：审计行已带操作人、时间、前后状态与摘要，
        正是页面时间轴需要的最小事实集；查询按部门 + 周期编码收敛，避免跨周期串数据。
        """
        period = await self._get_period(period_code)
        assert period is not None
        dept, _profile = await self._get_business_dept(dept_id)
        scope = await self._scope_dept_ids(module="self_evaluation", period_id=period.id)
        if scope is not None and dept.id not in scope:
            raise CustomException(msg="无权查看该部门的自评历史", code=RET.FORBIDDEN.code)

        rows = (
            await self.db.execute(
                select(AuditLogModel)
                .where(
                    AuditLogModel.operation_module == AUDIT_MODULE_REVIEW,
                    AuditLogModel.target_type == "self_eval",
                    AuditLogModel.target_id == str(dept.id),
                    AuditLogModel.target_name.contains(period.period_code),
                )
                .order_by(AuditLogModel.operated_time.desc(), AuditLogModel.id.desc())
                .limit(100)
            )
        ).scalars().all()
        labels = {
            AUDIT_TYPE_UPDATE: ("save", "保存草稿"),
            AUDIT_TYPE_SUBMIT: ("submit", "提交自评"),
            AUDIT_TYPE_APPROVE: ("approve", "初审通过"),
            AUDIT_TYPE_REJECT: ("reject", "初审驳回"),
        }
        result: list[SelfEvalHistorySchema] = []
        for row in rows:
            after = row.after_data if isinstance(row.after_data, dict) else {}
            before = row.before_data if isinstance(row.before_data, dict) else {}
            action, action_label = labels.get(row.operation_type, (row.operation_type, row.operation_type))
            if row.operation_type == AUDIT_TYPE_SUBMIT and "发起评审" in (row.change_summary or ""):
                action, action_label = "launch", "发起评审"
            reason = after.get("reason")
            result.append(
                SelfEvalHistorySchema(
                    action=action,
                    action_label=action_label,
                    operator_id=row.operator_id,
                    operator_name=row.operator_name or "",
                    operated_time=row.operated_time,
                    summary=row.change_summary or "",
                    reason=str(reason) if reason else None,
                    before_status=before.get("status"),
                    after_status=after.get("status"),
                )
            )
        return result

    async def evaluation_result(self, period_code: str, dept_id: int | None = None) -> EvaluationResultSchema:
        """P8 稳定输出：`contract-evaluation/v1` 按部门返回自评、初审、校准与述职结果。

        只读一次性批量查询（自评/评审/述职/合约版本各一条 SQL），不逐指标回查；
        字段权限仍在输出前裁剪，P8 不接触本域表结构。
        """
        period = await self._get_period(period_code)
        assert period is not None
        depts = await self._business_depts()
        scope = await self._scope_dept_ids(period_id=period.id)
        if scope is not None:
            depts = [(dept, profile) for dept, profile in depts if dept.id in scope]
        if dept_id is not None:
            depts = [(dept, profile) for dept, profile in depts if dept.id == dept_id]
            if not depts:
                raise CustomException(msg="无权查看该部门的评价结果", code=RET.FORBIDDEN.code)
        return await self._build_evaluation_result(period, depts)

    async def _build_evaluation_result(
        self, period: PeriodModel, depts: list[tuple[DeptModel, DeptProfileModel | None]]
    ) -> EvaluationResultSchema:
        """对已确定范围的部门组装结果。外部查询先裁剪部门，内部排名需要全周期数据。"""
        if not depts:
            return EvaluationResultSchema(
                contract_version=EVALUATION_RESULT_CONTRACT_VERSION,
                period_id=period.id,
                period_code=period.period_code,
            )
        dept_ids = [dept.id for dept, _profile in depts]
        profiles = {dept.id: (dept, profile) for dept, profile in depts}

        self_rows = (
            await self.db.execute(
                select(SelfEvalModel)
                .where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id.in_(dept_ids),
                    SelfEvalModel.is_deleted.is_(False),
                )
                .order_by(SelfEvalModel.dept_id.asc(), SelfEvalModel.sort_order.asc(), SelfEvalModel.id.asc())
            )
        ).scalars().all()
        if not self_rows:
            return EvaluationResultSchema(
                contract_version=EVALUATION_RESULT_CONTRACT_VERSION,
                period_id=period.id,
                period_code=period.period_code,
            )

        contracts = (
            await self.db.execute(
                select(ContractModel).where(
                    ContractModel.period_id == period.id,
                    ContractModel.dept_id.in_(dept_ids),
                    ContractModel.sign_status == "both_signed",
                    ContractModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        contract_by_dept = {contract.dept_id: contract for contract in contracts}
        versions = (
            await self.db.execute(
                select(ContractVersionModel)
                .where(
                    ContractVersionModel.contract_id.in_([contract.id for contract in contracts]),
                    ContractVersionModel.is_deleted.is_(False),
                )
                .order_by(ContractVersionModel.contract_id.asc(), ContractVersionModel.version_no.desc())
            )
        ).scalars().all() if contracts else []
        latest_version: dict[int, ContractVersionModel] = {}
        for version in versions:
            latest_version.setdefault(version.contract_id, version)

        score_rows = (
            await self.db.execute(
                select(ScoreReviewModel).where(
                    ScoreReviewModel.period_id == period.id,
                    ScoreReviewModel.dept_id.in_(dept_ids),
                    ScoreReviewModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        score_by_dept = {row.dept_id: row for row in score_rows}
        presentation_rows = (
            await self.db.execute(
                select(PresentationScoreModel).where(
                    PresentationScoreModel.period_id == period.id,
                    PresentationScoreModel.dept_id.in_(dept_ids),
                    PresentationScoreModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        presentation_by_dept = {row.dept_id: row for row in presentation_rows}

        reviewer_ids = {
            reviewer_id
            for row in score_rows
            for reviewer_id in (row.emt_reviewer_id, row.coo_reviewer_id)
            if reviewer_id
        }
        reviewer_names = (
            dict((await self.db.execute(select(UserModel.id, UserModel.name).where(UserModel.id.in_(reviewer_ids)))).all())
            if reviewer_ids else {}
        )

        self_levels = await effective_field_permissions(self.db, self.auth, OBJECT_SELF_EVALUATION)
        score_levels = await effective_field_permissions(self.db, self.auth, OBJECT_SCORE_REVIEW)
        grouped: dict[int, list[SelfEvalModel]] = {}
        for row in self_rows:
            grouped.setdefault(row.dept_id, []).append(row)

        result: list[EvaluationDeptResultSchema] = []
        for group_dept_id, rows in grouped.items():
            dept, profile = profiles[group_dept_id]
            contract = contract_by_dept.get(group_dept_id)
            version = latest_version.get(contract.id) if contract else None
            score_row = score_by_dept.get(group_dept_id)
            score_details = (
                _parse_indicator_details(score_row.indicator_details)
                if score_row is not None and _has_initial_scores(score_row) else []
            )
            details_by_target = {detail.target_id: detail for detail in score_details if detail.target_id}
            details_by_name = {detail.name: detail for detail in score_details if detail.name}
            items: list[EvaluationResultItemSchema] = []
            pairs: list[tuple[Decimal, Decimal]] = []
            initial_pairs: list[tuple[Decimal, Decimal]] = []
            no_team_pairs: list[tuple[Decimal, Decimal, str | None]] = []
            total_weight = ZERO
            for row in rows:
                total_weight += row.weight
                pairs.append((row.self_score, row.weight))
                detail = details_by_target.get(row.contract_target_id) if row.contract_target_id else None
                if detail is None:
                    detail = details_by_name.get(row.index_name)
                final_score = quantize(detail.base_score + detail.adjust_score) if detail else None
                if detail is not None:
                    initial_pairs.append((detail.base_score, row.weight))
                    no_team_pairs.append((detail.base_score, row.weight, row.index_category))
                item = EvaluationResultItemSchema(
                    contract_target_id=row.contract_target_id,
                    index_library_uuid=row.index_library_uuid,
                    index_name=row.index_name,
                    index_type=row.index_category,
                    annual_target=row.annual_target,
                    weight=row.weight,
                    cap_score=row.cap_score,
                    actual_value=row.actual_value,
                    progress_grade=row.progress_grade,
                    self_score=row.self_score,
                    completion_description=row.completion_description,
                    attachments=row.attachments or [],
                    next_quarter_plan=row.next_quarter_plan,
                    self_eval_status=row.status,
                    review_score=detail.base_score if detail else None,
                    review_adjust_score=detail.adjust_score if detail else None,
                    review_final_score=final_score,
                    review_weighted_score=quantize(final_score * row.weight / HUNDRED) if final_score is not None else None,
                    review_comment=detail.adjust_reason if detail else "",
                    review_initial_comment=detail.initial_comment if detail else "",
                )
                item = mask_hidden_fields(item, self_levels, SELF_EVAL_FIELDS)
                items.append(mask_hidden_fields(item, score_levels, SELF_EVAL_REVIEW_FIELDS))

            score_review = None
            if score_row is not None:
                score_review = EvaluationScoreReviewSchema(
                    id=score_row.id,
                    status=score_row.status,
                    review_stage=score_row.review_stage,
                    total_score=score_row.total_score,
                    no_team_score=score_row.no_team_score,
                    final_score=score_row.final_score,
                    emt_score=score_row.emt_score,
                    coo_score=score_row.coo_score,
                    emt_comment=score_row.emt_comment,
                    coo_comment=score_row.coo_comment,
                    emt_adjust=score_row.emt_adjust_value,
                    team_adjust=score_row.team_adjust_value,
                    ai_adjust=score_row.ai_adjust_value,
                    ceo_adjust=score_row.ceo_adjust_value,
                    adjustment_reason=score_row.adjustment_reason,
                    emt_reviewer_name=reviewer_names.get(score_row.emt_reviewer_id) if score_row.emt_reviewer_id else None,
                    coo_reviewer_name=reviewer_names.get(score_row.coo_reviewer_id) if score_row.coo_reviewer_id else None,
                    emt_reviewed_at=score_row.emt_reviewed_at,
                    coo_reviewed_at=score_row.coo_reviewed_at,
                )
                score_review = mask_hidden_fields(
                    score_review, score_levels,
                    {
                        "initialScore": ("total_score", "no_team_score"),
                        "finalScore": ("final_score", "emt_score", "coo_score", "emt_adjust", "team_adjust", "ai_adjust", "ceo_adjust"),
                        "reviewComment": ("emt_comment", "coo_comment", "adjustment_reason"),
                    },
                )
            presentation_row = presentation_by_dept.get(group_dept_id)
            presentation = (
                EvaluationPresentationSchema(
                    id=presentation_row.id,
                    status=presentation_row.status,
                    goal_trimmed_score=presentation_row.goal_trimmed_score,
                    team_trimmed_score=presentation_row.team_trimmed_score,
                    ai_trimmed_score=presentation_row.ai_trimmed_score,
                    final_score=presentation_row.final_score,
                    overall_comment=presentation_row.overall_comment,
                )
                if presentation_row is not None else None
            )
            submitted = [row.submitted_at for row in rows if row.submitted_at]
            updated = [row.updated_time for row in rows if row.updated_time]
            if score_row is not None:
                updated.append(score_row.updated_time)
            result.append(
                EvaluationDeptResultSchema(
                    dept_id=group_dept_id,
                    dept_name=rows[0].dept_name or dept.name,
                    head_id=(profile.head_id if profile else (contract.party_b_id if contract else None)),
                    head_name=(profile.head_name if profile else (contract.party_b_name if contract else "")),
                    org_type=(profile.dept_type if profile else (contract.dept_type if contract else "")),
                    contract=(
                        EvaluationContractVersionSchema(
                            contract_id=contract.id,
                            version_no=version.version_no,
                            version_type=version.version_type,
                            snapshot_origin=version.snapshot_origin,
                            signed_time=contract.signed_time,
                        )
                        if contract is not None and version is not None else None
                    ),
                    self_eval_status=max(
                        (row.status for row in rows),
                        key=lambda status: SELF_EVAL_STATUS_WEIGHT.get(status, 0),
                    ),
                    self_eval_submitted_at=_latest_time(submitted),
                    updated_at=_latest_time(updated),
                    items=items,
                    total_weight=quantize(total_weight),
                    self_weighted_score=quantize(calculate_normalized_total(pairs)),
                    initial_weighted_score=quantize(calculate_normalized_total(initial_pairs)),
                    no_team_score=quantize(calculate_no_team_total(no_team_pairs)),
                    final_score=quantize(
                        score_row.calibrated_score if score_row is not None and score_row.calibrated_score is not None else (score_row.final_score if score_row is not None else calculate_normalized_total(initial_pairs))
                    ),
                    score_review=score_review,
                    presentation=presentation,
                )
            )
        return EvaluationResultSchema(
            contract_version=EVALUATION_RESULT_CONTRACT_VERSION,
            period_id=period.id,
            period_code=period.period_code,
            depts=result,
        )

    # ==================== 2. 指标初评 ====================

    async def _sync_audit_record(self, period: PeriodModel, dept_id: int, rows: list[SelfEvalModel] | None = None, *, reset_scores: bool = False) -> ScoreReviewModel:
        """把自评行同步为初审记录（指标明细快照 + 初审基础分）。

        `biz_score_review` 同时承载初审与校准：旧 `status/review_stage` 继续供待办/P8，
        新页面读写 `audit_status/calibration_status`。初审通过前保持 `audit_status=pending`。
        """
        record = (
            await self.db.execute(
                select(ScoreReviewModel).where(
                    ScoreReviewModel.period_id == period.id,
                    ScoreReviewModel.dept_id == dept_id,
                    ScoreReviewModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().first()
        if rows is None:
            rows = (
                await self.db.execute(
                    select(SelfEvalModel)
                    .where(
                        SelfEvalModel.period_id == period.id,
                        SelfEvalModel.dept_id == dept_id,
                        SelfEvalModel.is_deleted.is_(False),  # noqa: E712
                        SelfEvalModel.status.in_(("submitted", "approved", "rejected")),
                    )
                    .order_by(SelfEvalModel.sort_order.asc(), SelfEvalModel.id.asc())
                )
            ).scalars().all()
        targets = {target.id: target for target in await self._contract_targets(dept_id, period.id)}
        existing: dict[int | str, ScoreIndicatorDetailSchema] = {}
        if record is not None:
            for detail in _parse_indicator_details(record.indicator_details):
                if detail.target_id:
                    existing[detail.target_id] = detail
                elif detail.name:
                    existing[detail.name] = detail
        details: list[ScoreIndicatorDetailSchema] = []
        for row in rows:
            target = targets.get(row.contract_target_id) if row.contract_target_id else None
            prev = existing.get(row.contract_target_id) if row.contract_target_id else None
            if prev is None:
                prev = existing.get(row.index_name)
            base_score = ZERO if reset_scores or prev is None else prev.base_score
            attribute = (target.attribute if target is not None else None) or ATTRIBUTE_WEIGHT
            detail = ScoreIndicatorDetailSchema(
                target_id=row.contract_target_id,
                index_code=((target.index_snapshot or {}).get("code") if target is not None else None) or (row.index_library_uuid or ""),
                name=row.index_name,
                type=row.index_category or (target.index_type if target is not None else ""),
                attribute=attribute,
                annual_target=(target.annual_target if target is not None and target.annual_target else row.annual_target) or "",
                actual_value=row.actual_value or "",
                self_comment=row.completion_description or "",
                attachments=[SelfEvalAttachmentSchema(**item) for item in (row.attachments or [])],
                weight=row.weight or ZERO,
                cap_score=row.cap_score,
                base_score=base_score,
                adjust_score=ZERO,
                adjust_reason="",
                initial_comment="" if reset_scores or prev is None else prev.initial_comment,
                calculated_score=_initial_item_score(base_score, row.weight or ZERO, attribute),
            )
            details.append(detail)
        if record is None:
            dept, _profile = await self._get_business_dept(dept_id)
            record = ScoreReviewModel(
                self_eval_id=rows[0].id if rows else None,
                period_id=period.id,
                dept_id=dept_id,
                dept_name=dept.name,
                status="pending_emt",
                review_stage="emt",
                audit_status="pending",
                calibration_status="pending_calibration",
                indicator_details=[],
                created_id=self._user_id,
                updated_id=self._user_id,
            )
            self.db.add(record)
        record.indicator_details = [item.model_dump(mode="json") for item in details]
        record.self_eval_id = rows[0].id if rows else record.self_eval_id
        record.total_score = quantize(sum((item.calculated_score or ZERO) for item in details))
        record.final_score = record.total_score
        record.no_team_score = calculate_no_team_total((item.base_score, item.weight, item.type) for item in details)
        if reset_scores or record.audit_status in (None, "", "pending", "rejected"):
            record.audit_status = "pending"
            record.status = "pending_emt"
            record.review_stage = "emt"
            record.adjustment_reason = None
            record.audit_comment = ""
            record.auditor_id = None
            record.audited_at = None
        await self.db.flush()
        return record

    async def _ensure_pending_audit_records(self, period: PeriodModel, scope: list[int] | None) -> None:
        """历史/刚提交的自评可能还没有初审记录，列表前补建。"""
        stmt = (
            select(SelfEvalModel.dept_id)
            .where(
                SelfEvalModel.period_id == period.id,
                SelfEvalModel.status == "submitted",
                SelfEvalModel.is_deleted.is_(False),  # noqa: E712
            )
            .distinct()
        )
        if scope is not None:
            stmt = stmt.where(SelfEvalModel.dept_id.in_(scope))
        dept_ids = set((await self.db.execute(stmt)).scalars().all())
        existing = set(
            (
                await self.db.execute(
                    select(ScoreReviewModel.dept_id).where(
                        ScoreReviewModel.period_id == period.id,
                        ScoreReviewModel.is_deleted.is_(False),  # noqa: E712
                    )
                )
            ).scalars().all()
        )
        for dept_id in dept_ids - existing:
            await self._sync_audit_record(period, dept_id)

    @staticmethod
    def _recover_self_eval(detail: ScoreIndicatorDetailSchema, row: SelfEvalModel | None) -> None:
        # 旧版初审打分会把自评字段清空。仅恢复已提交的同一指标，保留快照原值和评分。
        if row is None or row.status not in {"submitted", "approved"} or detail.actual_value:
            return
        detail.actual_value = row.actual_value or ""
        detail.annual_target = detail.annual_target or row.annual_target or ""
        detail.self_comment = detail.self_comment or row.completion_description or ""
        detail.index_code = detail.index_code or row.index_library_uuid or ""
        if not detail.attachments:
            detail.attachments = [SelfEvalAttachmentSchema.model_validate(ref) for ref in row.attachments or []]

    async def _audit_group(self, record: ScoreReviewModel, period: PeriodModel) -> InitialReviewGroupSchema:
        contract = await self._signed_contract(record.dept_id, period.id)
        auditor = await self.db.get(UserModel, record.auditor_id) if record.auditor_id else None
        self_rows = (
            await self.db.execute(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id == record.dept_id,
                    SelfEvalModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().all()
        self_by_target = {row.contract_target_id: row for row in self_rows if row.contract_target_id}
        self_by_name = {row.index_name: row for row in self_rows if row.contract_target_id is None}
        scored = _has_initial_scores(record)
        items: list[InitialReviewItemSchema] = []
        total_weight = ZERO
        for detail in _parse_indicator_details(record.indicator_details):
            row = self_by_target.get(detail.target_id) if detail.target_id else None
            if not detail.target_id:
                row = self_by_name.get(detail.name)
            self._recover_self_eval(detail, row)
            calculated = detail.calculated_score
            if calculated is None:
                calculated = _initial_item_score(detail.base_score, detail.weight, detail.attribute)
            items.append(
                InitialReviewItemSchema(
                    self_eval_id=row.id if row is not None else None,
                    contract_target_id=detail.target_id,
                    index_code=detail.index_code,
                    index_name=detail.name,
                    index_category=detail.type,
                    attribute=detail.attribute,
                    annual_target=detail.annual_target,
                    weight=detail.weight,
                    cap_score=detail.cap_score,
                    progress_grade=row.progress_grade if row is not None else "not_started",
                    self_score=row.self_score if row is not None else ZERO,
                    actual_value=detail.actual_value,
                    completion_description=detail.self_comment,
                    attachments=detail.attachments,
                    next_quarter_plan=row.next_quarter_plan if row is not None else "",
                    review_score=detail.base_score if scored else None,
                    review_weighted_score=calculated if scored else None,
                    review_note=detail.initial_comment,
                )
            )
            total_weight += detail.weight
        submit_times = [row.submitted_at for row in self_rows if row.submitted_at]
        return InitialReviewGroupSchema(
            audit_id=record.id,
            dept_id=record.dept_id,
            dept_name=record.dept_name,
            period_code=period.period_code,
            audit_status=record.audit_status,
            submit_time=max(submit_times).isoformat() if submit_times else None,
            contract_no=(contract.uuid or f"HT-{contract.id}") if contract is not None else "",
            party_b_name=(contract.party_b_name or contract.owner_name) if contract is not None else "",
            emt_name=contract.emt_name if contract is not None else "",
            auditor_name=(auditor.name or auditor.username) if auditor is not None else "",
            audited_at=record.audited_at.isoformat() if record.audited_at else None,
            audit_comment=record.audit_comment or "",
            pushed_to_calibration_at=record.pushed_to_calibration_at.isoformat() if record.pushed_to_calibration_at else None,
            items=items,
            weighted_score=record.final_score,
            no_team_score=record.no_team_score,
            total_weight=quantize(total_weight),
        )

    async def list_initial_review(
        self, period_code: str | None, status: str | None = None, keyword: str | None = None
    ) -> list[InitialReviewGroupSchema]:
        """初审列表：按部门返回待初审/已初审待提交/已驳回/已提交校准。"""
        await self._ensure_roles(
            frozenset({ROLE_PRESIDENT_OFFICE_OPS, ROLE_CEO, ROLE_COO}),
            msg="无权限查看经营合约初审",
        )
        period = await self._get_period(period_code, required=False)
        if period is None:
            return []
        scope = await self._scope_dept_ids(period_id=period.id)
        await self._ensure_pending_audit_records(period, scope)
        stmt = select(ScoreReviewModel).where(
            ScoreReviewModel.period_id == period.id,
            ScoreReviewModel.is_deleted.is_(False),  # noqa: E712
        )
        if scope is not None:
            stmt = stmt.where(ScoreReviewModel.dept_id.in_(scope))
        if status and status != "all":
            stmt = stmt.where(ScoreReviewModel.audit_status == status)
        if keyword:
            stmt = stmt.where(ScoreReviewModel.dept_name.ilike(f"%{keyword.strip()}%"))
        rows = (
            await self.db.execute(stmt.order_by(ScoreReviewModel.dept_id.asc()))
        ).scalars().all()
        return [await self._audit_group(row, period) for row in rows]

    async def initial_review_stats(self, period_code: str | None) -> InitialReviewStatsSchema:
        await self._ensure_roles(
            frozenset({ROLE_PRESIDENT_OFFICE_OPS, ROLE_CEO, ROLE_COO}),
            msg="无权限查看经营合约初审",
        )
        period = await self._get_period(period_code, required=False)
        if period is None:
            return InitialReviewStatsSchema()
        scope = await self._scope_dept_ids(period_id=period.id)
        await self._ensure_pending_audit_records(period, scope)
        stmt = select(ScoreReviewModel.audit_status, func.count()).where(
            ScoreReviewModel.period_id == period.id,
            ScoreReviewModel.is_deleted.is_(False),  # noqa: E712
        )
        if scope is not None:
            stmt = stmt.where(ScoreReviewModel.dept_id.in_(scope))
        counts = dict((await self.db.execute(stmt.group_by(ScoreReviewModel.audit_status))).all())
        return InitialReviewStatsSchema(
            pending=int(counts.get("pending", 0) or 0),
            audit_passed_pending_submit=int(counts.get("audit_passed_pending_submit", 0) or 0),
            rejected=int(counts.get("rejected", 0) or 0),
        )

    @staticmethod
    def _apply_audit_scores(
        record: ScoreReviewModel, scores: list, audit_comment: str
    ) -> list[ScoreIndicatorDetailSchema]:
        by_target = {item.contract_target_id: item for item in scores if item.contract_target_id}
        by_name = {item.index_name: item for item in scores if not item.contract_target_id and item.index_name}
        details = _parse_indicator_details(record.indicator_details)
        missing = [
            detail.name
            for detail in details
            if not (by_target.get(detail.target_id) or by_name.get(detail.name))
        ]
        if missing:
            raise CustomException(msg=f"请为全部指标填写初审得分：{'、'.join(missing)}", code=RET.PARAMERR.code)
        known_ids = {detail.target_id for detail in details}
        known_names = {detail.name for detail in details}
        unknown = [
            item.index_name or str(item.contract_target_id)
            for item in scores
            if (item.contract_target_id and item.contract_target_id not in known_ids)
            or (not item.contract_target_id and item.index_name not in known_names)
        ]
        if unknown:
            raise CustomException(msg=f"初审打分包含不属于该部门的指标：{'、'.join(unknown)}", code=RET.PARAMERR.code)
        updated: list[ScoreIndicatorDetailSchema] = []
        for detail in details:
            score_item = by_target.get(detail.target_id) or by_name.get(detail.name)
            assert score_item is not None
            if detail.cap_score is not None and score_item.review_score > detail.cap_score:
                raise CustomException(
                    msg=f"指标「{detail.name}」初审得分 {score_item.review_score} 超过赋分上限 {detail.cap_score}",
                    code=RET.PARAMERR.code,
                )
            updated.append(
                detail.model_copy(
                    update={
                        "base_score": score_item.review_score,
                        "initial_comment": score_item.review_note,
                        "adjust_reason": score_item.review_note,
                        "calculated_score": _initial_item_score(score_item.review_score, detail.weight, detail.attribute),
                        "adjust_score": ZERO,
                    }
                )
            )
        record.indicator_details = [item.model_dump(mode="json") for item in updated]
        record.total_score = quantize(sum((item.calculated_score or ZERO) for item in updated))
        record.final_score = record.total_score
        record.no_team_score = calculate_no_team_total((item.base_score, item.weight, item.type) for item in updated)
        record.audit_comment = audit_comment
        return updated

    async def approve_initial_review(self, data) -> dict[str, bool]:
        """初审通过：单项打分固化，状态置「已初审待提交」。"""
        await self._ensure_roles(frozenset({ROLE_PRESIDENT_OFFICE_OPS}), msg="仅总裁办运营/管理员可执行初审")
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_SCORE_REVIEW)
        assert_editable_fields(levels, {"initialScore", "reviewComment"})
        period = await self._get_period(data.period_code)
        dept, _profile = await self._get_business_dept(data.dept_id)
        assert period is not None
        rows = (
            await self.db.execute(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id == dept.id,
                    SelfEvalModel.status == "submitted",
                    SelfEvalModel.is_deleted.is_(False),  # noqa: E712
                ).order_by(SelfEvalModel.sort_order.asc(), SelfEvalModel.id.asc())
            )
        ).scalars().all()
        if not rows:
            raise CustomException(msg="未找到待初审的自评记录", code=RET.NOT_FOUND.code)
        record = await self._sync_audit_record(period, dept.id, rows)
        if record.audit_status not in {"pending", "rejected"}:
            raise CustomException(msg="当前初审记录不是待初审状态", code=RET.CONFLICT.code)
        self._apply_audit_scores(record, data.scores, data.audit_comment)
        now = datetime.now(UTC)
        record.audit_status = "audit_passed_pending_submit"
        record.auditor_id = self._user_id
        record.audited_at = now
        record.status = "pending_emt"
        record.review_stage = "emt"
        record.adjustment_reason = None
        record.updated_id = self._user_id
        # 流程实例仍按「自评全部 submitted」判断批次可初审，必须先推进流程再改行状态。
        # 管理员兜底审批不占用业务角色的流程待办，直接推进业务状态。
        if not has_admin_privilege(self.auth):
            await ensure_review_instance(self.db, self.auth, period_id=period.id, dept_id=dept.id, dept_name=dept.name)
            await act_review_initial(self.db, self.auth, period_id=period.id, dept_id=dept.id, action=ACTION_APPROVE, comment="初审通过")
        for row in rows:
            row.status = "approved"
            row.reject_reason = None
            row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_APPROVE,
            AUDIT_MODULE_REVIEW,
            "self_eval",
            dept.id,
            f"{dept.name}-{period.period_code} 初审通过",
            f"初审通过，综合总分 {record.final_score}",
            before_data={"audit_status": "pending"},
            after_data={
                "status": "approved",
                "audit_status": "audit_passed_pending_submit",
                "audit_total_score": str(record.final_score),
                "scores": [
                    {"name": detail.name, "base_score": str(detail.base_score), "note": detail.initial_comment}
                    for detail in _parse_indicator_details(record.indicator_details)
                ],
            },
        )
        return {"success": True}

    async def update_initial_review(self, data: InitialReviewModifySchema) -> dict[str, bool]:
        """已初审待提交阶段修改单项得分与总意见。"""
        await self._ensure_roles(frozenset({ROLE_PRESIDENT_OFFICE_OPS}), msg="仅总裁办运营/管理员可修改初审")
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_SCORE_REVIEW)
        assert_editable_fields(levels, {"initialScore", "reviewComment"})
        record = await self.db.get(ScoreReviewModel, data.audit_id)
        if record is None or record.is_deleted:
            raise CustomException(msg="初审记录不存在", code=RET.NOT_FOUND.code)
        if record.audit_status != "audit_passed_pending_submit":
            raise CustomException(msg="仅「已初审待提交」状态可修改", code=RET.CONFLICT.code)
        self._apply_audit_scores(record, data.scores, data.audit_comment)
        record.audited_at = datetime.now(UTC)
        record.auditor_id = self._user_id
        record.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            AUDIT_MODULE_REVIEW,
            "score_review",
            record.id,
            f"{record.dept_name} 初审修改",
            f"修改初审得分，综合总分 {record.final_score}",
            after_data={"audit_total_score": str(record.final_score)},
        )
        return {"success": True}

    async def reject_initial_review(self, data) -> dict[str, int]:
        """初审驳回：记录状态置 rejected，自评退回乙方修改。"""
        await self._ensure_roles(frozenset({ROLE_PRESIDENT_OFFICE_OPS}), msg="仅总裁办运营/管理员可执行初审驳回")
        period = await self._get_period(data.period_code)
        dept, _profile = await self._get_business_dept(data.dept_id)
        assert period is not None
        rows = (
            await self.db.execute(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id == dept.id,
                    SelfEvalModel.status == "submitted",
                    SelfEvalModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().all()
        if not rows:
            raise CustomException(msg="未找到待初审的自评记录", code=RET.NOT_FOUND.code)
        record = await self._sync_audit_record(period, dept.id, rows)
        now = datetime.now(UTC)
        record.audit_status = "rejected"
        record.status = "rejected"
        record.adjustment_reason = data.reason
        record.audit_comment = data.reason
        record.auditor_id = self._user_id
        record.audited_at = now
        record.updated_id = self._user_id
        if not has_admin_privilege(self.auth):
            await ensure_review_instance(self.db, self.auth, period_id=period.id, dept_id=dept.id, dept_name=dept.name)
            await act_review_initial(self.db, self.auth, period_id=period.id, dept_id=dept.id, action=ACTION_REJECT, comment=data.reason)
        for row in rows:
            row.status = "rejected"
            row.reject_reason = data.reason
            row.updated_id = self._user_id
        self_record = await self._self_eval_record(period.id, dept.id)
        if self_record is not None:
            self_record.status = "rejected"
            self_record.reject_reason = data.reason
            self_record.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_REJECT,
            AUDIT_MODULE_REVIEW,
            "self_eval",
            dept.id,
            f"{dept.name}-{period.period_code} 初审驳回",
            f"驳回 {len(rows)} 条自评，原因：{data.reason}",
            before_data={"audit_status": "pending"},
            after_data={"status": "rejected", "audit_status": "rejected", "rejected_count": len(rows), "reason": data.reason},
        )
        return {"rejected_count": len(rows)}

    async def submit_initial_calibration(self, data: InitialReviewSubmitCalibrationSchema) -> dict[str, int]:
        """单条/批量提交校准：仅「已初审待提交」可流转。"""
        await self._ensure_roles(frozenset({ROLE_PRESIDENT_OFFICE_OPS}), msg="仅总裁办运营/管理员可提交校准")
        period = await self._get_period(data.period_code)
        assert period is not None
        stmt = select(ScoreReviewModel).where(
            ScoreReviewModel.period_id == period.id,
            ScoreReviewModel.audit_status == "audit_passed_pending_submit",
            ScoreReviewModel.is_deleted.is_(False),  # noqa: E712
        )
        if data.audit_ids:
            stmt = stmt.where(ScoreReviewModel.id.in_(data.audit_ids))
        rows = (await self.db.execute(stmt)).scalars().all()
        if not rows:
            raise CustomException(msg="没有可提交校准的初审记录", code=RET.NOT_FOUND.code)
        now = datetime.now(UTC)
        for row in rows:
            row.audit_status = "submitted_calibration"
            row.pushed_to_calibration_at = now
            row.calibration_status = "pending_calibration"
            row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_SUBMIT,
            AUDIT_MODULE_REVIEW,
            "score_review",
            period.id,
            f"{period.period_code} 初审提交校准",
            f"提交 {len(rows)} 条初审记录至校准",
            after_data={"audit_ids": [row.id for row in rows]},
        )
        return {"submitted_count": len(rows)}

    # ==================== 3. 经营合约校准 ====================

    async def _calibration_item(self, row: ScoreReviewModel, period: PeriodModel) -> CalibrationItemSchema:
        contract = await self._signed_contract(row.dept_id, period.id)
        calibrated_by = await self.db.get(UserModel, row.calibrated_by) if row.calibrated_by else None
        details = _parse_indicator_details(row.indicator_details)
        missing_ids = [d.target_id for d in details if d.target_id and not d.actual_value]
        if missing_ids:
            submitted = await self.db.scalars(
                select(SelfEvalModel).where(
                    SelfEvalModel.period_id == period.id,
                    SelfEvalModel.dept_id == row.dept_id,
                    SelfEvalModel.contract_target_id.in_(missing_ids),
                    SelfEvalModel.status == "approved",
                    SelfEvalModel.is_deleted.is_(False),
                )
            )
            by_target = {item.contract_target_id: item for item in submitted}
            for detail in details:
                self._recover_self_eval(detail, by_target.get(detail.target_id))
        indicators = [
            CalibrationIndicatorSchema(
                contract_target_id=detail.target_id,
                completion_description=detail.self_comment,
                attachments=detail.attachments,
                index_code=detail.index_code,
                index_name=detail.name,
                index_category=detail.type,
                annual_target=detail.annual_target,
                actual_value=detail.actual_value,
                initial_item_score=detail.base_score,
                calculated_score=detail.calculated_score
                if detail.calculated_score is not None
                else _initial_item_score(detail.base_score, detail.weight, detail.attribute),
                initial_comment=detail.initial_comment,
            )
            for detail in details
        ]
        return CalibrationItemSchema(
            id=row.id,
            audit_id=row.id,
            dept_id=row.dept_id,
            dept_name=row.dept_name,
            period_code=period.period_code,
            party_b_name=(contract.party_b_name or contract.owner_name) if contract is not None else "",
            emt_name=contract.emt_name if contract is not None else "",
            initial_score=row.final_score,
            calibration_delta=row.calibration_delta,
            calibration_note=row.calibration_note or "",
            calibrated_score=row.calibrated_score,
            calibration_status=row.calibration_status or "pending_calibration",
            calibrated_by_name=(calibrated_by.name or calibrated_by.username) if calibrated_by is not None else "",
            calibrated_at=row.calibrated_at.isoformat() if row.calibrated_at else None,
            indicators=indicators,
        )

    async def list_calibrations(
        self, period_code: str | None, status: str | None = None, keyword: str | None = None
    ) -> list[CalibrationItemSchema]:
        """校准工作台：已初审提交校准的部门（含已完成校准）。"""
        await self._ensure_roles(
            frozenset({ROLE_EMT, ROLE_COO, ROLE_CEO}), msg="无权限查看经营合约校准"
        )
        period = await self._get_period(period_code, required=False)
        if period is None:
            return []
        scope = await self._scope_dept_ids(period_id=period.id)
        stmt = select(ScoreReviewModel).where(
            ScoreReviewModel.period_id == period.id,
            ScoreReviewModel.audit_status == "submitted_calibration",
            ScoreReviewModel.is_deleted.is_(False),  # noqa: E712
        )
        if scope is not None:
            stmt = stmt.where(ScoreReviewModel.dept_id.in_(scope))
        if status and status != "all":
            stmt = stmt.where(ScoreReviewModel.calibration_status == status)
        if keyword:
            stmt = stmt.where(ScoreReviewModel.dept_name.ilike(f"%{keyword.strip()}%"))
        rows = (
            await self.db.execute(stmt.order_by(ScoreReviewModel.dept_id.asc()))
        ).scalars().all()
        return [await self._calibration_item(row, period) for row in rows]

    async def _get_calibration_row(self, id: int) -> tuple[ScoreReviewModel, PeriodModel]:
        row = await self.db.get(ScoreReviewModel, id)
        if row is None or row.is_deleted:
            raise CustomException(msg="校准记录不存在", code=RET.NOT_FOUND.code)
        if row.audit_status != "submitted_calibration":
            raise CustomException(msg="该记录尚未提交校准", code=RET.CONFLICT.code)
        period = await self.db.get(PeriodModel, row.period_id)
        if period is None:
            raise CustomException(msg="考核周期不存在", code=RET.NOT_FOUND.code)
        return row, period

    async def update_calibration(self, id: int, data: CalibrationUpdateSchema) -> CalibrationItemSchema:
        """保存校准调分与说明；保存后重新进入待校准，提交时才定稿。"""
        await self._ensure_roles(frozenset({ROLE_EMT}), msg="无权限校准经营合约")
        row, period = await self._get_calibration_row(id)
        await self._assert_review_dept_scope(row.dept_id, period.id, "无权限校准该部门")
        row.calibration_delta = data.calibration_delta
        row.calibration_note = data.calibration_note
        row.calibration_status = "pending_calibration"
        row.status = "pending_emt"
        row.review_stage = "emt"
        row.calibrated_score = (
            quantize(row.final_score + data.calibration_delta)
            if data.calibration_delta is not None
            else None
        )
        row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            AUDIT_MODULE_REVIEW,
            "score_review",
            row.id,
            f"{row.dept_name} 经营合约校准",
            f"保存校准调分值 {data.calibration_delta}，校准后总分 {row.calibrated_score}",
            after_data={
                "calibration_delta": str(data.calibration_delta) if data.calibration_delta is not None else None,
                "calibration_note": data.calibration_note,
                "calibrated_score": str(row.calibrated_score) if row.calibrated_score is not None else None,
            },
        )
        return await self._calibration_item(row, period)

    async def submit_calibration(self, id: int) -> CalibrationItemSchema:
        """提交校准：校准调分值必填，定稿后同步下游组织绩效汇总。"""
        await self._ensure_roles(frozenset({ROLE_EMT}), msg="无权限提交校准")
        row, period = await self._get_calibration_row(id)
        await self._assert_review_dept_scope(row.dept_id, period.id, "无权限校准该部门")
        if row.calibration_delta is None:
            raise CustomException(msg="请先填写校准调分值（维持原分填 0）", code=RET.PARAMERR.code)
        # 图 3.1.2 的 EMT 校准节点：EMT 本人提交时推进在途实例；管理员兜底或流程不在本节点时不占用待办。
        if await has_review_task(self.db, period_id=row.period_id, dept_id=row.dept_id, user_id=self._user_id):
            await act_review_initial(
                self.db,
                self.auth,
                period_id=row.period_id,
                dept_id=row.dept_id,
                action=ACTION_APPROVE,
                comment="校准提交",
            )
        row.calibrated_score = quantize(row.final_score + row.calibration_delta)
        row.calibration_status = "calibrated"
        row.calibrated_by = self._user_id
        row.calibrated_at = datetime.now(UTC)
        row.status = "finalized"
        row.review_stage = "finalized"
        row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_APPROVE,
            AUDIT_MODULE_REVIEW,
            "score_review",
            row.id,
            f"{row.dept_name}-{period.period_code} 提交校准",
            f"校准完成：初评 {row.final_score} + 调分 {row.calibration_delta} = {row.calibrated_score}",
            after_data={
                "calibration_status": "calibrated",
                "initial_score": str(row.final_score),
                "calibration_delta": str(row.calibration_delta),
                "calibrated_score": str(row.calibrated_score),
            },
        )
        await SummaryService(self.auth, self.db)._recalculate_period(period)
        return await self._calibration_item(row, period)

    async def export_calibrations(
        self, period_code: str | None, status: str | None = None, keyword: str | None = None
    ) -> bytes:
        """导出校准表（xlsx）。"""
        await self._ensure_roles(
            frozenset({ROLE_EMT, ROLE_COO, ROLE_CEO}), msg="无权限导出校准表"
        )
        items = await self.list_calibrations(period_code=period_code, status=status, keyword=keyword)
        if not items:
            raise CustomException(msg="当前条件下没有可导出的校准记录", code=RET.NOT_FOUND.code)
        data = [
            {
                "dept_name": item.dept_name,
                "period_code": item.period_code,
                "party_b_name": item.party_b_name,
                "emt_name": item.emt_name,
                "initial_score": item.initial_score,
                "calibration_delta": item.calibration_delta if item.calibration_delta is not None else "",
                "calibration_note": item.calibration_note,
                "calibrated_score": item.calibrated_score if item.calibrated_score is not None else "",
                "status": "已完成校准" if item.calibration_status == "calibrated" else "待校准",
            }
            for item in items
        ]
        mapping = {
            "dept_name": "部门",
            "period_code": "周期",
            "party_b_name": "签约乙方",
            "emt_name": "分管EMT",
            "initial_score": "初评得分",
            "calibration_delta": "校准调分值",
            "calibration_note": "说明",
            "calibrated_score": "校准后总分",
            "status": "校准状态",
        }
        await self._audit(
            AUDIT_TYPE_EXPORT,
            AUDIT_MODULE_REVIEW,
            "score_review",
            period_code,
            f"{period_code} 校准表导出",
            f"导出校准表 {len(items)} 条",
        )
        return await ExcelUtil.aexport_list2excel(list_data=data, mapping_dict=mapping)

    # ==================== 3. 得分评审 ====================

    async def _score_review_query(self, search):
        """得分评审列表查询（角色 + 部门范围 + 筛选）。"""
        await self._ensure_roles(
            frozenset({ROLE_EMT, ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS, ROLE_DEPT_HEAD}),
            msg="无权限查看得分评审",
        )
        period = await self._get_period(search.period_code, required=False)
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
        return stmt.where(await period_dept_scope_filter(
            self.auth, self.db, ScoreReviewModel.period_id, ScoreReviewModel.dept_id, period_id=period.id if period else None,
        ))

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
        items = [await self._score_review_out(row, period_code, name_map) for row, period_code in rows]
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
        scope = await self._scope_dept_ids(period_id=row[0].period_id)
        if scope is not None and row[0].dept_id not in scope:
            raise CustomException(msg="得分评审记录不存在", code=RET.NOT_FOUND.code)
        name_map = await self._reviewer_name_map([row])
        return await self._score_review_out(row[0], row[1], name_map)

    async def score_review_history(self, id: int) -> list[SelfEvalHistorySchema]:
        """得分评审历史（保存校正/通过/驳回）：复用业务审计，只追加。

        与 `self_eval_history` 同构：审计行已带操作人、时间、前后阶段、调整值与原因，
        页面时间轴直接消费，不另建历史表。
        """
        await self._ensure_roles(
            frozenset({ROLE_EMT, ROLE_COO, ROLE_CEO, ROLE_PRESIDENT_OFFICE_OPS, ROLE_DEPT_HEAD, ROLE_EDITOR}),
            msg="无权限查看得分评审历史",
        )
        row, _period_code = await self._get_score_review_row(id)
        scope = await self._scope_dept_ids(period_id=row.period_id)
        if scope is not None and row.dept_id not in scope:
            raise CustomException(msg="得分评审记录不存在", code=RET.NOT_FOUND.code)
        logs = (
            await self.db.execute(
                select(AuditLogModel)
                .where(
                    AuditLogModel.operation_module == AUDIT_MODULE_REVIEW,
                    AuditLogModel.target_type == "score_review",
                    AuditLogModel.target_id == str(id),
                    AuditLogModel.operation_type.in_((AUDIT_TYPE_UPDATE, AUDIT_TYPE_APPROVE, AUDIT_TYPE_REJECT)),
                    AuditLogModel.is_deleted.is_(False),
                )
                .order_by(AuditLogModel.operated_time.asc(), AuditLogModel.id.asc())
                .limit(200)
            )
        ).scalars().all()
        labels = {
            AUDIT_TYPE_UPDATE: ("adjust", "保存校正"),
            AUDIT_TYPE_APPROVE: ("approve", "评审通过"),
            AUDIT_TYPE_REJECT: ("reject", "评审驳回"),
        }
        result: list[SelfEvalHistorySchema] = []
        for log in logs:
            after = log.after_data if isinstance(log.after_data, dict) else {}
            before = log.before_data if isinstance(log.before_data, dict) else {}
            action, action_label = labels[log.operation_type]
            reason = after.get("reason")
            result.append(
                SelfEvalHistorySchema(
                    action=action,
                    action_label=action_label,
                    operator_id=log.operator_id,
                    operator_name=log.operator_name or "",
                    operated_time=log.operated_time,
                    summary=log.change_summary or "",
                    reason=str(reason) if reason else None,
                    before_status=before.get("review_stage"),
                    after_status=after.get("review_stage"),
                )
            )
        return result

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

    async def _score_review_out(self, row: ScoreReviewModel, period_code: str, name_map: dict[int, str]) -> ScoreReviewItemSchema:
        """组装得分评审响应（JSONB 快照 → Schema，评审人姓名按主键回填）。"""
        out = ScoreReviewItemSchema.model_validate(row)
        out.period_code = period_code
        target_auth = await department_authorization(self.auth, self.db, row.dept_id, row.period_id)
        levels = await effective_field_permissions(self.db, target_auth, OBJECT_SCORE_REVIEW)
        out.indicator_details = [
            mask_hidden_fields(item, levels, SCORE_INDICATOR_FIELDS) for item in _parse_indicator_details(row.indicator_details)
        ]
        out.emt_adjust = ScoreAdjustPairSchema(value=row.emt_adjust_value, reason=row.emt_adjust_reason or "")
        out.team_adjust = ScoreAdjustPairSchema(value=row.team_adjust_value, reason=row.team_adjust_reason or "")
        out.ai_adjust = ScoreAdjustPairSchema(value=row.ai_adjust_value, reason=row.ai_adjust_reason or "")
        out.ceo_adjust = ScoreAdjustPairSchema(value=row.ceo_adjust_value, reason=row.ceo_adjust_reason or "")
        out.emt_reviewer_name = name_map.get(row.emt_reviewer_id) if row.emt_reviewer_id else None
        out.coo_reviewer_name = name_map.get(row.coo_reviewer_id) if row.coo_reviewer_id else None
        return mask_hidden_fields(out, levels, SCORE_FIELDS)

    async def update_score_review(self, id: int, data) -> ScoreReviewItemSchema:
        """保存得分校正：细项加权 + 四类总体调整 = 最终分（后端直出）。

        P7.4 口径：
        - 只写本阶段的最终得分与评审意见；初审单项分/权重是初审事实，回传不一致直接拒绝；
        - 逐项校正与四项总体调整只要非 0 就必须填写依据（方案 §4.7.2）；
        - 终审（finalized）后分数不可回退，只能走合约调整审批。
        """
        await self._ensure_roles(SCORE_REVIEW_EDIT_ROLES, msg="无权限编辑得分评审")
        row, period_code = await self._get_score_review_row(id)
        codes = await roles_for_department(self.auth, self.db, row.dept_id, row.period_id)
        stage = row.review_stage
        if stage not in {"emt", "coo"}:
            raise CustomException(msg="评审已完成，分数不可回退；如需调整请走合约调整审批", code=RET.PARAMERR.code)
        if not self._admin_override() and (
            (stage == "emt" and ROLE_EMT not in codes) or (stage == "coo" and ROLE_COO not in codes)
        ):
            raise CustomException(msg=f"当前评审阶段为 {stage}，您无权编辑", code=RET.FORBIDDEN.code)
        await self._assert_review_dept_scope(row.dept_id, row.period_id, f"当前评审阶段为 {stage}，您无权编辑")

        target_auth = await department_authorization(self.auth, self.db, row.dept_id, row.period_id)
        levels = await effective_field_permissions(self.db, target_auth, OBJECT_SCORE_REVIEW)
        assert_editable_fields(levels, {"finalScore", "reviewComment"})
        stored = _parse_indicator_details(row.indicator_details)
        stored_by_target = {detail.target_id: detail for detail in stored if detail.target_id}
        stored_by_name = {detail.name: detail for detail in stored if detail.name}
        submitted: dict[int | str, ScoreIndicatorDetailSchema] = {}
        for item in data.indicator_details:
            base = stored_by_target.get(item.target_id) if item.target_id else None
            if base is None:
                base = stored_by_name.get(item.name)
            if base is None:
                raise CustomException(msg=f"指标「{item.name or item.target_id}」不属于本次得分评审", code=RET.PARAMERR.code)
            key = base.target_id or base.name
            if key in submitted:
                raise CustomException(msg=f"指标「{base.name}」重复提交", code=RET.PARAMERR.code)
            if (
                to_decimal(item.base_score) != to_decimal(base.base_score)
                or to_decimal(item.weight) != to_decimal(base.weight)
                or (item.type or "") != (base.type or "")
            ):
                raise CustomException(
                    msg=f"指标「{base.name}」的初审得分与权重不可在得分评审阶段修改", code=RET.FORBIDDEN.code
                )
            if to_decimal(item.adjust_score) != ZERO and not (item.adjust_reason or "").strip():
                raise CustomException(msg=f"指标「{base.name}」调整分数后必须填写调整原因", code=RET.PARAMERR.code)
            submitted[key] = item
        # 未提交的指标保留原校正值：部分保存不会把其他指标已填的调整清空。
        indicators: list[ScoreIndicatorDetailSchema] = []
        for base in stored:
            item = submitted.get(base.target_id or base.name)
            indicators.append(
                base.model_copy(
                    update={
                        "adjust_score": to_decimal(item.adjust_score) if item is not None else to_decimal(base.adjust_score),
                        "adjust_reason": item.adjust_reason if item is not None else base.adjust_reason,
                    }
                )
            )
        # 四项总体调整按「省略即保留」处理：部分客户端只提交本阶段改动，不能把其他调整清零。
        adjustments = {
            "emt_adjust": ("EMT", data.emt_adjust),
            "team_adjust": ("团队建设", data.team_adjust),
            "ai_adjust": ("AI 建设", data.ai_adjust),
            "ceo_adjust": ("CEO", data.ceo_adjust),
        }
        effective: dict[str, ScoreAdjustPairSchema] = {}
        for field, (label, pair) in adjustments.items():
            if field in data.model_fields_set:
                if to_decimal(pair.value) != ZERO and not pair.reason.strip():
                    raise CustomException(msg=f"{label}总体调整分数后必须填写调整原因", code=RET.PARAMERR.code)
                effective[field] = pair
            else:
                effective[field] = ScoreAdjustPairSchema(
                    value=getattr(row, f"{field}_value"),
                    reason=getattr(row, f"{field}_reason") or "",
                )

        total_score = quantize(calculate_normalized_total((item.base_score + item.adjust_score, item.weight) for item in indicators))
        no_team_score = quantize(
            calculate_no_team_total((item.base_score + item.adjust_score, item.weight, item.type) for item in indicators)
        )
        final_score = quantize(
            total_score + sum((pair.value for pair in effective.values()), ZERO)
        )
        before_data = self._score_review_snapshot(row)
        row.indicator_details = [item.model_dump(mode="json") for item in indicators]
        row.total_score = total_score
        row.no_team_score = no_team_score
        for field, pair in effective.items():
            if field in data.model_fields_set:
                setattr(row, f"{field}_value", pair.value)
                setattr(row, f"{field}_reason", pair.reason)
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
            before_data=before_data,
            after_data=self._score_review_snapshot(row),
        )
        return await self.get_score_review(id)

    @staticmethod
    def _score_review_snapshot(row: ScoreReviewModel) -> dict[str, Any]:
        """得分评审的行级快照：用于审计追溯每轮改了哪项、改了多少、依据是什么。"""
        return {
            "review_stage": row.review_stage,
            "final_score": str(row.final_score),
            "indicators": [
                {
                    "name": item.name,
                    "base_score": str(item.base_score),
                    "adjust_score": str(item.adjust_score),
                    "adjust_reason": item.adjust_reason,
                }
                for item in _parse_indicator_details(row.indicator_details)
            ],
            "adjusts": {
                "emt": [str(row.emt_adjust_value), row.emt_adjust_reason or ""],
                "team": [str(row.team_adjust_value), row.team_adjust_reason or ""],
                "ai": [str(row.ai_adjust_value), row.ai_adjust_reason or ""],
                "ceo": [str(row.ceo_adjust_value), row.ceo_adjust_reason or ""],
            },
        }


    async def approve_score_review(self, id: int) -> ScoreReviewItemSchema:
        """通过当前阶段：EMT → COO → finalized。"""
        await self._ensure_roles(
            SCORE_REVIEW_EDIT_ROLES, msg="无权限通过得分评审", allow_superuser=False
        )
        row, period_code = await self._get_score_review_row(id)
        codes = await roles_for_department(self.auth, self.db, row.dept_id, row.period_id)
        await self._assert_review_dept_scope(row.dept_id, row.period_id, "无权限通过该部门的评审")
        now = datetime.now(UTC)
        if row.review_stage == "emt":
            if ROLE_EMT not in codes:
                raise CustomException(msg="仅 EMT 可通过此阶段评审", code=RET.FORBIDDEN.code)
            # 图 3.1.2 的 EMT 校准节点：有在途实例才推进，历史批次保持原样
            if await pending_review_instance(self.db, row.period_id, row.dept_id) is not None:
                await act_review_initial(
                    self.db,
                    self.auth,
                    period_id=row.period_id,
                    dept_id=row.dept_id,
                    action=ACTION_APPROVE,
                    comment="EMT 校准通过",
                )
            row.review_stage = "coo"
            row.status = "pending_coo"
            row.emt_reviewed_at = now
            row.emt_reviewer_id = self._user_id
            row.emt_score = row.final_score
            summary = "得分评审通过：emt → coo"
        elif row.review_stage == "coo":
            if ROLE_COO not in codes:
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
        await self._ensure_roles(
            SCORE_REVIEW_EDIT_ROLES, msg="无权限驳回得分评审", allow_superuser=False
        )
        row, period_code = await self._get_score_review_row(id)
        codes = await roles_for_department(self.auth, self.db, row.dept_id, row.period_id)
        await self._assert_review_dept_scope(row.dept_id, row.period_id, "无权限驳回该部门的评审")
        reason = (reason or "").strip()
        if not reason:
            raise CustomException(msg="驳回原因不能为空", code=RET.PARAMERR.code)
        stage = row.review_stage
        if stage == "emt":
            if ROLE_EMT not in codes:
                raise CustomException(msg="仅 EMT 可驳回此阶段评审", code=RET.FORBIDDEN.code)
            if await pending_review_instance(self.db, row.period_id, row.dept_id) is not None:
                await act_review_initial(
                    self.db,
                    self.auth,
                    period_id=row.period_id,
                    dept_id=row.dept_id,
                    action=ACTION_REJECT,
                    comment=reason,
                )
            row.review_stage = "emt"
            row.status = "rejected"
        elif stage == "coo":
            if ROLE_COO not in codes:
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

    @staticmethod
    def _presentation_out(row: PresentationScoreModel, period_code: str) -> PresentationScoreItemSchema:
        """述职台账行：兼容历史评委打分行，原始分缺省时回落到去极值分。"""
        def raw_or_trimmed(raw: Decimal, trimmed: Decimal) -> Decimal:
            return raw if raw not in (None, ZERO) or trimmed == ZERO else trimmed

        overall = row.overall_avg_score or row.final_score or ZERO
        return PresentationScoreItemSchema(
            id=row.id,
            period_id=row.period_id,
            period_code=period_code,
            dept_id=row.dept_id,
            dept_name=row.dept_name,
            contract_org_id=row.contract_org_id or row.dept_id,
            contract_org_name=row.contract_org_name or row.dept_name,
            presenter_id=row.presenter_id,
            presenter_name=row.presenter_name,
            org_type=row.org_type,
            goal_raw_score=raw_or_trimmed(row.goal_raw_score, row.goal_trimmed_score),
            goal_trimmed_score=row.goal_trimmed_score,
            team_raw_score=raw_or_trimmed(row.team_raw_score, row.team_trimmed_score),
            team_trimmed_score=row.team_trimmed_score,
            ai_raw_score=raw_or_trimmed(row.ai_raw_score, row.ai_trimmed_score),
            ai_trimmed_score=row.ai_trimmed_score,
            overall_avg_score=overall,
            final_score=overall,
            remark=row.remark or "",
            overall_comment=row.overall_comment,
            judge_scores=_parse_judge_scores(row.judge_scores),
            status="recorded" if row.status in {"submitted", "recorded"} else row.status,
        )

    async def _presentation_depts(
        self, dept_id: int | None = None, org_type: str | None = None, keyword: str | None = None
    ) -> list[tuple[DeptModel, DeptProfileModel | None]]:
        depts = await self._business_depts()
        if dept_id:
            depts = [(dept, profile) for dept, profile in depts if dept.id == dept_id]
        if org_type:
            variants = set(_org_type_variants(org_type))
            depts = [(dept, profile) for dept, profile in depts if (profile.dept_type if profile else "") in variants]
        if keyword:
            needle = keyword.strip()
            depts = [
                (dept, profile)
                for dept, profile in depts
                if needle in dept.name or needle in ((profile.head_name if profile else "") or "")
            ]
        return depts

    async def list_presentation_scores(
        self,
        period_code: str | None,
        dept_id: int | None = None,
        org_type: str | None = None,
        keyword: str | None = None,
    ) -> list[PresentationScoreItemSchema]:
        """述职台账：所有应述职组织都出一行，未录入的显示待补录。"""
        await self._ensure_roles(frozenset({ROLE_CEO, ROLE_COO}), msg="无权限查看述职情况汇总")
        period = await self._get_period(period_code, required=False)
        if period is None:
            return []
        depts = await self._presentation_depts(dept_id=dept_id, org_type=org_type, keyword=keyword)
        if not depts:
            return []
        dept_ids = [dept.id for dept, _profile in depts]
        rows = (
            await self.db.execute(
                select(PresentationScoreModel).where(
                    PresentationScoreModel.period_id == period.id,
                    PresentationScoreModel.dept_id.in_(dept_ids),
                    PresentationScoreModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().all()
        by_dept = {row.dept_id: row for row in rows}
        result: list[PresentationScoreItemSchema] = []
        for dept, profile in depts:
            row = by_dept.get(dept.id)
            if row is not None:
                result.append(self._presentation_out(row, period.period_code))
                continue
            result.append(
                PresentationScoreItemSchema(
                    period_id=period.id,
                    period_code=period.period_code,
                    dept_id=dept.id,
                    dept_name=dept.name,
                    contract_org_id=dept.id,
                    contract_org_name=dept.name,
                    presenter_id=profile.head_id if profile else None,
                    presenter_name=(profile.head_name if profile else "") or "",
                    org_type=profile.dept_type if profile else "",
                    status="pending",
                )
            )
        return result

    async def presentation_stats(self, period_code: str | None) -> PresentationStatsSchema:
        """述职统计卡：应述职/已归集/整体平均分/待补录。"""
        await self._ensure_roles(frozenset({ROLE_CEO, ROLE_COO}), msg="无权限查看述职情况汇总")
        period = await self._get_period(period_code, required=False)
        if period is None:
            return PresentationStatsSchema()
        depts = await self._presentation_depts()
        total = len(depts)
        rows = (
            await self.db.execute(
                select(PresentationScoreModel).where(
                    PresentationScoreModel.period_id == period.id,
                    PresentationScoreModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().all()
        recorded = [row for row in rows if row.status in {"submitted", "recorded"}]
        average = (
            quantize(sum((row.overall_avg_score or row.final_score or ZERO) for row in recorded) / Decimal(len(recorded)))
            if recorded
            else ZERO
        )
        return PresentationStatsSchema(
            total_orgs=total,
            recorded=len(recorded),
            average_score=average,
            missing=max(total - len(recorded), 0),
        )

    async def _upsert_presentation(
        self,
        period: PeriodModel,
        dept: DeptModel,
        profile: DeptProfileModel | None,
        data: PresentationSaveSchema,
        *,
        audit: bool = True,
    ) -> tuple[PresentationScoreItemSchema, bool]:
        """按周期+组织 upsert 述职得分；整体平均分由三项去极值分等权计算。"""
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
        if data.goal_raw_score is None and data.goal_trimmed_score is None and data.judge_scores:
            goal_raw = quantize(sum((item.score1 for item in data.judge_scores), ZERO) / Decimal(len(data.judge_scores)))
            team_raw = quantize(sum((item.score2 for item in data.judge_scores), ZERO) / Decimal(len(data.judge_scores)))
            ai_raw = quantize(sum((item.score3 for item in data.judge_scores), ZERO) / Decimal(len(data.judge_scores)))
            goal = trimmed_average(item.score1 for item in data.judge_scores)
            team = trimmed_average(item.score2 for item in data.judge_scores)
            ai = trimmed_average(item.score3 for item in data.judge_scores)
        else:
            goal_raw = data.goal_raw_score if data.goal_raw_score is not None else (data.goal_trimmed_score or ZERO)
            team_raw = data.team_raw_score if data.team_raw_score is not None else (data.team_trimmed_score or ZERO)
            ai_raw = data.ai_raw_score if data.ai_raw_score is not None else (data.ai_trimmed_score or ZERO)
            goal = data.goal_trimmed_score if data.goal_trimmed_score is not None else goal_raw
            team = data.team_trimmed_score if data.team_trimmed_score is not None else team_raw
            ai = data.ai_trimmed_score if data.ai_trimmed_score is not None else ai_raw
        overall = quantize((goal + team + ai) / Decimal("3"))
        existing = (
            await self.db.execute(
                select(PresentationScoreModel).where(
                    PresentationScoreModel.period_id == period.id,
                    PresentationScoreModel.dept_id == dept.id,
                    PresentationScoreModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().first()
        before_data = (
            {"overall_avg_score": str(existing.overall_avg_score or existing.final_score), "status": existing.status}
            if existing is not None
            else None
        )
        if existing is None:
            existing = PresentationScoreModel(
                period_id=period.id,
                dept_id=dept.id,
                dept_name=dept.name,
                contract_org_id=dept.id,
                contract_org_name=dept.name,
                presenter_id=profile.head_id if profile else None,
                presenter_name=data.presenter_name or ((profile.head_name if profile else "") or ""),
                org_type=profile.dept_type if profile else "",
                created_id=self._user_id,
                updated_id=self._user_id,
            )
            self.db.add(existing)
            created = True
        else:
            created = False
        if data.presenter_name:
            existing.presenter_name = data.presenter_name
        existing.contract_org_id = dept.id
        existing.contract_org_name = dept.name
        existing.judge_scores = judge_payload or existing.judge_scores
        existing.goal_raw_score = goal_raw
        existing.team_raw_score = team_raw
        existing.ai_raw_score = ai_raw
        existing.goal_trimmed_score = goal
        existing.team_trimmed_score = team
        existing.ai_trimmed_score = ai
        existing.overall_avg_score = overall
        existing.final_score = overall
        existing.remark = data.remark
        existing.overall_comment = data.overall_comment or existing.overall_comment
        existing.status = "recorded"
        existing.updated_id = self._user_id
        await self.db.flush()
        if audit:
            await self._audit(
                AUDIT_TYPE_UPDATE,
                AUDIT_MODULE_REVIEW,
                "presentation_score",
                existing.id,
                f"{dept.name}-{period.period_code} 述职得分",
                f"保存述职得分，整体平均分 {overall}",
                before_data=before_data,
                after_data={
                    "goal_raw_score": str(goal_raw),
                    "goal_trimmed_score": str(goal),
                    "team_raw_score": str(team_raw),
                    "team_trimmed_score": str(team),
                    "ai_raw_score": str(ai_raw),
                    "ai_trimmed_score": str(ai),
                    "overall_avg_score": str(overall),
                },
            )
        return self._presentation_out(existing, period.period_code), created

    async def save_presentation_score(self, data: PresentationSaveSchema) -> PresentationScoreItemSchema:
        """录入/编辑述职得分：仅系统管理员，整体平均分由后端计算。"""
        if not has_admin_privilege(self.auth):
            raise CustomException(msg="仅系统管理员可录入述职得分", code=RET.FORBIDDEN.code)
        period = await self._get_period(data.period_code)
        dept, profile = await self._get_business_dept(data.dept_id)
        assert period is not None
        result, _created = await self._upsert_presentation(period, dept, profile, data)
        await SummaryService(self.auth, self.db)._recalculate_period(period)
        return result

    async def delete_presentation_score(self, id: int) -> dict[str, bool]:
        """删除述职得分（软删除，仅管理员）。"""
        if not has_admin_privilege(self.auth):
            raise CustomException(msg="仅系统管理员可删除述职得分", code=RET.FORBIDDEN.code)
        row = await self.db.get(PresentationScoreModel, id)
        if row is None or row.is_deleted:
            raise CustomException(msg="述职得分记录不存在", code=RET.NOT_FOUND.code)
        row.is_deleted = True
        row.deleted_id = self._user_id
        row.deleted_time = datetime.now(UTC)
        row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_REJECT,
            AUDIT_MODULE_REVIEW,
            "presentation_score",
            row.id,
            f"{row.dept_name} 删除述职得分",
            "删除述职得分记录",
            before_data={"overall_avg_score": str(row.overall_avg_score or row.final_score)},
        )
        period = await self.db.get(PeriodModel, row.period_id)
        await SummaryService(self.auth, self.db)._recalculate_period(period)
        return {"success": True}

    async def import_presentation_scores(self, contents: bytes, period_code: str) -> PresentationImportResultSchema:
        """按《述职得分数据.csv》口径导入 Excel；按签约组织匹配部门。"""
        if not has_admin_privilege(self.auth):
            raise CustomException(msg="仅系统管理员可导入述职得分", code=RET.FORBIDDEN.code)
        period = await self._get_period(period_code)
        assert period is not None
        if contents[:4] == b"PK\x03\x04":
            rows = await ExcelUtil.aread_excel_to_dicts(contents)
        else:
            text = contents.decode("utf-8-sig")
            rows = list(csv.DictReader(io.StringIO(text)))
        depts = {dept.name: (dept, profile) for dept, profile in await self._business_depts()}
        created = updated = 0
        skipped: list[str] = []

        def number(source: dict, key: str) -> Decimal | None:
            value = source.get(key)
            if value in (None, ""):
                return None
            try:
                return quantize(Decimal(str(value)))
            except Exception:
                return None

        for index, row in enumerate(rows, start=2):
            org_name = str(row.get("签约组织") or row.get("部门") or "").strip()
            if not org_name or org_name not in depts:
                skipped.append(f"第{index}行：签约组织未匹配（{org_name or '空'}）")
                continue
            dept, profile = depts[org_name]

            data = PresentationSaveSchema(
                dept_id=dept.id,
                period_code=period.period_code,
                presenter_name=str(row.get("述职人") or "").strip(),
                goal_raw_score=number(row, "目标达成分"),
                team_raw_score=number(row, "组织与团队建设分"),
                ai_raw_score=number(row, "AI建设分"),
                goal_trimmed_score=number(row, "目标达成分(去极值)") or number(row, "目标达成分（去极值）"),
                team_trimmed_score=number(row, "组织与团队建设分(去极值)") or number(row, "组织与团队建设分（去极值）"),
                ai_trimmed_score=number(row, "AI建设分(去极值)") or number(row, "AI建设分（去极值）"),
                remark=str(row.get("备注") or "").strip(),
            )
            _result, was_created = await self._upsert_presentation(period, dept, profile, data, audit=False)
            if was_created:
                created += 1
            else:
                updated += 1
        await self._audit(
            AUDIT_TYPE_UPDATE,
            AUDIT_MODULE_REVIEW,
            "presentation_score",
            period.id,
            f"{period.period_code} 述职得分导入",
            f"导入述职得分：新增 {created}，覆盖 {updated}",
            after_data={"created": created, "updated": updated, "skipped": skipped},
        )
        if created or updated:
            await SummaryService(self.auth, self.db)._recalculate_period(period)
        return PresentationImportResultSchema(created=created, updated=updated, skipped=skipped)

    async def export_presentation_scores(
        self,
        period_code: str | None,
        dept_id: int | None = None,
        org_type: str | None = None,
        keyword: str | None = None,
    ) -> bytes:
        """导出述职台账（xlsx，12 列）。"""
        items = await self.list_presentation_scores(
            period_code=period_code, dept_id=dept_id, org_type=org_type, keyword=keyword
        )
        if not items:
            raise CustomException(msg="当前条件下没有可导出的述职记录", code=RET.NOT_FOUND.code)
        data = [
            {
                "presenter_name": item.presenter_name,
                "dept_name": item.dept_name,
                "contract_org_name": item.contract_org_name,
                "goal_raw_score": item.goal_raw_score,
                "goal_trimmed_score": item.goal_trimmed_score,
                "team_raw_score": item.team_raw_score,
                "team_trimmed_score": item.team_trimmed_score,
                "ai_raw_score": item.ai_raw_score,
                "ai_trimmed_score": item.ai_trimmed_score,
                "overall_avg_score": item.overall_avg_score,
                "remark": item.remark,
                "status": "已归集" if item.status == "recorded" else "待补录",
            }
            for item in items
        ]
        mapping = {
            "presenter_name": "述职人",
            "dept_name": "部门",
            "contract_org_name": "签约组织",
            "goal_raw_score": "目标达成分",
            "goal_trimmed_score": "目标达成分(去极值)",
            "team_raw_score": "组织与团队建设分",
            "team_trimmed_score": "组织与团队建设分(去极值)",
            "ai_raw_score": "AI建设分",
            "ai_trimmed_score": "AI建设分(去极值)",
            "overall_avg_score": "整体平均分",
            "remark": "备注",
            "status": "状态",
        }
        await self._audit(
            AUDIT_TYPE_EXPORT,
            AUDIT_MODULE_REVIEW,
            "presentation_score",
            period_code,
            f"{period_code} 述职台账导出",
            f"导出述职台账 {len(items)} 条",
        )
        return await ExcelUtil.aexport_list2excel(list_data=data, mapping_dict=mapping)

    # ==================== 5. 跨部门互评 ====================

    async def get_cross_review_config(self, period_code: str | None = None) -> CrossReviewConfigOutSchema:
        """管理员读取配置；该周期未保存过时返回未开启与空矩阵。"""
        self._assert_cross_admin()
        period = await self._cross_config_period(period_code)
        depts = await self._business_depts()
        row = await self._cross_config_row(period.id) if period is not None else None
        return self._cross_config_out(period, row, depts)

    async def save_cross_review_config(self, data: CrossReviewConfigUpdateSchema) -> CrossReviewConfigOutSchema:
        """保存配置；开启前必须已有互评关系，已有提交后不能增删评分维度。"""
        self._assert_cross_admin()
        period = await self._cross_config_period(data.period_code)
        if period is None:
            raise CustomException(msg="考核周期不存在", code=RET.NOT_FOUND.code)
        depts = await self._business_depts()
        dept_ids = [dept.id for dept, _profile in depts]
        dimensions = data.dimensions or list(CROSS_REVIEW_DIMENSIONS)
        if len({item.code for item in dimensions}) != len(dimensions):
            raise CustomException(msg="评分维度编码不能重复", code=RET.PARAMERR.code)
        dimension_total = sum(int(item.weight) for item in dimensions)
        if dimension_total != 100:
            raise CustomException(msg=f"评分维度权重合计须为 100%（当前 {dimension_total}%）", code=RET.PARAMERR.code)
        matrix = self._normalize_cross_matrix(data.matrix, dept_ids)
        if data.enabled:
            if not any(item.target_ids for item in matrix):
                raise CustomException(msg="开启前请至少配置一条互评关系", code=RET.PARAMERR.code)
            if data.peer_weight <= 0:
                raise CustomException(msg="开启时请填写大于 0 的计入「组织绩效汇总」权重", code=RET.PARAMERR.code)
            other = _summary_rule_weight_total(await _load_summary_rule(self.db, period.id))
            if other <= 0:
                raise CustomException(
                    msg="请先在「组织绩效汇总」配置本周期的合约与述职权重，再开启互评（与互评权重合计须为 100%）",
                    code=RET.PARAMERR.code,
                )
            if other + data.peer_weight != HUNDRED:
                raise CustomException(
                    msg=f"互评权重与合约/述职权重合计须为 100%（当前合约与述职 {quantize(other)}% + 互评 {data.peer_weight}%）",
                    code=RET.PARAMERR.code,
                )

        row = await self._cross_config_row(period.id)
        before = None
        if row is None:
            row = CrossReviewConfigModel(period_id=period.id, created_id=self._user_id, updated_id=self._user_id)
            self.db.add(row)
        else:
            if {item.code for item in dimensions} != {item.code for item in self._cross_config_dimensions(row)}:
                has_submission = await self.db.scalar(
                    select(CrossReviewModel.id).where(
                        CrossReviewModel.period_id == period.id,
                        CrossReviewModel.is_deleted.is_(False),  # noqa: E712
                    ).limit(1)
                )
                if has_submission is not None:
                    raise CustomException(msg="本期已有互评提交，不能增删评分维度（可调整权重与名称）", code=RET.PARAMERR.code)
            before = {
                "enabled": row.enabled,
                "peer_weight": row.peer_weight,
                "anonymous": row.anonymous,
                "trim_extremes": row.trim_extremes,
                "dimensions": row.dimensions,
                "matrix": row.matrix,
            }
            row.updated_id = self._user_id
        row.enabled = data.enabled
        row.peer_weight = data.peer_weight if data.enabled else 0
        row.anonymous = data.anonymous
        row.trim_extremes = data.trim_extremes
        row.dimensions = [item.model_dump() for item in dimensions]
        row.matrix = [item.model_dump() for item in matrix]
        await self.db.flush()
        relation_count = sum(len(item.target_ids) for item in matrix)
        await self._audit(
            AUDIT_TYPE_UPDATE if before is not None else AUDIT_TYPE_CREATE,
            AUDIT_MODULE_REVIEW,
            "cross_review_config",
            row.id,
            f"{period.period_code} 跨部门互评配置",
            f"保存跨部门互评配置（{'开启' if data.enabled else '关闭'}，权重 {row.peer_weight}%，互评关系 {relation_count} 条）",
            before_data=before,
            after_data={
                "enabled": row.enabled,
                "peer_weight": row.peer_weight,
                "anonymous": row.anonymous,
                "trim_extremes": row.trim_extremes,
                "dimension_count": len(dimensions),
                "relation_count": relation_count,
            },
        )
        return self._cross_config_out(period, row, depts)

    async def get_cross_review_workspace(self, period_code: str | None = None) -> CrossReviewWorkspaceSchema:
        """业务视角：我的互评任务、我可见的结果与统计。"""
        admin = has_admin_privilege(self.auth)
        codes = await self._role_codes()
        view_all = admin or bool(codes & CROSS_REVIEW_VIEW_ALL_ROLES)
        if not view_all and ROLE_DEPT_HEAD not in codes:
            raise CustomException(msg="当前身份无权访问跨部门互评", code=RET.FORBIDDEN.code)
        period = await self._cross_config_period(period_code)
        if period is None:
            return CrossReviewWorkspaceSchema(can_configure=admin)

        row = await self._cross_config_row(period.id)
        depts = {dept.id: (dept, profile) for dept, profile in await self._business_depts()}
        dimensions = self._cross_config_dimensions(row)
        matrix = {
            item.rater_id: item.target_ids
            for item in self._normalize_cross_matrix(self._cross_saved_matrix(row), list(depts))
            if item.target_ids
        }
        enabled = bool(row and row.enabled)
        anonymous = bool(row.anonymous) if row is not None else True
        trim_extremes = bool(row.trim_extremes) if row is not None else True
        my_depts = await self._my_head_dept_ids(period.id)
        all_targets = {target for targets in matrix.values() for target in targets}
        if view_all:
            scope = matrix
            visible_targets = all_targets
        else:
            scope = {rater: targets for rater, targets in matrix.items() if rater in my_depts}
            visible_targets = {target for target in all_targets if target in my_depts}
        my_raters = (my_depts & set(scope)) if enabled else set()
        needed = visible_targets | {target for rater in my_raters for target in scope[rater]}
        rows = (
            (
                await self.db.execute(
                    select(CrossReviewModel)
                    .where(
                        CrossReviewModel.period_id == period.id,
                        CrossReviewModel.dept_id.in_(needed),
                        CrossReviewModel.is_deleted.is_(False),  # noqa: E712
                    )
                    .order_by(CrossReviewModel.created_time.asc())
                )
            ).scalars().all()
            if needed
            else []
        )
        by_target: dict[int, list[CrossReviewModel]] = {}
        for item in rows:
            by_target.setdefault(item.dept_id, []).append(item)
        my_rows = {item.dept_id: item for item in rows if item.reviewer_id == self._user_id}

        tasks = [
            CrossReviewTaskSchema(
                rater_id=rater_id,
                rater_name=depts[rater_id][0].name,
                targets=[
                    self._cross_target(depts[target_id], my_rows.get(target_id), dimensions)
                    for target_id in scope[rater_id]
                ],
            )
            for rater_id in sorted(my_raters)
        ]
        show_details = view_all or not anonymous
        results: list[CrossReviewResultSchema] = []
        for target_id in sorted(visible_targets):
            dept, profile = depts[target_id]
            target_rows = by_target.get(target_id, [])
            scored = [
                (item, scores)
                for item in target_rows
                if (scores := _cross_scores(item.dimension_scores)) and _cross_weighted_total(scores, dimensions) is not None
            ]
            total, averages, trimmed = _cross_aggregate([scores for _item, scores in scored], dimensions, trim_extremes)
            results.append(
                CrossReviewResultSchema(
                    dept_id=target_id,
                    dept_name=dept.name,
                    dept_type=profile.dept_type if profile is not None else "",
                    head_name=profile.head_name if profile is not None else "",
                    expected_count=sum(1 for targets in matrix.values() if target_id in targets),
                    submitted_count=len(target_rows),
                    unscored_count=len(target_rows) - len(scored),
                    score=total,
                    trimmed=trimmed,
                    dimension_scores=[
                        CrossReviewResultDimensionSchema(code=item.code, name=item.name, weight=item.weight, score=averages.get(item.code))
                        for item in dimensions
                    ],
                    details=(
                        [
                            CrossReviewResultDetailSchema(
                                rater_dept_name=item.rater_dept_name,
                                reviewer_name=item.reviewer_name,
                                score=round(_cross_weighted_total(scores, dimensions) or 0, 2),
                                remark=item.comment or "",
                                submitted_at=item.created_time.isoformat(),
                            )
                            for item, scores in scored
                        ]
                        if show_details
                        else None
                    ),
                )
            )
        relations = sum(len(targets) for targets in scope.values())
        submitted = sum(
            1
            for item in rows
            if item.rater_dept_id in scope or (view_all and item.rater_dept_id is None and item.dept_id in visible_targets)
        )
        return CrossReviewWorkspaceSchema(
            period_code=period.period_code,
            enabled=enabled,
            peer_weight=int(row.peer_weight) if row is not None else 0,
            anonymous=anonymous,
            trim_extremes=trim_extremes,
            can_configure=admin,
            dimensions=dimensions,
            stats=CrossReviewStatsSchema(
                relations=relations,
                rater_count=len(scope),
                target_count=len({target for targets in scope.values() for target in targets}),
                expected=relations,
                submitted=submitted,
            ),
            tasks=tasks,
            results=results,
        )

    async def submit_cross_review(self, data: CrossReviewSubmitSchema) -> dict[str, Any]:
        """评价部门负责人提交互评；同一被评部门每周期只能提交一次。"""
        period = await self._get_period(data.period_code)
        assert period is not None
        row = await self._cross_config_row(period.id)
        if row is None or not row.enabled:
            raise CustomException(msg="本期未开启跨部门互评", code=RET.FORBIDDEN.code)
        depts = {dept.id: dept for dept, _profile in await self._business_depts()}
        matrix = {
            item.rater_id: item.target_ids
            for item in self._normalize_cross_matrix(self._cross_saved_matrix(row), list(depts))
        }
        if data.dept_id not in matrix.get(data.rater_id, []):
            raise CustomException(msg="该部门不在本期互评关系中", code=RET.FORBIDDEN.code)
        if data.rater_id not in await self._my_head_dept_ids(period.id):
            raise CustomException(msg="仅评价部门负责人可提交互评", code=RET.FORBIDDEN.code)
        if not self._user_id:
            raise CustomException(msg="请先登录", code=RET.FORBIDDEN.code)

        dimensions = self._cross_config_dimensions(row)
        scores = {item.code: float(item.score) for item in data.dimension_scores}
        unknown = sorted(set(scores) - {item.code for item in dimensions})
        if unknown:
            raise CustomException(msg=f"未知的互评维度：{'、'.join(unknown)}", code=RET.PARAMERR.code)
        missing = [item.name for item in dimensions if item.code not in scores]
        if missing:
            raise CustomException(msg=f"以下维度未评分：{'、'.join(missing)}", code=RET.PARAMERR.code)

        existing = (
            await self.db.execute(
                select(CrossReviewModel.id).where(
                    CrossReviewModel.period_id == period.id,
                    CrossReviewModel.dept_id == data.dept_id,
                    CrossReviewModel.reviewer_id == self._user_id,
                    CrossReviewModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().first()
        if existing is not None:
            raise CustomException(msg="您已对该部门提交过本周期的评价，不可重复提交", code=RET.DATAEXIST.code)

        dept = depts[data.dept_id]
        rater = depts[data.rater_id]
        payload = [
            {"dimensionId": item.code, "dimensionName": item.name, "score": scores[item.code]}
            for item in dimensions
        ]
        record = CrossReviewModel(
            period_id=period.id,
            dept_id=dept.id,
            dept_name=dept.name,
            rater_dept_id=rater.id,
            rater_dept_name=rater.name,
            reviewer_id=self._user_id,
            reviewer_name=self._user_name,
            dimension_scores=payload,
            comment=data.remark,
            created_id=self._user_id,
            updated_id=self._user_id,
        )
        self.db.add(record)
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_CREATE,
            AUDIT_MODULE_REVIEW,
            "cross_review",
            record.id,
            f"{rater.name}→{dept.name} {period.period_code} 跨部门互评",
            f"提交跨部门互评：{rater.name} 评价 {dept.name}",
            after_data={"rater_dept_id": rater.id, "dept_id": dept.id, "dimension_count": len(payload)},
        )
        if row.peer_weight:
            await SummaryService(self.auth, self.db)._recalculate_period(period)
        return {"success": True, "id": record.id, "score": round(_cross_weighted_total(scores, dimensions) or 0, 2)}

    async def cross_review_summary_input(self, period_code: str) -> tuple[int, dict[int, float]]:
        """组织绩效汇总的互评输入：互评权重与被评部门综合得分；未开启时权重为 0。"""
        period = await self._cross_config_period(period_code)
        row = await self._cross_config_row(period.id) if period is not None else None
        if row is None or not row.enabled or row.peer_weight <= 0:
            return 0, {}
        dimensions = self._cross_config_dimensions(row)
        rows = (
            await self.db.execute(
                select(CrossReviewModel).where(
                    CrossReviewModel.period_id == period.id,
                    CrossReviewModel.dept_id.is_not(None),
                    CrossReviewModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().all()
        grouped: dict[int, list[dict[str, float]]] = {}
        for item in rows:
            grouped.setdefault(item.dept_id, []).append(_cross_scores(item.dimension_scores))
        scores: dict[int, float] = {}
        for dept_id, scores_list in grouped.items():
            total, _averages, _trimmed = _cross_aggregate(scores_list, dimensions, bool(row.trim_extremes))
            if total is not None:
                scores[dept_id] = total
        return int(row.peer_weight), scores

    async def cross_review_enabled_weights(self, period_id: int | None) -> list[tuple[str, int]]:
        """已开启互评、且生效汇总规则为指定规则的周期及其互评权重（供规则保存时校验合计 100%）。"""
        rows = (
            await self.db.execute(
                select(CrossReviewConfigModel, PeriodModel)
                .join(PeriodModel, PeriodModel.id == CrossReviewConfigModel.period_id)
                .where(
                    CrossReviewConfigModel.enabled.is_(True),
                    CrossReviewConfigModel.is_deleted.is_(False),  # noqa: E712
                    PeriodModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).all()
        result: list[tuple[str, int]] = []
        for config, period in rows:
            if period_id is not None:
                if period.id == period_id:
                    result.append((period.period_code, int(config.peer_weight)))
                continue
            own_rule = await self.db.scalar(
                select(PerfSummaryRuleModel.id).where(
                    PerfSummaryRuleModel.period_id == period.id,
                    PerfSummaryRuleModel.is_deleted.is_(False),  # noqa: E712
                )
            )
            if own_rule is None:
                result.append((period.period_code, int(config.peer_weight)))
        return result

    def _assert_cross_admin(self) -> None:
        if not has_admin_privilege(self.auth):
            raise CustomException(msg="仅系统管理员可配置跨部门互评", code=RET.FORBIDDEN.code)

    async def _my_head_dept_ids(self, period_id: int) -> set[int]:
        """当前身份可代表的评价部门（被考核人/乙方负责的部门）。"""
        if not self._user_id:
            return set()
        grants = await role_dept_grants(self.auth, self.db, ROLE_DEPT_HEAD, None, period_id)
        identity = self.auth.identity
        if identity is None:
            return grants
        if identity.get("kind") == "dept" and identity.get("role_code") == ROLE_DEPT_HEAD:
            dept_id = identity.get("dept_id")
            return {dept_id} if dept_id in grants else set()
        return set()

    async def _cross_config_period(self, period_code: str | None) -> PeriodModel | None:
        """配置与任务周期：指定编码优先，否则取当前启用周期。"""
        if period_code:
            return await self._get_period(period_code)
        return (
            await self.db.execute(
                select(PeriodModel)
                .where(PeriodModel.is_deleted.is_(False), PeriodModel.status == 0)
                .order_by(PeriodModel.is_current.desc(), PeriodModel.period_code.desc())
                .limit(1)
            )
        ).scalars().first()

    async def _cross_config_row(self, period_id: int) -> CrossReviewConfigModel | None:
        return (
            await self.db.execute(
                select(CrossReviewConfigModel).where(
                    CrossReviewConfigModel.period_id == period_id,
                    CrossReviewConfigModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars().first()

    @staticmethod
    def _cross_config_dimensions(row: CrossReviewConfigModel | None) -> list[CrossReviewDimensionSchema]:
        if row is None or not row.dimensions:
            return list(CROSS_REVIEW_DIMENSIONS)
        result: list[CrossReviewDimensionSchema] = []
        for item in row.dimensions:
            if not isinstance(item, dict):
                continue
            try:
                result.append(CrossReviewDimensionSchema.model_validate(item))
            except Exception:  # noqa: BLE001 - 历史配置损坏时回退默认模板
                continue
        return result or list(CROSS_REVIEW_DIMENSIONS)

    @staticmethod
    def _cross_saved_matrix(row: CrossReviewConfigModel | None) -> list[CrossReviewMatrixRowSchema]:
        """读取已保存的矩阵；未保存过或结构损坏时返回空（不再生成默认关系）。"""
        if row is None or not isinstance(row.matrix, list):
            return []
        result: list[CrossReviewMatrixRowSchema] = []
        for item in row.matrix:
            if not isinstance(item, dict) or not isinstance(item.get("rater_id"), int):
                continue
            targets = item.get("target_ids")
            result.append(
                CrossReviewMatrixRowSchema(
                    rater_id=item["rater_id"],
                    target_ids=[target for target in targets if isinstance(target, int)] if isinstance(targets, list) else [],
                )
            )
        return result

    @staticmethod
    def _normalize_cross_matrix(
        matrix: list[CrossReviewMatrixRowSchema], dept_ids: list[int]
    ) -> list[CrossReviewMatrixRowSchema]:
        """只保留当前部门、去重、禁止自评，并补齐未配置的评价部门。"""
        valid = set(dept_ids)
        saved = {
            item.rater_id: [target for target in dict.fromkeys(item.target_ids) if target in valid and target != item.rater_id]
            for item in matrix
            if item.rater_id in valid
        }
        return [
            CrossReviewMatrixRowSchema(rater_id=dept_id, target_ids=saved.get(dept_id, []))
            for dept_id in dept_ids
        ]

    def _cross_config_out(
        self, period: PeriodModel | None, row: CrossReviewConfigModel | None, depts: list[tuple[DeptModel, DeptProfileModel | None]]
    ) -> CrossReviewConfigOutSchema:
        return CrossReviewConfigOutSchema(
            period_code=period.period_code if period is not None else "",
            configured=row is not None,
            enabled=bool(row.enabled) if row is not None else False,
            peer_weight=int(row.peer_weight) if row is not None else 0,
            anonymous=bool(row.anonymous) if row is not None else True,
            trim_extremes=bool(row.trim_extremes) if row is not None else True,
            dimensions=self._cross_config_dimensions(row),
            matrix=self._normalize_cross_matrix(self._cross_saved_matrix(row), [dept.id for dept, _profile in depts]),
            depts=[
                CrossReviewConfigDeptSchema(
                    id=dept.id,
                    name=dept.name,
                    dept_type=profile.dept_type if profile is not None else "",
                    head_name=profile.head_name if profile is not None else "",
                )
                for dept, profile in depts
            ],
        )

    @staticmethod
    def _cross_target(
        dept: tuple[DeptModel, DeptProfileModel | None],
        row: CrossReviewModel | None,
        dimensions: list[CrossReviewDimensionSchema],
    ) -> CrossReviewTargetSchema:
        """任务里的被评部门：附带我已提交的评分。"""
        entity, profile = dept
        scores = _cross_scores(row.dimension_scores) if row is not None else {}
        total = _cross_weighted_total(scores, dimensions) if row is not None else None
        return CrossReviewTargetSchema(
            dept_id=entity.id,
            dept_name=entity.name,
            dept_type=profile.dept_type if profile is not None else "",
            head_name=profile.head_name if profile is not None else "",
            submitted=row is not None,
            submitted_at=row.created_time.isoformat() if row is not None else None,
            score=round(total, 2) if total is not None else None,
            remark=(row.comment or "") if row is not None else "",
            dimension_scores=[
                CrossDimensionScoreSchema(code=item.code, score=scores[item.code])
                for item in dimensions
                if item.code in scores
            ],
        )


class SummaryService:
    """绩效汇总：列表 / 统计 / 规则 / 重算 / EMT 校准 / COO 核定 / CEO 核定 / 存档。

    计算链（总体架构 §11.4 + 汇总表 A–AG 列）：
    `comprehensive → 拉平 → 加速 → +EMT/团队/AI → COO 校准 → PBC → +CEO → 最终`。

    其中「拉平、加速系数、封顶值、综合权重、PBC 分档、COO 绩效最终得分」六项**没有正式口径**
    （§14 Q12/Q13），一律从 `biz_perf_summary_rule` 读取，不在代码里写死；规则未配置时只落
    原始得分（合约/述职/不含团队分等），派生系数留空并标记 `rule_missing`，不臆造结果。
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

    async def _ensure_roles(
        self, allowed: frozenset[str], msg: str, *, allow_superuser: bool = True,
    ) -> set[str]:
        codes = await self._role_codes()
        if allow_superuser and has_admin_privilege(self.auth):
            return codes
        if not codes & set(allowed):
            raise CustomException(msg=msg, code=RET.FORBIDDEN.code)
        return codes

    async def _get_period(self, period_code: str | None) -> PeriodModel:
        condition = PeriodModel.period_code == period_code if period_code else PeriodModel.is_current.is_(True)
        period = await self.db.scalar(select(PeriodModel).where(condition, PeriodModel.is_deleted.is_(False)))
        if period is None:
            msg = f"考核周期不存在：{period_code}" if period_code else "请先设置当前考核周期"
            raise CustomException(msg=msg, code=RET.NOT_FOUND.code)
        if not await period_accessible(self.auth, self.db, period.id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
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

    def _summary_stmt(self, period_id: int, search) -> Any:
        """汇总查询条件（列表与统计共用；筛选联动必须同口径）。"""
        stmt = select(PerfSummaryModel).where(PerfSummaryModel.period_id == period_id, PerfSummaryModel.is_deleted.is_(False))
        dept_type = getattr(search, "dept_type", None)
        if dept_type:
            stmt = stmt.where(PerfSummaryModel.org_type.in_(_org_type_variants(dept_type)))
        emt_name = (getattr(search, "emt_name", None) or "").strip()
        if emt_name:
            stmt = stmt.where(PerfSummaryModel.emt_name.ilike(f"%{emt_name}%"))
        keyword = (getattr(search, "keyword", None) or "").strip()
        if keyword:
            pattern = f"%{keyword}%"
            stmt = stmt.where(or_(PerfSummaryModel.dept_name.ilike(pattern), PerfSummaryModel.head_name.ilike(pattern)))
        statuses = [item.strip() for item in (getattr(search, "status", None) or "").split(",") if item.strip()]
        if statuses:
            allowed = {"not_evaluated", "pending_evaluation", "rule_missing", "calculating", "coo_reviewed", "ceo_reviewed", "calibrated", "archived"}
            statuses = [item for item in statuses if item in allowed]
            if statuses:
                stmt = stmt.where(PerfSummaryModel.status.in_(statuses))
        pbc_grade = getattr(search, "pbc_grade", None)
        if pbc_grade:
            stmt = stmt.where(
                func.coalesce(PerfSummaryModel.pbc_adjust, PerfSummaryModel.pbc_proposed, PerfSummaryModel.pbc_grade) == pbc_grade
            )
        if getattr(search, "only_evaluated", False):
            stmt = stmt.where(PerfSummaryModel.status.in_(EVALUATED_SUMMARY_STATUSES))
        return stmt

    async def _summary_rows(self, period_id: int, search=None):
        stmt = self._summary_stmt(period_id, search) if search is not None else select(PerfSummaryModel).where(
            PerfSummaryModel.period_id == period_id, PerfSummaryModel.is_deleted.is_(False)
        )
        order = getattr(search, "sort_by", None) if search is not None else None
        if order == "contract_score":
            stmt = stmt.order_by(PerfSummaryModel.contract_final_score.desc().nullslast(), PerfSummaryModel.id.asc())
        elif order == "dept_name":
            stmt = stmt.order_by(PerfSummaryModel.dept_name.asc(), PerfSummaryModel.id.asc())
        elif order == "final_score":
            stmt = stmt.order_by(PerfSummaryModel.final_score.desc().nullslast(), PerfSummaryModel.id.asc())
        else:
            stmt = stmt.order_by(PerfSummaryModel.final_score.desc().nullslast(), PerfSummaryModel.id.asc())
        return (await self.db.execute(stmt)).scalars().all()

    async def _reviewer_name_map(self, rows: Iterable[PerfSummaryModel]) -> dict[int, str]:
        """批量取 COO/CEO 核定人姓名（避免逐行查询）。"""
        ids = {user_id for row in rows for user_id in (row.coo_reviewer_id, row.ceo_reviewer_id) if user_id}
        if not ids:
            return {}
        return dict((await self.db.execute(select(UserModel.id, UserModel.name).where(UserModel.id.in_(ids)))).all())

    async def page(self, page_no: int, page_size: int, search) -> PageResultSchema[SummaryItemSchema]:
        """绩效汇总分页列表。"""
        codes = await self._ensure_roles(SUMMARY_VIEW_ROLES, msg="无权限查看绩效汇总")
        period = await self._get_period(search.period_code)
        stmt = self._summary_stmt(period.id, search)
        total = (await self.db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
        if search.sort_by == "contract_score":
            order = (PerfSummaryModel.contract_final_score.desc().nullslast(), PerfSummaryModel.id.asc())
        elif search.sort_by == "dept_name":
            order = (PerfSummaryModel.dept_name.asc(), PerfSummaryModel.id.asc())
        elif search.sort_by == "final_score":
            order = (PerfSummaryModel.final_score.desc().nullslast(), PerfSummaryModel.id.asc())
        else:
            order = (PerfSummaryModel.rank.asc().nullslast(), PerfSummaryModel.final_score.desc().nullslast(), PerfSummaryModel.id.asc())
        rows = (
            await self.db.execute(
                stmt.order_by(*order).offset((page_no - 1) * page_size).limit(page_size)
            )
        ).scalars().all()
        name_map = await self._reviewer_name_map(rows)
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_PERF_SUMMARY)
        rule = await self._load_rule(period.id)
        if self.auth.role_permissions is not None:
            # 查询与校准可能来自不同角色，编辑能力按校准接口实际授权计算。
            allowed = self.auth.roles_granting("module_perf:review:calibrate")
            codes = await get_user_role_codes(self.auth.model_copy(update={"allowed_role_codes": allowed}), self.db)
        admin = has_admin_privilege(self.auth)
        items = []
        for row in rows:
            item = self._summary_out(row, period.period_code, name_map, levels)
            item.calculation_issues = self._calculation_issues(row, rule)
            editable = item.evaluated and row.status not in {"calibrated", "archived"} and not item.calculation_issues
            item.can_edit_coo = editable and (admin or (ROLE_COO in codes and ROLE_CEO not in codes))
            item.can_edit_ceo = editable and (admin or (ROLE_CEO in codes and ROLE_COO not in codes))
            items.append(item)
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=items,
        )

    def _summary_out(
        self,
        row: PerfSummaryModel,
        period_code: str,
        name_map: dict[int, str] | None,
        levels: dict[str, str],
    ) -> SummaryItemSchema:
        out = SummaryItemSchema.model_validate(row)
        out.period_code = period_code
        out.archived = row.status == "archived"
        out.evaluated = row.status in EVALUATED_SUMMARY_STATUSES
        out.coo_confirmed = row.coo_reviewed_at is not None
        out.ceo_confirmed = row.ceo_reviewed_at is not None
        names = name_map or {}
        out.coo_reviewer_name = names.get(row.coo_reviewer_id) if row.coo_reviewer_id else None
        out.ceo_reviewer_name = names.get(row.ceo_reviewer_id) if row.ceo_reviewer_id else None
        return mask_hidden_fields(out, levels, SUMMARY_FIELDS)

    async def stats(self, search) -> SummaryStatsSchema:
        """PBC 分布 / 得分分布 / 组织类型雷达（复用列表数据，不另写聚合 SQL）。"""
        await self._ensure_roles(SUMMARY_VIEW_ROLES, msg="无权限查看绩效汇总")
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_PERF_SUMMARY)
        if any(levels.get(code) == "hidden" for code in ("compositeScore", "finalScore", "ranking")):
            return SummaryStatsSchema()
        period = await self._get_period(search.period_code)
        # 分布只统计已评价部门；未/待评价部门不计入 PBC/得分/雷达，避免假分拉低均值。
        rows = [row for row in await self._summary_rows(period.id, search) if row.status in EVALUATED_SUMMARY_STATUSES]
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

    # ==================== 计算规则（口径未确认，全部读配置，不写死） ====================

    async def _load_rule(self, period_id: int) -> PerfSummaryRuleModel | None:
        return await _load_summary_rule(self.db, period_id)

    @staticmethod
    def _by_org_rule(mapping: Any, org_type: str) -> Decimal | None:
        """按组织类型取规则值：精确匹配 → `其他` → `*`；都没有表示未配置。"""
        if not isinstance(mapping, dict):
            return None
        for key in (*_org_type_variants((org_type or "").strip()), "其他", "*"):
            value = mapping.get(key)
            if value not in (None, ""):
                return to_decimal(value)
        return None

    @staticmethod
    def _pbc_grade_by_rule(rule: PerfSummaryRuleModel | None, position: int, total: int) -> str | None:
        """按规则配置的累计占比划分 PBC：第 position 名（1 起）/ total。"""
        items = rule.pbc_json if rule else None
        if not isinstance(items, list) or not items or total <= 0:
            return None
        ordered = sorted(
            (item for item in items if isinstance(item, dict) and item.get("grade")),
            key=lambda item: to_decimal(item.get("ratio"), Decimal("1")),
        )
        if not ordered:
            return None
        ratio = Decimal(position) / Decimal(total)
        for item in ordered:
            if ratio <= to_decimal(item.get("ratio"), Decimal("1")):
                return str(item["grade"])
        return str(ordered[-1]["grade"])

    @staticmethod
    def _assign_ranks(rows: Iterable[PerfSummaryModel], attr: str) -> dict[int, int]:
        """按某列降序给有值的行编名次（1 起），返回 `{行ID: 名次}`。"""
        ordered = sorted(
            (row for row in rows if getattr(row, attr) is not None),
            key=lambda row: to_decimal(getattr(row, attr)),
            reverse=True,
        )
        return {row.id: index + 1 for index, row in enumerate(ordered)}

    @staticmethod
    def _rule_out(rule: PerfSummaryRuleModel, period_code: str | None) -> SummaryRuleOutSchema:
        """ORM 规则行 → 响应对象（JSON 列转列表/字典）。"""
        return SummaryRuleOutSchema(
            id=rule.id,
            period_id=rule.period_id,
            period_code=period_code,
            contract_weight=rule.contract_weight or ZERO,
            goal_weight=rule.goal_weight or ZERO,
            team_weight=rule.team_weight or ZERO,
            ai_weight=rule.ai_weight or ZERO,
            leveling_mode=rule.leveling_mode or "manual",
            acceleration={key: to_decimal(value) for key, value in (rule.acceleration_json or {}).items()},
            caps={key: to_decimal(value) for key, value in (rule.cap_json or {}).items()},
            pbc=[
                {"grade": item.get("grade"), "ratio": to_decimal(item.get("ratio"))}
                for item in (rule.pbc_json or [])
                if isinstance(item, dict) and item.get("grade")
            ],
            coo_final_mode=rule.coo_final_mode or "manual",
            remark=rule.remark or "",
        )

    async def get_rule(self, period_code: str | None) -> SummaryRuleOutSchema | None:
        """查询计算规则：优先本周期，其次全局默认。"""
        await self._ensure_roles(SUMMARY_VIEW_ROLES, msg="无权限查看绩效计算规则")
        period = await self._get_period(period_code) if period_code else None
        rule = await self._load_rule(period.id) if period else await self._load_rule(-1)
        if rule is None:
            return None
        code = period.period_code if period and rule.period_id else None
        return self._rule_out(rule, code)

    async def save_rule(self, data: SummaryRuleConfigSchema) -> SummaryRuleOutSchema:
        """新增/更新计算规则（按周期唯一；`period_id` 为空即全局默认）。"""
        await self._ensure_roles(SUMMARY_CALC_ROLES, msg="无权限配置绩效计算规则")
        period_code: str | None = None
        if data.period_id is not None:
            period = (await self.db.execute(select(PeriodModel).where(PeriodModel.id == data.period_id, PeriodModel.is_deleted.is_(False)))).scalars().first()
            if period is None:
                raise CustomException(msg="考核周期不存在", code=RET.NOT_FOUND.code)
            period_code = period.period_code
        stmt = select(PerfSummaryRuleModel).where(PerfSummaryRuleModel.is_deleted.is_(False))
        stmt = stmt.where(PerfSummaryRuleModel.period_id == data.period_id) if data.period_id is not None else stmt.where(PerfSummaryRuleModel.period_id.is_(None))
        rule = (await self.db.execute(stmt)).scalars().first()
        total = data.contract_weight + data.goal_weight + data.team_weight + data.ai_weight
        for code, peer_weight in await ReviewService(self.auth, self.db).cross_review_enabled_weights(data.period_id):
            if total + peer_weight != HUNDRED:
                raise CustomException(
                    msg=f"{code} 已开启跨部门互评：合约/述职权重与互评权重 {peer_weight}% 合计须为 100%（当前 {quantize(total)}% + {peer_weight}%）",
                    code=RET.PARAMERR.code,
                )
        values = {
            "contract_weight": data.contract_weight,
            "goal_weight": data.goal_weight,
            "team_weight": data.team_weight,
            "ai_weight": data.ai_weight,
            "leveling_mode": data.leveling_mode,
            "acceleration_json": {key: str(value) for key, value in data.acceleration.items()},
            "cap_json": {key: str(value) for key, value in data.caps.items()},
            "pbc_json": [{"grade": item.grade, "ratio": str(item.ratio)} for item in data.pbc],
            "coo_final_mode": data.coo_final_mode,
            "remark": data.remark,
        }
        if rule is None:
            rule = PerfSummaryRuleModel(period_id=data.period_id, created_id=self._user_id, updated_id=self._user_id, **values)
            self.db.add(rule)
        else:
            for field, value in values.items():
                setattr(rule, field, value)
            rule.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            "perf_summary_rule",
            rule.id,
            period_code or "全局默认",
            f"保存绩效计算规则：{period_code or '全局默认'}",
            after_data={"period_code": period_code, **{key: str(value) for key, value in values.items() if key.endswith("_weight")}},
        )
        return self._rule_out(rule, period_code)

    @staticmethod
    def _org_score_range(org_type: str) -> str:
        """组织类型 → 组织绩效赋分区间（总体架构 §11.1，已确认口径）。"""
        if "经营体" in (org_type or "") and "非经营体" not in (org_type or ""):
            return "0.8-1.3"
        if "有战略" in (org_type or ""):
            return "0.8-1.2"
        if "无战略" in (org_type or ""):
            return "0.9-1.1"
        return ""

    @staticmethod
    def _rank_values(values: dict[int, Decimal | None]) -> dict[int, int]:
        """按值降序编名次（1 起）；无值的行不参与。"""
        ordered = sorted(((row_id, value) for row_id, value in values.items() if value is not None), key=lambda item: to_decimal(item[1]), reverse=True)
        return {row_id: index + 1 for index, (row_id, _value) in enumerate(ordered)}

    async def recalculate(self, period_code: str) -> dict[str, Any]:
        """按规则配置重算整周期；已存档记录保持冻结，规则未配置时不臆造派生系数。"""
        await self._ensure_roles(SUMMARY_CALC_ROLES, msg="无权限重新计算绩效汇总")
        period = await self._get_period(period_code)
        return await self._recalculate_period(period)

    async def _lock_period(self, period_id: int) -> None:
        await self.db.execute(select(PeriodModel.id).where(PeriodModel.id == period_id).with_for_update())

    async def _recalculate_period(self, period: PeriodModel) -> dict[str, Any]:
        """上游已鉴权写入与手动重算共用，计算结果不向上游调用者返回。"""
        await self._lock_period(period.id)
        rule = await self._load_rule(period.id)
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
        # 排名和拉平依赖整组数据，重算后不能沿用旧签批。
        for row in existing_rows:
            if row.status not in {"archived", "calibrated"} and (row.coo_reviewed_at or row.ceo_reviewed_at):
                self._clear_signatures(row)

        # P7 评价结果唯一消费入口 `contract-evaluation/v1`：自评/初审/校准/述职一次批量取回，
        # 汇总不再直接读评价表，P7 内部结构变化不影响 P8。
        evaluation_result = await ReviewService(self.auth, self.db)._build_evaluation_result(period, depts)
        evaluation_by_dept = {item.dept_id: item for item in evaluation_result.depts}
        # 合约按（周期, 部门）唯一；只用于名称/UUID 等展示快照，评分与指标明细走评价契约
        contract_rows = (
            await self.db.execute(
                select(ContractModel)
                .where(ContractModel.period_id == period.id, ContractModel.is_deleted.is_(False))
                .order_by(ContractModel.id.desc())
            )
        ).scalars().all()
        contract_by_dept: dict[int, ContractModel] = {}
        for row in contract_rows:
            contract_by_dept.setdefault(row.dept_id, row)

        # 1) 只把「已完成评审(finalized)」的部门计入真实得分；未评价/待评价部门不臆造分数、不参与排名。
        calcs: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        for dept, profile in depts:
            existing = existing_by_dept.get(dept.id)
            # archived = 已存档；calibrated = 迁移进来的历史结果（H1 全量已核定），一律冻结。
            # 历史结果与「本期重算」是两件事，不能被一次重算清零（考核结果不可逆）。
            if existing is not None and existing.status in ("archived", "calibrated"):
                continue
            evaluation_row = evaluation_by_dept.get(dept.id)
            score_review = evaluation_row.score_review if evaluation_row is not None else None
            if score_review is None or score_review.status != "finalized":
                # 有评审但未完成 = 待评价；完全没有评审 = 未评价
                pending.append(
                    {
                        "dept": dept,
                        "profile": profile,
                        "existing": existing,
                        "status": "pending_evaluation" if score_review is not None else "not_evaluated",
                    }
                )
                continue
            presentation = evaluation_row.presentation
            contract_ref = evaluation_row.contract
            contract_row = contract_by_dept.get(dept.id)
            if contract_ref is None or contract_row is None or contract_row.id != contract_ref.contract_id:
                contract_row = contract_row if contract_ref is None else await self.db.get(ContractModel, contract_ref.contract_id)
            calcs.append(
                {
                    "dept": dept,
                    "profile": profile,
                    "existing": existing,
                    "contract_row": contract_row,
                    "evaluation_row": evaluation_row,
                    "contract": evaluation_row.final_score,
                    "no_team": evaluation_row.no_team_score,
                    "goal": presentation.goal_trimmed_score if presentation else ZERO,
                    "team": presentation.team_trimmed_score if presentation else ZERO,
                    "ai": presentation.ai_trimmed_score if presentation else ZERO,
                    "overall": presentation.final_score if presentation else ZERO,
                }
            )

        # 2) 原始分排名（全周期口径，与汇总表「初评排序/去团队排序/三维排序」一致）
        rank_fields = {"initial_rank": "contract", "no_team_rank": "no_team", "goal_rank": "goal", "team_rank": "team", "ai_rank": "ai", "overall_avg_rank": "overall"}
        rank_maps = {rank_attr: self._rank_values({item["dept"].id: item[value_attr] for item in calcs}) for rank_attr, value_attr in rank_fields.items()}

        # 3) 综合得分（权重来自规则）与组内拉平/加速/COO 校准
        weights = (
            (to_decimal(rule.contract_weight), to_decimal(rule.goal_weight), to_decimal(rule.team_weight), to_decimal(rule.ai_weight))
            if rule is not None
            else None
        )
        # 跨部门互评开启后，互评综合得分按配置权重计入综合得分；关闭时权重为 0，等于忽略本项
        peer_weight, peer_scores = await ReviewService(self.auth, self.db).cross_review_summary_input(period.period_code)
        groups: dict[str, list[dict[str, Any]]] = {}
        for calc in calcs:
            contract, goal, team, ai = calc["contract"], calc["goal"], calc["team"], calc["ai"]
            if not weights:
                calc["comprehensive"] = ZERO
                groups.setdefault(calc["profile"].dept_type or "未分类", []).append(calc)
                continue
            numerator = contract * weights[0] + goal * weights[1] + team * weights[2] + ai * weights[3]
            peer = peer_scores.get(calc["dept"].id)
            # 没有互评结果的部门不按 0 分计入：分母扣掉互评权重，按其余权重还原到 100%
            if peer is not None:
                numerator += to_decimal(peer) * peer_weight
            calc["comprehensive"] = quantize(numerator / (HUNDRED if peer is not None else HUNDRED - peer_weight))
            groups.setdefault(calc["profile"].dept_type or "未分类", []).append(calc)

        for org_type, group in groups.items():
            group_avg = sum((item["comprehensive"] for item in group), ZERO) / Decimal(len(group))
            factor = self._by_org_rule(rule.acceleration_json, org_type) if rule else None
            cap = self._by_org_rule(rule.cap_json, org_type) if rule else None
            for item in group:
                item["group_avg"] = group_avg
                existing = item["existing"]
                if rule is not None and rule.leveling_mode == "group_average_ratio":
                    item["leveling"] = quantize(item["comprehensive"] / group_avg, Q4) if group_avg > 0 else None
                else:
                    item["leveling"] = existing.performance_leveling if existing is not None else None
                leveling = item["leveling"]
                item["accelerated"] = quantize(leveling * factor, Q4) if leveling is not None and factor is not None else None
                item["emt"] = existing.emt_adjust if existing is not None else ZERO
                item["team_adjust"] = existing.team_adjust if existing is not None else ZERO
                item["ai_adjust"] = existing.ai_adjust if existing is not None else ZERO
                item["ceo"] = existing.ceo_adjust if existing is not None else ZERO
                accelerated = item["accelerated"]
                total = accelerated + item["emt"] + item["team_adjust"] + item["ai_adjust"] if accelerated is not None else None
                # 封顶值来自规则；未配置则不封顶（不写死 1.15 之类的经验值）
                item["coo_total"] = quantize(min(total, cap) if total is not None and cap is not None else total, Q4) if total is not None else None

        # 4) 组内按 COO 校准分值排名并分 PBC（PBC 规则未配置时留空）
        for _org_type, group in groups.items():
            scored = [item for item in group if item.get("coo_total") is not None]
            ordered = sorted(scored, key=lambda item: to_decimal(item["coo_total"]), reverse=True)
            for item in group:
                item["rank"] = None
                item["pbc"] = None
            for index, item in enumerate(ordered):
                item["rank"] = index + 1
                item["pbc"] = self._pbc_grade_by_rule(rule, index + 1, len(ordered))

        # 5) upsert：已评价部门写真实得分；未/待评价部门只写状态（不覆盖历史分数）
        rule_ready = rule is not None and bool(weights) and sum(weights or (), ZERO) > 0
        for calc in calcs:
            dept: DeptModel = calc["dept"]
            profile: DeptProfileModel = calc["profile"]
            existing: PerfSummaryModel | None = calc["existing"]
            evaluation_row = calc["evaluation_row"]
            contract_id = evaluation_row.contract.contract_id if evaluation_row.contract else None
            contract_uuid = (
                calc["contract_row"].uuid
                if contract_id and calc["contract_row"] is not None and calc["contract_row"].id == contract_id
                else None
            )
            values = {
                "dept_name": dept.name,
                "head_id": profile.head_id,
                "head_name": profile.head_name,
                "org_type": profile.dept_type,
                "org_score_range": self._org_score_range(profile.dept_type),
                "emt_name": calc["contract_row"].emt_name if calc.get("contract_row") is not None else "",
                "contract_id": contract_id,
                "contract_uuid": contract_uuid,
                "score_review_id": evaluation_row.score_review.id if evaluation_row.score_review else None,
                "presentation_score_id": evaluation_row.presentation.id if evaluation_row.presentation else None,
                "evaluation_snapshot": {
                    "contract_version": EVALUATION_RESULT_CONTRACT_VERSION,
                    **evaluation_row.model_dump(mode="json"),
                },
                "contract_final_score": quantize(calc["contract"]),
                "contract_score_note": (
                    f"权重合计 {quantize(evaluation_row.total_weight)}%，已按 100% 同比还原"
                    if evaluation_row.total_weight and evaluation_row.total_weight != HUNDRED
                    else ""
                ),
                "no_team_score": quantize(calc["no_team"]),
                "goal_score": quantize(calc["goal"]),
                "team_score": quantize(calc["team"]),
                "ai_score": quantize(calc["ai"]),
                "overall_avg_score": quantize(calc["overall"]),
                "comprehensive_score": quantize(calc["comprehensive"]),
                "performance_leveling": calc["leveling"],
                "accelerated_score": calc["accelerated"],
                "emt_adjust": calc["emt"],
                "team_adjust": calc["team_adjust"],
                "ai_adjust": calc["ai_adjust"],
                "emt_calibrated_score": calc["emt"],
                "coo_total_score": calc.get("coo_total"),
                "ceo_adjust": calc["ceo"],
                "pbc_grade": calc.get("pbc"),
                "rank": calc.get("rank"),
                "status": "calculating" if rule_ready else "rule_missing",
                "updated_id": self._user_id,
                **{rank_attr: rank_maps[rank_attr].get(dept.id) for rank_attr in rank_fields},
            }
            if existing is None:
                existing = PerfSummaryModel(period_id=period.id, dept_id=dept.id, created_id=self._user_id, **values)
                existing.pbc_proposed = calc.get("pbc")
                self.db.add(existing)
            else:
                for field, value in values.items():
                    setattr(existing, field, value)
                if existing.pbc_proposed is None:
                    existing.pbc_proposed = calc.get("pbc")
            # COO 校准分值之后的字段（②~⑤、最终得分）统一走同一套派生函数，避免两处口径漂移
            self._derive_row(existing, rule, calc.get("group_avg"))
        for calc in pending:
            existing = calc["existing"]
            if existing is not None:
                # 未/待评价不能保留上一轮派生系数，否则页面会把旧结果当成本期真实得分
                existing.status = calc["status"]
                existing.updated_id = self._user_id
                for field in ("contract_final_score", "no_team_score", "goal_score", "team_score", "ai_score", "overall_avg_score", "comprehensive_score", "emt_adjust", "team_adjust", "ai_adjust", "ceo_adjust"):
                    setattr(existing, field, ZERO)
                for field in ("performance_leveling", "accelerated_score", "emt_calibrated_score", "coo_total_score", "coo_final_score", "coo_final_adjusted", "coo_capped_score", "org_calibrated_score", "org_direct_score", "final_score", "rank", "pbc_grade", "initial_rank", "no_team_rank", "goal_rank", "team_rank", "ai_rank", "overall_avg_rank"):
                    setattr(existing, field, None)
                existing.coo_capped = False
                # 稳定关联同步清空：未/待评价时不能继续指向上一轮的评价结果
                for field in ("contract_id", "contract_uuid", "score_review_id", "presentation_score_id", "evaluation_snapshot"):
                    setattr(existing, field, None)
            else:
                self.db.add(
                    PerfSummaryModel(
                        period_id=period.id,
                        dept_id=calc["dept"].id,
                        dept_name=calc["dept"].name,
                        head_id=calc["profile"].head_id,
                        head_name=calc["profile"].head_name,
                        org_type=calc["profile"].dept_type,
                        org_score_range=self._org_score_range(calc["profile"].dept_type),
                        status=calc["status"],
                        created_id=self._user_id,
                        updated_id=self._user_id,
                    )
                )
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            "period",
            period.id,
            period.period_code,
            f"重新计算 {period.period_code} 绩效汇总：{len(calcs)} 个已评价部门计分，{len(pending)} 个未/待评价部门不计分，规则{'已配置' if rule_ready else '未配置'}",
            after_data={"period_code": period.period_code, "dept_count": len(calcs), "pending_count": len(pending), "rule": rule_ready},
        )
        return {"period_code": period.period_code, "dept_count": len(calcs), "rule_configured": rule_ready}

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
        if not await period_accessible(self.auth, self.db, row[0].period_id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
        return row[0], row[1]

    def _calculation_issues(self, row: PerfSummaryModel, rule: PerfSummaryRuleModel | None) -> list[str]:
        """校验原始汇总行，字段脱敏或分数为零均不代表规则缺失。"""
        if row.status in {"not_evaluated", "pending_evaluation", "archived", "calibrated"}:
            return []
        if rule is None or _summary_rule_weight_total(rule) <= ZERO:
            return ["weights"]
        issues = []
        if row.performance_leveling is None:
            issues.append("leveling" if rule.leveling_mode == "manual" else "groupAverage")
        if self._by_org_rule(rule.acceleration_json, row.org_type) is None:
            issues.append("acceleration")
        if rule.coo_final_mode == "manual" and row.coo_final_score is None and row.coo_final_adjusted is None:
            issues.append("cooFinal")
        derived = (row.accelerated_score, row.emt_calibrated_score, row.coo_total_score, row.final_score)
        if not issues and (
            row.status == "rule_missing"
            or any(value is None for value in derived)
            or (rule.coo_final_mode == "delta_from_contract" and row.coo_final_score is None)
        ):
            issues.append("recalculate")
        return issues

    def _require_calculation(self, rows: Iterable[PerfSummaryModel], rule: PerfSummaryRuleModel | None) -> None:
        labels = {
            "weights": "绩效计算规则或综合权重", "leveling": "手工拉平系数",
            "groupAverage": "正数组均值或最新拉平结果", "acceleration": "组织类型加速系数",
            "cooFinal": "COO 人工最终分或自动计算口径", "recalculate": "按当前规则重算的结果",
        }
        for row in rows:
            issues = self._calculation_issues(row, rule)
            if issues:
                missing = "、".join(labels[key] for key in issues)
                raise CustomException(msg=f"{row.dept_name} 缺少{missing}，请补齐后重算", code=RET.PARAMERR.code)

    def _derive_row(self, row: PerfSummaryModel, rule: PerfSummaryRuleModel | None, group_avg: Decimal | None) -> None:
        """按规则重算单行派生字段（拉平 → 加速 → COO 校准 → 最终）。

        规则缺失或口径未配置时，派生字段留空而不是落一个编造值。
        """
        if rule is not None and rule.leveling_mode == "group_average_ratio":
            row.performance_leveling = quantize(row.comprehensive_score / group_avg, Q4) if group_avg and group_avg > 0 else None
        factor = self._by_org_rule(rule.acceleration_json, row.org_type) if rule is not None else None
        leveling = row.performance_leveling
        # 合约分已包含 EMT 的百分制调分，②只记录额外的系数调整，不能重复叠加。
        row.emt_calibrated_score = row.emt_adjust
        if leveling is None or factor is None:
            row.accelerated_score = None
            if rule is None or rule.coo_final_mode == "delta_from_contract":
                row.coo_final_score = None
            row.org_direct_score = None
            row.coo_total_score = None
            row.coo_capped_score = None
            row.coo_capped = False
            row.final_score = None
            return
        row.accelerated_score = quantize(leveling * factor, Q4)
        total = row.accelerated_score + row.emt_adjust + row.team_adjust + row.ai_adjust
        cap = self._by_org_rule(rule.cap_json, row.org_type) if rule is not None else None
        row.coo_capped = cap is not None and total > cap
        capped = min(total, cap) if cap is not None else total
        row.coo_total_score = quantize(capped, Q4)
        row.coo_capped_score = quantize(capped, Q4)
        if rule is not None and rule.coo_final_mode == "delta_from_contract":
            row.coo_final_score = quantize(row.contract_final_score + (capped - row.accelerated_score) * HUNDRED)
        # 组织绩效「直接结果」优先取 COO 校准最终得分（含 AI 红黑榜调整），否则取 COO 校准分值；
        # 「经营体单独校准」为人工口径，填了就以它为准。
        row.org_direct_score = row.coo_final_adjusted if row.coo_final_adjusted is not None else row.coo_capped_score
        base = row.org_calibrated_score if row.org_calibrated_score is not None else row.org_direct_score
        row.final_score = None if base is None else quantize(base + row.ceo_adjust, Q4)

    async def _group_rows(self, period_id: int, org_type: str) -> list[PerfSummaryModel]:
        """同组织类型、未存档的汇总行（排名与拉平口径一致：已存档行冻结不参与）。"""
        return list(
            (
                await self.db.execute(
                    select(PerfSummaryModel).where(
                        PerfSummaryModel.period_id == period_id,
                        PerfSummaryModel.org_type == org_type,
                        PerfSummaryModel.status.in_(EVALUATED_SUMMARY_STATUSES - {"archived", "calibrated"}),
                        PerfSummaryModel.is_deleted.is_(False),
                    )
                )
            ).scalars().all()
        )

    def _refresh_group_rank(self, group_rows: list[PerfSummaryModel], rule: PerfSummaryRuleModel | None) -> None:
        """组内按 COO 校准分值排名并重分 PBC（PBC 规则未配置时置空）。"""
        ordered = sorted(
            (row for row in group_rows if row.coo_total_score is not None),
            key=lambda row: to_decimal(row.coo_total_score),
            reverse=True,
        )
        for index, row in enumerate(ordered):
            row.rank = index + 1
            row.pbc_grade = self._pbc_grade_by_rule(rule, index + 1, len(ordered))
            if row.pbc_adjust:
                row.pbc_grade = row.pbc_adjust

    @staticmethod
    def _clear_signatures(row: PerfSummaryModel) -> None:
        row.coo_reviewer_id = row.ceo_reviewer_id = None
        row.coo_reviewed_at = row.ceo_reviewed_at = None
        row.coo_sign_comment = row.ceo_sign_comment = None

    async def calibrate(self, id: int, data) -> SummaryItemSchema:
        """单行校准：EMT/团队/AI/CEO 加减分与特殊说明，按规则重算本行并刷新同组排名/PBC。"""
        await self._ensure_roles(SUMMARY_CALC_ROLES, msg="无权限校准绩效汇总")
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_PERF_SUMMARY)
        row, period_code = await self._get_summary_row(id)
        await self._lock_period(row.period_id)
        await self.db.refresh(row)
        rule = await self._load_rule(row.period_id)
        self._require_calculation([row], rule)
        if row.status not in EVALUATED_SUMMARY_STATUSES:
            raise CustomException(msg="未完成评价，不能校准", code=RET.PARAMERR.code)
        # finalScore 是系统派生的只读结果。输入项由下方角色白名单限制。
        if (row.special_note or "") != data.special_note:
            assert_editable_fields(levels, {"specialNote"})
        if row.status in {"archived", "calibrated"}:
            raise CustomException(msg="已归档或历史核定记录不可校准", code=RET.PARAMERR.code)
        codes = await self._role_codes()
        is_admin = has_admin_privilege(self.auth)
        is_coo = ROLE_COO in codes
        is_ceo = ROLE_CEO in codes
        if not is_admin:
            if is_coo == is_ceo:
                raise CustomException(msg="请选择 COO 或 CEO 身份后再调整", code=RET.FORBIDDEN.code)
            if is_coo and not is_ceo:
                forbidden = (
                    row.emt_adjust != data.emt_adjust
                    or row.ceo_adjust != data.ceo_adjust
                    or (data.pbc_adjust is not None and (row.pbc_adjust or "") != data.pbc_adjust)
                    or (data.coo_final_adjusted is not None and row.coo_final_adjusted != data.coo_final_adjusted)
                    or (data.org_calibrated_score is not None and row.org_calibrated_score != data.org_calibrated_score)
                    or (row.special_note or "") != data.special_note
                )
                if forbidden:
                    raise CustomException(msg="COO 仅可调整团队建设加减分、AI建设加减分与PBC拟定", code=RET.FORBIDDEN.code)
            elif is_ceo and not is_coo:
                forbidden = (
                    row.emt_adjust != data.emt_adjust
                    or row.team_adjust != data.team_adjust
                    or row.ai_adjust != data.ai_adjust
                    or (data.pbc_proposed is not None and (row.pbc_proposed or "") != data.pbc_proposed)
                    or (data.coo_final_adjusted is not None and row.coo_final_adjusted != data.coo_final_adjusted)
                    or (data.org_calibrated_score is not None and row.org_calibrated_score != data.org_calibrated_score)
                    or (row.special_note or "") != data.special_note
                )
                if forbidden:
                    raise CustomException(msg="CEO 仅可调整⑤CEO加减分与PBC最终结果", code=RET.FORBIDDEN.code)

        records = {
            "emtAdjust": {"value": str(data.emt_adjust), "reason": data.emt_adjust_reason},
            "teamAdjust": {"value": str(data.team_adjust), "reason": data.team_adjust_reason},
            "aiAdjust": {"value": str(data.ai_adjust), "reason": data.ai_adjust_reason},
            "ceoAdjust": {"value": str(data.ceo_adjust), "reason": data.ceo_adjust_reason},
            "cooFinalAdjust": (
                {"value": str(data.coo_final_adjusted), "reason": data.coo_final_adjust_reason}
                if data.coo_final_adjusted is not None
                else None
            ),
            "orgCalibrated": (
                {"value": str(data.org_calibrated_score), "reason": data.org_calibrated_reason}
                if data.org_calibrated_score is not None
                else None
            ),
            "specialNote": data.special_note,
            "pbcProposed": data.pbc_proposed,
            "pbcAdjust": data.pbc_adjust,
        }
        before = {
            "emt_adjust": row.emt_adjust,
            "team_adjust": row.team_adjust,
            "ai_adjust": row.ai_adjust,
            "ceo_adjust": row.ceo_adjust,
            "pbc_proposed": row.pbc_proposed,
            "pbc_adjust": row.pbc_adjust,
            "coo_final_adjusted": row.coo_final_adjusted,
            "org_calibrated_score": row.org_calibrated_score,
            "final_score": row.final_score,
        }
        changed = (
            row.emt_adjust != data.emt_adjust
            or row.team_adjust != data.team_adjust
            or row.ai_adjust != data.ai_adjust
            or row.ceo_adjust != data.ceo_adjust
            or (data.pbc_proposed is not None and row.pbc_proposed != data.pbc_proposed)
            or (data.pbc_adjust is not None and row.pbc_adjust != data.pbc_adjust)
            or (data.coo_final_adjusted is not None and row.coo_final_adjusted != data.coo_final_adjusted)
            or (data.org_calibrated_score is not None and row.org_calibrated_score != data.org_calibrated_score)
            or (row.special_note or "") != data.special_note
        )
        row.emt_adjust = data.emt_adjust
        row.team_adjust = data.team_adjust
        row.ai_adjust = data.ai_adjust
        row.ceo_adjust = data.ceo_adjust
        if data.pbc_proposed is not None:
            row.pbc_proposed = data.pbc_proposed
        if data.pbc_adjust is not None:
            row.pbc_adjust = data.pbc_adjust
            row.pbc_grade = data.pbc_adjust
        if data.coo_final_adjusted is not None:
            row.coo_final_adjusted = data.coo_final_adjusted
        if data.org_calibrated_score is not None:
            row.org_calibrated_score = data.org_calibrated_score
        row.special_note = data.special_note
        row.adjustment_records = records
        row.updated_id = self._user_id
        # 结果发生变化后原核定失效：COO/CEO 需基于新结果重新确认，避免用旧确认掩盖新数值
        if changed and (row.coo_reviewed_at or row.ceo_reviewed_at):
            self._clear_signatures(row)
            row.status = "calculating" if rule is not None else "rule_missing"

        group_rows = await self._group_rows(row.period_id, row.org_type)
        group_avg = (
            sum((item.comprehensive_score for item in group_rows if item.comprehensive_score is not None), ZERO) / Decimal(len(group_rows))
            if group_rows
            else None
        )
        self._derive_row(row, rule, group_avg)
        self._refresh_group_rank(group_rows, rule)
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_UPDATE,
            "perf_summary",
            row.id,
            row.dept_name,
            f"校准 {row.dept_name} 绩效得分",
            before_data=before,
            after_data={"final_score": row.final_score, "adjustment_records": records},
        )
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_PERF_SUMMARY)
        return self._summary_out(row, period_code, None, levels)

    async def mark_coo_reviewed(self, period_code: str, remark: str = "") -> list[PerfSummaryModel]:
        """COO 核定：整周期确认 COO 校准分值与 PBC 结果（规则未配置时拒绝）。

        COO 与 CEO 核定按业务流程图**并行**，互不前置；归档时再校验两方都已核定。
        """
        await self._ensure_roles(
            frozenset({ROLE_COO}), msg="无权限执行 COO 核定", allow_superuser=False
        )
        period = await self._get_period(period_code)
        await self._lock_period(period.id)
        rule = await self._load_rule(period.id)
        if rule is None:
            raise CustomException(msg="绩效计算规则未配置，无法执行 COO 核定", code=RET.PARAMERR.code)
        period_rows = await self._summary_rows(period.id, None)
        self._require_calculation(period_rows, rule)
        rows = [row for row in period_rows if row.status in EVALUATED_SUMMARY_STATUSES and row.status != "archived"]
        if not rows:
            raise CustomException(msg="当前周期没有可核定的绩效汇总记录", code=RET.NOT_FOUND.code)

        groups: dict[str, list[PerfSummaryModel]] = {}
        for row in rows:
            groups.setdefault(row.org_type, []).append(row)
        now = datetime.now(UTC)
        for _org_type, group in groups.items():
            group_avg = sum((item.comprehensive_score for item in group), ZERO) / Decimal(len(group))
            for row in group:
                self._derive_row(row, rule, group_avg)
            self._refresh_group_rank(group, rule)
        for row in rows:
            # CEO 已先行核定时保持 ceo_reviewed，避免并行核定把终态回退成 COO 阶段
            row.status = "ceo_reviewed" if row.ceo_reviewed_at is not None else "coo_reviewed"
            row.coo_reviewer_id = self._user_id
            row.coo_reviewed_at = now
            row.coo_sign_comment = remark
            row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_APPROVE,
            "period",
            period.id,
            period.period_code,
            f"COO 核定 {period.period_code} 绩效汇总：{len(rows)} 条",
            after_data={"coo_reviewed_count": len(rows), "remark": remark},
        )
        return rows

    async def coo_review(self, period_code: str, remark: str = "") -> dict[str, int]:
        """COO 核定（兼容旧路由）。"""
        from app.modules.perf.performance.service import PerformanceService

        result = await PerformanceService(self.auth, self.db).coo_review(period_code, remark)
        return {"coo_reviewed_count": result.count}

    async def mark_ceo_reviewed(self, data: SummaryCeoReviewSchema) -> list[PerfSummaryModel]:
        """CEO 最终核定：逐行加减分与 PBC 调整，落最终组织绩效得分。

        与 COO 核定并行：CEO 可先核定，归档时再校验 COO 是否完成。
        """
        await self._ensure_roles(
            frozenset({ROLE_CEO}), msg="无权限执行 CEO 核定", allow_superuser=False
        )
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_PERF_SUMMARY)
        if any(item.special_note for item in data.items):
            assert_editable_fields(levels, {"specialNote"})
        period = await self._get_period(data.period_code)
        await self._lock_period(period.id)
        rule = await self._load_rule(period.id)
        period_rows = await self._summary_rows(period.id, None)
        self._require_calculation(period_rows, rule)
        rows = [row for row in period_rows if row.status in EVALUATED_SUMMARY_STATUSES and row.status != "archived"]
        if not rows:
            raise CustomException(msg="当前周期没有可核定的绩效汇总记录", code=RET.PARAMERR.code)
        item_map = {item.id: item for item in data.items}
        unknown = [item.id for item in data.items if item.id not in {row.id for row in rows}]
        if unknown:
            raise CustomException(msg=f"汇总记录不存在或不可核定：{unknown}", code=RET.NOT_FOUND.code)

        now = datetime.now(UTC)
        for row in rows:
            item = item_map.get(row.id)
            if item is not None:
                row.ceo_adjust = item.ceo_adjust
                row.adjustment_records = {**(row.adjustment_records or {}), "ceoAdjust": {"value": str(item.ceo_adjust), "reason": item.ceo_adjust_reason}}
                if item.special_note:
                    row.special_note = item.special_note
                row.pbc_adjust = item.pbc_adjust
            base = row.org_calibrated_score if row.org_calibrated_score is not None else row.org_direct_score
            row.final_score = None if base is None else quantize(base + row.ceo_adjust, Q4)
            if row.pbc_adjust:
                row.pbc_grade = row.pbc_adjust
            elif rule is not None and row.rank is not None:
                group_total = len([item_row for item_row in rows if item_row.org_type == row.org_type])
                row.pbc_grade = self._pbc_grade_by_rule(rule, row.rank, group_total)
            row.status = "ceo_reviewed"
            row.ceo_reviewer_id = self._user_id
            row.ceo_reviewed_at = now
            row.ceo_sign_comment = data.remark
            row.updated_id = self._user_id
        await self.db.flush()
        await self._audit(
            AUDIT_TYPE_APPROVE,
            "period",
            period.id,
            period.period_code,
            f"CEO 核定 {period.period_code} 绩效汇总：{len(rows)} 条",
            after_data={"ceo_reviewed_count": len(rows), "remark": data.remark},
        )
        return rows

    async def ceo_review(self, data: SummaryCeoReviewSchema) -> dict[str, int]:
        """CEO 最终核定（兼容旧路由）。"""
        from app.modules.perf.performance.service import PerformanceService

        result = await PerformanceService(self.auth, self.db).ceo_review(data)
        return {"ceo_reviewed_count": result.count}

    async def export_summary(self, search) -> bytes:
        """导出组织绩效汇总宽表（25 列，xlsx）。"""
        await self._ensure_roles(SUMMARY_VIEW_ROLES, msg="无权限导出绩效汇总")
        period = await self._get_period(search.period_code)
        rows = await self._summary_rows(period.id, search)
        if not rows:
            raise CustomException(msg="当前条件下没有可导出的绩效汇总", code=RET.NOT_FOUND.code)
        data = [
            {
                "dept_name": row.dept_name,
                "head_name": row.head_name,
                "org_type": row.org_type,
                "org_score_range": row.org_score_range,
                "emt_name": row.emt_name,
                "overall_avg_score": row.overall_avg_score,
                "contract_note": "",
                "contract_final_score": row.contract_final_score,
                "initial_rank": row.initial_rank,
                "no_team_score": row.no_team_score,
                "no_team_rank": row.no_team_rank,
                "special_note": row.special_note or "",
                "performance_leveling": row.performance_leveling if row.performance_leveling is not None else "",
                "accelerated_score": row.accelerated_score if row.accelerated_score is not None else "",
                "emt_calibrated_score": row.emt_calibrated_score if row.emt_calibrated_score is not None else "",
                "team_adjust": row.team_adjust,
                "ai_adjust": row.ai_adjust,
                "coo_total_score": row.coo_total_score if row.coo_total_score is not None else "",
                "coo_final_score": row.coo_final_score if row.coo_final_score is not None else "",
                "org_calibrated_score": row.org_calibrated_score if row.org_calibrated_score is not None else "",
                "org_direct_score": row.org_direct_score if row.org_direct_score is not None else "",
                "ceo_adjust": row.ceo_adjust,
                "final_score": row.final_score if row.final_score is not None else "",
                "pbc_proposed": row.pbc_proposed or row.pbc_grade or "",
                "pbc_adjust": row.pbc_adjust or "",
            }
            for row in rows
        ]
        mapping = {
            "dept_name": "部门",
            "head_name": "部门负责人",
            "org_type": "组织类型",
            "org_score_range": "组织绩效赋分区间",
            "emt_name": "分管EMT",
            "overall_avg_score": "述职整体平均分",
            "contract_note": "经营合约得分",
            "contract_final_score": "经营合约初评最终分数",
            "initial_rank": "初评排序",
            "no_team_score": "去掉团队指标得分",
            "no_team_rank": "去掉团队排序",
            "special_note": "特殊校准说明",
            "performance_leveling": "绩效拉平",
            "accelerated_score": "①绩效加速后",
            "emt_calibrated_score": "②EMT校准分数",
            "team_adjust": "③团队建设加减分",
            "ai_adjust": "④AI建设加减分",
            "coo_total_score": "COO校准分值",
            "coo_final_score": "COO校准绩效最终得分",
            "org_calibrated_score": "组织绩效（经营体单独校准）",
            "org_direct_score": "组织绩效（直接结果）",
            "ceo_adjust": "⑤CEO加减分",
            "final_score": "最终组织绩效得分",
            "pbc_proposed": "PBC结果（拟定）",
            "pbc_adjust": "PBC调整（最终结果）",
        }
        await self._audit(
            operation_type=AUDIT_TYPE_EXPORT,
            target_type="period",
            target_id=period.id,
            target_name=f"{period.period_code} 绩效汇总导出",
            change_summary=f"导出绩效汇总 {len(rows)} 条",
        )
        return await ExcelUtil.aexport_list2excel(list_data=data, mapping_dict=mapping)

    async def mark_archived(self, period_code: str, *, auto: bool = False) -> list[PerfSummaryModel]:
        """整周期存档：COO 与 CEO 都核定后才可存档，之后不可校准/重算（结果不可逆）。"""
        if not auto:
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
        signed = set(await self.db.scalars(
            select(ContractModel.dept_id).where(
                ContractModel.period_id == period.id,
                ContractModel.sign_status == "both_signed",
                ContractModel.is_deleted.is_(False),
            )
        ))
        # 已签约组织必须完成评价。保留历史有效结果，忽略未签约的空白占位行。
        rows = [row for row in rows if row.dept_id in signed or row.status != "not_evaluated"]
        archived_ids = set(await self.db.scalars(
            select(PerfSummaryModel.dept_id).where(
                PerfSummaryModel.period_id == period.id,
                PerfSummaryModel.is_deleted.is_(False),
                PerfSummaryModel.status == "archived",
            )
        ))
        if signed - archived_ids - {row.dept_id for row in rows}:
            raise CustomException(msg="仍有双签部门未生成绩效汇总，不能存档", code=RET.PARAMERR.code)
        if not rows and not archived_ids:
            raise CustomException(msg="当前周期没有可归档的绩效结果", code=RET.PARAMERR.code)
        self._require_calculation(rows, await self._load_rule(period.id))
        unfinished = [
            row.dept_name
            for row in rows
            # 迁移进来的历史结果（calibrated）没有在线核定时间戳，保留原口径可归档
            if row.status != "calibrated" and (row.status not in EVALUATED_SUMMARY_STATUSES or not (row.coo_reviewed_at and row.ceo_reviewed_at))
        ]
        if unfinished:
            raise CustomException(
                msg=f"以下部门尚未完成 COO/CEO 双方核定，不能存档：{'、'.join(unfinished)}",
                code=RET.PARAMERR.code,
            )
        now = datetime.now(UTC)
        for row in rows:
            if row.status == "calibrated":
                # 历史迁移结果没有在线核定记录，归档时保留来源标记，校验时不误报「核定不完整」
                row.adjustment_records = {**(row.adjustment_records or {}), "archiveSource": "calibrated"}
            row.status = "archived"
            row.archived_at = now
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
        return rows

    async def archive(self, period_code: str) -> dict[str, int]:
        """存档（兼容旧路由）。"""
        from app.modules.perf.performance.service import PerformanceService

        result = await PerformanceService(self.auth, self.db).archive(period_code)
        return {"archived_count": result.count}
