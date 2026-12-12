"""考核周期 · Schema。

周期编码**不做格式强校验**：旧系统把 `26H1 / 26H2` 硬编码在 DTO 的 `IsIn` 校验里，跨年度必须改代码；
新系统只要求非空且唯一（唯一性在 Service 层查库校验），新年份/新半年度直接新增即可。
"""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.common.enums import RET
from app.core.base_schema import BaseSchema
from app.core.exceptions import CustomException
from app.core.validator import DateStr


def ensure_date_range(start_date: date | None, end_date: date | None) -> None:
    """起止日期区间校验（周期与排期共用）。

    Create 场景直接传两个新值；Update 场景由 Service 按「新值优先、否则取现值」合并后传入。
    """
    if start_date and end_date and end_date < start_date:
        raise CustomException(msg="结束日期不能早于开始日期", code=RET.PARAMERR.code)


class PeriodCreateSchema(BaseModel):
    """新建考核周期。

    `str_strip_whitespace` 先把首尾空格去掉再校验长度，因此「只填空格」与空串同罪。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    period_code: str = Field(..., min_length=1, max_length=20, description="周期编码（如 26H1，不做格式校验）")
    name: str = Field(..., min_length=1, max_length=100, description="周期名称（如 2026年上半年）")
    period_type: str = Field(default="半年度", max_length=20, description="周期类型（半年度/年度）")
    start_date: date | None = Field(default=None, description="周期开始日期")
    end_date: date | None = Field(default=None, description="周期结束日期")
    status: int = Field(default=0, ge=0, le=1, description="状态(0:启动 1:停用)")


class PeriodUpdateSchema(BaseModel):
    """修改考核周期（字段可选，未提交的字段保持不变）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_code: str | None = Field(default=None, min_length=1, max_length=20, description="周期编码")
    name: str | None = Field(default=None, min_length=1, max_length=100, description="周期名称")
    period_type: str | None = Field(default=None, max_length=20, description="周期类型（半年度/年度）")
    start_date: date | None = Field(default=None, description="周期开始日期")
    end_date: date | None = Field(default=None, description="周期结束日期")
    status: int | None = Field(default=None, ge=0, le=1, description="状态(0:启动 1:停用)")


class PeriodOutSchema(BaseSchema):
    """考核周期详情/列表响应。

    不继承 `UserBySchema`：本模块查询走显式 `select`（无 joinedload 预加载），带上 `created_by` /
    `updated_by` 关系会在异步上下文触发隐式惰性加载（MissingGreenlet）；审计时间由
    `BaseSchema.created_time / updated_time` 提供。
    """

    period_code: str = Field(..., description="周期编码")
    name: str = Field(..., description="周期名称")
    period_type: str = Field(default="半年度", description="周期类型（半年度/年度）")
    start_date: DateStr | None = Field(default=None, description="周期开始日期")
    end_date: DateStr | None = Field(default=None, description="周期结束日期")
    is_current: bool = Field(default=False, description="是否当前周期（全局唯一）")
    status: int = Field(default=0, description="状态(0:启动 1:停用)")


class PeriodQueryParam(BaseModel):
    """周期列表查询条件。"""

    period_code: str | None = Field(default=None, max_length=20, description="周期编码（模糊匹配）")
    name: str | None = Field(default=None, max_length=100, description="周期名称（模糊匹配）")
    status: int | None = Field(default=None, ge=0, le=1, description="状态(0:启动 1:停用)")
    is_current: bool | None = Field(default=None, description="是否当前周期")
