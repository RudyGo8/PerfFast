"""考核排期 · 阶段控制台 Schema。

阶段状态只有 `not_started / active / closed` 三个持久值；进度（`done / total`）与签约数
都是按业务表实时统计的派生值，不落库。
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.base_schema import BaseSchema
from app.core.validator import DateStr, DateTimeStr
from app.modules.perf.constants import (
    ALL_STAGE_STATUSES,
    LAUNCH_DRAFT,
    LAUNCH_EVAL,
    LAUNCH_SIGN,
)

StageStatusStr = Literal["not_started", "active", "closed"]
LaunchKindStr = Literal["draft", "sign", "eval"]


class StageOutSchema(BaseSchema):
    """阶段排期行（含实时进度）。"""

    period_id: int = Field(..., description="考核周期ID")
    stage_code: str = Field(..., description="阶段码")
    seq: int = Field(default=0, description="阶段序号")
    name: str = Field(..., description="阶段名称")
    module: str = Field(default="", description="关联业务模块")
    start_date: DateStr | None = Field(default=None, description="开始日期")
    end_date: DateStr | None = Field(default=None, description="截止日期")
    status: str = Field(default="not_started", description="阶段状态")
    enabled: bool = Field(default=False, description="阶段总开关")
    notify_roles: str = Field(default="", description="通知对象")
    auto_remind: bool = Field(default=True, description="是否开启超时自动催办")
    overdue_days: int = Field(default=1, description="超时催办阈值（天）")
    remind_time: str = Field(default="09:30", description="每日定时推送时间")
    message_template: str | None = Field(default=None, description="飞书消息卡片模板")
    launched_at: DateTimeStr | None = Field(default=None, description="一键发起时间")
    done: int = Field(default=0, description="已完成部门数")
    total: int = Field(default=0, description="覆盖考核部门数")
    rate: float = Field(default=0.0, description="阶段进度百分比")


class StageOverviewSchema(BaseModel):
    """阶段控制台总览：周期信息 + 顶部统计 + 7 阶段排期。"""

    period_id: int = Field(..., description="考核周期ID")
    period_code: str = Field(default="", description="周期编码")
    period_name: str = Field(default="", description="周期名称")
    period_type: str = Field(default="半年度", description="周期类型")
    start_date: DateStr | None = Field(default=None, description="周期开始日期")
    end_date: DateStr | None = Field(default=None, description="周期结束日期")
    is_current: bool = Field(default=False, description="是否当前周期")
    dept_total: int = Field(default=0, description="覆盖考核部门数")
    signed_count: int = Field(default=0, description="已签约部门数")
    enabled_count: int = Field(default=0, description="已开启阶段开关数")
    remind_count: int = Field(default=0, description="生效中的自动催办规则数")
    active_names: list[str] = Field(default_factory=list, description="进行中的阶段名称")
    stages: list[StageOutSchema] = Field(default_factory=list, description="7 阶段排期")


class StageUpdateSchema(BaseModel):
    """维护阶段排期：起止时间与状态。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    start_date: date | None = Field(default=None, description="开始日期")
    end_date: date | None = Field(default=None, description="截止日期")
    status: StageStatusStr = Field(..., description="阶段状态")

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in ALL_STAGE_STATUSES:
            raise ValueError("阶段状态仅支持 not_started / active / closed")
        return value


class StageSwitchSchema(BaseModel):
    """切换阶段总开关。"""

    enabled: bool = Field(..., description="是否开启")


class StageRuleSchema(BaseModel):
    """飞书通知与超时催办配置。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    auto_remind: bool = Field(..., description="是否开启超时自动催办")
    overdue_days: int = Field(default=1, ge=1, le=3, description="超时催办阈值（天）")
    remind_time: str = Field(default="09:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="每日定时推送时间")
    message_template: str | None = Field(default=None, max_length=2000, description="飞书消息卡片模板")


class StageLaunchSchema(BaseModel):
    """一键发起（编制 / 签约 / 考核）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    period_id: int = Field(..., ge=1, description="考核周期ID")
    kind: LaunchKindStr = Field(..., description="发起类型")
    note: str | None = Field(default=None, max_length=500, description="附加通知说明")
    dry_run: bool = Field(default=False, description="只预览校验结果，不执行")


class StageLaunchOutSchema(BaseModel):
    """一键发起结果 / 预览。"""

    kind: LaunchKindStr = Field(..., description="发起类型")
    stage_code: str = Field(..., description="对应阶段码")
    check: str = Field(default="", description="校验结论")
    target: str = Field(default="", description="通知触达对象")
    affected: int = Field(default=0, description="影响部门数")
    dept_names: list[str] = Field(default_factory=list, description="影响部门名称")
    dry_run: bool = Field(default=False, description="是否为预览")
    launched_at: DateTimeStr | None = Field(default=None, description="发起时间")


class StageNotifyLogOutSchema(BaseModel):
    """通知与催办留痕条目。"""

    id: int = Field(..., description="留痕ID")
    stage_code: str = Field(..., description="阶段码")
    action_type: str = Field(..., description="动作类型")
    title: str = Field(default="", description="动作标题")
    target: str = Field(default="", description="触达对象")
    summary: str = Field(default="", description="留痕说明")
    operator_name: str = Field(default="", description="操作人")
    operated_at: DateTimeStr | None = Field(default=None, description="操作时间")


LAUNCH_KINDS = (LAUNCH_DRAFT, LAUNCH_SIGN, LAUNCH_EVAL)
