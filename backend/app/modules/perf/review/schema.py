"""绩效业务 · 经营合约评价域 Schema。

入参/出参统一 snake_case，与前端 `src/api/module_perf/review.ts` 一一对应。
分数统一用 `Decimal` 接收，禁止 float 进入业务计算（方案 §7.6）。
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr

# 自评进度 7 档（逐字复刻妙搭 SelfEvaluationItem.progressGrade）
ReviewProgressGrade = Literal[
    "not_started",
    "planning",
    "mid_execution",
    "steady_progress",
    "final_stage",
    "completed",
    "exceeded",
]

# 自评可编辑状态：只有草稿与被驳回允许改写
SELF_EVAL_EDITABLE_STATUSES: frozenset[str] = frozenset({"draft", "rejected"})

# 互评四档
CrossReviewLevel = Literal["excellent", "good", "qualified", "needs_improvement"]


class ReviewPeriodOptionSchema(BaseModel):
    """评价域周期下拉项（评价页只读）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="周期ID")
    period_code: str = Field(description="周期编码")
    name: str = Field(description="周期名称")
    is_current: bool = Field(default=False, description="是否当前周期")


class ReviewDeptOptionSchema(BaseModel):
    """评价域部门下拉项（评价页只读）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="部门ID")
    name: str = Field(description="部门名称")
    dept_type: str = Field(default="", description="部门类型")


class SelfEvalQueryParam(BaseModel):
    """自评查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_id: int | None = Field(default=None, ge=1, description="部门ID；为空取当前用户可访问的第一个部门")


class SelfEvalSaveItemSchema(BaseModel):
    """自评单行入参：只允许写进度档位、完成情况、下季度计划。

    指标名称/权重/目标是评价时点快照，由服务端按 `index_name` 定位已有记录，**不接受前端改写**。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    index_name: str = Field(..., min_length=1, max_length=500, description="指标名称（定位键）")
    progress_grade: ReviewProgressGrade = Field(..., description="进度评价 7 档")
    completion_description: str = Field(default="", max_length=5000, description="完成情况说明")
    next_quarter_plan: str = Field(default="", max_length=5000, description="下季度改进计划")


class SelfEvalBatchSaveSchema(BaseModel):
    """自评整表保存/提交/发起评审入参。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    dept_id: int = Field(..., ge=1, description="部门ID")
    items: list[SelfEvalSaveItemSchema] = Field(..., min_length=1, description="自评行；至少一项")


class SelfEvalOutSchema(BaseSchema):
    """自评行响应（含指标快照）。"""

    period_id: int = Field(description="考核周期ID")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    index_name: str = Field(description="指标名称")
    index_category: str = Field(default="", description="指标类别")
    annual_target: str = Field(default="", description="年度目标值")
    weight: Decimal = Field(default=Decimal("0"), description="权重（百分数）")
    sort_order: int = Field(default=0, description="排序")
    progress_grade: str = Field(default="not_started", description="进度档位")
    self_score: Decimal = Field(default=Decimal("0"), description="档位换算分")
    completion_description: str = Field(default="", description="完成情况说明")
    supporting_materials: str = Field(default="", description="支撑材料")
    next_quarter_plan: str = Field(default="", description="下季度改进计划")
    status: str = Field(default="draft", description="状态")
    reject_reason: str | None = Field(default=None, description="驳回原因")
    submit_count: int = Field(default=0, description="提交次数")
    submitted_at: DateTimeStr | None = Field(default=None, description="提交时间")


class SelfEvalGroupSchema(BaseModel):
    """自评按指标类别分组。"""

    category: str = Field(default="未分类", description="指标类别")
    items: list[SelfEvalOutSchema] = Field(default_factory=list, description="该类别下的指标")


