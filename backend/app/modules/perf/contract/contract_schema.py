"""经营合约 · Schema。

两类字段刻意保持字符串：
- `weight` / `cap_score`：空串表示「未填」，转 number 会丢掉这一语义（看板 §6.3 陷阱 1），
  因此入参收字符串、出参把 Numeric 格式化成最短字符串；
- `annual_target`：旧数据是自由文本（如 `100%`、`≥90分`），不当数字解析。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.enums import RET
from app.core.base_schema import BaseSchema
from app.core.exceptions import CustomException
from app.core.validator import DateTimeStr

ContractTargetSource = Literal["strategy", "library", "ai", "manual"]
ContractTargetAttribute = Literal["权重指标", "底限型指标", "红黑榜"]
ContractApprovalStatus = Literal[
    "draft",
    "pending_review",
    "pending_emt",
    "pending_coo",
    "pending_ceo",
    "ceo_approved",
    "rejected",
]
ContractSignStatus = Literal[
    "unsigned", "sign_initiated", "party_b_signed", "both_signed", "sign_rejected"
]

# 逐条审批意见的最大长度，与整体审批意见（`comment`）保持一致
OPINION_MAX_LENGTH = 1000
# 四列意见的字段名，顺序固定为审批链顺序（初审 → 分管EMT → COO → CEO）
OPINION_FIELDS: tuple[str, ...] = (
    "review_opinion",
    "emt_opinion",
    "coo_opinion",
    "ceo_opinion",
)


def decimal_to_str(value: Decimal | None) -> str | None:
    """把库里的 Numeric 输出为最短字符串：`25.00 → "25"`、`12.50 → "12.5"`、`None → None`。"""
    if value is None:
        return None
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def parse_decimal(value: Any, label: str) -> Decimal | None:
    """把前端字符串解析成 Decimal；空串/None 表示未填。非法值直接抛参数错误。"""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip()
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise CustomException(msg=f"{label}必须是数字", code=RET.PARAMERR.code) from exc


class _DecimalStrMixin(BaseModel):
    """Numeric → 字符串的统一序列化入口。"""

    @field_validator("weight", "cap_score", mode="before", check_fields=False)
    @classmethod
    def serialize_decimal(cls, value: Any) -> Any:
        if isinstance(value, Decimal):
            return decimal_to_str(value)
        return value


class ContractTargetInSchema(BaseModel):
    """目标行入参：`id` 为空表示新增（仅允许 manual 来源）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    id: int | None = Field(default=None, ge=1, description="已有目标ID（不传表示新增）")
    uuid: str | None = Field(
        default=None,
        max_length=64,
        description="已有目标UUID（稳定明细ID；与 id 二选一定位已有行）",
    )
    source: ContractTargetSource = Field(
        default="manual", description="来源（strategy/library/ai/manual）"
    )
    strategy_name: str | None = Field(
        default=None, max_length=200, description="二级策略名称"
    )
    index_name: str | None = Field(default=None, max_length=500, description="指标名称")
    index_type: str | None = Field(default=None, max_length=50, description="指标类型")
    attribute: ContractTargetAttribute = Field(
        default="权重指标", description="指标属性（权重指标/底限型指标/红黑榜）"
    )
    data_source_dept: str | None = Field(
        default=None, max_length=200, description="取数源（一级部门名称）"
    )
    measure_dimension: str | None = Field(default=None, description="衡量维度")
    annual_target: str | None = Field(
        default=None, max_length=200, description="年度目标值"
    )
    weight: str | None = Field(default=None, description="权重（%），空串=未填")
    cap_score: str | None = Field(
        default=None, description="赋分上限（目标页只读；审批新增指标时作为初始值）"
    )
    strategy_level2_id: str | None = Field(
        default=None, max_length=64, description="二级战略ID（新增 strategy 行时必填）"
    )
    index_library_id: str | None = Field(
        default=None, max_length=64, description="指标库ID（新增 library 行时必填）"
    )

    @field_validator("attribute", mode="before")
    @classmethod
    def normalize_attribute(cls, value: Any) -> Any:
        """兼容 1207 评审文案「红黑榜指标」与存量枚举「红黑榜」。"""
        if value in (None, ""):
            return "权重指标"
        return "红黑榜" if value == "红黑榜指标" else value

    @field_validator("weight", "cap_score", mode="before")
    @classmethod
    def normalize_decimal_field(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (Decimal, int, float)):
            return str(value)
        text = str(value).strip()
        return text or None


