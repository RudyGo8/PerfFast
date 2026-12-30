"""绩效业务 · 经营合约评价域 Schema。

入参/出参统一 snake_case，与前端 `src/api/module_perf/review.ts` 一一对应。
分数统一用 `Decimal` 接收，禁止 float 进入业务计算（方案 §7.6）。
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr
from app.modules.perf.demand.demand_schema import DemandEvidenceItemSchema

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
    head_name: str = Field(default="", description="部门负责人/述职人")


class SelfEvalQueryParam(BaseModel):
    """自评查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_id: int | None = Field(default=None, ge=1, description="部门ID；为空优先取已发起考核的可访问部门")


class SelfEvalAttachmentSchema(BaseModel):
    """自评附件引用（文件由统一存储接口上传，这里只保存引用）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=255, description="文件名")
    url: str = Field(..., min_length=1, max_length=1000, description="文件地址")
    size: int | None = Field(default=None, ge=0, description="文件大小（字节）")
    type: str | None = Field(default=None, max_length=100, description="文件类型")


class SelfEvalSaveItemSchema(BaseModel):
    """自评单行入参：只允许写实际完成值、进度档位、完成情况、附件与下季度计划。

    指标名称/权重/目标是评价时点快照，由服务端按 `contract_target_id`（合约指标明细稳定 ID）
    定位，**不接受前端改写**；`index_name` 只作展示冗余，未传稳定 ID 时（旧客户端）才回退按名称定位。
    可省略字段表示「不修改」，避免旧客户端整表保存时把未提供的值清空。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    contract_target_id: int | None = Field(default=None, ge=1, description="合约指标明细ID（稳定定位键）")
    index_name: str = Field(default="", max_length=500, description="指标名称（展示冗余；无稳定ID时用于回退定位）")
    actual_value: str | None = Field(default=None, max_length=5000, description="实际完成值（文本，省略则保留）")
    progress_grade: ReviewProgressGrade | None = Field(default=None, description="进度评价 7 档，省略则保留")
    completion_description: str = Field(default="", max_length=5000, description="完成情况说明")
    attachments: list[SelfEvalAttachmentSchema] | None = Field(
        default=None, max_length=20, description="附件引用；省略则保留，传空数组表示清空"
    )
    next_quarter_plan: str = Field(default="", max_length=5000, description="下季度改进计划")

    @model_validator(mode="after")
    def validate_locator(self) -> "SelfEvalSaveItemSchema":
        if not self.contract_target_id and not self.index_name:
            raise ValueError("contract_target_id 与 index_name 至少提供一个")
        return self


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
    contract_target_id: int | None = Field(default=None, description="合约指标明细ID（稳定定位键）")
    index_library_uuid: str | None = Field(default=None, description="指标库条目UUID快照（P6 证据匹配键）")
    index_code: str = Field(default="", description="指标编号")
    index_name: str = Field(description="指标名称")
    index_category: str = Field(default="", description="指标类别")
    attribute: str = Field(default="", description="指标属性（权重指标/底限型指标/红黑榜）")
    annual_target: str = Field(default="", description="年度目标值")
    weight: Decimal = Field(default=Decimal("0"), description="权重（百分数）")
    cap_score: Decimal | None = Field(default=None, description="赋分上限")
    sort_order: int = Field(default=0, description="排序")
    actual_value: str = Field(default="", description="实际完成情况")
    progress_grade: str = Field(default="not_started", description="进度档位")
    self_score: Decimal = Field(default=Decimal("0"), description="档位换算分")
    completion_description: str = Field(default="", description="佐证材料与自评说明")
    attachments: list[SelfEvalAttachmentSchema] = Field(default_factory=list, description="附件引用")
    supporting_materials: str = Field(default="", description="旧支撑材料文本")

    @field_validator("attachments", mode="before")
    @classmethod
    def _empty_attachments(cls, value):
        """历史行/未写过的行 attachments 为 NULL，按空列表输出。"""
        return value or []
    next_quarter_plan: str = Field(default="", description="下季度改进计划")
    # 初审/校准结果只读回显，事实来源仍是 biz_score_review.indicator_details。
    review_score: Decimal | None = Field(default=None, description="初审单项分")
    review_adjust_score: Decimal | None = Field(default=None, description="评审逐项校正分")
    review_final_score: Decimal | None = Field(default=None, description="评审最终单项分（初审+校正）")
    review_weighted_score: Decimal | None = Field(default=None, description="评审加权得分（最终单项分×权重/100）")
    review_comment: str = Field(default="", description="评审意见")
    review_initial_comment: str = Field(default="", description="初审评价意见（校正后仍保留）")
    evidence: list[DemandEvidenceItemSchema] = Field(default_factory=list, description="P6 数据合集证据包")
    status: str = Field(default="draft", description="状态")
    reject_reason: str | None = Field(default=None, description="驳回原因")
    submit_count: int = Field(default=0, description="提交次数")
    submitted_at: DateTimeStr | None = Field(default=None, description="提交时间")


class SelfEvalGroupSchema(BaseModel):
    """自评按指标类别分组。"""

    category: str = Field(default="未分类", description="指标类别")
    items: list[SelfEvalOutSchema] = Field(default_factory=list, description="该类别下的指标")


class SelfEvalProgressSchema(BaseModel):
    """三方并行填报进度（不暴露被行级过滤的指标明细）。"""

    finance_total: int = Field(default=0, description="财务指标总数")
    finance_completed: int = Field(default=0, description="财务指标已完成数")
    team_total: int = Field(default=0, description="团队管理指标总数")
    team_completed: int = Field(default=0, description="团队管理指标已完成数")
    business_total: int = Field(default=0, description="业务/战略指标总数")
    business_completed: int = Field(default=0, description="业务/战略指标已完成数")


