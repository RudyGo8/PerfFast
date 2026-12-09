"""P9 智析 / 智数输入输出契约。

规则结果沿用 P7/P8 的 ``ContractRuleResult``，不另造 RulePack 协议；这里只补充
「参数来源」（业务已确认 / 辅助分析参数）与严重级别。所有数值以字符串或 Decimal
返回，未取得的数据保持 None，不以 0 或 PASS 冒充。
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.perf.contract_ai.schema import ContractRuleResult
from app.modules.perf.demand.demand_schema import DemandIndexRefSchema

ReportType = Literal["dept", "org", "quarter", "risk", "management"]
QueryTopic = Literal[
    "dept_performance",
    "below_target",
    "pending_evaluations",
    "overdue_demands",
    "missing_evidence",
    "dept_trend",
    "contribution",
    "metric_definition",
    "unsupported",
]


class AnalyticsRuleResult(ContractRuleResult):
    """分析规则结论：在 P7 规则契约上补严重级别与参数来源。"""

    severity: Literal["info", "warn", "fail"] = "info"
    parameter_source: Literal["business", "auxiliary", "none"] = "none"


# ==================== 作用域与通用行 ====================


class AnalyticsScopeOut(BaseModel):
    """服务端解析后的分析范围；前端只读。"""

    period_id: int | None = None
    period_code: str = ""
    period_name: str = ""
    dept_id: int | None = None
    dept_name: str = ""
    org_type: str = ""
    generated_at: str = ""
    data_version: str = ""
    rule_version: str = ""
    field_restricted: bool = False
    status_scope: list[str] = Field(default_factory=list)


class AnalyticsAiQuery(BaseModel):
    """分析查询公共入参；周期缺省取当前周期，部门缺省表示整个授权范围。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_code: str | None = Field(default=None, max_length=20, description="考核周期编码；缺省用当前周期")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID；缺省为授权范围内全部")
    org_type: str | None = Field(default=None, max_length=50, description="组织类型筛选（可选）")


class AnalyticsCountsOut(BaseModel):
    """数据状态分层计数：已生效 / 待评价 / 草稿 / 缺失，绝不混合计算。"""

    total: int = 0
    effective: int = 0
    pending: int = 0
    draft: int = 0
    missing: int = 0


class AnalyticsScoreStatsOut(BaseModel):
    """单一尺度得分统计；没有有效数据时全部为 None。"""

    count: int = 0
    average: str | None = None
    median: str | None = None
    minimum: str | None = None
    maximum: str | None = None
    total: str | None = None


class AnalyticsScoresOut(BaseModel):
    """两套尺度分开统计：0-100 综合分与 1.0~1.15 最终系数不得混用。"""

    comprehensive: AnalyticsScoreStatsOut = Field(default_factory=AnalyticsScoreStatsOut)
    final: AnalyticsScoreStatsOut = Field(default_factory=AnalyticsScoreStatsOut)


class AnalyticsDistributionRow(BaseModel):
    name: str
    count: int = 0
    percent: str = "0.00"


class AnalyticsWeightRow(BaseModel):
    """权重结构：按指标类型汇总权重与条数。"""

    name: str
    count: int = 0
    weight: str = "0"
    percent: str = "0.00"


class AnalyticsAchievementSummaryOut(BaseModel):
    total: int = 0
    achieved: int = 0
    below: int = 0
    missing_actual: int = 0
    uncomparable: int = 0
    achievement_rate: str | None = None


class AnalyticsAchievementRow(BaseModel):
    dept_name: str = ""
    index_name: str = ""
    target: str = ""
    actual: str = ""
    unit: str = ""
    achievement_rate: str | None = None
    status: Literal["achieved", "below", "uncomparable", "missing"] = "uncomparable"
    reason: str = ""
    grade: str = ""
    basis: Literal["numeric", "none"] = "none"


class AnalyticsProgressRow(BaseModel):
    stage: str
    label: str
    count: int = 0
    total: int = 0
    percent: str = "0.00"


class AnalyticsStrategyOut(BaseModel):
    """战略跟踪完成情况；周期口径与绩效周期分开展示。"""

    period: str = ""
    quarter: str = ""
    total: int = 0
    reported: int = 0
    completed: int = 0
    at_risk: int = 0
    not_reported: int = 0
    completion_rate: str | None = None
    note: str = ""


class AnalyticsGapOut(BaseModel):
    code: str
    name: str
    count: int = 0
    detail: str = ""