class ContractStrategyOptionSchema(BaseModel):
    """战略承接选项（部门对应的二级策略）。"""

    id: int
    uuid: str | None = Field(default=None, description="二级策略UUID（稳定引用）")
    strategy_name: str = Field(default="", description="所属一级策略名称")
    index_name: str = Field(description="二级策略名称（带入后作为指标名称）")
    measure_dimension: str | None = Field(default=None, description="衡量维度")
    annual_target: str | None = Field(
        default=None, description="年度目标值（随战略带入，只读）"
    )


class ContractLibraryOptionSchema(BaseModel):
    """指标库选项。"""

    id: int
    uuid: str | None = Field(default=None, description="指标库条目UUID（稳定引用）")
    version: str | None = Field(
        default=None, description="指标库条目版本（最近更新时间）"
    )
    name: str
    index_type: str
    attribute: str | None = Field(
        default=None, description="指标属性（权重指标/底限型指标/红黑榜）"
    )
    category: str = ""
    definition: str | None = None
    target_ref: str | None = None
    source_dept: str | None = Field(default=None, description="取数源部门名称")
    dept_names: list[str] = Field(default_factory=list, description="适用范围部门名称")


class ContractLibraryQueryParam(BaseModel):
    """指标库选项查询条件。"""

    dept_id: int | None = Field(
        default=None, ge=1, description="考核部门ID（用于默认过滤）"
    )
    period_id: int | None = Field(
        default=None, ge=1, description="考核周期ID（用于按周期解析部门范围）"
    )
    index_type: str | None = Field(default=None, max_length=50, description="指标类型")
    keyword: str | None = Field(
        default=None, max_length=100, description="指标名称关键字"
    )


class ContractTargetSaveSchema(BaseModel):
    """整表保存目标（前端提交完整目标集合，后端按来源校验锁定字段与权重合计）。"""

    contract_id: int | None = Field(
        default=None, ge=1, description="合约ID（为空表示新建草稿）"
    )
    dept_id: int = Field(..., ge=1, description="考核部门ID")
    period_id: int = Field(..., ge=1, description="考核周期ID")
    targets: list[ContractTargetInSchema] = Field(
        ..., min_length=1, description="目标行（至少 1 条）"
    )


class ContractTargetAdjustmentSchema(BaseModel):
    """初审调整项：在目标当前值上叠加增量（逐条意见走 `ContractTargetOpinionSchema`）。"""

    target_id: int = Field(..., ge=1, description="目标ID")
    weight_delta: str | None = Field(default=None, description="权重增量（可为负）")
    cap_score_delta: str | None = Field(
        default=None, description="赋分上限增量（可为负）"
    )

    @field_validator("weight_delta", "cap_score_delta", mode="before")
    @classmethod
    def normalize_delta(cls, value: Any) -> Any:
        if value is None:
            return None
        text = str(value).strip()
        return text or None


