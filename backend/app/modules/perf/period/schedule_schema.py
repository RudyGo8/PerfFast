"""考核排期 · Schema。

状态口径与旧系统一致（审计 A.4）：
- 持久值只有 `not_started / in_progress / completed`，任意值之间自由流转、无前置守卫；
- `overdue` **不落库**，由「未完成 且 结束日期已过」在读取时派生，因此禁止作为入参。
"""

from datetime import date
from typing import Annotated, Final

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from app.core.base_schema import BaseSchema
from app.core.validator import DateStr
from app.modules.perf.constants import (
    SCHEDULE_COMPLETED,
    SCHEDULE_IN_PROGRESS,
    SCHEDULE_NOT_STARTED,
    SCHEDULE_OVERDUE,
)

SCHEDULE_STATUS_SET: Final = frozenset({SCHEDULE_NOT_STARTED, SCHEDULE_IN_PROGRESS, SCHEDULE_COMPLETED})


def _validate_schedule_status(value: str) -> str:
    """只接受 3 个持久状态；`overdue` 是派生值，写库会造成数据口径撕裂。"""
    status = value.strip() if isinstance(value, str) else ""
    if status not in SCHEDULE_STATUS_SET:
        raise ValueError("状态仅支持 not_started / in_progress / completed；overdue 由结束日期派生，不可直接设置")
    return status


ScheduleStatusStr = Annotated[str, AfterValidator(_validate_schedule_status)]


class ScheduleCreateSchema(BaseModel):
    """新建排期任务。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_id: int = Field(..., ge=1, description="考核周期ID")
    phase: str = Field(..., min_length=1, max_length=100, description="阶段名称（如 一、目标制定）")
    task_name: str = Field(..., min_length=1, max_length=500, description="任务名称")
    start_date: date | None = Field(default=None, description="开始日期")
    end_date: date | None = Field(default=None, description="结束日期")
    work_days: int | None = Field(default=None, ge=0, description="工作日数（纯展示）")
    owner_role: str | None = Field(default=None, max_length=50, description="责任角色码")
    owner_id: int | None = Field(default=None, ge=1, description="责任用户ID（可选）")
    owner_name: str | None = Field(default=None, max_length=100, description="责任方名称快照")
    status: ScheduleStatusStr = Field(default=SCHEDULE_NOT_STARTED, description="任务状态")
    remark: str | None = Field(default=None, description="备注")
    sort_order: int | None = Field(default=None, description="排序（留空则追加到该周期末尾）")


class ScheduleUpdateSchema(BaseModel):
    """修改排期任务（字段可选，未提交的字段保持不变）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    phase: str | None = Field(default=None, min_length=1, max_length=100, description="阶段名称")
    task_name: str | None = Field(default=None, min_length=1, max_length=500, description="任务名称")
    start_date: date | None = Field(default=None, description="开始日期")
    end_date: date | None = Field(default=None, description="结束日期")
    work_days: int | None = Field(default=None, ge=0, description="工作日数（纯展示）")
    owner_role: str | None = Field(default=None, max_length=50, description="责任角色码")
    owner_id: int | None = Field(default=None, ge=1, description="责任用户ID（可选）")
    owner_name: str | None = Field(default=None, max_length=100, description="责任方名称快照")
    status: ScheduleStatusStr | None = Field(default=None, description="任务状态")
    remark: str | None = Field(default=None, description="备注")
    sort_order: int | None = Field(default=None, description="排序")


class ScheduleStatusSchema(BaseModel):
    """更新排期任务状态（自由流转，与旧系统一致，不做「已完成不可回退」之类的前置校验）。"""

    status: ScheduleStatusStr = Field(..., description="任务状态")


class ScheduleReorderSchema(BaseModel):
    """批量重排：按数组顺序把 `sort_order` 重写为 1..N。"""

    ids: list[int] = Field(..., min_length=1, description="按目标顺序排列的排期任务ID")


class ScheduleOutSchema(BaseSchema):
    """排期任务响应（含前端 phase 分组所需字段）。

    不继承 `UserBySchema` 的原因同 `PeriodOutSchema`：显式 `select` 未预加载审计关系。
    """

    period_id: int = Field(..., description="考核周期ID")
    phase: str = Field(..., description="阶段名称")
    task_name: str = Field(..., description="任务名称")
    start_date: DateStr | None = Field(default=None, description="开始日期")
    end_date: DateStr | None = Field(default=None, description="结束日期")
    work_days: int | None = Field(default=None, description="工作日数（纯展示）")
    owner_role: str | None = Field(default=None, description="责任角色码")
    owner_id: int | None = Field(default=None, description="责任用户ID")
    owner_name: str | None = Field(default=None, description="责任方名称快照")
    status: str = Field(default=SCHEDULE_NOT_STARTED, description="任务状态（持久值）")
    remark: str | None = Field(default=None, description="备注")
    sort_order: int = Field(default=0, description="排序（周期内全局排序，非 phase 内）")
    is_overdue: bool = Field(default=False, description="是否逾期（派生值：未完成且结束日期已过）")


class ScheduleQueryParam(BaseModel):
    """排期列表查询条件。

    `status=overdue` 是查询态，不落库：服务层翻译成「未完成且结束日期已过」，
    否则筛选「已逾期」永远查不到数据（持久值里没有 overdue）。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    phase: str | None = Field(default=None, max_length=100, description="阶段名称（精确匹配）")
    status: str | None = Field(default=None, max_length=20, description="任务状态（含派生 overdue）")
    owner_role: str | None = Field(default=None, max_length=50, description="责任角色码")
    task_name: str | None = Field(default=None, max_length=500, description="任务名称（模糊匹配）")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in (*SCHEDULE_STATUS_SET, SCHEDULE_OVERDUE):
            raise ValueError("状态仅支持 not_started / in_progress / completed / overdue")
        return v


class ScheduleProgressSchema(BaseModel):
    """考核排期进度概览（页面头部与工作台共用口径）。"""

    period_id: int = Field(description="考核周期ID")
    period_code: str = Field(default="", description="周期编码")
    total: int = Field(default=0, description="任务总数")
    not_started: int = Field(default=0, description="未开始数")
    in_progress: int = Field(default=0, description="进行中数")
    completed: int = Field(default=0, description="已完成数")
    overdue: int = Field(default=0, description="逾期数（未完成且结束日期已过）")
    completion_rate: float = Field(default=0.0, description="完成率（0-100，保留两位小数）")
