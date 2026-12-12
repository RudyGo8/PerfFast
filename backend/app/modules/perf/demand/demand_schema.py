"""数据需求（数据合集）· Schema。

状态取值与旧库 `data_demands.status` 一致（前端筛选与状态标签共用同一词表），
周期用 `period_id` 关联，响应额外带 `period_code` 供列表展示与筛选回显。

引用类字段的结构在 P6.1 收紧（旧库对应 JSONB 全为 `[]`，没有历史结构包袱）：
- 支撑指标按指标库 `index_id/index_uuid` 稳定引用，服务层回查指标库生成名称快照；
- 附件/数据链接只保留展示与追溯必需字段，并对数量、长度做上限校验。

`is_overdue` 与排期一致是**派生值**（未完成且截止时间已过），不落库：避免后台定时任务
把状态改来改去，也避免「已逾期」与「实际已过期」两份事实。参考 OpenProject WorkPackage
的 `derived_progress` 与 Frappe `Version` 的「只在字段真正变化时记录」。
"""

from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.common.enums import RET
from app.core.base_schema import BaseSchema
from app.core.exceptions import CustomException
from app.core.validator import DateTimeStr
from app.modules.perf.constants import ALL_DEMAND_SOURCES, ALL_DEMAND_STATUSES, DEMAND_SOURCE_BIZ

# 单条数据需求允许的引用数量上限：业务上一条需求通常不超过 10 个指标/附件。
MAX_INDEX_REFS = 50
MAX_ATTACHMENTS = 20
MAX_DATA_LINKS = 20


def validate_resource_url(value: str) -> str:
    """附件与数据链接只允许站内相对路径或 http(s)。

    前端用 `ElLink :href` 直接渲染这些地址，放行 `javascript:` / `data:` 会让承接方
    把可执行脚本塞进运营或 P7 复核页，形成存储型 XSS。参考 Frappe File 只接受
    受限 URL 前缀的做法，在入口处收敛协议。
    """
    if value.startswith("/") and not value.startswith("//"):
        return value
    parts = urlsplit(value)
    if parts.scheme.lower() in {"http", "https"} and parts.netloc:
        return value
    raise ValueError("链接仅支持 http(s) 或站内相对路径")


def ensure_status(status: str | None) -> str | None:
    """校验状态取值在四态词表内（None 原样返回，交给 Service 决定默认值）。"""
    if status is None:
        return None
    if status not in ALL_DEMAND_STATUSES:
        raise CustomException(msg=f"数据需求状态非法：{status}", code=RET.PARAMERR.code)
    return status


def ensure_source(source_type: str | None) -> str | None:
    """校验数据来源取值在三类词表内（None 原样返回）。"""
    if source_type is None:
        return None
    if source_type not in ALL_DEMAND_SOURCES:
        raise CustomException(msg=f"数据来源非法：{source_type}", code=RET.PARAMERR.code)
    return source_type


class DemandIndexRefSchema(BaseModel):
    """支撑指标引用。

    入参只认 `index_id` 或 `index_uuid`，名称与编号由服务层按指标库回填，
    防止前端伪造名称后与指标库口径漂移。响应会把回填后的四个字段一起返回。
    """

    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True)

    # 旧前端字段名 id/name 继续可读（旧库 JSONB 为空，仅兼容旧客户端请求）。
    index_id: int | None = Field(
        default=None, ge=1, validation_alias=AliasChoices("index_id", "id"), description="指标库ID"
    )
    index_uuid: str | None = Field(default=None, max_length=64, description="指标库UUID（稳定引用）")
    index_name: str | None = Field(
        default=None, max_length=500, validation_alias=AliasChoices("index_name", "name"), description="指标名称快照"
    )
    index_code: str | None = Field(default=None, max_length=50, description="指标编号快照")

    @model_validator(mode="after")
    def validate_locator(self) -> "DemandIndexRefSchema":
        if not self.index_id and not self.index_uuid:
            raise ValueError("支撑指标需提供 index_id 或 index_uuid")
        return self


