"""P8 智评输入输出契约。

规则结果直接复用 P7 的 ``ContractRuleResult``（编号/版本/场景/对象/状态/事实/位置/建议），
不另造一套 RulePack 协议。数值一律用字符串或 Decimal，未取得的数据保持 None，
不以 0 或 PASS 冒充。
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.perf.contract_ai.schema import (
    ContractAiCheck,
    ContractRuleResult,
    ContractSemanticIssue,
    RuleStatus,
)
from app.modules.perf.demand.demand_schema import (
    DemandAttachmentSchema,
    DemandDataLinkSchema,
    DemandIndexRefSchema,
)
from app.modules.perf.review.schema import EvaluationResultItemSchema

EvaluationRuleResult = ContractRuleResult

# ==================== 通用作用域 ====================


class EvaluationAiScopeOut(BaseModel):
    """服务端解析后的评价范围；前端只能展示，不能改写。"""

    period_id: int | None = None
    period_code: str = ""
    dept_id: int | None = None
    dept_name: str = ""
    contract_id: int | None = None
    contract_version_no: int | None = None
    self_eval_status: str = ""
    score_review_status: str = ""
    review_stage: str = ""
    editable: bool = False
    can_submit: bool = False


class EvaluationAiQuery(BaseModel):
    """评价 AI 查询的公共入参：周期与部门都必须明确，避免默认值造成越权读取。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_code: str = Field(..., min_length=1, max_length=20, description="考核周期编码")
    dept_id: int = Field(..., ge=1, description="考核部门ID")


# ==================== 上下文 ====================


class EvaluationAiMeasureOut(BaseModel):
    """从原文解析出的数值口径；解析不了时 value 为空，不臆造 0。"""

    raw: str = ""
    value: str | None = None
    unit: str = ""
    parseable: bool = False
    reason: str = ""


class EvaluationAiItemOut(EvaluationResultItemSchema):
    """评价条目 + 证据摘要 + 数据版本（全部来自真实查询）。"""

    evidence_count: int = Field(default=0, ge=0)
    confirmed_evidence_count: int = Field(default=0, ge=0)
    data_version: str = Field(default="", description="该行最近更新时间（有则返回）")
    target_measure: EvaluationAiMeasureOut = Field(default_factory=EvaluationAiMeasureOut)
    actual_measure: EvaluationAiMeasureOut = Field(default_factory=EvaluationAiMeasureOut)
    index_attribute: str = ""


class EvaluationAiContextOut(BaseModel):
    """上下文：只读、无模型调用，供前端面板和 Agent 工具共用。"""

    scope: EvaluationAiScopeOut
    identity: dict = Field(default_factory=dict)
    basic_info: dict = Field(default_factory=dict)
    items: list[EvaluationAiItemOut] = Field(default_factory=list)
    summary: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    generated_at: str = ""
    elapsed_ms: int = 0


# ==================== 数据证据与质量 ====================


class EvaluationEvidenceRef(BaseModel):
    """一条可引用的数据合集证据；保留来源定位与匹配依据。"""

    demand_id: int
    demand_content: str = ""
    status: str = ""
    is_overdue: bool = False
    data_source: str = ""
    provider_dept_name: str = ""
    owner_name: str = ""
    submitted_at: str = ""
    update_note: str = ""
    period_code: str = ""
    relation: str = ""
    attachments: list[DemandAttachmentSchema] = Field(default_factory=list)
    data_links: list[DemandDataLinkSchema] = Field(default_factory=list)
    supporting_indexes: list[DemandIndexRefSchema] = Field(default_factory=list)
    match_method: str = Field(default="none", description="stable_id/name_snapshot/content_overlap/none")
    match_basis: list[str] = Field(default_factory=list)
    locator: str = ""
    data_version: str = ""


