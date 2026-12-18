"""P7 经营合约 AI 的输入输出契约。

数值一律以字符串出入参（与合约模块一致，保留「未填」与小数精度）；规则状态固定为
PASS / WARN / FAIL，未取得数据时为 ``unassessed``，不以 0 分或 PASS 冒充。
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.perf.index_ai.schema import IndexDraftTimings

RuleStatus = Literal["pass", "warn", "fail", "unassessed"]

# ==================== 编制上下文 ====================


class ContractAiScopeOut(BaseModel):
    """本次分析的作用域：来自服务端解析，前端只能展示不能改写。"""

    contract_id: int | None = None
    dept_id: int | None = None
    dept_name: str = ""
    period_id: int | None = None
    period_code: str = ""
    approval_status: str = ""
    editable: bool = False
    can_submit: bool = False


class ContractAiTargetIn(BaseModel):
    """编制页当前草稿的一行（未保存也可分析；不落库）。"""

    seq: int = Field(default=0, ge=0)
    source: str = Field(default="manual", max_length=20)
    strategy_name: str | None = Field(default=None, max_length=200)
    index_name: str | None = Field(default=None, max_length=500)
    index_type: str | None = Field(default=None, max_length=50)
    attribute: str | None = Field(default=None, max_length=20, description="指标属性；未传按权重指标")
    measure_dimension: str | None = Field(default=None, max_length=5000)
    annual_target: str | None = Field(default=None, max_length=200)
    weight: str | None = Field(default=None, max_length=20)
    cap_score: str | None = Field(default=None, max_length=20)
    strategy_level2_id: str | None = Field(default=None, max_length=64)
    index_library_id: str | None = Field(default=None, max_length=64)
    index_library_uuid: str | None = Field(default=None, max_length=64)
    index_snapshot: dict = Field(default_factory=dict)


class ContractAiTargetOut(ContractAiTargetIn):
    """服务端补全后的草稿行（含历史依据）。"""

    historical_usage: int = Field(default=0, ge=0, description="历史合约中的使用次数")
    historical_weights: list[str] = Field(default_factory=list, description="历史权重（去重，字符串）")
    historical_targets: list[str] = Field(default_factory=list, description="历史年度目标值（去重）")
    present_in_draft: bool = Field(default=False, description="当前草稿是否已包含该指标")


class ContractAiContextOut(BaseModel):
    scope: ContractAiScopeOut
    identity: dict = Field(default_factory=dict, description="当前有效业务身份（用户名/部门/角色）")
    dept_profile: dict = Field(default_factory=dict, description="部门业务画像；缺失项明确为空")
    strategies: list[dict] = Field(default_factory=list, description="部门战略承接（真实二级策略）")
    current_targets: list[ContractAiTargetOut] = Field(default_factory=list)
    history: list[dict] = Field(default_factory=list, description="本部门历史合约指标（按周期倒序）")
    warnings: list[str] = Field(default_factory=list)

# ==================== 指标推荐 ====================


class ContractAiDraftRequest(BaseModel):
    """编制顾问请求：部门/周期缺省取当前身份与当前周期；草稿行可为未保存内容。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    dept_id: int | None = Field(default=None, ge=1)
    period_id: int | None = Field(default=None, ge=1)
    contract_id: int | None = Field(default=None, ge=1)
    keyword: str = Field(default="", max_length=500)
    limit: int = Field(default=5, ge=1, le=10)
    targets: list[ContractAiTargetIn] = Field(default_factory=list, max_length=100)


class ContractAiDraftFillRequest(ContractAiDraftRequest):
    """自主新增指标弹窗的智能填充：复用推荐引擎，一次模型调用生成结构化字段。"""

    description: str = Field(..., min_length=2, max_length=2000, description="用户的考核意图")
    allowed_types: list[str] = Field(default_factory=list, max_length=10, description="当前身份可维护的指标类型")


class ContractAiDraftFillFields(BaseModel):
    """可直接回填「自主新增非库指标」表单的字段。"""

    index_type: str = Field(default="", max_length=50)
    index_name: str = Field(default="", max_length=500)
    measure_dimension: str = Field(default="", max_length=500)
    attribute: str = Field(default="", max_length=20)
    annual_target: str = Field(default="", max_length=200)
    data_source_dept: str = Field(default="", max_length=200)
    category: str = Field(default="", max_length=100)


class ContractAiDraftFillOut(BaseModel):
    """智能填充结果：只回填表单草稿，不保存、不提交。"""

    draft: ContractAiDraftFillFields = Field(default_factory=ContractAiDraftFillFields)
    basis_name: str = ""
    reason: str = ""
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    timings: IndexDraftTimings = Field(default_factory=IndexDraftTimings)