class DemandAttachmentSchema(BaseModel):
    """附件引用（响应/历史展示）。

    读取侧不做协议校验：历史数据或迁移数据可能包含旧客户端写入的地址，
    响应模型拦截会让整页证据无法打开；写入侧由 `DemandAttachmentInputSchema` 收敛。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=255, description="文件名")
    url: str = Field(..., min_length=1, max_length=1000, description="文件地址")
    size: int | None = Field(default=None, ge=0, description="文件大小（字节）")
    type: str | None = Field(default=None, max_length=100, description="文件类型")


class DemandAttachmentInputSchema(DemandAttachmentSchema):
    """附件写入校验：只接受 http(s) 或站内相对路径。"""

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return validate_resource_url(value)


class DemandDataLinkSchema(BaseModel):
    """数据链接（云文档等外部来源；读取侧不做协议校验）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    label: str | None = Field(default=None, max_length=200, description="链接名称")
    url: str = Field(..., min_length=1, max_length=1000, description="链接地址")


class DemandDataLinkInputSchema(DemandDataLinkSchema):
    """数据链接写入校验：只接受 http(s) 或站内相对路径。"""

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return validate_resource_url(value)


class DataDemandOutSchema(BaseSchema):
    """数据需求列表/详情响应。"""

    period_id: int = Field(..., description="考核周期ID")
    period_code: str | None = Field(default=None, description="周期编码（关联 biz_period）")
    source_type: str = Field(default=DEMAND_SOURCE_BIZ, description="数据来源（biz/ops/dw）")
    demand_content: str = Field(..., description="需求内容")
    demand_description: str | None = Field(default=None, description="需求说明")
    category: str | None = Field(default=None, description="需求分类")
    data_source: str | None = Field(default=None, description="数据来源")
    supporting_indexes: list[DemandIndexRefSchema] = Field(default_factory=list, description="支撑指标引用")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    provider_dept_name: str | None = Field(default=None, description="承接部门名称")
    applied_depts: list[dict[str, Any]] = Field(default_factory=list, description="涉及应用部门 [{dept_id, dept_name}]")
    owner_id: int | None = Field(default=None, description="承接负责人ID")
    owner_name: str | None = Field(default=None, description="承接负责人姓名")
    deadline: DateTimeStr | None = Field(default=None, description="填报截止时间")
    submitted_at: DateTimeStr | None = Field(default=None, description="提交时间")
    status: str = Field(..., description="状态")
    is_overdue: bool = Field(default=False, description="是否逾期（派生：未完成且截止时间已过）")
    remark: str | None = Field(default=None, description="运营备注")
    feedback: str | None = Field(default=None, description="运营反馈/退回说明")
    feedback_by_id: int | None = Field(default=None, description="反馈人ID")
    feedback_by_name: str | None = Field(default=None, description="反馈人姓名")
    feedback_at: DateTimeStr | None = Field(default=None, description="反馈时间")
    update_note: str | None = Field(default=None, description="承接部门更新说明")
    attachments: list[DemandAttachmentSchema] = Field(default_factory=list, description="附件引用")
    data_links: list[DemandDataLinkSchema] = Field(default_factory=list, description="数据链接")
    dept_internal_note: str | None = Field(default=None, description="部门内部备注")


class DataDemandQueryParam(BaseModel):
    """数据需求查询条件。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    source_type: str | None = Field(default=None, max_length=20, description="数据来源（biz/ops/dw）")
    category: str | None = Field(default=None, max_length=100, description="需求分类")
    status: str | None = Field(default=None, max_length=20, description="状态")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    applied_dept_id: int | None = Field(default=None, description="涉及应用部门ID")
    owner_id: int | None = Field(default=None, description="承接负责人ID")
    overdue_only: bool = Field(default=False, description="只看逾期（未完成且截止时间已过）")
    keyword: str | None = Field(default=None, max_length=200, description="需求内容/说明关键词")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        return ensure_status(v)

    @field_validator("source_type")
    @classmethod
    def validate_source_type(cls, v: str | None) -> str | None:
        return ensure_source(v)


class DataDemandCreateSchema(BaseModel):
    """新建数据需求（运营侧维护基础信息段）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_id: int = Field(..., ge=1, description="考核周期ID")
    source_type: str = Field(default=DEMAND_SOURCE_BIZ, max_length=20, description="数据来源（biz/ops/dw）")
    demand_content: str = Field(..., min_length=1, max_length=2000, description="需求内容")
    demand_description: str | None = Field(default=None, max_length=5000, description="需求说明")
    category: str | None = Field(default=None, max_length=100, description="需求分类")
    data_source: str | None = Field(default=None, max_length=200, description="数据来源")
    supporting_indexes: list[DemandIndexRefSchema] = Field(default_factory=list, description="支撑指标引用", max_length=MAX_INDEX_REFS)
    applied_dept_ids: list[int] = Field(default_factory=list, description="涉及应用部门ID列表")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    owner_id: int | None = Field(default=None, description="承接负责人ID")
    deadline: datetime | None = Field(default=None, description="填报截止时间")
    status: str | None = Field(default=None, description="状态（默认待承接）")
    remark: str | None = Field(default=None, max_length=2000, description="运营备注")
    update_note: str | None = Field(default=None, max_length=5000, description="承接部门更新说明")
    attachments: list[DemandAttachmentInputSchema] = Field(
        default_factory=list, description="附件引用", max_length=MAX_ATTACHMENTS
    )
    data_links: list[DemandDataLinkInputSchema] = Field(
        default_factory=list, description="数据链接", max_length=MAX_DATA_LINKS
    )
    dept_internal_note: str | None = Field(default=None, max_length=5000, description="部门内部备注")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        return ensure_status(v)

    @field_validator("source_type")
    @classmethod
    def validate_source_type(cls, v: str | None) -> str | None:
        return ensure_source(v)