class SelfEvalListOutSchema(BaseModel):
    """自评列表整体响应：`dept_id` 与分组列表。"""

    dept_id: int | None = Field(default=None, description="实际返回的部门ID")
    dept_name: str = Field(default="", description="部门名称")
    period_code: str = Field(default="", description="周期编码")
    overall_status: str = Field(default="draft", description="整表状态（取最高档）")
    groups: list[SelfEvalGroupSchema] = Field(default_factory=list, description="按类别分组")


class InitialReviewScoreItemSchema(BaseModel):
    """初审单项打分。"""

    index_name: str = Field(..., min_length=1, max_length=500, description="指标名称（定位键）")
    review_score: Decimal = Field(..., ge=0, le=150, description="初审单项分（0-150）")
    review_note: str = Field(default="", max_length=2000, description="初审备注")


class InitialReviewApproveSchema(BaseModel):
    """初审通过入参。"""

    dept_id: int = Field(..., ge=1, description="部门ID")
    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    scores: list[InitialReviewScoreItemSchema] = Field(..., min_length=1, description="初审打分；至少一项")


class InitialReviewRejectSchema(BaseModel):
    """初审驳回入参。"""

    dept_id: int = Field(..., ge=1, description="部门ID")
    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    reason: str = Field(..., min_length=1, max_length=2000, description="驳回原因")


class InitialReviewItemSchema(BaseModel):
    """初审明细行：自评快照 + 初审打分。"""

    self_eval_id: int = Field(description="自评记录ID")
    index_name: str = Field(description="指标名称")
    index_category: str = Field(default="", description="指标类别")
    weight: Decimal = Field(default=Decimal("0"), description="权重")
    progress_grade: str = Field(default="not_started", description="自评进度档位")
    self_score: Decimal = Field(default=Decimal("0"), description="自评档位换算分")
    completion_description: str = Field(default="", description="完成情况说明")
    next_quarter_plan: str = Field(default="", description="下季度改进计划")
    review_score: Decimal = Field(default=Decimal("0"), description="初审单项分（未打分为 0）")
    review_note: str = Field(default="", description="初审备注")


class InitialReviewGroupSchema(BaseModel):
    """初审按部门聚合。"""

    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    period_code: str = Field(description="周期编码")
    submit_time: str | None = Field(default=None, description="最晚提交时间")
    items: list[InitialReviewItemSchema] = Field(default_factory=list, description="明细")
    weighted_score: Decimal = Field(default=Decimal("0"), description="自评加权分 = Σ(档位分×权重)/Σ权重")


class ScoreIndicatorDetailSchema(BaseModel):
    """得分评审指标快照。"""

    name: str = Field(default="", max_length=500, description="指标名称")
    type: str = Field(default="", max_length=100, description="指标类型")
    weight: Decimal = Field(default=Decimal("0"), ge=0, le=100, description="权重（百分数）")
    base_score: Decimal = Field(default=Decimal("0"), description="基础分")
    adjust_score: Decimal = Field(default=Decimal("0"), description="细项校正分")
    adjust_reason: str = Field(default="", max_length=2000, description="校正原因")


class ScoreAdjustPairSchema(BaseModel):
    """总体调整的「值 + 原因」对。"""

    value: Decimal = Field(default=Decimal("0"), description="调整值")
    reason: str = Field(default="", max_length=2000, description="调整原因")


class ScoreReviewUpdateSchema(BaseModel):
    """得分评审保存校正入参（四项调整成对提交）。"""

    indicator_details: list[ScoreIndicatorDetailSchema] = Field(default_factory=list, description="指标明细")
    emt_adjust: ScoreAdjustPairSchema = Field(default_factory=ScoreAdjustPairSchema, description="EMT 调整")
    team_adjust: ScoreAdjustPairSchema = Field(default_factory=ScoreAdjustPairSchema, description="团队建设调整")
    ai_adjust: ScoreAdjustPairSchema = Field(default_factory=ScoreAdjustPairSchema, description="AI 建设调整")
    ceo_adjust: ScoreAdjustPairSchema = Field(default_factory=ScoreAdjustPairSchema, description="CEO 调整")