class ContractAiRecommendItem(BaseModel):
    """一条真实指标推荐；编号/名称/定义/历史使用与来源均来自业务数据。"""

    index_id: int
    attribute: str = ""
    source_dept_name: str = ""
    code: str | None = None
    name: str
    index_type: str = ""
    category: str = ""
    definition: str | None = None
    measure_dimension: str | None = None
    score: float = 0
    reason: str = ""
    matched_on: list[str] = Field(default_factory=list)
    historical_usage: int = 0
    historical_weights: list[str] = Field(default_factory=list)
    historical_targets: list[str] = Field(default_factory=list)
    strategy_refs: list[str] = Field(default_factory=list)
    present_in_draft: bool = False
    source: str = Field(default="指标库", description="来源（指标库/历史合约/战略承接）")
    # 推荐依据与风险：来源类型 + 可回溯引用，前端「推荐依据」直接展示。
    basis: list[dict] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class ContractAiRecommendOut(BaseModel):
    scope: ContractAiScopeOut
    keyword: str = ""
    items: list[ContractAiRecommendItem] = Field(default_factory=list)
    missing_dimensions: list[dict] = Field(default_factory=list, description="草稿未覆盖的指标分类及可选数量")
    duplicate_names: list[str] = Field(default_factory=list, description="当前草稿内重复指标名称")
    stats: dict = Field(default_factory=dict)
    facts: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    generated_at: str = ""
    elapsed_ms: int = 0

# ==================== 草稿检查 ====================


class ContractAiCheck(BaseModel):
    code: str
    label: str
    status: RuleStatus
    detail: str = ""
    basis: str = ""
    suggestion: str = ""
    location: str = ""
    blocking: bool = Field(default=False, description="是否为提交阶段强制阻断（只来自现有提交校验）")


class ContractAiAnalyzeOut(BaseModel):
    scope: ContractAiScopeOut
    checks: list[ContractAiCheck] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)
    history_comparison: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    generated_at: str = ""
    elapsed_ms: int = 0

# ==================== RulePack 审查 ====================


class ContractRuleResult(BaseModel):
    """一条确定性规则结论；强制阻断只来自现有提交校验。"""

    code: str
    name: str
    version: str
    scenario: str
    object: str = ""
    status: RuleStatus
    blocking: bool = False
    facts: list[str] = Field(default_factory=list)
    location: str = ""
    suggestion: str = ""


class ContractSemanticIssue(BaseModel):
    """LLM 语义审查结论：只作提示，不改变规则结果与提交条件。"""

    code: str
    category: str
    object: str = ""
    status: RuleStatus = "warn"
    detail: str = ""
    suggestion: str = ""
    source: Literal["llm"] = "llm"


class ContractAiReviewRequest(BaseModel):
    contract_id: int = Field(..., ge=1)
    semantic: bool = Field(default=False, description="是否追加 LLM 语义审查（默认只跑确定性规则）")
    refresh: bool = Field(default=False, description="忽略同内容缓存，强制重算")


class ContractAiReviewOut(BaseModel):
    contract_id: int
    version_no: int = 0
    content_hash: str = ""
    rule_version: str = ""
    status: Literal["pass", "warn", "fail"] = "pass"
    summary: dict = Field(default_factory=dict)
    rules: list[ContractRuleResult] = Field(default_factory=list)
    semantic: list[ContractSemanticIssue] = Field(default_factory=list)
    cached: bool = False
    stale: bool = Field(default=False, description="缓存结果与当前内容/规则版本不一致")
    facts: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model: str = ""
    generated_at: str = ""
    elapsed_ms: int = 0

# ==================== 差异化审核视角 ====================


class ContractAiReviewMode(BaseModel):
    """审核视角：服务端由会话身份与审批节点推导，接口不接受前端指定。"""

    role: Literal["emt", "ops", "general"] = "general"
    label: str = ""
    capabilities: list[str] = Field(default_factory=list, description="该视角覆盖的审核能力（展示用，非权限）")
    identity_kind: str = ""
    identity_role: str = ""
    node: str = Field(default="", description="合约当前审批节点 key")
    node_label: str = ""
    at_node: bool = Field(default=False, description="当前身份是否正是该节点的处理人")
    reason: str = ""


class ContractAiPeerOrg(BaseModel):
    dept_id: int
    dept_name: str = ""
    target_count: int = 0
    approval_status: str = ""


