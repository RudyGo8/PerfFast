"""P2.5 统一审批与待办中心 · Schema。

列表与详情都只承载**流程侧**信息（标题、状态、节点、处理人、意见），
业务明细仍由原业务页面按各自数据权限展示，避免在统一入口复制敏感字段。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.core.validator import DateTimeStr


class InboxQueryParam(BaseModel):
    """统一任务查询条件。"""

    flow_type: str | None = Field(default=None, max_length=50, description="流程类型（业务类型）")
    keyword: str | None = Field(default=None, max_length=200, description="业务标题关键字")
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID")
    dept_id: int | None = Field(default=None, ge=1, description="责任部门ID")
    status: str | None = Field(default=None, max_length=200, description="处理状态（多个用逗号分隔）")
    start_time: datetime | None = Field(default=None, description="时间范围开始")
    end_time: datetime | None = Field(default=None, description="时间范围结束")


class InboxStatusOptionSchema(BaseModel):
    """流程状态选项。"""

    value: str
    label: str


class InboxFlowMetaSchema(BaseModel):
    """流程类型元数据，供前端渲染筛选项与详情跳转。"""

    biz_type: str
    label: str
    detail_path: str | None = None
    statuses: list[InboxStatusOptionSchema] = Field(default_factory=list)


class InboxKindOptionSchema(BaseModel):
    """任务分类选项。"""

    value: str
    label: str


class InboxMetaSchema(BaseModel):
    """待办中心元数据。"""

    flows: list[InboxFlowMetaSchema] = Field(default_factory=list)
    kinds: list[InboxKindOptionSchema] = Field(default_factory=list)


class InboxDeptOptionSchema(BaseModel):
    id: int
    name: str


class InboxApprovalNotificationSchema(BaseModel):
    id: int
    title: str
    node_name: str
    role_code: str | None
    biz_type: str
    biz_id: int
    instance_id: int | None
    task_id: int | None = None
    # 段位提交通知直接跳目标制定页，需要部门/周期定位
    dept_id: int | None = None
    period_id: int | None = None
    created_at: DateTimeStr


class InboxApprovalNotificationsSchema(BaseModel):
    unread: int = 0
    items: list[InboxApprovalNotificationSchema] = Field(default_factory=list)


class InboxItemSchema(BaseModel):
    """统一任务条目（服务端分页，不含业务明细）。"""

    key: str = Field(..., description="前端列表稳定 key")
    biz_type: str = Field(..., description="业务类型")
    biz_type_label: str = Field(..., description="业务类型名称")
    biz_id: int = Field(..., description="业务单据ID")
    instance_id: int | None = Field(default=None, description="引擎实例ID（业务表来源为空）")
    task_id: int | None = Field(default=None, description="运行任务ID")
    title: str = Field(..., description="业务标题")
    period_id: int | None = Field(default=None, description="考核周期ID")
    period_code: str | None = Field(default=None, description="考核周期编码")
    dept_id: int | None = Field(default=None, description="责任部门ID")
    dept_name: str | None = Field(default=None, description="责任部门名称")
    status: str = Field(..., description="流程/业务状态")
    status_label: str = Field(..., description="状态名称")
    node_label: str | None = Field(default=None, description="当前节点名称")
    submitter_id: int | None = Field(default=None, description="提交人ID")
    submitter_name: str | None = Field(default=None, description="提交人姓名")
    submitted_at: DateTimeStr | None = Field(default=None, description="提交时间")
    acted_at: DateTimeStr | None = Field(default=None, description="我的处理时间（已办）")
    round_no: int = Field(default=1, description="当前轮次")
    total_rounds: int | None = Field(default=None, description="总轮次")
    detail_path: str | None = Field(default=None, description="业务详情页面路径（引擎实例为空）")


class InboxSummaryFieldSchema(BaseModel):
    """业务摘要字段。"""

    label: str
    value: str


class InboxActiveNodeSchema(BaseModel):
    """当前活动节点。"""

    node_key: str | None = Field(default=None, description="节点 key")
    node_name: str | None = Field(default=None, description="节点名称")
    node_type: str | None = Field(default=None, description="节点类型")
    approve_mode: str | None = Field(default=None, description="审批模式")
    status: str | None = Field(default=None, description="节点状态")
    branch_key: str | None = Field(default=None, description="并行分支")
    entered_at: DateTimeStr | None = Field(default=None, description="激活时间")
    handlers: list[str] = Field(default_factory=list, description="处理人/候选人")


class InboxTimelineSchema(BaseModel):
    """审批轨迹条目（按轮次展示）。"""

    round_no: int = Field(default=1, description="轮次")
    node_key: str | None = Field(default=None, description="节点 key")
    node_name: str | None = Field(default=None, description="节点名称")
    action: str = Field(..., description="动作")
    action_label: str = Field(..., description="动作名称")
    operator_id: int | None = Field(default=None, description="处理人ID")
    operator_name: str | None = Field(default=None, description="处理人姓名")
    comment: str | None = Field(default=None, description="处理意见")
    acted_at: DateTimeStr | None = Field(default=None, description="处理时间")
    state: str = Field(default="done", description="轨迹状态（done/current/rejected）")
    branch_key: str | None = Field(default=None, description="并行分支")


class InboxActionSchema(BaseModel):
    """后端判定的当前可执行动作。"""

    action: str = Field(..., description="动作码")
    label: str = Field(..., description="按钮文案")
    enabled: bool = Field(default=False, description="当前是否允许执行")
    reason: str | None = Field(default=None, description="不可执行原因")


class InboxDetailSchema(BaseModel):
    """统一流程详情：业务摘要 + 活动节点 + 审批轨迹 + 可执行动作。"""

    item: InboxItemSchema
    actionable_contract: bool = False
    contract_task_id: int | None = None
    definition_name: str | None = Field(default=None, description="流程定义名称")
    summary: list[InboxSummaryFieldSchema] = Field(default_factory=list)
    active_nodes: list[InboxActiveNodeSchema] = Field(default_factory=list)
    timeline: list[InboxTimelineSchema] = Field(default_factory=list)
    actions: list[InboxActionSchema] = Field(default_factory=list)


class InboxCountSchema(BaseModel):
    """工作台待办数量；四类与列表共用同一权限过滤口径。"""

    todo: int = Field(default=0, description="我的待办")
    done: int = Field(default=0, description="我的已办")
    initiated: int = Field(default=0, description="我发起的")
    cc: int = Field(default=0, description="抄送我的")


__all__ = [
    "InboxActionSchema",
    "InboxActiveNodeSchema",
    "InboxCountSchema",
    "InboxDetailSchema",
    "InboxFlowMetaSchema",
    "InboxItemSchema",
    "InboxKindOptionSchema",
    "InboxMetaSchema",
    "InboxQueryParam",
    "InboxStatusOptionSchema",
    "InboxSummaryFieldSchema",
    "InboxTimelineSchema",
]
