"""指标推荐与质量检查的请求/响应契约（只读）。"""

from typing import Literal

from pydantic import BaseModel, Field

from app.modules.perf.index.schema import IndexDuplicateItem


class IndexRecommendRequest(BaseModel):
    """指标推荐输入；部门/周期缺省时取当前业务身份与当前周期。"""

    keyword: str = Field(default="", max_length=500, description="业务主题或指标关键词")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID")
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    limit: int = Field(default=5, ge=1, le=10, description="返回候选数")
    semantic: bool = Field(default=True, description="是否启用向量语义召回")


class IndexQualityCheckRequest(BaseModel):
    """指标质量检查输入：对应指标新增申请的六个核心字段及任务/结果说明。"""

    name: str = Field(..., min_length=1, max_length=500)
    index_type: str = Field(default="", max_length=50)
    category: str = Field(default="", max_length=100)
    attribute: str | None = Field(default=None, max_length=20)
    definition: str = Field(default="", max_length=5000)
    target_ref: str = Field(default="", max_length=5000)
    measure_dimension: str = Field(default="", max_length=2000)
    source_dept_id: int | None = Field(default=None, ge=1)
    task_description: str = Field(default="", max_length=2000)
    result_indicator: str = Field(default="", max_length=2000)
    dept_id: int | None = Field(default=None, ge=1)
    period_id: int | None = Field(default=None, ge=1)


class IndexQualityIssue(BaseModel):
    """单条质量结论；规则结论与 LLM 补充结论使用同一结构。"""

    code: str
    label: str
    status: Literal["pass", "warn", "fail"]
    detail: str = ""
    suggestion: str = ""
    source: Literal["rule", "llm"] = "rule"


class IndexRecommendation(BaseModel):
    """一条指标推荐及可核验依据。"""

    id: int
    name: str
    code: str | None = None
    index_type: str = ""
    category: str = ""
    attribute: str | None = None
    definition: str | None = None
    target_ref: str | None = None
    depts: str | None = None
    source_dept_id: int | None = None
    score: float = 0
    reason: str = ""
    matched_on: list[str] = Field(default_factory=list)
    historical_usage: int = 0
    strategy_refs: list[str] = Field(default_factory=list)
    semantic_score: float | None = None
    quality: list[IndexQualityIssue] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class IndexRecommendOut(BaseModel):
    """推荐结果；facts/evidence/provenance 供前端展示与证据核验。"""

    scope: dict = Field(default_factory=dict)
    keyword: str = ""
    recommendations: list[IndexRecommendation] = Field(default_factory=list)
    duplicate_exact: list[IndexDuplicateItem] = Field(default_factory=list)
    duplicate_semantic: list[IndexDuplicateItem] = Field(default_factory=list)
    facts: list[dict] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)
    provenance: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    generated_at: str = ""


class IndexQualityOut(BaseModel):
    """质量检查结果。"""

    name: str
    score: int = 0
    summary: str = ""
    issues: list[IndexQualityIssue] = Field(default_factory=list)
    duplicate_exact: list[IndexDuplicateItem] = Field(default_factory=list)
    duplicate_semantic: list[IndexDuplicateItem] = Field(default_factory=list)
    facts: list[dict] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)
    provenance: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    generated_at: str = ""


class IndexDuplicateCheckRequest(BaseModel):
    """AI 语义查重输入：名称、定义与目标参考共同决定相似度。"""

    name: str = Field(..., min_length=1, max_length=500)
    definition: str = Field(default="", max_length=5000)
    target_ref: str = Field(default="", max_length=5000)
    category: str = Field(default="", max_length=100)
    dept_id: int | None = Field(default=None, ge=1)


class IndexSimilarItem(BaseModel):
    """相似指标及真实相似度/口径差异；similarity 为空表示关键词降级结果。"""

    id: int
    uuid: str | None = None
    name: str
    code: str | None = None
    index_type: str = ""
    category: str = ""
    definition: str | None = None
    status: int = 0
    version: int = 1
    similarity: float | None = None
    match_type: Literal["exact", "semantic", "keyword"] = "semantic"
    level: Literal["high", "medium", "low", "keyword"] = "medium"
    difference: str = ""
    suggestion: str = ""


class IndexDuplicateCheckOut(BaseModel):
    """查重结果；exact 为精确同名，similar 为语义/关键词相似。"""

    name: str
    exact: list[IndexDuplicateItem] = Field(default_factory=list)
    similar: list[IndexSimilarItem] = Field(default_factory=list)
    has_risk: bool = False
    source: Literal["vector", "keyword", "exact"] = "exact"
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    facts: list[dict] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)
    elapsed_ms: int = 0
    generated_at: str = ""


class _DuplicateDifference(BaseModel):
    index_id: int
    difference: str = ""
    suggestion: str = ""


class DuplicateReview(BaseModel):
    """LLM 只补充口径差异与建议，不改变真实检索分。"""

    items: list[_DuplicateDifference] = Field(default_factory=list)


class IndexDraftRequest(BaseModel):
    """新增指标弹窗的 AI 辅助填写输入。"""

    description: str = Field(..., min_length=2, max_length=2000, description="自然语言业务描述")
    dept_id: int | None = Field(default=None, ge=1)
    period_id: int | None = Field(default=None, ge=1)


class IndexDraftFields(BaseModel):
    """可回填新增指标表单的字段；申请责任部门不在其中，由系统解析。"""

    name: str = Field(default="", max_length=500)
    index_type: str = Field(default="", max_length=50)
    category: str = Field(default="", max_length=100)
    attribute: str | None = Field(default=None, max_length=20)
    definition: str = Field(default="", max_length=5000)
    target_ref: str = Field(default="", max_length=5000)
    measure_dimension: str = Field(default="", max_length=2000)
    source_dept_id: int | None = Field(default=None, ge=1)


class IndexDraftOut(BaseModel):
    """AI 辅助填写结果；basis 为召回依据，便于用户核对。"""

    draft: IndexDraftFields
    basis_id: int | None = None
    basis_name: str = ""
    reason: str = ""
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    facts: list[dict] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)
    provenance: list[dict] = Field(default_factory=list)
    generated_at: str = ""


class _RecommendationItem(BaseModel):
    index_id: int
    reason: str = ""
    suggested_dimension: str = ""


class RecommendationReview(BaseModel):
    """LLM 只补充推荐理由与建议维度，不改变规则召回与排序。"""

    items: list[_RecommendationItem] = Field(default_factory=list)


class _LlmIssue(BaseModel):
    code: str = "llm_consistency"
    label: str
    status: Literal["warn", "fail"] = "warn"
    detail: str = ""
    suggestion: str = ""


class QualityReview(BaseModel):
    """LLM 质量复核结果；确定性规则结论仍以规则为准。"""

    summary: str = ""
    issues: list[_LlmIssue] = Field(default_factory=list)
    suggested_name: str = ""
    suggested_definition: str = ""


class IndexDraftReview(BaseModel):
    """LLM 生成的新增指标草稿字段；不包含申请责任部门。"""

    name: str = ""
    index_type: str = ""
    category: str = ""
    attribute: str = ""
    definition: str = ""
    target_ref: str = ""
    measure_dimension: str = ""