class ContractAiPeerBenchmark(BaseModel):
    """同类组织对标：描述性统计，flags 为启发式提示，不阻断审批。"""

    available: bool = False
    reason: str = ""
    period_code: str = ""
    dept_type: str = ""
    scope: str = ""
    orgs: list[ContractAiPeerOrg] = Field(default_factory=list)
    counts: dict = Field(default_factory=dict)
    types: list[dict] = Field(default_factory=list, description="指标类型占比：当前/中位数/均值")
    attributes: list[dict] = Field(default_factory=list, description="指标属性占比：当前/中位数/均值")
    weights: dict = Field(default_factory=dict)
    targets: list[dict] = Field(default_factory=list, description="同名指标目标值差异")
    peers_only: list[str] = Field(default_factory=list, description="同类组织有而本合约没有的指标")
    duplicates: dict = Field(default_factory=dict)
    abnormal: dict = Field(default_factory=dict)
    history: dict = Field(default_factory=dict)
    flags: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ContractAiOpinionItem(BaseModel):
    contract_id: int
    period_code: str = ""
    round: int = 1
    action: str = ""
    operator_name: str = ""
    operated_time: str = ""
    comment: str = ""
    handling: dict = Field(default_factory=dict, description="处理情况：是否重提/是否改动/最终状态")


class ContractAiOpinionSummary(BaseModel):
    available: bool = False
    reason: str = ""
    total: int = 0
    approve: int = 0
    reject: int = 0
    categories: list[dict] = Field(default_factory=list, description="按关键词归类的意见主题")
    items: list[ContractAiOpinionItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

# ==================== 审核简报 ====================


class ContractAiBriefRequest(BaseModel):
    contract_id: int = Field(..., ge=1)
    semantic: bool = Field(default=False, description="是否生成 AI 风险分析（默认只做确定性统计）")
    refresh: bool = Field(default=False, description="忽略缓存并重新生成")
    async_mode: bool = Field(default=False, alias="async", description="启用持久任务异步生成（需 AI 工作进程）")

    model_config = ConfigDict(populate_by_name=True)


class ContractAiBriefOut(BaseModel):
    contract_id: int
    status: Literal["completed", "queued", "running", "failed", "cancelled"] = "completed"
    task_id: str | None = None
    version_no: int = 0
    content_hash: str = ""
    rule_version: str = ""
    mode: ContractAiReviewMode = Field(default_factory=ContractAiReviewMode, description="差异化审核视角")
    basic_info: dict = Field(default_factory=dict)
    structure: dict = Field(default_factory=dict)
    weights: dict = Field(default_factory=dict)
    strategy: dict = Field(default_factory=dict)
    version_diff: dict = Field(default_factory=dict)
    history_compare: dict = Field(default_factory=dict)
    review: dict = Field(default_factory=dict)
    risks: list[ContractAiCheck] = Field(default_factory=list)
    key_checks: list[str] = Field(default_factory=list)
    semantic_summary: str = ""
    peer: ContractAiPeerBenchmark | None = Field(default=None, description="同类组织对标（运营视角）")
    opinions: ContractAiOpinionSummary | None = Field(default=None, description="历史 EMT 意见归纳（运营视角）")
    opinion_draft: str = Field(default="", description="审核意见草稿；仅建议，不自动提交")
    facts: list[dict] = Field(default_factory=list)
    cached: bool = False
    stale: bool = False
    model: str = ""
    warnings: list[str] = Field(default_factory=list)
    error: str = ""
    generated_at: str = ""
    elapsed_ms: int = 0

# ==================== 版本/历史对比 ====================


class ContractAiCompareOut(BaseModel):
    contract_id: int
    basic_info: dict = Field(default_factory=dict)
    version_diff: dict = Field(default_factory=dict)
    history_compare: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)

# ==================== 文档解析 ====================


class ContractDocumentSection(BaseModel):
    title: str = ""
    level: int = 0
    text: str = ""
    location: str = ""


class ContractDocumentTable(BaseModel):
    name: str = ""
    location: str = ""
    rows: list[list[str]] = Field(default_factory=list)


class ContractExtractedItem(BaseModel):
    """从文档中提取的一行指标候选；保留原文与来源定位，等待人工确认。"""

    index_name: str = ""
    definition: str = ""
    formula: str = ""
    annual_target: str = ""
    weight: str = ""
    attribute: str = ""
    index_type: str = ""
    measure_dimension: str = ""
    dept_name: str = ""
    period_code: str = ""
    source_text: str = ""
    location: str = ""
    kind: Literal["extracted", "converted", "inferred", "unrecognized"] = "extracted"
    confidence: float = Field(default=0.0, ge=0, le=1)


class ContractDocumentOut(BaseModel):
    task_id: str | None = None
    status: Literal["completed", "queued", "running", "failed", "cancelled"] = "completed"
    file_name: str = ""
    file_type: str = ""
    file_hash: str = ""
    file_size: int = 0
    parser: str = ""
    sections: list[ContractDocumentSection] = Field(default_factory=list)
    tables: list[ContractDocumentTable] = Field(default_factory=list)
    text_preview: str = ""
    items: list[ContractExtractedItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str = ""
    elapsed_ms: int = 0


class ContractTranslationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contract_id: int = Field(gt=0)
    field: Literal["rejection", "measure_dimension"]
    target_uuid: str | None = Field(default=None, min_length=1, max_length=64)


class ContractTranslationOut(BaseModel):
    source: str
    translation: str