class AnalyticsOverviewOut(BaseModel):
    scope: AnalyticsScopeOut
    counts: AnalyticsCountsOut
    scores: AnalyticsScoresOut
    grade_distribution: list[AnalyticsDistributionRow] = Field(default_factory=list)
    score_distribution: list[AnalyticsDistributionRow] = Field(default_factory=list)
    org_type_distribution: list[AnalyticsDistributionRow] = Field(default_factory=list)
    weight_structure: list[AnalyticsWeightRow] = Field(default_factory=list)
    achievement: AnalyticsAchievementSummaryOut = Field(default_factory=AnalyticsAchievementSummaryOut)
    achievement_rows: list[AnalyticsAchievementRow] = Field(default_factory=list)
    progress: list[AnalyticsProgressRow] = Field(default_factory=list)
    strategy: AnalyticsStrategyOut | None = None
    gaps: list[AnalyticsGapOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ==================== 趋势与对比 ====================


class AnalyticsTrendPoint(BaseModel):
    period_code: str
    period_name: str = ""
    start_date: str = ""
    end_date: str = ""
    status: str = ""
    evaluated: bool = False
    comprehensive_score: str | None = None
    final_score: str | None = None
    change: str | None = None
    growth_rate: str | None = None
    comparable: bool = False
    reason: str = ""


class AnalyticsTrendSeriesOut(BaseModel):
    subject: str
    dimension: str = "final_score"
    points: list[AnalyticsTrendPoint] = Field(default_factory=list)
    direction: Literal["up", "down", "flat", "unknown"] = "unknown"
    warnings: list[str] = Field(default_factory=list)


class AnalyticsScoreCompareRow(BaseModel):
    dept_id: int | None = None
    dept_name: str = ""
    self_weighted_score: str | None = None
    initial_weighted_score: str | None = None
    final_score: str | None = None
    self_vs_final: str | None = None
    rank: int | None = None


class AnalyticsComparabilityOut(BaseModel):
    check: str
    status: Literal["pass", "warn", "unassessed"]
    note: str = ""


class AnalyticsTrendOut(BaseModel):
    scope: AnalyticsScopeOut
    subject_type: Literal["org", "dept"] = "org"
    series: list[AnalyticsTrendSeriesOut] = Field(default_factory=list)
    yoy: AnalyticsTrendPoint | None = None
    qoq: AnalyticsTrendPoint | None = None
    dept_comparison: list[AnalyticsScoreCompareRow] = Field(default_factory=list)
    comparability: list[AnalyticsComparabilityOut] = Field(default_factory=list)
    history_periods: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ==================== 贡献与差异 ====================


class AnalyticsContributionRow(BaseModel):
    index_name: str
    index_type: str = ""
    weight: str = "0"
    self_score: str | None = None
    review_score: str | None = None
    final_score: str | None = None
    benchmark_score: str | None = None
    delta: str | None = None
    weighted_delta: str | None = None
    share: str | None = None
    previous_weight: str | None = None
    weight_change: str | None = None
    weight_effect: str | None = None
    classification: Literal["decomposition", "correlation", "uncomparable"] = "decomposition"
    source: str = ""


class AnalyticsContributionOut(BaseModel):
    scope: AnalyticsScopeOut
    mode: Literal["self_vs_final", "benchmark", "weight_change"] = "self_vs_final"
    method: str = ""
    denominator: str = ""
    benchmark: str = ""
    total_delta: str | None = None
    rows: list[AnalyticsContributionRow] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ==================== 风险诊断 ====================


class AnalyticsRiskOut(BaseModel):
    scope: AnalyticsScopeOut
    rule_version: str
    summary: dict[str, int] = Field(default_factory=dict)
    results: list[AnalyticsRuleResult] = Field(default_factory=list)
    key_checks: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ==================== 智能报告 ====================


class AnalyticsReportSection(BaseModel):
    code: str
    title: str
    content: str = ""
    items: list[dict[str, str]] = Field(default_factory=list)
    source: str = ""


class AnalyticsReportSeries(BaseModel):
    name: str
    data: list[str] = Field(default_factory=list)


class AnalyticsReportChart(BaseModel):
    code: str
    title: str
    chart_type: Literal["bar", "line", "pie"] = "bar"
    categories: list[str] = Field(default_factory=list)
    series: list[AnalyticsReportSeries] = Field(default_factory=list)
    unit: str = ""


class AnalyticsReportTable(BaseModel):
    code: str
    title: str
    columns: list[dict[str, str]] = Field(default_factory=list)
    rows: list[dict[str, str]] = Field(default_factory=list)


class AnalyticsReportOut(BaseModel):
    scope: AnalyticsScopeOut
    report_type: ReportType = "org"
    title: str
    sections: list[AnalyticsReportSection] = Field(default_factory=list)
    charts: list[AnalyticsReportChart] = Field(default_factory=list)
    tables: list[AnalyticsReportTable] = Field(default_factory=list)
    sources: list[dict[str, str]] = Field(default_factory=list)
    key_checks: list[str] = Field(default_factory=list)
    semantic: bool = False
    cache: Literal["hit", "miss", "bypass"] = "bypass"
    warnings: list[str] = Field(default_factory=list)


class AnalyticsReportRequest(AnalyticsAiQuery):
    report_type: ReportType = Field(default="org", description="报告类型")
    semantic: bool = Field(default=False, description="是否追加一次模型润色（默认关闭）")
    refresh: bool = Field(default=False, description="忽略同内容缓存强制重算")


# ==================== 数据质量 ====================


class DataQualityDimensionOut(BaseModel):
    code: str
    name: str
    status: Literal["pass", "warn", "fail", "unassessed"] = "unassessed"
    findings: int = 0
    facts: list[str] = Field(default_factory=list)


class DataQualityFindingOut(BaseModel):
    code: str
    name: str
    dimension: str = ""
    severity: Literal["high", "medium", "low", "info"] = "info"
    object: str = ""
    detail: str = ""
    source: str = ""
    suggestion: str = ""


class DataQualityOut(BaseModel):
    scope: AnalyticsScopeOut
    rule_version: str
    summary: dict[str, int] = Field(default_factory=dict)
    dimensions: list[DataQualityDimensionOut] = Field(default_factory=list)
    findings: list[DataQualityFindingOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ==================== 证据覆盖 ====================


class CoverageRowOut(BaseModel):
    dept_id: int | None = None
    dept_name: str = ""
    index_uuid: str | None = None
    index_name: str
    weight: str = "0"
    demand_ids: list[int] = Field(default_factory=list)
    demand_status: str = "none"
    match_method: str = "none"
    confirmed: bool = False
    candidate: bool = False
    missing_fields: list[str] = Field(default_factory=list)


class CoverageDeptGapOut(BaseModel):
    dept_id: int
    dept_name: str
    indicators: int = 0
    confirmed: int = 0
    pending: int = 0
    missing: int = 0
    coverage_rate: str | None = None


class CoverageDuplicateOut(BaseModel):
    index_name: str
    demand_ids: list[int] = Field(default_factory=list)
    dept_names: list[str] = Field(default_factory=list)


class CoverageOut(BaseModel):
    scope: AnalyticsScopeOut
    summary: dict[str, int] = Field(default_factory=dict)
    rows: list[CoverageRowOut] = Field(default_factory=list)
    dept_gaps: list[CoverageDeptGapOut] = Field(default_factory=list)
    duplicates: list[CoverageDuplicateOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ==================== 数据需求建议 ====================


class DemandSimilarOut(BaseModel):
    demand_id: int
    demand_content: str = ""
    status: str = ""
    reason: str = ""


class DemandDraftOut(BaseModel):
    index_uuid: str | None = None
    index_id: int | None = None
    index_name: str
    category: str = ""
    demand_content: str
    data_source: str = ""
    provider_dept_id: int | None = None
    provider_dept_name: str = ""
    requires_manual_selection: bool = False
    supporting_indexes: list[DemandIndexRefSchema] = Field(default_factory=list)
    similar_demands: list[DemandSimilarOut] = Field(default_factory=list)
    reason: str = ""


class DemandReminderOut(BaseModel):
    demand_id: int
    demand_content: str = ""
    provider_dept_name: str = ""
    owner_name: str = ""
    deadline: str = ""
    status: str = ""
    kind: Literal["overdue", "due_soon", "pending_takeover"] = "pending_takeover"


class DemandSuggestionOut(BaseModel):
    scope: AnalyticsScopeOut
    drafts: list[DemandDraftOut] = Field(default_factory=list)
    reminders: list[DemandReminderOut] = Field(default_factory=list)
    checks: list[AnalyticsRuleResult] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ==================== 自然语言结构化查询 ====================


class DataQueryPlanOut(BaseModel):
    topic: QueryTopic = "unsupported"
    period_code: str = ""
    dept_id: int | None = None
    keyword: str = ""
    limit: int = 20
    matched_by: str = "rule"
    confidence: str = "medium"


class DataQueryRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(..., min_length=1, max_length=500, description="自然语言问题")
    period_code: str | None = Field(default=None, max_length=20, description="考核周期；缺省用当前周期")
    dept_id: int | None = Field(default=None, ge=1, description="部门；趋势/贡献问题必填或从上下文取")
    limit: int = Field(default=20, ge=1, le=200, description="返回行数上限")


class DataQueryOut(BaseModel):
    question: str = ""
    plan: DataQueryPlanOut = Field(default_factory=DataQueryPlanOut)
    status: Literal["ok", "unsupported", "forbidden", "failed"] = "ok"
    answer: str = ""
    columns: list[dict[str, str]] = Field(default_factory=list)
    rows: list[dict[str, str]] = Field(default_factory=list)
    facts: list[dict[str, str]] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ==================== 统计口径问答 ====================


class MetricDefinitionMatchOut(BaseModel):
    index_id: int
    index_uuid: str | None = None
    name: str
    code: str = ""
    index_type: str = ""
    category: str = ""
    status: int = 0
    version: int = 1
    score: int = 0


class MetricDefinitionOut(BaseModel):
    keyword: str = ""
    matches: list[MetricDefinitionMatchOut] = Field(default_factory=list)
    selected: MetricDefinitionMatchOut | None = None
    definition: str = ""
    target_ref: str = ""
    history: str = ""
    source_dept_name: str = ""
    owner_dept_name: str = ""
    unit: str = ""
    related_demand_ids: list[int] = Field(default_factory=list)
    scoring_rule: dict[str, str] = Field(default_factory=dict)
    policy_note: str = ""
    facts: list[dict[str, str]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class MetricDefinitionRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    keyword: str = Field(..., min_length=1, max_length=200, description="指标名称或口径关键词")
    period_code: str | None = Field(default=None, max_length=20, description="用于展示当期评分规则")