class SelfEvalListOutSchema(BaseModel):
    """自评列表整体响应：`dept_id` 与分组列表。"""

    dept_id: int | None = Field(default=None, description="实际返回的部门ID")
    dept_name: str = Field(default="", description="部门名称")
    period_code: str = Field(default="", description="周期编码")
    record_id: int | None = Field(default=None, description="自评主记录ID")
    overall_status: str = Field(default="locked", description="整体状态（locked/self_evaluating/submitted/rejected/archived）")
    contract_no: str = Field(default="", description="合约编号")
    contract_status: str = Field(default="", description="合约状态标签")
    party_b_name: str = Field(default="", description="签约乙方（部门负责人）")
    emt_name: str = Field(default="", description="分管 EMT")
    finance_uploaded: bool = Field(default=False, description="财务指标已上传")
    hrbp_uploaded: bool = Field(default=False, description="团队管理指标已上传")
    assistant_uploaded: bool = Field(default=False, description="业务/战略指标已上传")
    can_save: bool = Field(default=False, description="当前身份是否可保存草稿")
    can_submit: bool = Field(default=False, description="当前身份是否可提交初审（仅被考核人/乙方）")
    role_codes: list[str] = Field(default_factory=list, description="当前用户在本科室的评价角色编码")
    is_admin: bool = Field(default=False, description="是否系统管理员")
    upload_types: list[str] = Field(default_factory=list, description="当前身份可上传的维度（finance/hrbp/assistant）")
    index_write_types: list[str] | None = Field(
        default=None, description="当前身份可写的指标类型；None 表示不限（被考核人/编制人/运营/管理员）"
    )
    visible_types: list[str] | None = Field(
        default=None, description="当前身份可见的指标类型；None 表示不限（财务/人力BP 强制行级过滤）"
    )
    evaluation_launched: bool = Field(
        default=False, description="该部门本期是否已发起考核；未发起时完成情况录入只读"
    )
    evidence_contract_version: str = Field(
        default="data-collection-evidence/v1", description="P6 证据包契约版本"
    )
    progress: SelfEvalProgressSchema = Field(default_factory=SelfEvalProgressSchema, description="三方并行填报进度")
    groups: list[SelfEvalGroupSchema] = Field(default_factory=list, description="按类别分组")


class SelfEvalUploadSchema(SelfEvalBatchSaveSchema):
    """上传入参：先保存当前填报，再按角色标记对应维度已上传。"""

    upload_type: Literal["finance", "hrbp", "assistant"] = Field(..., description="上传维度")


class SelfEvalHistorySchema(BaseModel):
    """自评历史记录（来自业务审计，只追加）。"""

    action: str = Field(description="动作码（save/submit/launch/approve/reject）")
    action_label: str = Field(description="动作名称")
    operator_id: int | None = Field(default=None, description="操作人ID")
    operator_name: str = Field(default="", description="操作人姓名快照")
    operated_time: DateTimeStr = Field(description="操作时间")
    summary: str = Field(default="", description="变更摘要")
    reason: str | None = Field(default=None, description="驳回/退回原因")
    before_status: str | None = Field(default=None, description="变更前状态")
    after_status: str | None = Field(default=None, description="变更后状态")


class InitialReviewScoreItemSchema(BaseModel):
    """初审单项打分（按合约指标明细稳定 ID 定位）。"""

    contract_target_id: int | None = Field(default=None, ge=1, description="合约指标明细ID（稳定定位键）")
    index_name: str = Field(default="", max_length=500, description="指标名称（无稳定ID时回退定位）")
    review_score: Decimal = Field(..., ge=0, le=150, description="初审单项分（0-赋分上限，上限由服务端校验）")
    review_note: str = Field(default="", max_length=2000, description="初审备注")

    @model_validator(mode="after")
    def validate_locator(self) -> "InitialReviewScoreItemSchema":
        if not self.contract_target_id and not self.index_name:
            raise ValueError("contract_target_id 与 index_name 至少提供一个")
        return self


class InitialReviewApproveSchema(BaseModel):
    """初审通过入参。"""

    dept_id: int = Field(..., ge=1, description="部门ID")
    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    scores: list[InitialReviewScoreItemSchema] = Field(..., min_length=1, description="初审打分；至少一项")
    audit_comment: str = Field(default="", max_length=5000, description="总初审意见")


class InitialReviewRejectSchema(BaseModel):
    """初审驳回入参。"""

    dept_id: int = Field(..., ge=1, description="部门ID")
    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    reason: str = Field(..., min_length=1, max_length=2000, description="驳回原因")


class InitialReviewItemSchema(BaseModel):
    """初审明细行：自评快照 + 初审打分。"""

    self_eval_id: int | None = Field(default=None, description="自评记录ID")
    contract_target_id: int | None = Field(default=None, description="合约指标明细ID")
    index_code: str = Field(default="", description="指标编号")
    index_name: str = Field(description="指标名称")
    index_category: str = Field(default="", description="指标类别")
    attribute: str = Field(default="", description="指标属性")
    annual_target: str = Field(default="", description="签约目标值")
    weight: Decimal = Field(default=Decimal("0"), description="权重")
    cap_score: Decimal | None = Field(default=None, description="赋分上限")
    progress_grade: str = Field(default="not_started", description="自评进度档位")
    self_score: Decimal = Field(default=Decimal("0"), description="自评档位换算分")
    actual_value: str = Field(default="", description="自评完成情况")
    completion_description: str = Field(default="", description="佐证材料与自评说明")
    attachments: list[SelfEvalAttachmentSchema] = Field(default_factory=list, description="佐证附件")
    next_quarter_plan: str = Field(default="", description="下季度改进计划")
    review_score: Decimal | None = Field(default=None, description="单项初审得分，未打分为空")
    review_weighted_score: Decimal | None = Field(default=None, description="自动计算得分，未打分为空")
    review_note: str = Field(default="", description="初审情况说明")


