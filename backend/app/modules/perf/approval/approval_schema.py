"""公共审批 · Schema。

请求侧不接受 `submitter_id` / `operator_id`：操作人一律取登录态，避免客户端伪造审批人。
响应侧不继承 `UserBySchema`：审批查询走显式 `select`（无 joinedload 预加载），携带
`created_by` / `updated_by` 关系会在异步上下文触发隐式惰性加载（MissingGreenlet）。
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr
from app.modules.perf.constants import RESUBMIT_ALLOW, RESUBMIT_DENY


class ApprovalNodeInSchema(BaseModel):
    """提交时的节点定义（按数组顺序生成 seq=1..N）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    node_code: str = Field(..., min_length=1, max_length=50, description="节点编码（review/emt/coo/ceo/ops）")
    node_name: str | None = Field(default=None, max_length=100, description="节点名称")
    approver_role: str | None = Field(default=None, max_length=50, description="审批角色码（按角色指派）")
    assignee_id: int | None = Field(default=None, ge=1, description="指定审批人ID（留空表示按角色判定）")
    capabilities: dict[str, Any] | None = Field(default=None, description="节点附加能力白名单")

    @model_validator(mode="after")
    def validate_approver(self):
        """每个节点必须给出「审批角色」或「指定审批人」之一，否则没人能处理。"""
        if self.assignee_id is None and not (self.approver_role or "").strip():
            raise ValueError("每个节点必须指定 approver_role 或 assignee_id")
        return self


class ApprovalSubmitSchema(BaseModel):
    """提交审批。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    biz_type: str = Field(..., min_length=1, max_length=50, description="业务类型（contract/index_change/review...）")
    biz_id: int = Field(..., ge=1, description="业务单据ID")
    biz_title: str | None = Field(default=None, max_length=200, description="单据标题快照")
    nodes: list[ApprovalNodeInSchema] = Field(..., min_length=1, description="审批节点（有序）")
    payload: dict[str, Any] | None = Field(default=None, description="提交时单据快照")
    payload_patch: dict[str, Any] | None = Field(default=None, description="变更差量（before/after）")
    resubmit_policy: str = Field(default=RESUBMIT_ALLOW, description="驳回后策略（allow=可重提 / deny=驳回即终态）")

    @model_validator(mode="after")
    def validate_resubmit_policy(self):
        """驳回策略只有 allow / deny 两个取值。"""
        if self.resubmit_policy not in {RESUBMIT_ALLOW, RESUBMIT_DENY}:
            raise ValueError("驳回策略仅支持 allow / deny")
        return self


class ApprovalActionSchema(BaseModel):
    """审批动作（通过）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    instance_id: int = Field(..., ge=1, description="审批实例ID")
    node_seq: int | None = Field(default=None, ge=1, description="期望处理的节点序号（可选，用于重复提交幂等判定）")
    comment: str | None = Field(default=None, description="审批意见（通过时可选）")


class ApprovalRejectSchema(ApprovalActionSchema):
    """驳回（意见必填，与旧系统一致）。"""

    comment: str = Field(..., min_length=1, description="驳回意见（必填）")


class ApprovalWithdrawSchema(BaseModel):
    """撤回审批。"""

    instance_id: int = Field(..., ge=1, description="审批实例ID")
    comment: str | None = Field(default=None, description="撤回原因")


class ApprovalResubmitSchema(BaseModel):
    """驳回后重新提交。"""

    instance_id: int = Field(..., ge=1, description="审批实例ID")


class ApprovalNodeOutSchema(BaseSchema):
    """审批节点响应。"""

    model_config = ConfigDict(from_attributes=True)

    instance_id: int = Field(..., description="审批实例ID")
    seq: int = Field(..., description="节点序号（从 1 开始）")
    node_code: str = Field(..., description="节点编码")
    node_name: str | None = Field(default=None, description="节点名称")
    approver_role: str | None = Field(default=None, description="审批角色码")
    assignee_id: int | None = Field(default=None, description="指定审批人ID")
    status: str = Field(..., description="节点状态（pending/waiting/approved/rejected/skipped）")
    acted_at: DateTimeStr | None = Field(default=None, description="处理时间")
    comment: str | None = Field(default=None, description="审批意见")
    capabilities: dict[str, Any] | None = Field(default=None, description="节点附加能力白名单")


class ApprovalLogOutSchema(BaseSchema):
    """审批流水响应。"""

    model_config = ConfigDict(from_attributes=True)

    instance_id: int = Field(..., description="审批实例ID")
    node_code: str | None = Field(default=None, description="发生节点编码")
    action: str = Field(..., description="动作（submit/resubmit/approve/reject/withdraw/admin_bypass）")
    operator_id: int | None = Field(default=None, description="操作人ID")
    operator_name: str | None = Field(default=None, description="操作人姓名快照")
    comment: str | None = Field(default=None, description="审批意见")
    from_status: str | None = Field(default=None, description="流转前状态")
    to_status: str | None = Field(default=None, description="流转后状态")


class ApprovalInstanceSchema(BaseSchema):
    """审批实例摘要（不含节点与流水）。"""

    model_config = ConfigDict(from_attributes=True)

    biz_type: str = Field(..., description="业务类型")
    biz_id: int = Field(..., description="业务单据ID")
    biz_title: str | None = Field(default=None, description="单据标题快照")
    status: str = Field(..., description="流程状态（pending/approved/rejected/withdrawn）")
    current_seq: int = Field(..., description="当前节点序号")
    total_nodes: int = Field(..., description="节点总数")
    round: int = Field(..., description="提交轮次（驳回重提 +1）")
    submitter_id: int | None = Field(default=None, description="提交人ID")
    submitted_at: DateTimeStr | None = Field(default=None, description="提交时间")
    completed_at: DateTimeStr | None = Field(default=None, description="结束时间")
    payload_snapshot: dict[str, Any] | None = Field(default=None, description="提交时单据快照")
    payload_patch: dict[str, Any] | None = Field(default=None, description="变更差量")
    resubmit_policy: str = Field(default=RESUBMIT_ALLOW, description="驳回后策略")
    version: int = Field(default=0, description="乐观锁版本号")


class ApprovalInstanceOutSchema(ApprovalInstanceSchema):
    """审批实例详情（含全部节点与流水）。"""

    nodes: list[ApprovalNodeOutSchema] = Field(default_factory=list, description="审批节点（按 seq 升序）")
    logs: list[ApprovalLogOutSchema] = Field(default_factory=list, description="审批流水（按发生顺序）")


class ApprovalTodoOutSchema(BaseModel):
    """待办条目：实例摘要 + 当前待处理节点。"""

    instance: ApprovalInstanceSchema = Field(..., description="审批实例摘要")
    node: ApprovalNodeOutSchema = Field(..., description="当前待处理节点")


class ApprovalQueryParam(BaseModel):
    """待办查询条件。"""

    biz_type: str | None = Field(default=None, max_length=50, description="业务类型")
