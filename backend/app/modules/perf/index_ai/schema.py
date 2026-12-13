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
    # 供智约复用的两个开关：关键词只做加分项；部门档案不依赖关键词也能进入上下文。
    keyword_required: bool = Field(default=True, description="关键词是否作为硬过滤条件")
    context_query: str = Field(default="", max_length=2000, description="上下文检索文本；缺省用 keyword")
    include_dept_profile: bool = Field(default=False, description="是否读取目标部门的有效档案")
    include_memory: bool = Field(default=True, description="是否读取组织记忆")
    include_knowledge: bool = Field(default=True, description="是否检索制度知识；草稿填充默认关闭")
    check_duplicates: bool = Field(default=True, description="是否返回精确/语义查重；草稿填充默认关闭")
    # 当前业务页面与草稿类别：只参与相关性判断与结构缺口提示，不改动业务数据。
    page: dict = Field(default_factory=dict, description="页面上下文（页面名/筛选）")
    categories: list[str] = Field(default_factory=list, max_length=30, description="当前草稿已覆盖的指标类别")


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
    source_dept_name: str = ""
    score: float = 0
    reason: str = ""
    matched_on: list[str] = Field(default_factory=list)
    historical_usage: int = 0
    strategy_refs: list[str] = Field(default_factory=list)
    semantic_score: float | None = None
    quality: list[IndexQualityIssue] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    # 来源区分：指标库已有指标 / 建议变更的已有指标 / AI 新生成候选，三者不得混为一谈。
    origin: Literal["library", "change", "ai_generated"] = "library"
    # 推荐依据：每条都带来源类型与可回溯引用，供前端「推荐依据」展示。
    basis: list[dict] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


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
    # 本轮上下文摘要：用了哪些档案/记忆/制度条款，以及排序权重（可解释、可复现）。
    context: dict = Field(default_factory=dict)
    weights: dict = Field(default_factory=dict)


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


class IndexSimilarRequest(BaseModel):
    """指标详情「相似指标」输入：按指标 ID 排除自身。"""

    index_id: int = Field(ge=1, description="指标ID")
    limit: int = Field(default=5, ge=1, le=10, description="返回条数上限")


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
    """新增指标弹窗的 AI 辅助填写输入；智约复用时补充草稿与取数源约束。"""

    description: str = Field(..., min_length=2, max_length=2000, description="自然语言业务描述")
    dept_id: int | None = Field(default=None, ge=1)
    period_id: int | None = Field(default=None, ge=1)
    semantic: bool = Field(default=True, description="是否启用向量语义召回")
    include_memory: bool = Field(default=False, description="是否读取组织记忆")
    categories: list[str] = Field(default_factory=list, max_length=30, description="当前草稿已覆盖的指标类别")
    exclude_names: list[str] = Field(default_factory=list, max_length=100, description="已有指标名称；不重复推荐")
    allowed_types: list[str] = Field(default_factory=list, max_length=10, description="当前身份可维护的指标类型")
    source_depts: list[str] = Field(default_factory=list, max_length=100, description="系统真实取数源部门名称")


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
    source_dept_name: str = Field(default="", max_length=200)


class IndexDraftTimings(BaseModel):
    """智能填充耗时拆分（毫秒）：数据库/检索、上下文组装、模型推理、结果校验。"""

    db_ms: int = 0
    queue_ms: int = 0
    model_ms: int = 0
    validate_ms: int = 0
    total_ms: int = 0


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
    timings: IndexDraftTimings = Field(default_factory=IndexDraftTimings)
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
    source_dept_name: str = ""


# ─────────────────────────── 指标健康度（P6.3） ───────────────────────────


class IndexHealthRuleOut(BaseModel):
    """单条健康度规则结论；``unassessed`` 表示数据不足，不能按 0 分处理。"""

    code: str
    label: str
    status: Literal["pass", "warn", "fail", "unassessed"]
    detail: str = ""
    basis: str = Field(default="", description="计算依据（数据来源与取值）")
    suggestion: str = ""


class IndexHealthDimensionOut(BaseModel):
    """一个治理维度的得分与规则明细；``score`` 为空表示该维度未评估。"""

    code: str
    label: str
    weight: float
    status: Literal["pass", "warn", "fail", "unassessed"]
    score: int | None = None
    rules: list[IndexHealthRuleOut] = Field(default_factory=list)


