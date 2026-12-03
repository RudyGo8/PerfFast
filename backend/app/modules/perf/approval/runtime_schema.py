"""P2.2 工作流运行时输出 Schema。"""

from __future__ import annotations

from typing import Any

from pydantic import ConfigDict, Field

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr


class WorkflowRuntimeTaskOutSchema(BaseSchema):
    """运行任务。"""

    model_config = ConfigDict(from_attributes=True)

    instance_id: int = Field(..., description="流程实例ID")
    node_id: int = Field(..., description="运行节点ID")
    candidate_key: str = Field(..., description="候选人键")
    assignee_id: int | None = Field(default=None, description="处理人ID")
    assignee_name: str | None = Field(default=None, description="处理人姓名快照")
    assignee_role: str | None = Field(default=None, description="处理角色快照")
    status: str = Field(..., description="任务状态")
    action: str | None = Field(default=None, description="实际动作")
    comment: str | None = Field(default=None, description="处理意见")
    round: int = Field(..., description="执行轮次")
    acted_at: DateTimeStr | None = Field(default=None, description="处理时间")
    snapshot: dict[str, Any] | None = Field(default=None, description="任务生成时快照")
    version: int = Field(default=0, description="乐观锁版本号")


class WorkflowRuntimeNodeOutSchema(BaseSchema):
    """运行节点。"""

    model_config = ConfigDict(from_attributes=True)

    instance_id: int = Field(..., description="流程实例ID")
    seq: int = Field(..., description="节点序号")
    node_key: str | None = Field(default=None, description="定义节点 key")
    node_type: str | None = Field(default=None, description="节点类型")
    approve_mode: str | None = Field(default=None, description="审批模式")
    branch_key: str = Field(default="", description="并行分支路径")
    parent_node_id: int | None = Field(default=None, description="并行 split 节点ID")
    node_name: str | None = Field(default=None, description="节点名称")
    status: str = Field(..., description="节点状态")
    round: int = Field(..., description="执行轮次")
    reject_to: str | None = Field(default=None, description="驳回目标快照")
    entered_at: DateTimeStr | None = Field(default=None, description="激活时间")
    completed_at: DateTimeStr | None = Field(default=None, description="完成时间")
    comment: str | None = Field(default=None, description="审批意见")


class WorkflowRuntimeInstanceOutSchema(BaseSchema):
    """流程实例运行详情。"""

    model_config = ConfigDict(from_attributes=True)

    biz_type: str = Field(..., description="业务类型")
    biz_id: int = Field(..., description="业务单据ID")
    biz_title: str | None = Field(default=None, description="单据标题")
    definition_id: int | None = Field(default=None, description="流程定义ID")
    definition_version_id: int | None = Field(default=None, description="流程版本ID")
    period_id: int | None = Field(default=None, description="考核周期ID")
    dept_id: int | None = Field(default=None, description="责任部门ID")
    status: str = Field(..., description="流程状态")
    round: int = Field(..., description="执行轮次")
    current_node_key: str | None = Field(default=None, description="当前节点 key（线性兼容）")
    active_node_keys: list[str] = Field(default_factory=list, description="活动节点 key 集合")
    reject_target: str | None = Field(default=None, description="驳回目标")
    submitted_at: DateTimeStr | None = Field(default=None, description="提交时间")
    completed_at: DateTimeStr | None = Field(default=None, description="结束时间")
    archived_at: DateTimeStr | None = Field(default=None, description="归档时间")
    nodes: list[WorkflowRuntimeNodeOutSchema] = Field(default_factory=list, description="运行节点")
    tasks: list[WorkflowRuntimeTaskOutSchema] = Field(default_factory=list, description="运行任务")


__all__ = [
    "WorkflowRuntimeInstanceOutSchema",
    "WorkflowRuntimeNodeOutSchema",
    "WorkflowRuntimeTaskOutSchema",
]
