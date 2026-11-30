"""绩效工作台 · Schema。

工作台一次返回 5 个区块。KPI 的 `state` 用来区分「真实值 0」与「数据源未实现」：
P3/P4 业务表（合约、自评、评分等）尚未创建时返回 `value=None, state="not_implemented"`，
禁止用 0 冒充真实业务数据。
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.core.validator import DateTimeStr

KpiState = Literal["ok", "not_implemented"]
ProcessStatus = Literal["done", "current", "pending"]


class WelcomeSchema(BaseModel):
    """欢迎区：当前登录人、角色、部门与考核周期。"""

    name: str = Field(default="", description="当前用户姓名")
    role_names: list[str] = Field(default_factory=list, description="当前用户角色名称（由 get_user_role_codes 的角色码映射 sys_role.name）")
    dept_name: str = Field(default="", description="所属部门名称")
    period_code: str = Field(default="", description="当前考核周期编码")
    period_name: str = Field(default="", description="当前考核周期名称")


class KpiItemSchema(BaseModel):
    """KPI 卡片。"""

    key: str = Field(..., description="指标标识")
    label: str = Field(..., description="指标名称")
    value: int | None = Field(default=None, description="指标值；数据源未实现时为 null")
    unit: str = Field(default="", description="单位")
    state: KpiState = Field(default="ok", description="数据状态：ok=真实值，not_implemented=数据源未实现")


class QuickLinkSchema(BaseModel):
    """快捷入口。"""

    title: str = Field(..., description="入口名称")
    path: str = Field(..., description="前端路由路径")
    perm: str = Field(..., description="访问该入口所需的权限标识")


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


class DashboardOutSchema(BaseModel):
    """工作台聚合响应。"""

    welcome: WelcomeSchema = Field(..., description="欢迎区")
    kpis: list[KpiItemSchema] = Field(default_factory=list, description="KPI 卡片")
    quick_links: list[QuickLinkSchema] = Field(default_factory=list, description="快捷入口（已按权限过滤）")
    todos: TodoListSchema = Field(..., description="待办清单")
    process: list[ProcessStageSchema] = Field(default_factory=list, description="绩效流程进度")
