"""业务审计 · Schema。

`before_data / after_data` 是行级快照（不是 HTTP 请求体），列表直接返回完整 JSONB，
前端展开行做差异对比；不额外提供详情接口（列表已含全部字段）。
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr


class AuditLogOutSchema(BaseSchema):
    """审计日志详情/列表响应。"""

    operator_id: int | None = Field(default=None, description="操作人ID")
    operator_name: str = Field(default="", description="操作人姓名")
    operation_module: str = Field(..., description="业务模块")
    operation_type: str = Field(..., description="操作类型")
    target_type: str | None = Field(default=None, description="操作对象类型")
    target_id: str | None = Field(default=None, description="操作对象ID")
    target_name: str | None = Field(default=None, description="操作对象名称")
    change_summary: str | None = Field(default=None, description="变更摘要")
    before_data: dict[str, Any] | None = Field(default=None, description="变更前行级快照")
    after_data: dict[str, Any] | None = Field(default=None, description="变更后行级快照")
    result: str = Field(default="success", description="操作结果（success/failed）")
    error_message: str | None = Field(default=None, description="失败原因")
    operated_time: DateTimeStr = Field(..., description="操作时间")
    simulated_id: int | None = Field(default=None, description="模拟身份用户ID")
    simulated_name: str | None = Field(default=None, description="模拟身份姓名")


class AuditLogQueryParam(BaseModel):
    """审计日志查询条件（模块/类型/操作人/时间区间）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    operation_module: str | None = Field(default=None, max_length=50, description="业务模块")
    operation_type: str | None = Field(default=None, max_length=50, description="操作类型")
    operator_id: int | None = Field(default=None, description="操作人ID")
    operator_name: str | None = Field(default=None, max_length=100, description="操作人姓名（模糊匹配）")
    target_type: str | None = Field(default=None, max_length=50, description="操作对象类型")
    target_id: str | None = Field(default=None, max_length=64, description="操作对象ID")
    result: str | None = Field(default=None, max_length=20, description="操作结果（success/failed）")
    start_time: datetime | None = Field(default=None, description="操作时间起（ISO 8601，含时区）")
    end_time: datetime | None = Field(default=None, description="操作时间止（ISO 8601，含时区）")
