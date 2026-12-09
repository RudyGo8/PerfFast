"""绩效业务 · 指标域 Schema。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr

from .constants import INDEX_ATTRIBUTES, INDEX_TYPES, PENDING_STATUS_MAP, normalize_index_type


class IndexOutSchema(BaseSchema):
    """指标库列表/详情响应。

    不继承 `UserBySchema`：查询走显式 `select`，不带 `created_by` 关系，
    异步上下文里访问关系会触发隐式惰性加载（MissingGreenlet）。
    """

    name: str = Field(description="指标名称")
    code: str | None = Field(default=None, description="指标编号（按类型自动生成）")
    index_type: str = Field(description="指标类型")
    attribute: str | None = Field(default=None, description="指标属性（底限型指标/权重指标/红黑榜）")
    category: str = Field(description="指标分类")
    depts: str | None = Field(default=None, description="推荐应用组织原文（顿号分隔）")
    depts_truncated: bool = Field(default=False, description="推荐应用组织是否为截断文本")
    dept_ids: list[int] = Field(default_factory=list, description="可解析的考核部门ID")
    dept_names: list[str] = Field(default_factory=list, description="可解析的考核部门名称")
    source_dept_id: int | None = Field(default=None, description="取数源部门ID")
    source_dept_name: str | None = Field(default=None, description="取数源部门名称")
    definition: str | None = Field(default=None, description="指标定义&计算公式")
    target_ref: str | None = Field(default=None, description="目标参考")
    history: str | None = Field(default=None, description="历史沿革")
    status: int = Field(default=0, description="状态(0:启用 1:停用)")
    version: int = Field(default=1, description="当前版本号")
    usage_count: int = Field(default=0, description="历史使用频次（已签约经营合约引用次数）")
    owner_dept_id: int | None = Field(default=None, description="申请责任部门ID")
    owner_dept_name: str | None = Field(default=None, description="申请责任部门名称")
    effective_at: DateTimeStr | None = Field(default=None, description="生效时间")
    expired_at: DateTimeStr | None = Field(default=None, description="失效时间")
    sort_order: int = Field(default=0, description="排序")
    creator_id: int | None = Field(default=None, description="指标创建人ID")
    creator_name: str | None = Field(default=None, description="创建人姓名快照")

    @classmethod
    def from_model(
        cls,
        row: Any,
        dept_pairs: list[tuple[int, str]] | None = None,
        *,
        source_dept_name: str | None = None,
        usage_count: int = 0,
    ) -> IndexOutSchema:
        """由 ORM 行与批量查询结果组装响应对象。"""
        out = cls.model_validate(row)
        pairs = dept_pairs or []
        out.dept_ids = [dept_id for dept_id, _ in pairs]
        out.dept_names = [name for _, name in pairs]
        out.index_type = normalize_index_type(out.index_type)
        out.source_dept_name = source_dept_name
        out.usage_count = usage_count
        return out


class IndexQueryParam(BaseModel):
    """指标库查询条件。"""

    keyword: str | None = Field(default=None, max_length=500, description="关键词（名称/编号/定义）")
    name: str | None = Field(default=None, max_length=500, description="指标名称（模糊匹配）")
    code: str | None = Field(default=None, max_length=50, description="指标编号（模糊匹配）")
    index_type: str | None = Field(default=None, max_length=50, description="指标类型")
    attribute: str | None = Field(default=None, max_length=20, description="指标属性")
    attribute_unset: bool = Field(default=False, description="仅未设置指标属性的指标（含空字符串）")
    category: str | None = Field(default=None, max_length=100, description="指标分类")
    status: int | None = Field(default=None, ge=0, le=1, description="状态(0:启用 1:停用)")
    usable: bool = Field(default=False, description="仅可选指标（启用且在生效期内）")
    dept_id: int | None = Field(default=None, ge=1, description="推荐应用组织部门ID")
    source_dept_id: int | None = Field(default=None, ge=1, description="取数源部门ID")


class IndexDuplicateItem(BaseModel):
    """同名指标查重结果（指标库条目）。"""

    id: int = Field(description="指标ID")
    uuid: str | None = Field(default=None, description="指标UUID")
    name: str = Field(description="指标名称")
    code: str | None = Field(default=None, description="指标编号")
    index_type: str = Field(description="指标类型")
    definition: str | None = Field(default=None, description="指标定义&计算公式")
    status: int = Field(default=0, description="状态(0:启用 1:停用)")
    version: int = Field(default=1, description="当前版本号")
    similarity: float | None = Field(default=None, description="语义相似度（仅语义查重结果）")
    match_type: str = Field(default="exact", description="匹配类型（exact/semantic）")


class IndexDuplicateApplication(BaseModel):
    """同名指标在途申请。"""

    id: int = Field(description="审批单ID")
    change_no: str | None = Field(default=None, description="申请编号")
    index_name: str | None = Field(default=None, description="指标名称快照")
    change_type: str = Field(description="变更类型")
    status: str = Field(description="审批状态")
    applicant_name: str | None = Field(default=None, description="申请人")
    applied_at: DateTimeStr | None = Field(default=None, description="提交时间")


class IndexDuplicateOutSchema(BaseModel):
    """指标查重结果：指标库同名条目 + 在途新增申请 + AI 语义查重预留位。"""

    name: str = Field(description="查询的指标名称")
    normalized_name: str = Field(description="归一化名称")
    matches: list[IndexDuplicateItem] = Field(default_factory=list, description="指标库同名指标")
    has_in_flight: bool = Field(default=False, description="存在同名在途申请")
    applications: list[IndexDuplicateApplication] = Field(default_factory=list, description="在途新增申请")
    semantic_matches: list[IndexDuplicateItem] = Field(default_factory=list, description="AI 语义查重结果（P9 接入，当前为空）")


class _IndexTypeValidated(BaseModel):
    """指标类型/属性取值校验（H2 简称与旧全称都接受，统一落简称）。"""

    @field_validator("index_type", check_fields=False)
    @classmethod
    def validate_index_type(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_index_type(value)
        if normalized not in INDEX_TYPES:
            raise ValueError(f"指标类型无效：{value!r}，仅支持 {'/'.join(INDEX_TYPES)}")
        return normalized

    @field_validator("attribute", check_fields=False)
    @classmethod
    def validate_attribute(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value not in INDEX_ATTRIBUTES:
            raise ValueError(f"指标属性无效：{value!r}，仅支持 {'/'.join(INDEX_ATTRIBUTES)}")
        return value


class IndexCreateSchema(_IndexTypeValidated):
    """指标新增申请。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=500, description="指标名称")
    index_type: str = Field(..., min_length=1, max_length=50, description="指标类型")
    attribute: str | None = Field(default=None, max_length=20, description="指标属性（选填）")
    category: str | None = Field(default=None, max_length=100, description="指标分类（选填）")
    dept_ids: list[int] = Field(default_factory=list, description="推荐应用组织（一级部门，空值=通用）")
    source_dept_id: int = Field(..., ge=1, description="取数源（必填）")
    responsible_dept_id: int | None = Field(
        default=None, ge=1, description="申请责任部门（一级部门；未填时取发起人当前部门）"
    )
    definition: str = Field(..., min_length=1, max_length=5000, description="指标定义&计算公式（必填）")
    target_ref: str | None = Field(default=None, max_length=5000, description="目标参考")
    history: str | None = Field(default=None, max_length=5000, description="历史沿革")
    change_reason: str | None = Field(default=None, max_length=1000, description="变更原因（记录到版本历史）")
    request_id: str | None = Field(default=None, max_length=64, description="客户端幂等键（重复提交返回原申请）")