class ScoreReviewRejectSchema(BaseModel):
    """得分评审驳回入参。"""

    reason: str = Field(..., min_length=1, max_length=2000, description="驳回原因")


class ScoreReviewQueryParam(BaseModel):
    """得分评审列表查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_id: int | None = Field(default=None, ge=1, description="部门ID")
    stage: str | None = Field(default=None, max_length=30, description="阶段/状态（支持逗号分隔多个）")
    keyword: str | None = Field(default=None, max_length=100, description="部门名称关键词")


class ScoreReviewItemSchema(BaseSchema):
    """得分评审响应。"""

    self_eval_id: int | None = Field(default=None, description="来源自评ID")
    period_id: int = Field(description="周期ID")
    period_code: str = Field(default="", description="周期编码")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    emt_score: Decimal | None = Field(default=None, description="EMT 阶段得分")
    emt_comment: str | None = Field(default=None, description="EMT 评语")
    emt_reviewer_id: int | None = Field(default=None, description="EMT 评审人ID")
    emt_reviewer_name: str | None = Field(default=None, description="EMT 评审人姓名")
    emt_reviewed_at: DateTimeStr | None = Field(default=None, description="EMT 评审时间")
    coo_score: Decimal | None = Field(default=None, description="COO 阶段得分")
    coo_comment: str | None = Field(default=None, description="COO 评语")
    coo_reviewer_id: int | None = Field(default=None, description="COO 评审人ID")
    coo_reviewer_name: str | None = Field(default=None, description="COO 评审人姓名")
    coo_reviewed_at: DateTimeStr | None = Field(default=None, description="COO 评审时间")
    final_score: Decimal = Field(default=Decimal("0"), description="最终得分")
    adjustment_reason: str | None = Field(default=None, description="驳回原因")
    status: str = Field(default="pending_emt", description="状态")
    review_stage: str = Field(default="emt", description="当前阶段")
    emt_adjust: ScoreAdjustPairSchema = Field(default_factory=ScoreAdjustPairSchema, description="EMT 调整")
    team_adjust: ScoreAdjustPairSchema = Field(default_factory=ScoreAdjustPairSchema, description="团队建设调整")
    ai_adjust: ScoreAdjustPairSchema = Field(default_factory=ScoreAdjustPairSchema, description="AI 建设调整")
    ceo_adjust: ScoreAdjustPairSchema = Field(default_factory=ScoreAdjustPairSchema, description="CEO 调整")
    indicator_details: list[ScoreIndicatorDetailSchema] = Field(default_factory=list, description="指标明细")


class PresentationJudgeScoreSchema(BaseModel):
    """单个评委的三维打分。"""

    judge_id: int | None = Field(default=None, ge=1, description="评委用户ID")
    judge_name: str = Field(default="", max_length=100, description="评委姓名")
    score1: Decimal = Field(default=Decimal("0"), ge=0, le=150, description="目标达成")
    score2: Decimal = Field(default=Decimal("0"), ge=0, le=150, description="组织与团队建设")
    score3: Decimal = Field(default=Decimal("0"), ge=0, le=150, description="AI 建设")
    comment: str = Field(default="", max_length=2000, description="评委备注")


class PresentationSaveSchema(BaseModel):
    """述职打分保存入参（按 dept + period upsert）。"""

    dept_id: int = Field(..., ge=1, description="部门ID")
    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    judge_scores: list[PresentationJudgeScoreSchema] = Field(..., min_length=1, description="评委打分；至少一位")
    overall_comment: str = Field(default="", max_length=5000, description="总体评价")


class PresentationQueryParam(BaseModel):
    """述职打分查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_id: int | None = Field(default=None, ge=1, description="部门ID")


