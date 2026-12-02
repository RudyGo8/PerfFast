"""数据需求（数据合集）· Schema。

状态取值与旧库 `data_demands.status` 一致（前端筛选与状态标签共用同一词表），
周期用 `period_id` 关联，响应额外带 `period_code` 供列表展示与筛选回显。
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.common.enums import RET
from app.core.base_schema import BaseSchema
from app.core.exceptions import CustomException
from app.core.validator import DateTimeStr
from app.modules.perf.constants import ALL_DEMAND_STATUSES

# 支撑指标 / 附件 / 数据链接的 JSON 结构与旧系统一致，只做浅层结构校验
IndexRef = dict[str, Any]
AttachmentRef = dict[str, Any]
DataLinkRef = dict[str, Any]
DeptRef = dict[str, Any]


def ensure_status(status: str | None) -> str | None:
    """校验状态取值在四态词表内（None 原样返回，交给 Service 决定默认值）。"""
    if status is None:
        return None
    if status not in ALL_DEMAND_STATUSES:
        raise CustomException(msg=f"数据需求状态非法：{status}", code=RET.PARAMERR.code)
    return status


class DataDemandOutSchema(BaseSchema):
    """数据需求列表/详情响应。"""

    period_id: int = Field(..., description="考核周期ID")
    period_code: str | None = Field(default=None, description="周期编码（关联 biz_period）")
    demand_content: str = Field(..., description="需求内容")
    demand_description: str | None = Field(default=None, description="需求说明")
    category: str | None = Field(default=None, description="需求分类")
    supporting_indexes: list[IndexRef] = Field(default_factory=list, description="支撑指标引用")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    provider_dept_name: str | None = Field(default=None, description="承接部门名称")
    applied_depts: list[DeptRef] = Field(default_factory=list, description="涉及应用部门 [{dept_id, dept_name}]")
    owner_id: int | None = Field(default=None, description="承接负责人ID")
    owner_name: str | None = Field(default=None, description="承接负责人姓名")
    deadline: DateTimeStr | None = Field(default=None, description="填报截止时间")
    submitted_at: DateTimeStr | None = Field(default=None, description="提交时间")
    status: str = Field(..., description="状态")
    remark: str | None = Field(default=None, description="运营备注")
    update_note: str | None = Field(default=None, description="承接部门更新说明")
    attachments: list[AttachmentRef] = Field(default_factory=list, description="附件引用")
    data_links: list[DataLinkRef] = Field(default_factory=list, description="数据链接")
    dept_internal_note: str | None = Field(default=None, description="部门内部备注")


class DataDemandQueryParam(BaseModel):
    """数据需求查询条件。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_code: str | None = Field(default=None, max_length=20, description="周期编码")
    category: str | None = Field(default=None, max_length=100, description="需求分类")
    status: str | None = Field(default=None, max_length=20, description="状态")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    owner_id: int | None = Field(default=None, description="承接负责人ID")
    keyword: str | None = Field(default=None, max_length=200, description="需求内容/说明关键词")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        return ensure_status(v)


class DataDemandCreateSchema(BaseModel):
    """新建数据需求（运营侧维护基础信息段）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_id: int = Field(..., ge=1, description="考核周期ID")
    demand_content: str = Field(..., min_length=1, max_length=2000, description="需求内容")
    demand_description: str | None = Field(default=None, max_length=5000, description="需求说明")
    category: str | None = Field(default=None, max_length=100, description="需求分类")
    supporting_indexes: list[IndexRef] = Field(default_factory=list, description="支撑指标引用")
    applied_dept_ids: list[int] = Field(default_factory=list, description="涉及应用部门ID列表")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    owner_id: int | None = Field(default=None, description="承接负责人ID")
    deadline: datetime | None = Field(default=None, description="填报截止时间")
    status: str | None = Field(default=None, description="状态（默认待承接）")
    remark: str | None = Field(default=None, max_length=2000, description="运营备注")
    update_note: str | None = Field(default=None, max_length=5000, description="承接部门更新说明")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        return ensure_status(v)


class DataDemandUpdateSchema(BaseModel):
    """修改数据需求（字段可选；可改范围由 Service 按角色/归属判定）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    demand_content: str | None = Field(default=None, min_length=1, max_length=2000, description="需求内容")
    demand_description: str | None = Field(default=None, max_length=5000, description="需求说明")
    category: str | None = Field(default=None, max_length=100, description="需求分类")
    supporting_indexes: list[IndexRef] | None = Field(default=None, description="支撑指标引用")
    applied_dept_ids: list[int] | None = Field(default=None, description="涉及应用部门ID列表")
    provider_dept_id: int | None = Field(default=None, description="承接部门ID")
    owner_id: int | None = Field(default=None, description="承接负责人ID")
    deadline: datetime | None = Field(default=None, description="填报截止时间")
    remark: str | None = Field(default=None, max_length=2000, description="运营备注")
    update_note: str | None = Field(default=None, max_length=5000, description="承接部门更新说明")
    attachments: list[AttachmentRef] | None = Field(default=None, description="附件引用")
    data_links: list[DataLinkRef] | None = Field(default=None, description="数据链接")
    dept_internal_note: str | None = Field(default=None, max_length=5000, description="部门内部备注")


class DataDemandStatusSchema(BaseModel):
    """状态流转入参。"""

    status: str = Field(..., max_length=20, description="目标状态")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        result = ensure_status(v)
        if result is None:
            raise CustomException(msg="目标状态不能为空", code=RET.PARAMERR.code)
        return result