class ContractTargetOpinionSchema(BaseModel):
    """逐条审批意见（按 `target_id` 定位目标行）。

    四列都可出现在入参里，但服务端只接受「当前节点」对应的那一列：
    - 审核意见只属于填写它的节点，其他节点出现在入参中直接 403（防越权改写他人意见）；
    - `null` / 不传 = 不改动该列；空串 = 清空该列；其余按原文写入；
    - 同一 `target_id` 重复出现直接 400，避免同一次审批内互相覆盖。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    target_id: int = Field(..., ge=1, description="目标ID")
    review_opinion: str | None = Field(
        default=None,
        max_length=OPINION_MAX_LENGTH,
        description="初审意见（仅初审节点可写）",
    )
    emt_opinion: str | None = Field(
        default=None,
        max_length=OPINION_MAX_LENGTH,
        description="分管EMT意见（仅EMT节点可写）",
    )
    coo_opinion: str | None = Field(
        default=None,
        max_length=OPINION_MAX_LENGTH,
        description="COO意见（仅COO节点可写）",
    )
    ceo_opinion: str | None = Field(
        default=None,
        max_length=OPINION_MAX_LENGTH,
        description="CEO意见（仅CEO节点可写）",
    )


class ContractSubmitSchema(BaseModel):
    contract_id: int = Field(..., ge=1, description="合约ID")
    comment: str | None = Field(default=None, max_length=1000, description="提交说明")


class ContractApprovalTargetEditSchema(BaseModel):
    """审核期在线编辑：名称/类型/UUID 锁定；赋分上限仅总裁办运营初审可改。"""

    id: int = Field(..., ge=1, description="目标行ID")
    measure_dimension: str | None = Field(
        default=None, max_length=5000, description="定义与公式"
    )
    attribute: ContractTargetAttribute | None = Field(
        default=None, description="指标属性"
    )
    annual_target: str | None = Field(
        default=None, max_length=200, description="目标值"
    )
    weight: str | None = Field(
        default=None, description="权重（%），底限/红黑榜固定为 0"
    )
    cap_score: str | None = Field(
        default=None, description="赋分上限（0~150，仅总裁办运营初审可改）"
    )
    data_source_dept: str | None = Field(
        default=None, max_length=200, description="取数源部门"
    )


class ContractApproveSchema(BaseModel):
    contract_id: int = Field(..., ge=1, description="合约ID")
    comment: str | None = Field(default=None, max_length=1000, description="审批意见")
    adjustments: list[ContractTargetAdjustmentSchema] | None = Field(
        default=None, description="初审目标调整（仅初审节点）"
    )
    opinions: list[ContractTargetOpinionSchema] | None = Field(
        default=None, description="当前节点的逐条意见（仅可写本节点列）"
    )
    target_edits: list[ContractApprovalTargetEditSchema] | None = Field(
        default=None, description="审核期在线编辑的目标字段"
    )
    target_deletes: list[int] | None = Field(
        default=None, description="审核期删除的非战略指标ID"
    )
    target_adds: list[ContractTargetInSchema] | None = Field(
        default=None,
        description="总裁办运营初审新增指标（仅 manual/library）",
    )


class ContractBatchSubmitSchema(BaseModel):
    """运营缓冲池批量提交 COO：一次推进多份已初审合约。"""

    contract_ids: list[int] = Field(
        ..., min_length=1, max_length=200, description="合约ID列表"
    )


class ContractBatchSubmitOutSchema(BaseModel):
    submitted: list[int] = Field(default_factory=list, description="已提交合约ID")
    failed: list[dict[str, Any]] = Field(
        default_factory=list, description="失败合约与原因"
    )


class ContractRejectSchema(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    contract_id: int = Field(..., ge=1, description="合约ID")
    comment: str = Field(
        ..., min_length=1, max_length=1000, description="驳回原因（必填）"
    )


class ContractEvaluationLaunchSchema(BaseModel):
    """发起考核：签约归档后解锁该部门的 P7.1 完成情况录入。"""

    contract_id: int = Field(..., ge=1, description="合约ID")


class ContractEvaluationBatchLaunchSchema(BaseModel):
    """一键批量发起考核：扫描当前筛选范围（周期/部门/部门类型）内已签约且未发起的合约。"""

    period_id: int = Field(..., ge=1, description="考核周期ID")
    dept_id: int | None = Field(
        default=None, ge=1, description="只发起指定部门（空=范围内全部）"
    )
    dept_type: str | None = Field(default=None, max_length=50, description="部门类型")
    dry_run: bool = Field(default=False, description="只预览可发起的部门，不写库")


class ContractRemindSchema(BaseModel):
    """飞书催办（模拟发送）：向该合约当前卡点责任人发提醒。"""

    contract_id: int = Field(..., ge=1, description="合约ID")


class ContractRemindBatchSchema(BaseModel):
    """批量催办：扫描当前筛选范围内尚未完成签约的合约。"""

    period_id: int = Field(..., ge=1, description="考核周期ID")
    dept_id: int | None = Field(
        default=None, ge=1, description="只催办指定部门（空=范围内全部）"
    )
    dept_type: str | None = Field(default=None, max_length=50, description="部门类型")


class ContractRemindOutSchema(BaseModel):
    """催办结果：单条返回责任人，批量返回部门数与责任人合集。"""

    count: int = Field(default=0, description="催办的单据数")
    targets: list[str] = Field(
        default_factory=list, description="当前卡点责任人（姓名+角色）"
    )


class ContractEvaluationBatchLaunchOutSchema(BaseModel):
    """批量发起结果 / 预览。"""

    count: int = Field(default=0, description="发起（或可发起）的部门数")
    dept_names: list[str] = Field(default_factory=list, description="部门名称")
    dry_run: bool = Field(default=False, description="是否为预览")


class ContractLegacyResetSchema(BaseModel):
    """历史在途合约兼容重置：接入 P2 前已提交、但没有流程实例的存量数据。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    contract_id: int = Field(..., ge=1, description="合约ID")
    reason: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="重置原因（必填，写入审批时间轴与审计日志）",
    )