class IndexUpdateSchema(_IndexTypeValidated):
    """指标修改申请（未提交字段保持不变）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=500, description="指标名称")
    index_type: str | None = Field(default=None, min_length=1, max_length=50, description="指标类型")
    attribute: str | None = Field(default=None, max_length=20, description="指标属性（选填）")
    category: str | None = Field(default=None, min_length=1, max_length=100, description="指标分类")
    dept_ids: list[int] | None = Field(default=None, description="推荐应用组织部门ID")
    source_dept_id: int | None = Field(default=None, ge=1, description="取数源（一级部门ID）")
    responsible_dept_id: int | None = Field(
        default=None, ge=1, description="申请责任部门（一级部门；未填时沿用指标当前责任部门）"
    )
    definition: str | None = Field(default=None, max_length=5000, description="指标定义&计算公式")
    target_ref: str | None = Field(default=None, max_length=5000, description="目标参考")
    history: str | None = Field(default=None, max_length=5000, description="历史沿革")
    change_reason: str = Field(..., min_length=1, max_length=1000, description="变更原因（必填，记录到版本历史）")
    request_id: str | None = Field(default=None, max_length=64, description="客户端幂等键（重复提交返回原申请）")


class IndexDeleteSchema(BaseModel):
    """提交指标废弃申请（1207 评审：废弃原因必填）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    ids: list[int] = Field(..., min_length=1, description="指标ID列表")
    reason: str = Field(..., min_length=1, max_length=1000, description="废弃原因（必填，记录到审批单）")