class IndexGovernanceSuggestionOut(BaseModel):
    """治理建议；``safe=False`` 表示存在引用或在途流程，不可直接废弃。"""

    action: Literal[
        "keep",
        "complete_definition",
        "optimize_formula",
        "check_duplicate",
        "merge",
        "change",
        "deprecate",
        "review",
    ]
    label: str
    reason: str
    safe: bool = True
    blocked_by: list[str] = Field(default_factory=list)


class IndexHealthOut(BaseModel):
    """单个指标的健康度诊断结果；规则版本与依据随结果返回，便于复算与追溯。"""

    index_id: int
    code: str | None = None
    name: str
    index_type: str = ""
    category: str = ""
    status: int = 0
    version: int = 1
    score: int | None = None
    grade: str = ""
    rule_version: str = ""
    dimensions: list[IndexHealthDimensionOut] = Field(default_factory=list)
    unassessed: list[str] = Field(default_factory=list, description="未评估的维度名称")
    relations: dict = Field(default_factory=dict, description="使用频次、引用、版本与在途审批事实")
    suggestions: list[IndexGovernanceSuggestionOut] = Field(default_factory=list)
    facts: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0
    generated_at: str = ""


class IndexHealthRequest(BaseModel):
    """单指标/少量指标健康度诊断输入。"""

    index_ids: list[int] = Field(min_length=1, max_length=50, description="指标ID列表")


class IndexHealthBatchRequest(BaseModel):
    """批量诊断范围：显式选择的指标优先，否则按权限内的筛选条件取数。"""

    index_ids: list[int] = Field(default_factory=list, max_length=200, description="选中的指标ID")
    dept_id: int | None = Field(default=None, ge=1, description="推荐应用组织部门ID")
    category: str | None = Field(default=None, max_length=100)
    index_type: str | None = Field(default=None, max_length=50)
    status: int | None = Field(default=None, ge=0, le=1)
    keyword: str | None = Field(default=None, max_length=500)
    limit: int = Field(default=50, ge=1, le=200, description="筛选结果最多诊断数量")


class IndexHealthBatchOut(BaseModel):
    """批量诊断结果：状态、失败明细与截断标记都如实返回。"""

    status: Literal["completed", "queued", "running", "failed", "cancelled"] = "completed"
    task_id: str | None = None
    total: int = 0
    items: list[IndexHealthOut] = Field(default_factory=list)
    failed: list[dict] = Field(default_factory=list, description="无法诊断的指标与原因")
    summary: dict = Field(default_factory=dict)
    truncated: bool = False
    rule_version: str = ""
    elapsed_ms: int = 0


class IndexContextOut(BaseModel):
    """推荐上下文视图：来源、计数与耗时，供前端「推荐依据」与排查使用。"""

    context: dict = Field(default_factory=dict)
    weights: dict = Field(default_factory=dict)
    generated_at: str = ""


class IndexDraftFromDocumentRequest(BaseModel):
    """从业务资料提取指标候选：只读解析，采纳由人工在前端确认。"""

    document_id: str = Field(min_length=8, max_length=64, description="知识库/档案资料文档ID")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID")
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    semantic: bool = Field(default=False, description="是否同时做语义查重（会调用嵌入服务）")
    limit: int = Field(default=10, ge=1, le=30, description="最多返回的候选数")


class IndexDraftCandidate(BaseModel):
    """一条从资料里提取的候选：保留来源位置与置信度，动作由查重结果决定。"""

    name: str
    definition: str = ""
    formula: str = ""
    target: str = ""
    weight: str = ""
    index_type: str = ""
    measure_dimension: str = ""
    dept_name: str = ""
    period_code: str = ""
    location: str = ""
    source_text: str = ""
    confidence: float = 0
    kind: str = "extracted"
    # create=建议新增 / change=建议在已有指标上调整 / exists=指标库已有
    action: Literal["create", "change", "exists"] = "create"
    matches: list[dict] = Field(default_factory=list, description="查重命中的已有指标")
    needs_review: bool = False


class IndexDraftFromDocumentOut(BaseModel):
    """资料 → 候选 → 查重 的结果；不改动指标库，不自动提交。"""

    document_id: str
    document_title: str = ""
    method: str = ""
    candidates: list[IndexDraftCandidate] = Field(default_factory=list)
    duties: list[dict] = Field(default_factory=list)
    pending: list[dict] = Field(default_factory=list, description="待人工确认项")
    warnings: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0