class InitialReviewGroupSchema(BaseModel):
    """初审按部门聚合。"""

    audit_id: int | None = Field(default=None, description="初审记录ID")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    period_code: str = Field(description="周期编码")
    audit_status: str = Field(default="pending", description="初审状态")
    submit_time: str | None = Field(default=None, description="最晚提交时间")
    contract_no: str = Field(default="", description="合约编号")
    party_b_name: str = Field(default="", description="签约乙方")
    emt_name: str = Field(default="", description="分管 EMT")
    auditor_name: str = Field(default="", description="初审人")
    audited_at: str | None = Field(default=None, description="初审完成时间")
    audit_comment: str = Field(default="", description="总初审意见")
    pushed_to_calibration_at: str | None = Field(default=None, description="提交校准时间")
    items: list[InitialReviewItemSchema] = Field(default_factory=list, description="明细")
    weighted_score: Decimal = Field(default=Decimal("0"), description="初审综合总分")
    no_team_score: Decimal = Field(default=Decimal("0"), description="不含团队管理指标得分")
    total_weight: Decimal = Field(default=Decimal("0"), description="权重合计（校验是否 100%）")


class InitialReviewQueryParam(BaseModel):
    """初审列表查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    status: str | None = Field(default=None, max_length=30, description="初审状态；为空=全部")
    keyword: str | None = Field(default=None, max_length=100, description="部门关键词")


class InitialReviewStatsSchema(BaseModel):
    """初审统计卡。"""

    pending: int = Field(default=0, description="待初审")
    audit_passed_pending_submit: int = Field(default=0, description="已初审待提交")
    rejected: int = Field(default=0, description="已驳回待修改")


class InitialReviewModifySchema(BaseModel):
    """已初审待提交阶段的修改入参。"""

    audit_id: int = Field(..., ge=1, description="初审记录ID")
    scores: list[InitialReviewScoreItemSchema] = Field(..., min_length=1, description="初审打分")
    audit_comment: str = Field(default="", max_length=5000, description="总初审意见")


class InitialReviewSubmitCalibrationSchema(BaseModel):
    """提交校准入参；不传 audit_ids 时批量推送当前周期全部已初审待提交记录。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    audit_ids: list[int] = Field(default_factory=list, description="初审记录ID列表")


class CalibrationIndicatorSchema(BaseModel):
    """校准右侧指标明细（只读）。"""

    contract_target_id: int | None = Field(default=None, description="合约指标明细ID")
    completion_description: str = Field(default="", description="自评说明")
    attachments: list[SelfEvalAttachmentSchema] = Field(default_factory=list, description="佐证附件")
    index_code: str = Field(default="", description="指标编号")
    index_name: str = Field(default="", description="指标名称")
    index_category: str = Field(default="", description="指标类型")
    annual_target: str = Field(default="", description="目标值")
    actual_value: str = Field(default="", description="自评完成情况")
    initial_item_score: Decimal = Field(default=Decimal("0"), description="初评单项得分")
    calculated_score: Decimal = Field(default=Decimal("0"), description="自动计算得分")
    initial_comment: str = Field(default="", description="初审说明")


class CalibrationItemSchema(BaseModel):
    """经营合约校准行。"""

    id: int = Field(description="校准/初审记录ID")
    audit_id: int = Field(description="初审记录ID")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    period_code: str = Field(default="", description="周期编码")
    party_b_name: str = Field(default="", description="签约乙方")
    emt_name: str = Field(default="", description="分管 EMT")
    initial_score: Decimal = Field(default=Decimal("0"), description="初评得分")
    calibration_delta: Decimal | None = Field(default=None, description="校准调分值")
    calibration_note: str = Field(default="", description="校准说明")
    calibrated_score: Decimal | None = Field(default=None, description="校准后总分")
    calibration_status: str = Field(default="pending_calibration", description="校准状态")
    calibrated_by_name: str = Field(default="", description="校准人")
    calibrated_at: DateTimeStr | None = Field(default=None, description="校准时间")
    indicators: list[CalibrationIndicatorSchema] = Field(default_factory=list, description="指标明细")