class IndexMetaItem(BaseModel):
    """类型/分类计数。"""

    label: str = Field(description="名称")
    count: int = Field(default=0, description="数量")


class IndexDeptOption(BaseModel):
    """部门下拉选项。"""

    value: int = Field(description="部门ID")
    label: str = Field(description="部门名称")


class IndexMetaOutSchema(BaseModel):
    """指标库筛选项与表单选项。"""

    types: list[IndexMetaItem] = Field(default_factory=list, description="指标类型及数量")
    attributes: list[str] = Field(default_factory=list, description="指标属性选项")
    categories: list[IndexMetaItem] = Field(default_factory=list, description="指标分类及数量")
    depts: list[IndexDeptOption] = Field(default_factory=list, description="考核部门选项（推荐应用组织/取数源共用）")


class IndexVersionOutSchema(BaseSchema):
    """指标版本快照响应。"""

    index_id: int = Field(description="指标ID")
    version: int = Field(description="版本号")
    change_id: int | None = Field(default=None, description="来源审批单ID")
    change_type: str = Field(description="变更类型（create/update/delete）")
    snapshot: dict[str, Any] = Field(default_factory=dict, description="版本快照")
    before_snapshot: dict[str, Any] | None = Field(default=None, description="上一版本快照（V1 为空）")
    diff: dict[str, Any] | None = Field(default=None, description="变更差异（新增/修改/删除字段）")
    change_reason: str | None = Field(default=None, description="变更原因")
    operator_id: int | None = Field(default=None, description="落地操作人ID")
    operator_name: str | None = Field(default=None, description="落地操作人姓名")
    effective_from: DateTimeStr | None = Field(default=None, description="版本生效时间")


class IndexContractRefSchema(BaseModel):
    """指标被经营合约引用的明细（详情抽屉展示近两期）。"""

    contract_id: int = Field(description="经营合约ID")
    period_id: int = Field(description="考核周期ID")
    period_code: str | None = Field(default=None, description="周期编码（如 26H2）")
    period_name: str | None = Field(default=None, description="周期名称")
    dept_name: str = Field(default="", description="考核部门名称快照")
    sign_status: str = Field(default="", description="签约状态")
    updated_time: DateTimeStr | None = Field(default=None, description="合约更新时间")


class IndexChangeWorkflowNodeSchema(BaseModel):
    """指标申请的工作流审批节点（按实际执行轨迹返回）。"""

    node_key: str | None = Field(default=None, description="定义节点 key")
    node_name: str = Field(description="节点名称")
    node_type: str | None = Field(default=None, description="节点类型")
    status: str = Field(description="节点状态（waiting/pending/approved/rejected/skipped）")
    round: int = Field(default=1, description="执行轮次")
    approvers: list[str] = Field(default_factory=list, description="节点处理人姓名")
    comment: str | None = Field(default=None, description="审批意见或跳过说明")
    acted_at: DateTimeStr | None = Field(default=None, description="节点完成时间")


class IndexChangeCcRecordSchema(BaseModel):
    """审批单抄送记录（取自流程 CC 事件）。"""

    node_name: str | None = Field(default=None, description="抄送节点名称")
    recipient_name: str = Field(description="抄送接收人姓名")
    sent_at: DateTimeStr | None = Field(default=None, description="抄送时间")