class ContractSignSchema(BaseModel):
    contract_id: int = Field(..., ge=1, description="合约ID")
    party: Literal["a", "b"] = Field(
        ..., description="签署方（a=甲方/EMT，b=乙方/部门负责人）"
    )


class ContractSignInitiateSchema(BaseModel):
    """发起签约：审批通过后由总裁办运营发起，乙方才会收到待签任务。"""

    contract_id: int = Field(..., ge=1, description="合约ID")


class ContractSignInitiateBatchSchema(BaseModel):
    """一键发起签约：批量推进当前筛选范围内待运营发起的合约。"""

    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID")
    party_a_id: int | None = Field(default=None, ge=1, description="签约甲方ID")
    party_b_id: int | None = Field(default=None, ge=1, description="签约乙方ID")


class ContractSignInitiateBatchOutSchema(BaseModel):
    initiated: list[int] = Field(default_factory=list, description="已发起签约合约ID")
    failed: list[dict[str, Any]] = Field(
        default_factory=list, description="失败合约与原因"
    )


class ContractSignRejectSchema(BaseModel):
    """签约方拒签：记录拒签方与原因，合约退回已驳回重新审批。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    contract_id: int = Field(..., ge=1, description="合约ID")
    party: Literal["a", "b"] = Field(..., description="拒签方（a=甲方，b=乙方）")
    reason: str = Field(
        ..., min_length=1, max_length=1000, description="拒签原因（必填）"
    )


class ContractTargetOutSchema(_DecimalStrMixin, BaseSchema):
    """目标行出参。"""

    contract_id: int = Field(default=0, description="合约ID")
    seq: int = Field(default=0, description="行序号")
    source: ContractTargetSource = Field(default="manual", description="来源")
    strategy_name: str | None = Field(default=None, description="二级策略名称")
    index_name: str | None = Field(default=None, description="指标名称")
    index_type: str | None = Field(default=None, description="指标类型")
    attribute: ContractTargetAttribute = Field(
        default="权重指标", description="指标属性"
    )
    data_source_dept: str | None = Field(
        default=None, description="取数源（一级部门名称）"
    )
    measure_dimension: str | None = Field(default=None, description="衡量维度")
    annual_target: str | None = Field(default=None, description="年度目标值")
    weight: str | None = Field(default=None, description="权重（%），null=未填")
    cap_score: str | None = Field(default=None, description="赋分上限")
    excess_score: str | None = Field(
        default=None, description="超额赋分值 = 权重 ×（赋分上限 − 100）/ 100"
    )
    strategy_level2_id: str | None = Field(default=None, description="旧系统二级战略ID")
    index_library_id: str | None = Field(default=None, description="指标库ID")
    index_library_uuid: str | None = Field(
        default=None, description="指标库条目UUID（稳定引用）"
    )
    index_snapshot: dict[str, Any] | None = Field(
        default=None, description="指标库引用版本快照"
    )
    review_opinion: str | None = Field(default=None, description="初审意见")
    emt_opinion: str | None = Field(default=None, description="分管EMT意见")
    coo_opinion: str | None = Field(default=None, description="COO意见")
    ceo_opinion: str | None = Field(default=None, description="CEO意见")


class ContractApprovalOutSchema(BaseSchema):
    """审批/签约流水出参。"""

    contract_id: int = Field(default=0, description="合约ID")
    round: int = Field(default=1, description="审批轮次")
    node: str = Field(default="submit", description="节点")
    action: str = Field(default="submit", description="动作")
    operator_id: int | None = Field(default=None, description="操作人ID")
    operator_name: str = Field(default="", description="操作人姓名快照")
    comment: str | None = Field(default=None, description="审批意见")
    adjustments: list[dict[str, Any]] | None = Field(
        default=None, description="初审目标调整明细"
    )
    opinions: list[dict[str, Any]] | None = Field(
        default=None, description="本节点逐条意见快照（历史意见）"
    )
    target_diffs: list[dict[str, Any]] | None = Field(
        default=None, description="本节点在线改字段/删指标留痕"
    )
    operated_time: DateTimeStr | None = Field(default=None, description="操作时间")


class ContractOutSchema(BaseSchema):
    """合约列表/详情公共字段。"""

    period_id: int = Field(default=0, description="考核周期ID")
    period_code: str | None = Field(default=None, description="周期编码")
    period_name: str | None = Field(default=None, description="周期名称")
    dept_id: int = Field(default=0, description="考核部门ID")
    dept_name: str = Field(default="", description="部门名称快照")
    dept_type: str = Field(default="", description="部门类型快照")
    owner_name: str = Field(default="", description="部门负责人（乙方）")
    approval_status: ContractApprovalStatus = Field(
        default="draft", description="审批状态"
    )
    sign_status: ContractSignStatus = Field(default="unsigned", description="签约状态")
    submit_count: int = Field(default=0, description="提交轮次")
    version_no: int = Field(default=0, description="当前冻结版本号（0=未冻结）")
    reject_reason: str | None = Field(default=None, description="最近驳回原因")
    emt_id: int | None = Field(default=None, description="分管EMT ID")
    emt_name: str = Field(default="", description="分管EMT姓名")
    party_a_id: int | None = Field(default=None, description="甲方ID")
    party_a_name: str = Field(default="", description="甲方姓名")
    party_b_id: int | None = Field(default=None, description="乙方ID")
    party_b_name: str = Field(default="", description="乙方姓名")
    current_node: str | None = Field(
        default=None, description="当前待办节点（coo_submit=已初审待提交COO）"
    )
    submitted_time: DateTimeStr | None = Field(default=None, description="最近提交时间")
    party_b_signed_time: DateTimeStr | None = Field(
        default=None, description="乙方签署时间"
    )
    party_a_signed_time: DateTimeStr | None = Field(
        default=None, description="甲方签署时间"
    )
    signed_time: DateTimeStr | None = Field(
        default=None, description="双方签署完成时间"
    )
    target_count: int = Field(default=0, description="目标条数")
    weight_total: str | None = Field(default=None, description="权重合计")
    cap_score_total: str | None = Field(default=None, description="赋分上限合计")
    team_weight_total: str | None = Field(
        default=None, description="团队管理指标权重合计（须 ≤ 10%）"
    )
    # 以下四项由服务端按当前身份实时判定，前端按钮状态一律以此为准
    legacy_in_flight: bool = Field(
        default=False, description="在途但没有进行中的公共流程实例（P2 接入前存量）"
    )
    can_approve: bool = Field(
        default=False, description="当前用户持有该合约当前节点的待办"
    )
    can_sign: bool = Field(default=False, description="当前用户可签署该合约当前待签方")
    sign_party: Literal["a", "b"] | None = Field(
        default=None, description="当前用户可签署的签约方"
    )
    can_initiate: bool = Field(default=False, description="当前用户可发起该合约签约")
    can_reset_legacy: bool = Field(
        default=False, description="当前用户可执行历史在途兼容重置"
    )
    archived_at: DateTimeStr | None = Field(
        default=None, description="归档时间（归档后只读）"
    )
    archive_reason: str | None = Field(default=None, description="归档原因")
    archived: bool = Field(default=False, description="是否已归档")
    evaluation_launched_at: DateTimeStr | None = Field(
        default=None, description="发起考核时间（空=未发起）"
    )

    @field_validator("approval_status", mode="before")
    @classmethod
    def normalize_approval_status(cls, value: Any) -> Any:
        """旧库可能存在 `submitted` / `review_approved` 等历史状态，未知值回落到 draft，避免详情整体 500。"""
        allowed = {
            "draft",
            "pending_review",
            "pending_emt",
            "pending_coo",
            "pending_ceo",
            "ceo_approved",
            "rejected",
        }
        return value if value in allowed else "draft"

    @field_validator("sign_status", mode="before")
    @classmethod
    def normalize_sign_status(cls, value: Any) -> Any:
        allowed = {
            "unsigned",
            "sign_initiated",
            "party_b_signed",
            "both_signed",
            "sign_rejected",
        }
        return value if value in allowed else "unsigned"


class ContractSignRecordOutSchema(BaseModel):
    """签署记录：取自审批流水的签署动作；历史数据缺失流水时由合约签署时间合成。"""

    party: Literal["a", "b"] = Field(description="签署方（a=甲方，b=乙方）")
    action: str = Field(default="", description="动作（sign_b/sign_a）")
    operator_id: int | None = Field(default=None, description="签署人ID")
    operator_name: str = Field(default="", description="签署人姓名快照")
    comment: str | None = Field(default=None, description="签署说明")
    operated_time: DateTimeStr | None = Field(default=None, description="签署时间")
    version_no: int = Field(
        default=0, description="该次签署对应的冻结版本号（乙方签署时为 0）"
    )


class ContractDetailOutSchema(ContractOutSchema):
    """合约详情：主体 + 目标 + 审批流水 + 签署记录。"""

    targets: list[ContractTargetOutSchema] = Field(
        default_factory=list, description="目标明细"
    )
    approval_records: list[ContractApprovalOutSchema] = Field(
        default_factory=list, description="审批流水（时间轴）"
    )
    sign_records: list[ContractSignRecordOutSchema] = Field(
        default_factory=list, description="签署记录"
    )


class ContractVersionOutSchema(BaseSchema):
    """合约冻结版本（新版本在前；`snapshot` 为签约/调整时的完整镜像）。

    `diff` 对齐 Frappe `Version` 与 OpenMetadata `changeDescription`：由服务端比较
    相邻两个不可变快照生成，历史版本只读，前端不再自行拼装差异口径。
    """

    contract_id: int = Field(description="合约ID")
    version_no: int = Field(description="版本号")
    version_type: str = Field(description="版本类型（signed/amended）")
    snapshot_origin: str = Field(
        description="快照来源（signing=真实签约；backfill=历史重建）"
    )
    reason: str | None = Field(default=None, description="版本原因")
    operator_name: str = Field(default="", description="操作人姓名快照")
    snapshot: dict[str, Any] = Field(default_factory=dict, description="合约完整快照")
    diff: dict[str, Any] | None = Field(
        default=None, description="相对上一版本的差异（首个版本为空）"
    )


class ContractPeriodOptionSchema(BaseModel):
    """周期下拉项。"""

    id: int
    period_code: str
    name: str
    is_current: bool = False


class ContractDeptOptionSchema(BaseModel):
    """部门下拉项：带负责人/甲方快照，目标页创建合约时用。"""

    dept_id: int
    dept_name: str
    dept_type: str = ""
    party_a_id: int | None = None
    party_a_name: str = ""
    party_b_id: int | None = None
    party_b_name: str = ""


class ContractOptionsOutSchema(BaseModel):
    """目标制定页的基础选项。"""

    periods: list[ContractPeriodOptionSchema] = Field(
        default_factory=list, description="周期选项"
    )
    depts: list[ContractDeptOptionSchema] = Field(
        default_factory=list, description="当前用户可写的考核部门"
    )
    source_depts: list[str] = Field(
        default_factory=list, description="取数源部门候选（一级部门名称）"
    )


class ContractTargetSheetOutSchema(BaseModel):
    """目标制定页整表数据：合约（可为空）+ 目标 + 部门/周期信息。"""

    visible_index_types: list[str] = Field(default_factory=list)
    index_type_counts: dict[str, int] = Field(default_factory=dict, description="各类指标数量，含仅可查看数量的分类")
    contract: ContractDetailOutSchema | None = Field(
        default=None, description="合约（该部门本期未制定时为空）"
    )
    targets: list[ContractTargetOutSchema] = Field(
        default_factory=list, description="目标行"
    )
    field_permissions: dict[str, str] = Field(
        default_factory=dict, description="当前身份的字段权限"
    )
    index_write_types: list[str] | None = Field(
        default=None,
        description="当前身份可写的指标类型；None 表示不限（被考核人/编制人/运营/管理员）",
    )
    can_edit: bool = Field(
        default=False, description="当前身份可保存该部门目标（服务端权威判定）"
    )
    can_submit: bool = Field(
        default=False, description="当前身份可提交该部门合约（服务端权威判定）"
    )
    can_submit_section: bool = Field(
        default=False,
        description="当前身份可把本人负责的部分提交给乙方部门负责人（财务/人力BP/战略管理）",
    )
    section_ready: dict[str, bool] = Field(
        default_factory=dict,
        description="各段编制完成标记：strategy/finance/hrbp → 是否已提交给乙方",
    )
    dept: ContractDeptOptionSchema | None = Field(default=None, description="部门信息")
    period: ContractPeriodOptionSchema | None = Field(
        default=None, description="周期信息"
    )


class ContractStatsOutSchema(BaseModel):
    """合约统计卡片。"""

    total: int = 0
    submitted: int = 0
    in_approval: int = 0
    approved: int = 0
    signed: int = 0
    rejected: int = 0


class ContractApprovalStatsOutSchema(BaseModel):
    """审批页顶部统计：各状态数量一次返回；`coo_buffer` 仅对有审批权限者给出。"""

    todo: int = 0
    pending_emt: int = 0
    pending_review: int = 0
    pending_coo: int = 0
    reviewed: int = 0
    rejected: int = 0
    coo_buffer: int | None = None


class ContractQueryParam(BaseModel):
    """合约列表查询条件。"""

    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID")
    dept_type: str | None = Field(default=None, max_length=50, description="部门类型")
    party_a_id: int | None = Field(default=None, ge=1, description="签约甲方ID")
    party_b_id: int | None = Field(default=None, ge=1, description="签约乙方ID")
    approval_status: str | None = Field(
        default=None, max_length=100, description="审批状态（逗号分隔多选）"
    )
    current_node: str | None = Field(
        default=None, max_length=50, description="当前待办节点（review/emt/coo_submit/coo）"
    )
    sign_status: str | None = Field(
        default=None, max_length=100, description="签约状态（逗号分隔多选）"
    )
    keyword: str | None = Field(
        default=None, max_length=100, description="部门/签署人关键字"
    )
    todo: bool = Field(default=False, description="只看当前用户有审批待办的合约")
    legacy_only: bool = Field(
        default=False, description="只看已提交但无进行中流程实例的历史在途合约"
    )
    incomplete_only: bool = Field(default=False, description="只看未完成签约归档的部门")


class ContractPendingSignQueryParam(BaseModel):
    """待签约列表查询条件。"""

    tab: Literal[
        "all", "pending_init", "pending_b", "pending_a", "pending_rejected", "signed"
    ] = Field(default="all", description="签约状态筛选")
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID")
    party_a_id: int | None = Field(default=None, ge=1, description="签约甲方ID")
    party_b_id: int | None = Field(default=None, ge=1, description="签约乙方ID")
    keyword: str | None = Field(
        default=None, max_length=100, description="部门/签署人关键字"
    )
    mine: bool = Field(default=False, description="只看当前用户需要处理的合约")


class ContractTargetSheetQueryParam(BaseModel):
    """目标制定页查询条件：给合约ID，或给部门+周期。"""

    contract_id: int | None = Field(default=None, ge=1, description="合约ID")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID")
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")


class ContractSignedQueryParam(BaseModel):
    """已签约合约快照查询条件（评价模块按部门 + 周期取数）。"""

    dept_id: int = Field(..., ge=1, description="考核部门ID")
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    period_code: str | None = Field(
        default=None, max_length=20, description="周期编码（与 period_id 二选一）"
    )


class ContractSignedTargetOutSchema(BaseModel):
    """已签约指标明细契约：以目标 uuid 为稳定主键，冻结后再取数。"""

    id: int | None = Field(default=None, description="目标行主键（存量自评按此关联）")
    uuid: str = Field(..., description="目标明细稳定UUID（跨模块引用键）")
    seq: int = Field(default=0, description="行序号")
    source: ContractTargetSource = Field(default="manual", description="来源")
    strategy_name: str | None = Field(default=None, description="二级策略名称")
    index_name: str | None = Field(default=None, description="指标名称")
    index_type: str | None = Field(default=None, description="指标类型")
    attribute: ContractTargetAttribute = Field(
        default="权重指标", description="指标属性"
    )
    data_source_dept: str | None = Field(
        default=None, description="取数源（一级部门名称）"
    )
    measure_dimension: str | None = Field(default=None, description="衡量维度")
    annual_target: str | None = Field(default=None, description="年度目标值")
    weight: str | None = Field(default=None, description="权重（%）")
    cap_score: str | None = Field(default=None, description="赋分上限")
    excess_score: str | None = Field(default=None, description="超额赋分值")
    strategy_level2_id: str | None = Field(default=None, description="二级战略ID")
    index_library_uuid: str | None = Field(default=None, description="指标库条目UUID")
    index_snapshot: dict[str, Any] | None = Field(
        default=None, description="指标库引用版本快照"
    )
    review_opinion: str | None = Field(default=None, description="初审意见")
    emt_opinion: str | None = Field(default=None, description="分管EMT意见")
    coo_opinion: str | None = Field(default=None, description="COO意见")
    ceo_opinion: str | None = Field(default=None, description="CEO意见")

    @field_validator("weight", "cap_score", "excess_score", mode="before")
    @classmethod
    def serialize_decimal(cls, value: Any) -> Any:
        if isinstance(value, Decimal):
            return decimal_to_str(value)
        return value


class ContractSignedOutSchema(BaseModel):
    """已签约合约快照（双方签署完成后冻结，供评价模块取数）。"""

    contract_id: int
    contract_uuid: str | None = None
    period_id: int
    period_code: str | None = None
    dept_id: int
    dept_name: str = ""
    dept_type: str = ""
    owner_name: str = ""
    party_a_id: int | None = None
    party_a_name: str = ""
    party_b_id: int | None = None
    party_b_name: str = ""
    party_b_signed_time: DateTimeStr | None = None
    party_a_signed_time: DateTimeStr | None = None
    signed_time: DateTimeStr | None = None
    frozen_time: DateTimeStr | None = Field(
        default=None, description="冻结时间（= 双方签署完成时间）"
    )
    version_no: int = Field(
        default=0, description="冻结版本号（0=历史签约合约，读取实时目标）"
    )
    snapshot_origin: str = Field(
        default="live",
        description="数据来源（signing=真实签约快照；backfill=历史重建快照；live=未冻结，读实时目标）",
    )
    targets: list[ContractSignedTargetOutSchema] = Field(
        default_factory=list, description="冻结指标明细"
    )


# ==================== P7.6 季度监控 / 归属人变更 / 归档 ====================


class ContractTrackingQueryParam(BaseModel):
    """季度监控查询条件。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    dept_id: int = Field(..., ge=1, description="部门ID")
    quarter: str | None = Field(
        default=None, max_length=10, description="季度编码；为空取第一个未锁定季度"
    )