class EvaluationEvidenceRow(BaseModel):
    """评价指标与数据证据的匹配结果。"""

    contract_target_id: int | None = None
    index_library_uuid: str | None = None
    index_name: str = ""
    index_version: str = ""
    index_attribute: str = ""
    annual_target: str = ""
    actual_value: str = ""
    unit: str = ""
    weight: str = "0"
    period_code: str = ""
    dept_name: str = ""
    match_status: Literal["confirmed", "pending", "conflict", "none"] = "none"
    match_basis: list[str] = Field(default_factory=list)
    evidence: list[EvaluationEvidenceRef] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    quality: list[EvaluationRuleResult] = Field(default_factory=list)


class EvaluationEvidenceOut(BaseModel):
    scope: EvaluationAiScopeOut
    rule_version: str = ""
    contract_version: str = "data-collection-evidence/v1"
    rows: list[EvaluationEvidenceRow] = Field(default_factory=list)
    summary: dict = Field(default_factory=dict)
    quality: list[EvaluationRuleResult] = Field(default_factory=list)
    facts: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    generated_at: str = ""
    elapsed_ms: int = 0


# ==================== 智能自评 ====================


class EvaluationSelfDraftRequest(EvaluationAiQuery):
    target_ids: list[int] = Field(
        default_factory=list, max_length=200, description="只生成这些合约指标明细；空表示全部"
    )
    semantic: bool = Field(default=False, description="是否追加一次模型润色（默认确定性模板）")
    note: str = Field(
        default="", max_length=500, description="用户补充说明：仅作撰写线索，不新增事实"
    )
    actual_value: str | None = Field(
        default=None,
        max_length=5000,
        description="单指标生成时覆盖实际完成值（页面未保存的输入）；多指标时忽略",
    )


class EvaluationSelfDraftItem(BaseModel):
    contract_target_id: int | None = None
    index_name: str = ""
    annual_target: str = ""
    actual_value: str = ""
    unit: str = ""
    weight: str = "0"
    current_description: str = ""
    proposed_description: str = ""
    proposed_plan: str = ""
    achievement_rate: str | None = Field(default=None, description="实际/目标×100；无法计算时为 None")
    difference: str | None = None
    evidence_refs: list[int] = Field(default_factory=list)
    evidence_status: str = ""
    missing: list[str] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)
    source: Literal["deterministic", "llm_polished"] = "deterministic"
    narrative: str = ""


class EvaluationSelfDraftOut(BaseModel):
    scope: EvaluationAiScopeOut
    status: Literal["completed", "queued", "running", "failed", "cancelled"] = "completed"
    task_id: str | None = None
    items: list[EvaluationSelfDraftItem] = Field(default_factory=list)
    summary: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    error: str = ""
    generated_at: str = ""
    elapsed_ms: int = 0


class EvaluationSelfBatchRequest(EvaluationSelfDraftRequest):
    async_mode: bool = Field(default=False, alias="async", description="超过同步上限或显式开启时走持久任务")

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)


# ==================== RulePack 审查 ====================


class EvaluationReviewRequest(EvaluationAiQuery):
    semantic: bool = Field(default=False, description="是否追加 LLM 语义审查（默认仅确定性规则）")
    refresh: bool = Field(default=False, description="忽略版本缓存，强制重算")


class EvaluationReviewOut(BaseModel):
    period_code: str = ""
    dept_id: int
    contract_id: int | None = None
    content_hash: str = ""
    rule_version: str = ""
    status: Literal["pass", "warn", "fail"] = "pass"
    summary: dict = Field(default_factory=dict)
    rules: list[EvaluationRuleResult] = Field(default_factory=list)
    semantic: list[ContractSemanticIssue] = Field(default_factory=list)
    blocking: list[str] = Field(default_factory=list)
    cached: bool = False
    stale: bool = False
    facts: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    generated_at: str = ""
    elapsed_ms: int = 0


# ==================== 初审意见 ====================


class EvaluationInitialScoreInput(BaseModel):
    """页面当前录入的初审分；只用于本次意见生成，不落库。"""

    contract_target_id: int | None = None
    index_name: str = Field(default="", max_length=500)
    review_score: Decimal | None = Field(default=None, ge=-100, le=150)
    review_note: str = Field(default="", max_length=2000)