class IndexChangeOutSchema(BaseSchema):
    """指标变更审批单响应。"""

    change_no: str | None = Field(default=None, description="申请编号")
    change_type: str = Field(description="变更类型（create/update/delete）")
    index_id: int | None = Field(default=None, description="指标ID")
    index_name: str | None = Field(default=None, description="指标名称快照")
    index_code: str | None = Field(default=None, description="指标编号（列表补齐）")
    before_data: dict[str, Any] | None = Field(default=None, description="变更前数据")
    after_data: dict[str, Any] | None = Field(default=None, description="变更后数据")
    status: str = Field(description="审批状态")
    base_version: int | None = Field(default=None, description="申请基准版本（落地前校验）")
    period_id: int | None = Field(default=None, description="考核周期ID")
    responsible_dept_id: int | None = Field(default=None, description="申请责任部门ID")
    responsible_dept_name: str | None = Field(default=None, description="申请责任部门名称")
    index_creator_id: int | None = Field(default=None, description="指标创建人ID")
    index_creator_name: str | None = Field(default=None, description="指标创建人姓名")
    applicant_identity: dict[str, Any] | None = Field(default=None, description="发起时实际生效身份快照")
    request_fingerprint: str | None = Field(default=None, description="请求内容指纹")
    duplicate_confirmed: bool = Field(default=False, description="同名指标是否已确认继续新增")
    duplicate_matches: list[dict[str, Any]] | None = Field(default=None, description="确认继续新增时的同名指标快照")
    current_round: int = Field(default=1, description="当前审批轮次")
    total_rounds: int = Field(default=3, description="总审批轮次")
    submit_count: int = Field(default=1, description="提交次数")
    approval_history: list[dict[str, Any]] | None = Field(default=None, description="完整操作/审批历史")
    is_pending_inclusion: bool = Field(default=False, description="是否待确认指标收录")
    ops_approver_id: int | None = Field(default=None, description="总裁办运营审批人ID")
    ops_approver_name: str | None = Field(default=None, description="总裁办运营审批人姓名")
    ops_approved_at: DateTimeStr | None = Field(default=None, description="总裁办运营审批时间")
    ops_reject_reason: str | None = Field(default=None, description="总裁办运营驳回原因")
    emt_approver_id: int | None = Field(default=None, description="EMT审批人ID")
    emt_approver_name: str | None = Field(default=None, description="EMT审批人姓名")
    emt_approved_at: DateTimeStr | None = Field(default=None, description="EMT审批时间")
    emt_reject_reason: str | None = Field(default=None, description="EMT驳回原因")
    coo_approver_id: int | None = Field(default=None, description="COO审批人ID")
    coo_approver_name: str | None = Field(default=None, description="COO审批人姓名")
    coo_approved_at: DateTimeStr | None = Field(default=None, description="COO审批时间")
    coo_reject_reason: str | None = Field(default=None, description="COO驳回原因")
    applied_at: DateTimeStr | None = Field(default=None, description="申请提交时间")
    applicant_id: int | None = Field(default=None, description="申请人ID")
    applicant_name: str | None = Field(default=None, description="申请人姓名快照")
    applicant_dept_name: str | None = Field(default=None, description="申请人部门快照")
    applicant_role_names: list[str] | None = Field(default=None, description="申请人发起时的业务角色快照")
    workflow_instance_id: int | None = Field(default=None, description="公共工作流实例ID（未接入时为 null）")
    workflow_nodes: list[IndexChangeWorkflowNodeSchema] = Field(
        default_factory=list, description="工作流审批节点（详情返回，列表为空）"
    )
    cc_records: list[IndexChangeCcRecordSchema] = Field(default_factory=list, description="抄送轨迹（详情返回）")
    current_node_name: str | None = Field(default=None, description="当前待办节点名称（列表）")
    duplicate_count: int = Field(default=0, description="生效库同名指标数（排除自身，列表）")


class IndexChangeQueryParam(BaseModel):
    """指标变更审批查询条件。"""

    change_no: str | None = Field(default=None, max_length=32, description="申请编号（模糊匹配）")
    index_name: str | None = Field(default=None, max_length=500, description="指标名称（模糊匹配）")
    change_type: str | None = Field(default=None, max_length=20, description="变更类型")
    status: str | None = Field(default=None, max_length=30, description="审批状态")
    is_pending_inclusion: bool | None = Field(default=None, description="是否待确认指标收录")
    applicant_name: str | None = Field(default=None, max_length=100, description="申请人（模糊匹配）")
    keyword: str | None = Field(default=None, max_length=500, description="关键词（单号/指标名称/发起人）")
    scope: Literal["todo", "done", "cc"] | None = Field(default=None, description="我的视角（待我审批/我已审批/抄送给我）")
    status_group: Literal["in_review", "approved", "rejected"] | None = Field(default=None, description="状态分组")
    applied_from: datetime | None = Field(default=None, description="发起时间起（含）")
    applied_to: datetime | None = Field(default=None, description="发起时间止（含当天）")