class PresentationScoreItemSchema(BaseSchema):
    """述职打分响应。"""

    period_id: int = Field(description="周期ID")
    period_code: str = Field(default="", description="周期编码")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    presenter_id: int | None = Field(default=None, description="述职人ID")
    presenter_name: str = Field(default="", description="述职人姓名")
    org_type: str = Field(default="", description="组织类型")
    judge_scores: list[PresentationJudgeScoreSchema] = Field(default_factory=list, description="评委打分")
    goal_trimmed_score: Decimal = Field(default=Decimal("0"), description="目标达成去极值分")
    team_trimmed_score: Decimal = Field(default=Decimal("0"), description="团队建设去极值分")
    ai_trimmed_score: Decimal = Field(default=Decimal("0"), description="AI 建设去极值分")
    final_score: Decimal = Field(default=Decimal("0"), description="综合得分")
    overall_comment: str | None = Field(default=None, description="总体评价")
    status: str = Field(default="draft", description="状态")


class CrossDimensionScoreSchema(BaseModel):
    """互评维度评分。"""

    code: str = Field(default="", max_length=50, description="维度编码")
    name: str = Field(default="", max_length=100, description="维度名称快照")
    level: CrossReviewLevel = Field(default="qualified", description="等级")


class CrossReviewDimensionSchema(BaseModel):
    """互评维度模板项。"""

    code: str = Field(description="维度编码")
    name: str = Field(description="维度名称")
    description: str = Field(default="", description="维度说明")
    weight: int = Field(default=0, description="维度权重（百分数，仅展示）")


class CrossReviewDeptSchema(BaseModel):
    """互评部门卡片。"""

    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(description="部门名称")
    dept_type: str = Field(default="", description="部门类型")
    head_name: str = Field(default="", description="部门负责人")
    reviewed: bool = Field(default=False, description="当前用户本周期是否已评价")
    reviewed_time: str | None = Field(default=None, description="提交时间")


class CrossReviewQueryParam(BaseModel):
    """互评部门/模板/提交查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_type: str | None = Field(default=None, max_length=50, description="部门类型")
    keyword: str | None = Field(default=None, max_length=100, description="部门名称关键词")


class CrossReviewSubmitSchema(BaseModel):
    """提交互评入参。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    dept_id: int = Field(..., ge=1, description="被评部门ID")
    dimension_scores: list[CrossDimensionScoreSchema] = Field(..., min_length=1, description="维度评分")
    remark: str = Field(default="", max_length=5000, description="整体评价备注")


class CrossReviewSubmissionSchema(BaseSchema):
    """我的互评提交记录。"""

    period_id: int = Field(description="周期ID")
    period_code: str = Field(default="", description="周期编码")
    dept_id: int | None = Field(default=None, description="被评部门ID")
    dept_name: str = Field(default="", description="被评部门名称")
    template_name: str | None = Field(default=None, description="旧模板名称")
    reviewer_id: int | None = Field(default=None, description="评价人ID")
    reviewer_name: str = Field(default="", description="评价人姓名")
    dimension_scores: list[CrossDimensionScoreSchema] = Field(default_factory=list, description="维度评分")
    remark: str | None = Field(default=None, description="整体评价备注")
    reviewed_time: str | None = Field(default=None, description="提交时间")