class ContractTrackingSaveItemSchema(BaseModel):
    """单指标季度填报。"""

    contract_target_id: int = Field(..., ge=1, description="合约指标明细ID")
    plan_content: str = Field(default="", max_length=5000, description="季度计划")
    actual_progress: str = Field(default="", max_length=5000, description="实际进展")
    completion_rate: Decimal | None = Field(
        default=None, ge=0, le=100, description="完成率（0-100）"
    )


class ContractTrackingSaveSchema(BaseModel):
    """批量保存季度监控（只追加 revisions，不回改历史）。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    dept_id: int = Field(..., ge=1, description="部门ID")
    quarter: str = Field(..., min_length=1, max_length=10, description="季度编码")
    submit: bool = Field(
        default=False, description="是否提交（提交后状态为 submitted）"
    )
    items: list[ContractTrackingSaveItemSchema] = Field(
        ..., min_length=1, description="至少一项"
    )


class ContractTrackingItemSchema(BaseModel):
    """季度监控行：指标快照 + 最新填报。"""

    contract_target_id: int = Field(description="合约指标明细ID")
    index_name: str = Field(description="指标名称快照")
    index_type: str = Field(default="", description="指标类型")
    annual_target: str = Field(default="", description="年度目标值")
    weight: str | None = Field(default=None, description="权重")
    quarter: str = Field(description="季度编码")
    plan_content: str = Field(default="", description="季度计划")
    actual_progress: str = Field(default="", description="实际进展")
    completion_rate: Decimal | None = Field(default=None, description="完成率（0-100）")
    status: str = Field(
        default="draft", description="状态（draft/submitted/locked/empty）"
    )
    revision_count: int = Field(default=0, description="历史填报次数")
    updated_by_name: str | None = Field(default=None, description="最近填报人")
    updated_time: DateTimeStr | None = Field(default=None, description="最近填报时间")


class ContractTrackingOutSchema(BaseModel):
    """季度监控整表。"""

    period_code: str = Field(description="周期编码")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称")
    quarter: str = Field(description="当前季度")
    quarter_options: list[str] = Field(
        default_factory=list, description="本周期可选季度"
    )
    locked: bool = Field(default=False, description="当前季度是否已锁定（结束后只读）")
    items: list[ContractTrackingItemSchema] = Field(
        default_factory=list, description="指标填报"
    )


class ContractTransferSchema(BaseModel):
    """合约归属人变更（管理员，设计 §4.10.2）。"""

    contract_id: int = Field(..., ge=1, description="合约ID")
    new_party_b_id: int = Field(..., ge=1, description="新负责人用户ID")
    reason: str = Field(..., min_length=1, max_length=500, description="变更原因")


class ContractArchiveSchema(BaseModel):
    """按周期一键归档（管理员，设计 §4.10.2/§4.10.3）。"""

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码")
    reason: str = Field(default="", max_length=500, description="归档原因")


class ContractArchiveOutSchema(BaseModel):
    """归档结果。"""

    archived_count: int = Field(default=0, description="本次归档合约数")
    skipped_count: int = Field(default=0, description="未满足考核完成而跳过的合约数")
    dept_names: list[str] = Field(default_factory=list, description="已归档部门")