class CalibrationQueryParam(BaseModel):
    """校准列表查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    status: str | None = Field(default=None, max_length=30, description="校准状态；为空=全部")
    keyword: str | None = Field(default=None, max_length=100, description="部门/乙方关键词")


class CalibrationUpdateSchema(BaseModel):
    """校准调分与说明。"""

    calibration_delta: Decimal | None = Field(default=None, description="校准调分值；提交时必填")
    calibration_note: str = Field(default="", max_length=2000, description="校准说明（选填）")


class ScoreIndicatorDetailSchema(BaseModel):
    """得分评审指标快照。"""

    target_id: int | None = Field(default=None, description="合约指标明细ID（稳定标识）")
    index_code: str = Field(default="", max_length=100, description="指标编号快照")
    name: str = Field(default="", max_length=500, description="指标名称")
    type: str = Field(default="", max_length=100, description="指标类型")
    attribute: str = Field(default="", max_length=30, description="指标属性")
    annual_target: str = Field(default="", max_length=500, description="签约目标值")
    actual_value: str = Field(default="", max_length=5000, description="自评实际完成情况")
    self_comment: str = Field(default="", max_length=5000, description="佐证材料与自评说明")
    attachments: list[SelfEvalAttachmentSchema] = Field(default_factory=list, description="佐证附件")
    weight: Decimal = Field(default=Decimal("0"), ge=0, le=100, description="权重（百分数）")
    cap_score: Decimal | None = Field(default=None, description="赋分上限")
    base_score: Decimal = Field(default=Decimal("0"), description="单项初审得分（百分制）")
    adjust_score: Decimal = Field(default=Decimal("0"), description="细项校正分")
    adjust_reason: str = Field(default="", max_length=2000, description="校正原因")
    initial_comment: str = Field(default="", max_length=2000, description="初审情况说明")
    calculated_score: Decimal | None = Field(default=None, description="自动计算得分")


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
    total_score: Decimal = Field(default=Decimal("0"), description="总分（Σ 加权得分）")
    no_team_score: Decimal = Field(default=Decimal("0"), description="不含团队管理指标得分")
    final_score: Decimal = Field(default=Decimal("0"), description="初审最终得分")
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
    """述职得分录入（管理员）。原始分/去极值分可直接录入，也可沿用评委打分计算。"""

    dept_id: int = Field(..., ge=1, description="部门/签约组织ID")
    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    presenter_name: str = Field(default="", max_length=100, description="述职人姓名（缺省取部门负责人）")
    goal_raw_score: Decimal | None = Field(default=None, ge=0, le=150, description="目标达成分（原始）")
    team_raw_score: Decimal | None = Field(default=None, ge=0, le=150, description="组织与团队建设分（原始）")
    ai_raw_score: Decimal | None = Field(default=None, ge=0, le=150, description="AI建设分（原始）")
    goal_trimmed_score: Decimal | None = Field(default=None, ge=0, le=150, description="目标达成分（去极值）")
    team_trimmed_score: Decimal | None = Field(default=None, ge=0, le=150, description="组织与团队建设分（去极值）")
    ai_trimmed_score: Decimal | None = Field(default=None, ge=0, le=150, description="AI建设分（去极值）")
    remark: str = Field(default="", max_length=5000, description="备注")
    judge_scores: list[PresentationJudgeScoreSchema] = Field(default_factory=list, description="评委打分（兼容旧录入）")
    overall_comment: str = Field(default="", max_length=5000, description="总体评价（兼容旧字段）")


class PresentationQueryParam(BaseModel):
    """述职得分查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_id: int | None = Field(default=None, ge=1, description="部门/签约组织ID")
    org_type: str | None = Field(default=None, max_length=50, description="组织类型")
    keyword: str | None = Field(default=None, max_length=100, description="述职人/部门关键词")


class PresentationScoreItemSchema(BaseSchema):
    """述职得分台账行。"""

    period_id: int = Field(description="周期ID")
    period_code: str = Field(default="", description="周期编码")
    dept_id: int = Field(description="部门/签约组织ID")
    dept_name: str = Field(default="", description="部门名称")
    contract_org_id: int | None = Field(default=None, description="签约组织ID")
    contract_org_name: str = Field(default="", description="签约组织名称")
    presenter_id: int | None = Field(default=None, description="述职人ID")
    presenter_name: str = Field(default="", description="述职人姓名")
    org_type: str = Field(default="", description="组织类型")
    goal_raw_score: Decimal = Field(default=Decimal("0"), description="目标达成分（原始）")
    goal_trimmed_score: Decimal = Field(default=Decimal("0"), description="目标达成分（去极值）")
    team_raw_score: Decimal = Field(default=Decimal("0"), description="组织与团队建设分（原始）")
    team_trimmed_score: Decimal = Field(default=Decimal("0"), description="组织与团队建设分（去极值）")
    ai_raw_score: Decimal = Field(default=Decimal("0"), description="AI建设分（原始）")
    ai_trimmed_score: Decimal = Field(default=Decimal("0"), description="AI建设分（去极值）")
    overall_avg_score: Decimal = Field(default=Decimal("0"), description="整体平均分")
    final_score: Decimal = Field(default=Decimal("0"), description="综合得分（兼容旧字段）")
    remark: str = Field(default="", description="备注")
    overall_comment: str | None = Field(default=None, description="总体评价（兼容旧字段）")
    judge_scores: list[PresentationJudgeScoreSchema] = Field(default_factory=list, description="评委打分（历史）")
    status: str = Field(default="pending", description="状态（pending/recorded）")


class PresentationStatsSchema(BaseModel):
    """述职统计卡。"""

    total_orgs: int = Field(default=0, description="应述职组织数")
    recorded: int = Field(default=0, description="已归集述职得分")
    average_score: Decimal = Field(default=Decimal("0"), description="全公司整体平均分")
    missing: int = Field(default=0, description="待补录组织")


class PresentationImportResultSchema(BaseModel):
    """述职 Excel 导入结果。"""

    created: int = Field(default=0, description="新增条数")
    updated: int = Field(default=0, description="覆盖更新条数")
    skipped: list[str] = Field(default_factory=list, description="未匹配或跳过的行")


class CrossDimensionScoreSchema(BaseModel):
    """互评维度评分（百分制）。"""

    code: str = Field(..., min_length=1, max_length=50, description="维度编码")
    score: float = Field(..., ge=0, le=100, description="维度得分（0-100）")


class CrossReviewDimensionSchema(BaseModel):
    """互评维度模板项。"""

    code: str = Field(description="维度编码")
    name: str = Field(description="维度名称")
    description: str = Field(default="", description="维度说明")
    weight: int = Field(default=0, ge=0, le=100, description="维度权重（百分数）")