class DataDemandUpdateSchema(BaseModel):
    """修改数据需求（字段可选；可改范围由 Service 按角色/归属判定）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    demand_content: str | None = Field(default=None, min_length=1, max_length=2000, description="需求内容")
    demand_description: str | None = Field(default=None, max_length=5000, description="需求说明")
    category: str | None = Field(default=None, max_length=100, description="需求分类")
    data_source: str | None = Field(default=None, max_length=200, description="数据来源")
    supporting_indexes: list[DemandIndexRefSchema] | None = Field(
        default=None, description="支撑指标引用", max_length=MAX_INDEX_REFS
    )
    applied_dept_ids: list[int] | None = Field(default=None, description="涉及应用部门ID列表")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    owner_id: int | None = Field(default=None, description="承接负责人ID")
    deadline: datetime | None = Field(default=None, description="填报截止时间")
    remark: str | None = Field(default=None, max_length=2000, description="运营备注")
    update_note: str | None = Field(default=None, max_length=5000, description="承接部门更新说明")
    attachments: list[DemandAttachmentInputSchema] | None = Field(
        default=None, description="附件引用", max_length=MAX_ATTACHMENTS
    )
    data_links: list[DemandDataLinkInputSchema] | None = Field(
        default=None, description="数据链接", max_length=MAX_DATA_LINKS
    )
    dept_internal_note: str | None = Field(default=None, max_length=5000, description="部门内部备注")


class DataDemandAssignSchema(BaseModel):
    """数据需求分配入参（运营把需求指派给承接部门/负责人）。

    `owner_id` 留空时按部门负责人自动带出（`biz_dept_profile.head_id`）；仍为空则保持
    「部门已分配、负责人待认领」，不伪造负责人。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    provider_dept_id: int = Field(..., ge=1, description="承接部门ID")
    owner_id: int | None = Field(default=None, ge=1, description="承接负责人ID（留空取部门负责人）")
    deadline: datetime | None = Field(default=None, description="填报截止时间")