class IndexChangeStatsSchema(BaseModel):
    """指标审批中心统计卡：全库 4 态 + 我的审批 3 态。"""

    total: int = Field(default=0, description="申请单总数")
    in_review: int = Field(default=0, description="审批中")
    approved: int = Field(default=0, description="已通过生效")
    rejected: int = Field(default=0, description="已驳回待修改")
    todo: int = Field(default=0, description="待我审批")
    done: int = Field(default=0, description="我已审批")
    cc: int = Field(default=0, description="抄送给我")


class IndexApproveSchema(BaseModel):
    """审批通过参数。"""

    id: int = Field(..., ge=1, description="审批单ID")
    round: int | None = Field(default=None, ge=1, le=3, description="前端看到的审批轮次（可选，用于并发校验）")
    comment: str | None = Field(default=None, max_length=1000, description="审批意见（选填）")


class IndexRejectSchema(BaseModel):
    """审批驳回参数。"""

    id: int = Field(..., ge=1, description="审批单ID")
    round: int | None = Field(default=None, ge=1, le=3, description="前端看到的审批轮次（可选，用于并发校验）")
    reason: str = Field(..., min_length=1, max_length=1000, description="驳回原因")


class IndexResubmitSchema(BaseModel):
    """公共流程驳回后的重提参数。"""

    id: int = Field(..., ge=1, description="审批单ID")


class IndexWithdrawSchema(BaseModel):
    """公共流程撤回参数（仅申请人、且本轮尚无人处理）。"""

    id: int = Field(..., ge=1, description="审批单ID")
    reason: str | None = Field(default=None, max_length=1000, description="撤回原因")