class CrossReviewSubmitSchema(BaseModel):
    """提交互评入参。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    rater_id: int = Field(..., ge=1, description="评价部门ID")
    dept_id: int = Field(..., ge=1, description="被评部门ID")
    dimension_scores: list[CrossDimensionScoreSchema] = Field(..., min_length=1, description="维度评分")
    remark: str = Field(default="", max_length=5000, description="整体评价备注")


class CrossReviewTargetSchema(BaseModel):
    """我的互评任务里的被评部门。"""

    dept_id: int = Field(description="被评部门ID")
    dept_name: str = Field(description="被评部门名称")
    dept_type: str = Field(default="", description="组织类型")
    head_name: str = Field(default="", description="部门负责人")
    submitted: bool = Field(default=False, description="我是否已提交")
    submitted_at: str | None = Field(default=None, description="提交时间")
    score: float | None = Field(default=None, description="我给出的加权总分")
    remark: str = Field(default="", description="我的评价备注")
    dimension_scores: list[CrossDimensionScoreSchema] = Field(default_factory=list, description="我的维度评分")


class CrossReviewTaskSchema(BaseModel):
    """我作为评价部门的互评任务。"""

    rater_id: int = Field(description="评价部门ID")
    rater_name: str = Field(description="评价部门名称")
    targets: list[CrossReviewTargetSchema] = Field(default_factory=list, description="被评部门")


class CrossReviewResultDimensionSchema(BaseModel):
    """被评部门的维度均分。"""

    code: str = Field(description="维度编码")
    name: str = Field(description="维度名称")
    weight: int = Field(default=0, description="维度权重（百分数）")
    score: float | None = Field(default=None, description="维度均分")


class CrossReviewResultDetailSchema(BaseModel):
    """单条评价明细（匿名保护时不返回给被评部门）。"""

    rater_dept_name: str = Field(default="", description="评价部门")
    reviewer_name: str = Field(default="", description="评价人")
    score: float = Field(description="加权总分")
    remark: str = Field(default="", description="评价备注")
    submitted_at: str = Field(default="", description="提交时间")


class CrossReviewResultSchema(BaseModel):
    """被评部门的互评结果。"""

    dept_id: int = Field(description="被评部门ID")
    dept_name: str = Field(description="被评部门名称")
    dept_type: str = Field(default="", description="组织类型")
    head_name: str = Field(default="", description="部门负责人")
    expected_count: int = Field(default=0, description="应评价方数（互评关系）")
    submitted_count: int = Field(default=0, description="已提交评价数")
    unscored_count: int = Field(default=0, description="未计入得分的历史等级评价数")
    score: float | None = Field(default=None, description="综合得分")
    trimmed: bool = Field(default=False, description="是否已按去极值算法计分")
    dimension_scores: list[CrossReviewResultDimensionSchema] = Field(default_factory=list, description="维度均分")
    details: list[CrossReviewResultDetailSchema] | None = Field(default=None, description="评价明细；无权查看时为空")


class CrossReviewStatsSchema(BaseModel):
    """互评统计（按当前身份可见范围）。"""

    relations: int = Field(default=0, description="互评关系数")
    rater_count: int = Field(default=0, description="评价部门数")
    target_count: int = Field(default=0, description="被评部门数")
    expected: int = Field(default=0, description="应提交评价数")
    submitted: int = Field(default=0, description="已提交评价数")


class CrossReviewWorkspaceSchema(BaseModel):
    """跨部门互评业务视角：我的任务、可见结果与统计。"""

    period_code: str = Field(default="", description="考核周期编码")
    enabled: bool = Field(default=False, description="本期是否开启互评")
    peer_weight: int = Field(default=0, description="计入组织绩效汇总权重（%）")
    anonymous: bool = Field(default=True, description="匿名评议保护")
    trim_extremes: bool = Field(default=True, description="去极值均分算法")
    can_configure: bool = Field(default=False, description="当前身份是否可配置")
    dimensions: list[CrossReviewDimensionSchema] = Field(default_factory=list, description="评分维度模板")
    stats: CrossReviewStatsSchema = Field(default_factory=CrossReviewStatsSchema, description="统计")
    tasks: list[CrossReviewTaskSchema] = Field(default_factory=list, description="我的互评任务")
    results: list[CrossReviewResultSchema] = Field(default_factory=list, description="我可见的互评结果")


class CrossReviewMatrixRowSchema(BaseModel):
    """互评关系矩阵一行：评价部门可评价的被评部门。"""

    rater_id: int = Field(description="评价部门ID")
    target_ids: list[int] = Field(default_factory=list, description="被评部门ID列表")


class CrossReviewConfigDeptSchema(BaseModel):
    """互评配置页可选部门。"""

    id: int = Field(description="部门ID")
    name: str = Field(description="部门名称")
    dept_type: str = Field(default="", description="组织类型")
    head_name: str = Field(default="", description="部门负责人")


class CrossReviewConfigOutSchema(BaseModel):
    """跨部门互评管理员配置。"""

    period_code: str = Field(default="", description="考核周期编码")
    configured: bool = Field(default=False, description="该周期是否已保存过配置")
    enabled: bool = Field(default=False, description="本期是否开启互评")
    peer_weight: int = Field(default=0, ge=0, le=30, description="计入组织绩效汇总权重（%），关闭时固定为 0")
    anonymous: bool = Field(default=True, description="匿名评议保护")
    trim_extremes: bool = Field(default=True, description="去极值均分算法")
    dimensions: list[CrossReviewDimensionSchema] = Field(default_factory=list, description="评分维度模板")
    matrix: list[CrossReviewMatrixRowSchema] = Field(default_factory=list, description="互评关系矩阵")
    depts: list[CrossReviewConfigDeptSchema] = Field(default_factory=list, description="可选评价部门")


class CrossReviewConfigUpdateSchema(BaseModel):
    """跨部门互评配置保存入参。"""

    period_code: str | None = Field(default=None, max_length=20, description="考核周期编码；为空取当前周期")
    enabled: bool = Field(default=False, description="本期是否开启互评")
    peer_weight: int = Field(default=0, ge=0, le=30, description="计入组织绩效汇总权重（%），关闭时固定为 0")
    anonymous: bool = Field(default=True, description="匿名评议保护")
    trim_extremes: bool = Field(default=True, description="去极值均分算法")
    dimensions: list[CrossReviewDimensionSchema] = Field(default_factory=list, description="评分维度模板")
    matrix: list[CrossReviewMatrixRowSchema] = Field(default_factory=list, description="互评关系矩阵")


class SummaryQueryParam(BaseModel):
    """绩效汇总查询条件（列表与统计共用，保证筛选联动同口径）。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_type: str | None = Field(default=None, max_length=50, description="组织类型")
    emt_name: str | None = Field(default=None, max_length=100, description="分管EMT")
    keyword: str | None = Field(default=None, max_length=100, description="部门/负责人关键词")
    status: str | None = Field(default=None, max_length=200, description="状态，逗号分隔多个")
    pbc_grade: str | None = Field(default=None, max_length=20, description="PBC 结果")
    only_evaluated: bool = Field(default=False, description="只看已完成评价的部门")
    sort_by: str | None = Field(default=None, max_length=30, description="排序字段（contract_score/final_score/dept_name）")