class EvaluationInitialOpinionRequest(EvaluationAiQuery):
    scores: list[EvaluationInitialScoreInput] = Field(
        default_factory=list, max_length=200, description="页面未保存的初审分；空表示按已保存数据"
    )


class EvaluationInitialOpinionOut(BaseModel):
    """初审意见草稿：确定性核查事实 + 可选快模型改写；只读、不保存、不审批。"""

    period_code: str = ""
    dept_id: int
    dept_name: str = ""
    opinion: str = ""
    draft: str = ""
    basis: list[str] = Field(default_factory=list)
    model: str = ""
    warnings: list[str] = Field(default_factory=list)
    generated_at: str = ""
    elapsed_ms: int = 0


# ==================== 评分差异 ====================


class EvaluationScoreDiffItem(BaseModel):
    contract_target_id: int | None = None
    index_name: str = ""
    index_type: str = ""
    weight: str = "0"
    cap_score: str = ""
    self_score: str | None = None
    initial_score: str | None = None
    adjust_score: str | None = None
    final_score: str | None = None
    system_final_score: str | None = None
    self_vs_initial: str | None = None
    initial_vs_final: str | None = None
    manual_vs_system: str | None = None
    formula: str = ""
    adjustment_reason: str = ""
    evidence_refs: list[int] = Field(default_factory=list)


class EvaluationScoreDiffOut(BaseModel):
    scope: EvaluationAiScopeOut
    rule_version: str = ""
    totals: dict = Field(default_factory=dict)
    checks: list[EvaluationRuleResult] = Field(default_factory=list)
    items: list[EvaluationScoreDiffItem] = Field(default_factory=list)
    history_compare: dict = Field(default_factory=dict)
    facts: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    generated_at: str = ""
    elapsed_ms: int = 0


# ==================== 审核简报 ====================


class EvaluationBriefRequest(EvaluationAiQuery):
    semantic: bool = Field(default=False, description="是否生成 AI 风险分析（默认只做确定性统计）")
    refresh: bool = Field(default=False, description="忽略版本缓存并重新生成")
    async_mode: bool = Field(default=False, alias="async", description="启用持久任务异步生成")

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)


class EvaluationBriefOut(BaseModel):
    period_code: str = ""
    dept_id: int
    contract_id: int | None = None
    status: Literal["completed", "queued", "running", "failed", "cancelled"] = "completed"
    task_id: str | None = None
    content_hash: str = ""
    rule_version: str = ""
    basic_info: dict = Field(default_factory=dict)
    structure: dict = Field(default_factory=dict)
    scores: dict = Field(default_factory=dict)
    evidence: dict = Field(default_factory=dict)
    quality: list[EvaluationRuleResult] = Field(default_factory=list)
    diffs: dict = Field(default_factory=dict)
    review: dict = Field(default_factory=dict)
    risks: list[ContractAiCheck] = Field(default_factory=list)
    key_checks: list[str] = Field(default_factory=list)
    semantic_summary: str = ""
    facts: list[dict] = Field(default_factory=list)
    cached: bool = False
    stale: bool = False
    model: str = ""
    warnings: list[str] = Field(default_factory=list)
    error: str = ""
    generated_at: str = ""
    elapsed_ms: int = 0


__all__ = [
    "EvaluationAiContextOut",
    "EvaluationAiItemOut",
    "EvaluationAiMeasureOut",
    "EvaluationAiQuery",
    "EvaluationAiScopeOut",
    "EvaluationBriefOut",
    "EvaluationBriefRequest",
    "EvaluationEvidenceOut",
    "EvaluationEvidenceRef",
    "EvaluationEvidenceRow",
    "EvaluationInitialOpinionOut",
    "EvaluationInitialOpinionRequest",
    "EvaluationInitialScoreInput",
    "EvaluationReviewOut",
    "EvaluationReviewRequest",
    "EvaluationRuleResult",
    "EvaluationScoreDiffItem",
    "EvaluationScoreDiffOut",
    "EvaluationSelfBatchRequest",
    "EvaluationSelfDraftItem",
    "EvaluationSelfDraftOut",
    "EvaluationSelfDraftRequest",
    "RuleStatus",
]