class PendingIndexOutSchema(BaseSchema):
    """待确认指标（候选池）响应。"""

    change_no: str | None = Field(default=None, description="申请编号（候选单据号）")
    index_name: str = Field(description="指标名称")
    code: str | None = Field(default=None, description="已预留的指标编号（提交收录时分配）")
    index_type: str = Field(description="指标类型")
    attribute: str | None = Field(default=None, description="指标属性")
    data_source_name: str | None = Field(default=None, description="取数源部门")
    definition: str | None = Field(default=None, description="指标定义与计算公式")
    data_source_id: int | None = Field(default=None, description="取数源一级部门ID")
    measurement_dimension: str | None = Field(default=None, description="计量维度")
    annual_target_value: str | None = Field(default=None, description="年度目标值")
    weight: str | None = Field(default=None, description="权重")
    cap_score: str | None = Field(default=None, description="封顶分")
    source_type: str | None = Field(default=None, description="候选来源（manual/contract）")
    source_contract_id: int | None = Field(default=None, description="原始合约ID")
    source_contract_uuid: str | None = Field(default=None, description="原始合约UUID")
    source_contract_name: str | None = Field(default=None, description="来源合约")
    source_dept_name: str | None = Field(default=None, description="来源部门")
    source_period_code: str | None = Field(default=None, description="来源周期编码（如 26H2）")
    source_period_name: str | None = Field(default=None, description="来源周期名称")
    owner_dept_id: int | None = Field(default=None, description="申请责任部门ID")
    owner_dept_name: str | None = Field(default=None, description="责任部门")
    creator_name: str | None = Field(default=None, description="创建人姓名")
    index_id: int | None = Field(default=None, description="收录后的正式指标ID")
    index_uuid: str | None = Field(default=None, description="收录后的正式指标UUID")
    submit_count: int = Field(default=1, description="提交收录次数")
    reject_reason: str | None = Field(default=None, description="最近一次驳回意见")
    duplicate_status: str | None = Field(default=None, description="查重预检结论（duplicate/in_flight）")
    duplicate_code: str | None = Field(default=None, description="查重命中的指标编号或申请编号")
    duplicate_name: str | None = Field(default=None, description="查重命中的指标/申请名称")
    status: str = Field(description="状态（pending/in_approval/approved/rejected）")

    @classmethod
    def from_model(cls, row: Any) -> PendingIndexOutSchema:
        """由 `biz_index_change` 候选行组装候选池响应（字段散落在 after_data JSON）。"""
        after: dict[str, Any] = row.after_data or {}
        return cls(
            id=row.id,
            uuid=row.uuid,
            created_time=row.created_time,
            updated_time=row.updated_time,
            is_deleted=row.is_deleted,
            deleted_time=row.deleted_time,
            change_no=row.change_no,
            index_name=row.index_name or str(after.get("name") or ""),
            code=after.get("code"),
            index_type=normalize_index_type(str(after.get("indexType") or "")),
            attribute=after.get("attribute"),
            data_source_id=after.get("dataSourceId"),
            data_source_name=after.get("dataSourceName"),
            measurement_dimension=after.get("measurementDimension"),
            annual_target_value=after.get("annualTargetValue"),
            weight=after.get("weight"),
            cap_score=after.get("capScore"),
            source_type=after.get("sourceType"),
            source_contract_id=after.get("sourceContractId"),
            source_contract_uuid=after.get("sourceContractUuid"),
            source_contract_name=after.get("sourceContractName"),
            source_dept_name=after.get("sourceDeptName"),
            definition=after.get("definition"),
            # owner_dept_id 对外表示「推荐应用组织」，优先取候选字段；责任部门仅作兜底
            owner_dept_id=after.get("ownerDeptId") or row.responsible_dept_id,
            owner_dept_name=after.get("ownerDeptName") or row.responsible_dept_name,
            creator_name=after.get("creatorName") or row.applicant_name,
            index_id=row.index_id,
            index_uuid=after.get("indexUuid"),
            submit_count=row.submit_count if row.submit_count is not None else 0,
            reject_reason=PendingIndexOutSchema._last_reject_reason(row),
            status=PENDING_STATUS_MAP.get(row.status, row.status),
        )

    @staticmethod
    def _last_reject_reason(row: Any) -> str | None:
        """驳回意见：优先取审批历史里最近一次驳回原因，兼容旧轮次字段。"""
        history = row.approval_history or []
        for entry in reversed(history):
            if entry.get("action") == "reject" and str(entry.get("reason") or "").strip():
                return str(entry["reason"]).strip()
        for reason in (row.coo_reject_reason, row.emt_reject_reason, row.ops_reject_reason):
            if str(reason or "").strip():
                return str(reason).strip()
        return None


class PendingIndexQueryParam(BaseModel):
    """待确认指标查询条件。"""

    keyword: str | None = Field(default=None, max_length=500, description="关键词（指标名称/原始口径/提报人，模糊匹配）")
    index_type: str | None = Field(default=None, max_length=50, description="指标类型")
    status: str | None = Field(default=None, max_length=30, description="状态（pending/in_approval/approved/rejected）")
    period_code: str | None = Field(default=None, max_length=20, description="来源周期编码（如 26H2）")
    source_dept_id: int | None = Field(default=None, ge=1, description="来源部门ID（一级部门）")


class PendingIndexStatisticsSchema(BaseModel):
    """待确认指标统计卡。"""

    pending: int = Field(default=0, description="待处理候选指标")
    in_approval: int = Field(default=0, description="收录审批中")
    approved: int = Field(default=0, description="累计已收录入库")
    ai_flagged: int = Field(default=0, description="AI 疑似重复/质检提示")