class DataDemandStatusSchema(BaseModel):
    """状态流转入参。

    `feedback` 只允许运营/管理员填写，随状态流转一起留痕（如退回补充时说明原因）。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    status: str = Field(..., max_length=20, description="目标状态")
    feedback: str | None = Field(default=None, max_length=5000, description="运营反馈/退回说明")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        result = ensure_status(v)
        if result is None:
            raise CustomException(msg="目标状态不能为空", code=RET.PARAMERR.code)
        return result


class DemandProgressDeptSchema(BaseModel):
    """按承接部门汇总的进度。"""

    dept_id: int | None = Field(default=None, description="承接部门ID")
    dept_name: str = Field(default="未分配", description="承接部门名称")
    total: int = Field(default=0, description="需求总数")
    completed: int = Field(default=0, description="已完成数")
    overdue: int = Field(default=0, description="逾期数")


class DemandProgressSchema(BaseModel):
    """数据需求进度概览（页面顶部卡片与工作台共用口径）。"""

    period_id: int = Field(description="考核周期ID")
    period_code: str = Field(default="", description="周期编码")
    total: int = Field(default=0, description="需求总数")
    pending_takeover: int = Field(default=0, description="待承接数")
    updating: int = Field(default=0, description="更新中数")
    completed: int = Field(default=0, description="已完成数")
    overdue: int = Field(default=0, description="逾期数（含状态为已逾期与派生逾期）")
    completion_rate: float = Field(default=0.0, description="完成率（0-100，保留两位小数）")
    by_dept: list[DemandProgressDeptSchema] = Field(default_factory=list, description="按承接部门汇总")


class DemandFieldChangeSchema(BaseModel):
    """历史记录中的一个字段变化（口径参考 Frappe Version.get_diff）。"""

    field: str = Field(description="字段编码")
    label: str = Field(description="字段中文名")
    before: Any = Field(default=None, description="变更前")
    after: Any = Field(default=None, description="变更后")


class DemandHistorySchema(BaseModel):
    """数据需求历史记录条目。"""

    id: int = Field(description="审计记录ID")
    operation_type: str = Field(description="操作类型")
    operation_label: str = Field(description="操作类型中文名")
    operator_id: int | None = Field(default=None, description="操作人ID")
    operator_name: str = Field(default="", description="操作人姓名")
    operated_at: DateTimeStr | None = Field(default=None, description="操作时间")
    summary: str | None = Field(default=None, description="变更摘要")
    changes: list[DemandFieldChangeSchema] = Field(default_factory=list, description="字段级变更")


class DemandEvidenceItemSchema(BaseModel):
    """P7 证据条目：合约自评/初审可直接引用的数据合集结果。"""

    demand_id: int = Field(description="数据需求ID")
    period_id: int = Field(description="考核周期ID")
    period_code: str = Field(default="", description="周期编码")
    demand_content: str = Field(description="需求内容")
    data_source: str | None = Field(default=None, description="数据来源")
    status: str = Field(description="状态")
    is_overdue: bool = Field(default=False, description="是否逾期")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    provider_dept_name: str | None = Field(default=None, description="承接部门名称")
    owner_name: str | None = Field(default=None, description="承接负责人姓名")
    submitted_at: DateTimeStr | None = Field(default=None, description="提交时间")
    update_note: str | None = Field(default=None, description="承接说明")
    attachments: list[DemandAttachmentSchema] = Field(default_factory=list, description="附件引用")
    data_links: list[DemandDataLinkSchema] = Field(default_factory=list, description="数据链接")
    supporting_indexes: list[DemandIndexRefSchema] = Field(default_factory=list, description="支撑指标引用")
    relation: Literal["applied", "provider", "both"] = Field(
        default="provider", description="与查询部门的关系（应用部门/承接部门/两者）"
    )


class DemandEvidenceSchema(BaseModel):
    """P7 稳定接口契约：数据合集证据包。

    `contract_version` 是契约版本号，P7 只依赖本 Schema 的字段；后续新增字段只允许
    追加（向后兼容），修改既有字段语义必须提升版本号。参考 OpenMetadata
    `EntityHistory` 的版本化思路：消费方按版本适配，而不是跟随页面实现漂移。

    与经营合约的关联方式：P7 用合约指标行的 `index_library_uuid`（或手工指标的
    `index_name`）+ `dept_id` + 周期编码调用本契约，不直接依赖数据合集内部表结构；
    合约目标被调整/重签不会回头改写已产生的数据证据。
    """

    contract_version: Literal["data-collection-evidence/v1"] = Field(
        default="data-collection-evidence/v1", description="契约版本"
    )
    period_code: str = Field(default="", description="周期编码")
    dept_id: int | None = Field(default=None, description="查询部门ID")
    items: list[DemandEvidenceItemSchema] = Field(default_factory=list, description="证据条目")


class DwTableCreateSchema(BaseModel):
    """新增数仓表目录条目。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=128, description="数仓表名")
    domain: str = Field(default="自定义", max_length=50, description="所属数据域")
    description: str = Field(default="", max_length=2000, description="口径说明")


class DwTableOutSchema(BaseSchema):
    """数仓表目录条目。"""

    name: str = Field(..., description="数仓表名")
    domain: str = Field(default="自定义", description="所属数据域")
    description: str = Field(default="", description="口径说明")


__all__ = [
    "DataDemandAssignSchema",
    "DwTableCreateSchema",
    "DwTableOutSchema",
    "DataDemandCreateSchema",
    "DataDemandOutSchema",
    "DataDemandQueryParam",
    "DataDemandStatusSchema",
    "DataDemandUpdateSchema",
    "DemandAttachmentInputSchema",
    "DemandAttachmentSchema",
    "DemandDataLinkInputSchema",
    "DemandDataLinkSchema",
    "DemandEvidenceItemSchema",
    "DemandEvidenceSchema",
    "DemandFieldChangeSchema",
    "DemandHistorySchema",
    "DemandIndexRefSchema",
    "DemandProgressDeptSchema",
    "DemandProgressSchema",
    "ensure_source",
    "ensure_status",
]
