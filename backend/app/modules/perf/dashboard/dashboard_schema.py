"""绩效工作台 · Schema。

工作台一次返回欢迎区、待办与角色化工作台数据。管理员端（admin）与用户端（personal）共用
`workbench` 容器，各区块字段为 `None` 表示「当前身份无该数据源权限」，空列表表示「有权限但
当前周期无数据」——两者不能混用，前端据此显示「无权限」或「暂无数据」。
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.core.validator import DateTimeStr

ProcessStatus = Literal["done", "current", "pending"]


class WelcomeSchema(BaseModel):
    """欢迎区：当前登录人、角色、部门与考核周期。"""

    name: str = Field(default="", description="当前用户姓名")
    role_names: list[str] = Field(default_factory=list, description="当前用户角色名称（由 get_user_role_codes 的角色码映射 sys_role.name）")
    dept_name: str = Field(default="", description="所属部门名称")
    period_code: str = Field(default="", description="当前考核周期编码")
    period_name: str = Field(default="", description="当前考核周期名称")


class TodoItemSchema(BaseModel):
    """待办条目。"""

    type: str = Field(..., description="待办类型（审批业务类型）")
    title: str = Field(..., description="待办标题")
    biz_id: int = Field(..., description="业务单据ID")
    path: str = Field(..., description="前端跳转路径")
    deadline: DateTimeStr | None = Field(default=None, description="截止时间；审批节点暂无截止字段时为空")


class TodoListSchema(BaseModel):
    """待办列表：`total` 为未截断总数，`items` 为当前返回的明细。"""

    total: int = Field(default=0, ge=0, description="待办总数")
    items: list[TodoItemSchema] = Field(default_factory=list, description="待办明细")


class ProcessStageSchema(BaseModel):
    """绩效流程阶段。"""

    code: str = Field(..., description="阶段编码")
    name: str = Field(..., description="阶段名称")
    status: ProcessStatus = Field(..., description="阶段状态：done/current/pending")


class DashboardCycleStageSchema(ProcessStageSchema):
    deadline: date | None = None
    available: bool = True


class CountByNameSchema(BaseModel):
    name: str
    value: int


class ScheduleItemSchema(BaseModel):
    """近期考核排期。"""

    id: int
    phase: str = ""
    task_name: str = ""
    status: str = ""
    start_date: date | None = None
    end_date: date | None = None
    owner_role: str | None = None


class ContractItemSchema(BaseModel):
    """用户端「我的合约」列表项。"""

    id: int
    dept_name: str = ""
    approval_status: str = ""
    sign_status: str = ""
    signed_time: DateTimeStr | None = None
    updated_time: DateTimeStr | None = None


class WorkbenchSummarySchema(BaseModel):
    """管理员端四张卡片的分母/分子；比率由前端计算，避免提前四舍五入。"""

    assessment_departments: int | None = Field(default=None, description="考核部门数")
    contract_targets: int | None = Field(default=None, description="本周期合约指标明细行数")
    contracts: int | None = Field(default=None, description="本周期合约数")
    signed_contracts: int | None = Field(default=None, description="已双签合约数")
    completed_assessments: int | None = Field(default=None, description="已完成考核（绩效汇总已校准/归档）的部门数")


class WorkbenchAdminSchema(BaseModel):
    summary: WorkbenchSummarySchema | None = None
    dept_types: list[CountByNameSchema] | None = Field(default=None, description="考核组织类型分布")
    target_types: list[CountByNameSchema] | None = Field(default=None, description="合约指标类型分布")
    dept_systems: list[CountByNameSchema] | None = Field(default=None, description="体系部门分布")
    signed_by_day: list[CountByNameSchema] | None = Field(default=None, description="按双签完成日累计的签订趋势")
    upcoming_schedule: list[ScheduleItemSchema] | None = Field(default=None, description="近期排期（未完成任务，按开始日期排序）")
    pending_contract_approvals: int | None = None
    overdue_schedule: int | None = None
    rejected_reviews: int | None = None


class WorkbenchPersonalSchema(BaseModel):
    contracts: int | None = None
    pending_sign: int | None = None
    pending_evaluation: int | None = None
    attainment: list[CountByNameSchema] | None = None
    attainment_history: list[CountByNameSchema] | None = None
    contract_items: list[ContractItemSchema] | None = Field(default=None, description="我的合约（按更新时间倒序，最多 5 条）")
    upcoming_schedule: list[ScheduleItemSchema] | None = Field(default=None, description="与我角色相关的近期排期")


class WorkbenchSchema(BaseModel):
    audience: Literal["admin", "personal"]
    cycle: list[DashboardCycleStageSchema] = Field(default_factory=list)
    departments: list[str] = Field(default_factory=list)
    admin: WorkbenchAdminSchema | None = None
    personal: WorkbenchPersonalSchema | None = None


class DashboardOutSchema(BaseModel):
    """工作台聚合响应。"""

    welcome: WelcomeSchema = Field(..., description="欢迎区")
    todos: TodoListSchema = Field(..., description="待办清单")
    workbench: WorkbenchSchema = Field(..., description="当前身份与周期的工作台数据")