class SummaryQueryParam(BaseModel):
    """绩效汇总查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_type: str | None = Field(default=None, max_length=50, description="组织类型")


class SummaryItemSchema(BaseSchema):
    """绩效汇总行。"""

    period_id: int = Field(description="周期ID")
    period_code: str = Field(default="", description="周期编码")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    head_id: int | None = Field(default=None, description="被考核人ID")
    head_name: str = Field(default="", description="被考核人姓名")
    org_type: str = Field(default="", description="组织类型")
    contract_final_score: Decimal = Field(default=Decimal("0"), description="合约初评最终分")
    goal_score: Decimal = Field(default=Decimal("0"), description="目标达成得分")
    team_score: Decimal = Field(default=Decimal("0"), description="团队建设得分")
    ai_score: Decimal = Field(default=Decimal("0"), description="AI 建设得分")
    comprehensive_score: Decimal = Field(default=Decimal("0"), description="综合得分")
    performance_leveling: Decimal = Field(default=Decimal("0"), description="绩效拉平系数")
    accelerated_score: Decimal = Field(default=Decimal("0"), description="绩效加速后系数")
    emt_adjust: Decimal = Field(default=Decimal("0"), description="EMT 校准")
    team_adjust: Decimal = Field(default=Decimal("0"), description="团队加减分")
    ai_adjust: Decimal = Field(default=Decimal("0"), description="AI 加减分")
    coo_capped_score: Decimal = Field(default=Decimal("0"), description="COO 校准封顶后系数")
    ceo_adjust: Decimal = Field(default=Decimal("0"), description="CEO 加减分")
    final_score: Decimal = Field(default=Decimal("0"), description="最终组织绩效系数")
    pbc_grade: str | None = Field(default=None, description="PBC 分档")
    rank: int | None = Field(default=None, description="组内排名")
    adjustment_records: dict | None = Field(default=None, description="四组调整值与原因快照")
    special_note: str | None = Field(default=None, description="特殊说明")
    status: str = Field(default="calculating", description="状态（calculating/calibrated/archived/pending_evaluation/not_evaluated）")
    archived: bool = Field(default=False, description="是否已存档")
    evaluated: bool = Field(default=False, description="是否已完成评价（仅 calibrated/archived 为真实得分；未/待评价分数无意义）")


class SummaryPbcDistributionSchema(BaseModel):
    """PBC 分布项。"""

    grade: str = Field(description="PBC 档位")
    count: int = Field(default=0, description="数量")
    percent: Decimal = Field(default=Decimal("0"), description="占比（%）")


class SummaryScoreDistributionSchema(BaseModel):
    """得分区间分布项。"""

    range: str = Field(description="区间标签")
    count: int = Field(default=0, description="数量")


class SummaryRadarSchema(BaseModel):
    """组织类型 × 维度平均分。"""

    dimension: str = Field(description="维度")
    org_type: str = Field(description="组织类型")
    score: Decimal = Field(default=Decimal("0"), description="平均分")


class SummaryStatsSchema(BaseModel):
    """绩效汇总统计。"""

    total_count: int = Field(default=0, description="总记录数")
    pbc_distribution: list[SummaryPbcDistributionSchema] = Field(default_factory=list, description="PBC 分布")
    score_distribution: list[SummaryScoreDistributionSchema] = Field(default_factory=list, description="得分分布")
    radar_data: list[SummaryRadarSchema] = Field(default_factory=list, description="雷达数据")


class SummaryCalibrateSchema(BaseModel):
    """单行校准入参（值 + 原因成对，原因落 adjustment_records）。"""

    emt_adjust: Decimal = Field(default=Decimal("0"), description="EMT 校准加减分")
    emt_adjust_reason: str = Field(default="", max_length=2000, description="EMT 校准原因")
    team_adjust: Decimal = Field(default=Decimal("0"), description="团队加减分")
    team_adjust_reason: str = Field(default="", max_length=2000, description="团队加减分原因")
    ai_adjust: Decimal = Field(default=Decimal("0"), description="AI 加减分")
    ai_adjust_reason: str = Field(default="", max_length=2000, description="AI 加减分原因")
    ceo_adjust: Decimal = Field(default=Decimal("0"), description="CEO 加减分")
    ceo_adjust_reason: str = Field(default="", max_length=2000, description="CEO 加减分原因")
    special_note: str = Field(default="", max_length=5000, description="特殊说明")


class SummaryPeriodSchema(BaseModel):
    """重算/存档入参。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")


class SummaryRecalculateOutSchema(BaseModel):
    """重算结果摘要。"""

    period_code: str = Field(description="周期编码")
    dept_count: int = Field(default=0, description="重算部门数")


class ReviewOptionsSchema(BaseModel):
    """评价页下拉选项集合。"""

    periods: list[ReviewPeriodOptionSchema] = Field(default_factory=list, description="周期选项")
    depts: list[ReviewDeptOptionSchema] = Field(default_factory=list, description="当前用户可访问部门")