class SummaryItemSchema(BaseSchema):
    """绩效汇总行。"""

    calculation_issues: list[str] = Field(default_factory=list, description="阻止本周期签批的计算缺项")
    can_edit_coo: bool = Field(default=False, description="允许校准及拟定 PBC")
    can_edit_ceo: bool = Field(default=False, description="允许终审 PBC")

    period_id: int = Field(description="周期ID")
    period_code: str = Field(default="", description="周期编码")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    head_id: int | None = Field(default=None, description="被考核人ID")
    head_name: str = Field(default="", description="被考核人姓名")
    org_type: str = Field(default="", description="组织类型")
    org_score_range: str = Field(default="", description="组织绩效赋分区间")
    emt_name: str = Field(default="", description="分管EMT")
    contract_id: int | None = Field(default=None, description="合约ID（计算时点）")
    contract_uuid: str | None = Field(default=None, description="合约UUID快照")
    score_review_id: int | None = Field(default=None, description="得分评审ID（计算时点）")
    presentation_score_id: int | None = Field(default=None, description="述职打分ID（计算时点）")
    contract_final_score: Decimal = Field(default=Decimal("0"), description="合约初评最终分")
    contract_score_note: str = Field(default="", description="经营合约得分权重还原备注")
    initial_rank: int | None = Field(default=None, description="初评排序")
    no_team_score: Decimal = Field(default=Decimal("0"), description="去掉团队指标得分")
    no_team_rank: int | None = Field(default=None, description="去掉团队指标排序")
    goal_score: Decimal = Field(default=Decimal("0"), description="目标达成得分")
    team_score: Decimal = Field(default=Decimal("0"), description="团队建设得分")
    ai_score: Decimal = Field(default=Decimal("0"), description="AI 建设得分")
    overall_avg_score: Decimal = Field(default=Decimal("0"), description="述职整体平均分")
    comprehensive_score: Decimal = Field(default=Decimal("0"), description="综合得分")
    performance_leveling: Decimal | None = Field(default=None, description="绩效拉平系数（规则未配置时为空）")
    accelerated_score: Decimal | None = Field(default=None, description="①绩效加速后系数")
    emt_adjust: Decimal = Field(default=Decimal("0"), description="②EMT 校准加减分")
    team_adjust: Decimal = Field(default=Decimal("0"), description="③团队建设加减分")
    ai_adjust: Decimal = Field(default=Decimal("0"), description="④AI 建设加减分")
    emt_calibrated_score: Decimal | None = Field(default=None, description="②EMT 校准分数（系数口径）")
    coo_total_score: Decimal | None = Field(default=None, description="COO 校准分值（=①+②+③+④）")
    coo_final_score: Decimal | None = Field(default=None, description="COO 校准绩效最终得分")
    coo_final_adjusted: Decimal | None = Field(default=None, description="COO 校准最终得分（含 AI 红黑榜调整）")
    coo_capped_score: Decimal | None = Field(default=None, description="COO 校准封顶后系数")
    coo_capped: bool = Field(default=False, description="COO 校准是否触发赋分区间封顶/保底")
    org_calibrated_score: Decimal | None = Field(default=None, description="组织绩效（经营体单独校准）")
    org_direct_score: Decimal | None = Field(default=None, description="组织绩效（直接结果）")
    ceo_adjust: Decimal = Field(default=Decimal("0"), description="⑤CEO 加减分")
    final_score: Decimal | None = Field(default=None, description="最终组织绩效得分（系数口径）")
    pbc_grade: str | None = Field(default=None, description="PBC 结果")
    pbc_proposed: str | None = Field(default=None, description="PBC 结果（拟定）")
    pbc_adjust: str | None = Field(default=None, description="PBC 调整")
    rank: int | None = Field(default=None, description="组内排名")
    goal_rank: int | None = Field(default=None, description="目标达成排序")
    team_rank: int | None = Field(default=None, description="组织与团队建设排序")
    ai_rank: int | None = Field(default=None, description="AI 建设排序")
    overall_avg_rank: int | None = Field(default=None, description="整体平均分排序")
    coo_reviewer_name: str | None = Field(default=None, description="COO 核定人")
    coo_reviewed_at: DateTimeStr | None = Field(default=None, description="COO 核定时间")
    ceo_reviewer_name: str | None = Field(default=None, description="CEO 核定人")
    ceo_reviewed_at: DateTimeStr | None = Field(default=None, description="CEO 核定时间")
    adjustment_records: dict | None = Field(default=None, description="四组调整值与原因快照")
    special_note: str | None = Field(default=None, description="特殊校准说明")
    coo_sign_comment: str | None = Field(default=None, description="COO 签批意见")
    ceo_sign_comment: str | None = Field(default=None, description="CEO 签批意见")
    status: str = Field(
        default="calculating",
        description="状态（calculating/coo_reviewed/ceo_reviewed/calibrated/archived/pending_evaluation/not_evaluated）",
    )
    archived: bool = Field(default=False, description="是否已存档")
    archived_at: DateTimeStr | None = Field(default=None, description="归档时间")
    snapshot_version: int | None = Field(default=None, description="最近冻结快照版本")
    coo_confirmed: bool = Field(default=False, description="COO 是否已核定")
    ceo_confirmed: bool = Field(default=False, description="CEO 是否已核定")
    evaluated: bool = Field(default=False, description="是否已完成评价（仅 coo_reviewed/ceo_reviewed/calibrated/archived 为真实得分；未/待评价分数无意义）")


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
    # 汇总表「COO 校准最终得分（含 AI 红黑榜调整）」「组织绩效（经营体单独校准）」为人工口径；
    # 留 None 表示沿用自动派生值，显式传值才覆盖（0 也是合法人工值）。
    pbc_proposed: str | None = Field(default=None, description="PBC 结果（拟定，COO 可调）")
    pbc_adjust: str | None = Field(default=None, description="PBC 调整（最终结果，CEO 可调）")
    coo_final_adjusted: Decimal | None = Field(default=None, description="COO 校准最终得分（人工覆盖）")
    coo_final_adjust_reason: str = Field(default="", max_length=2000, description="COO 最终得分人工口径原因")
    org_calibrated_score: Decimal | None = Field(default=None, description="组织绩效（经营体单独校准）")
    org_calibrated_reason: str = Field(default="", max_length=2000, description="经营体单独校准原因")
    special_note: str = Field(default="", max_length=5000, description="特殊说明")