class PendingIndexCreateSchema(_IndexTypeValidated):
    """新建待确认指标（定义/取数源在发起收录审批时补填）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    index_name: str = Field(..., min_length=1, max_length=500, description="指标名称")
    index_type: str = Field(..., min_length=1, max_length=50, description="指标类型")
    attribute: str | None = Field(default=None, max_length=20, description="默认指标属性（选填）")
    definition: str | None = Field(default=None, max_length=5000, description="指标定义与计算公式")
    source_dept_id: int | None = Field(default=None, ge=1, description="取数源（一级部门ID）")
    measurement_dimension: str | None = Field(default=None, max_length=200, description="计量维度")
    annual_target_value: str | None = Field(default=None, max_length=200, description="年度目标值")
    weight: str | None = Field(default=None, max_length=50, description="权重")
    cap_score: str | None = Field(default=None, max_length=50, description="封顶分")
    source_type: str | None = Field(default=None, max_length=20, description="候选来源（manual/contract，默认 manual）")
    source_contract_id: int | None = Field(default=None, ge=1, description="原始合约ID")
    source_contract_uuid: str | None = Field(default=None, max_length=64, description="原始合约UUID")
    source_contract_name: str | None = Field(default=None, max_length=500, description="来源合约")
    source_dept_name: str | None = Field(default=None, max_length=200, description="来源部门")
    owner_dept_id: int | None = Field(default=None, ge=1, description="申请责任部门ID")
    owner_dept_name: str | None = Field(default=None, max_length=200, description="责任部门")


class PendingIndexUpdateSchema(_IndexTypeValidated):
    """修改待确认指标（仅待收录/已驳回状态可改）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    index_name: str | None = Field(default=None, min_length=1, max_length=500, description="指标名称")
    index_type: str | None = Field(default=None, min_length=1, max_length=50, description="指标类型")
    attribute: str | None = Field(default=None, max_length=20, description="默认指标属性（选填）")
    definition: str | None = Field(default=None, max_length=5000, description="指标定义与计算公式")
    source_dept_id: int | None = Field(default=None, ge=1, description="取数源（一级部门ID）")
    measurement_dimension: str | None = Field(default=None, max_length=200, description="计量维度")
    annual_target_value: str | None = Field(default=None, max_length=200, description="年度目标值")
    weight: str | None = Field(default=None, max_length=50, description="权重")
    cap_score: str | None = Field(default=None, max_length=50, description="封顶分")
    source_type: str | None = Field(default=None, max_length=20, description="候选来源（manual/contract）")
    source_contract_id: int | None = Field(default=None, ge=1, description="原始合约ID")
    source_contract_uuid: str | None = Field(default=None, max_length=64, description="原始合约UUID")
    source_contract_name: str | None = Field(default=None, max_length=500, description="来源合约")
    source_dept_name: str | None = Field(default=None, max_length=200, description="来源部门")
    owner_dept_id: int | None = Field(default=None, ge=1, description="申请责任部门ID")
    owner_dept_name: str | None = Field(default=None, max_length=200, description="责任部门")


class PendingIndexSubmitSchema(BaseModel):
    """发起收录审批：补充分类、定义与取数源。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    id: int = Field(..., ge=1, description="候选ID")
    category: str | None = Field(default=None, max_length=100, description="指标分类（选填）")
    attribute: str | None = Field(default=None, max_length=20, description="指标属性（选填）")
    source_dept_id: int = Field(..., ge=1, description="取数源（必填）")
    responsible_dept_id: int | None = Field(default=None, ge=1, description="申请责任部门（未填时取候选责任部门或发起人部门）")
    definition: str = Field(..., min_length=1, max_length=5000, description="指标定义（必填）")

    @field_validator("attribute")
    @classmethod
    def validate_attribute(cls, value: str | None) -> str | None:
        if value is not None and value not in INDEX_ATTRIBUTES:
            raise ValueError(f"指标属性无效：{value!r}，仅支持 {'/'.join(INDEX_ATTRIBUTES)}")
        return value


__all__ = [
    "IndexApproveSchema",
    "IndexChangeCcRecordSchema",
    "IndexChangeOutSchema",
    "IndexChangeQueryParam",
    "IndexContractRefSchema",
    "IndexCreateSchema",
    "IndexDeleteSchema",
    "IndexDeptOption",
    "IndexDuplicateApplication",
    "IndexDuplicateItem",
    "IndexDuplicateOutSchema",
    "IndexMetaItem",
    "IndexMetaOutSchema",
    "IndexOutSchema",
    "IndexQueryParam",
    "IndexRejectSchema",
    "IndexResubmitSchema",
    "IndexUpdateSchema",
    "IndexVersionOutSchema",
    "PendingIndexCreateSchema",
    "PendingIndexOutSchema",
    "PendingIndexQueryParam",
    "PendingIndexStatisticsSchema",
    "PendingIndexSubmitSchema",
    "PendingIndexUpdateSchema",
]