class SummaryPeriodSchema(BaseModel):
    """重算/存档入参。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")


SummaryPbcGrade = Literal["A", "B+", "B", "C"]


class SummaryRulePbcItemSchema(BaseModel):
    """PBC 分档规则项：按组内排名累计占比划分。"""

    grade: SummaryPbcGrade = Field(description="档位")
    ratio: Decimal = Field(..., ge=0, le=1, description="累计占比上界（如 0.1 表示前 10%）")


class SummaryRuleConfigSchema(BaseModel):
    """绩效汇总计算规则（按周期配置；口径未确认，禁止写死在代码里）。"""

    period_id: int | None = Field(default=None, description="周期ID；为空表示全局默认规则")
    contract_weight: Decimal = Field(default=Decimal("0"), ge=0, le=100, description="经营合约权重（%）")
    goal_weight: Decimal = Field(default=Decimal("0"), ge=0, le=100, description="述职-目标达成权重（%）")
    team_weight: Decimal = Field(default=Decimal("0"), ge=0, le=100, description="述职-组织与团队建设权重（%）")
    ai_weight: Decimal = Field(default=Decimal("0"), ge=0, le=100, description="述职-AI建设权重（%）")
    leveling_mode: Literal["manual", "group_average_ratio"] = Field(default="manual", description="拉平口径")
    acceleration: dict[str, Decimal] = Field(default_factory=dict, description="加速系数 {组织类型: 系数}")
    caps: dict[str, Decimal] = Field(default_factory=dict, description="封顶值 {组织类型: 系数上限}")
    pbc: list[SummaryRulePbcItemSchema] = Field(default_factory=list, description="PBC 分档（按档位顺序）")
    coo_final_mode: Literal["manual", "delta_from_contract"] = Field(default="manual", description="COO 绩效最终得分口径")
    remark: str = Field(default="", max_length=2000, description="规则说明/待确认备注")


class SummaryRuleOutSchema(SummaryRuleConfigSchema):
    """规则响应（附带主键与周期编码）。"""

    id: int = Field(description="规则ID")
    period_code: str | None = Field(default=None, description="周期编码")


class SummaryCooReviewSchema(BaseModel):
    """COO 核定入参：按周期整批核定（计算 COO 校准分值与 PBC 结果）。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    remark: str = Field(default="", max_length=2000, description="核定说明")


class SummaryCeoAdjustItemSchema(BaseModel):
    """CEO 逐行加减分与 PBC 调整。"""

    id: int = Field(..., ge=1, description="汇总记录ID")
    ceo_adjust: Decimal = Field(default=Decimal("0"), description="⑤CEO 加减分")
    ceo_adjust_reason: str = Field(default="", max_length=2000, description="CEO 加减分原因")
    pbc_adjust: SummaryPbcGrade | None = Field(default=None, description="PBC 调整档位")
    special_note: str = Field(default="", max_length=5000, description="特殊说明")


class SummaryCeoReviewSchema(BaseModel):
    """CEO 最终核定入参。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    items: list[SummaryCeoAdjustItemSchema] = Field(default_factory=list, description="逐行调整；可只调整部分部门")
    remark: str = Field(default="", max_length=2000, description="核定说明")


class SummaryRecalculateOutSchema(BaseModel):
    """重算结果摘要。"""

    period_code: str = Field(description="周期编码")
    dept_count: int = Field(default=0, description="重算部门数")
    rule_configured: bool = Field(default=False, description="计算规则是否已配置（未配置时派生系数留空）")


class ReviewOptionsSchema(BaseModel):
    """评价页下拉选项集合。"""

    periods: list[ReviewPeriodOptionSchema] = Field(default_factory=list, description="周期选项")
    depts: list[ReviewDeptOptionSchema] = Field(default_factory=list, description="当前用户可访问部门")


# ==================== P7 评价结果契约（P8 消费） ====================

# 契约版本：字段只允许向后追加；修改既有字段语义必须提升版本号。
# 参考 OpenMetadata EntityHistory 的版本化输出：消费方按版本适配，不跟随内部表结构漂移。
EVALUATION_RESULT_CONTRACT_VERSION = "contract-evaluation/v1"


class EvaluationContractVersionSchema(BaseModel):
    """签约快照版本信息（评价结果的合同依据）。"""

    contract_id: int = Field(description="合约ID")
    version_no: int = Field(description="冻结版本号")
    version_type: str = Field(default="signed", description="版本类型")
    snapshot_origin: str = Field(default="signing", description="快照来源")
    signed_time: DateTimeStr | None = Field(default=None, description="签署完成时间")


class EvaluationResultItemSchema(BaseModel):
    """单项评价结果：自评 + 初审 + 逐项校正。"""

    contract_target_id: int | None = Field(default=None, description="合约指标明细ID")
    index_library_uuid: str | None = Field(default=None, description="指标库条目UUID")
    index_name: str = Field(description="指标名称快照")
    index_type: str = Field(default="", description="指标类型快照")
    annual_target: str = Field(default="", description="年度目标值快照")
    weight: Decimal = Field(default=Decimal("0"), description="权重（百分数）")
    cap_score: Decimal | None = Field(default=None, description="赋分上限")
    actual_value: str = Field(default="", description="实际完成值")
    progress_grade: str = Field(default="not_started", description="进度档位")
    self_score: Decimal = Field(default=Decimal("0"), description="自评档位换算分")
    completion_description: str = Field(default="", description="完成情况说明")
    attachments: list[SelfEvalAttachmentSchema] = Field(default_factory=list, description="附件引用")
    next_quarter_plan: str = Field(default="", description="下季度改进计划")
    self_eval_status: str = Field(default="draft", description="自评状态")
    review_score: Decimal | None = Field(default=None, description="初审单项分")
    review_adjust_score: Decimal | None = Field(default=None, description="评审逐项校正分")
    review_final_score: Decimal | None = Field(default=None, description="评审最终单项分")
    review_weighted_score: Decimal | None = Field(default=None, description="评审加权得分")
    review_comment: str = Field(default="", description="评审意见")
    review_initial_comment: str = Field(default="", description="初审评价意见（校正后仍保留）")


class EvaluationScoreReviewSchema(BaseModel):
    """EMT/COO 校准结果（得分评审）。"""

    id: int = Field(description="得分评审ID")
    status: str = Field(description="状态")
    review_stage: str = Field(description="当前阶段")
    total_score: Decimal = Field(default=Decimal("0"), description="加权总分")
    no_team_score: Decimal = Field(default=Decimal("0"), description="不含团队指标得分")
    final_score: Decimal = Field(default=Decimal("0"), description="最终得分")
    emt_score: Decimal | None = Field(default=None, description="EMT 阶段得分")
    coo_score: Decimal | None = Field(default=None, description="COO 阶段得分")
    emt_comment: str | None = Field(default=None, description="EMT 评语")
    coo_comment: str | None = Field(default=None, description="COO 评语")
    emt_adjust: Decimal = Field(default=Decimal("0"), description="EMT 总体调整值")
    team_adjust: Decimal = Field(default=Decimal("0"), description="团队建设调整值")
    ai_adjust: Decimal = Field(default=Decimal("0"), description="AI 建设调整值")
    ceo_adjust: Decimal = Field(default=Decimal("0"), description="CEO 调整值")
    adjustment_reason: str | None = Field(default=None, description="驳回原因")
    emt_reviewer_name: str | None = Field(default=None, description="EMT 评审人姓名")
    coo_reviewer_name: str | None = Field(default=None, description="COO 评审人姓名")
    emt_reviewed_at: DateTimeStr | None = Field(default=None, description="EMT 评审时间")
    coo_reviewed_at: DateTimeStr | None = Field(default=None, description="COO 评审时间")


class EvaluationPresentationSchema(BaseModel):
    """述职打分结果。"""

    id: int = Field(description="述职打分ID")
    status: str = Field(description="状态")
    goal_trimmed_score: Decimal = Field(default=Decimal("0"), description="目标达成去极值分")
    team_trimmed_score: Decimal = Field(default=Decimal("0"), description="团队建设去极值分")
    ai_trimmed_score: Decimal = Field(default=Decimal("0"), description="AI 建设去极值分")
    final_score: Decimal = Field(default=Decimal("0"), description="综合得分")
    overall_comment: str | None = Field(default=None, description="总体评价")


class EvaluationDeptResultSchema(BaseModel):
    """部门评价结果（一个部门一行）。"""

    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(description="部门名称快照")
    head_id: int | None = Field(default=None, description="被考核人ID")
    head_name: str = Field(default="", description="被考核人姓名快照")
    org_type: str = Field(default="", description="组织类型")
    contract: EvaluationContractVersionSchema | None = Field(default=None, description="签约快照版本")
    self_eval_status: str = Field(default="draft", description="自评整表状态")
    self_eval_submitted_at: DateTimeStr | None = Field(default=None, description="最近提交时间")
    updated_at: DateTimeStr | None = Field(default=None, description="评价数据最近更新时间")
    items: list[EvaluationResultItemSchema] = Field(default_factory=list, description="指标评价明细")
    total_weight: Decimal = Field(default=Decimal("0"), description="权重合计")
    self_weighted_score: Decimal = Field(default=Decimal("0"), description="自评加权得分（权重归一）")
    initial_weighted_score: Decimal = Field(default=Decimal("0"), description="初审加权得分（权重归一）")
    no_team_score: Decimal = Field(default=Decimal("0"), description="不含团队指标得分")
    final_score: Decimal = Field(default=Decimal("0"), description="评审最终得分")
    score_review: EvaluationScoreReviewSchema | None = Field(default=None, description="EMT/COO 校准结果")
    presentation: EvaluationPresentationSchema | None = Field(default=None, description="述职打分结果")


class EvaluationResultSchema(BaseModel):
    """`contract-evaluation/v1`：P8 绩效汇总唯一消费入口。"""

    contract_version: Literal["contract-evaluation/v1"] = Field(
        default="contract-evaluation/v1", description="契约版本"
    )
    period_id: int = Field(description="考核周期ID")
    period_code: str = Field(description="考核周期编码")
    depts: list[EvaluationDeptResultSchema] = Field(default_factory=list, description="部门评价结果")
