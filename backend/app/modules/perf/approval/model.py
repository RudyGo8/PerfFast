"""绩效业务 · 公共审批能力模型。

设计依据（源系统审计）：
- 仓内存在 4 套形态各异的审批：合约 4 级 + 双签、指标变更 3 级、指标收录 1 级、评审 1~2 级。
- 共通骨架约 75% 可抽象：`有序节点 + 节点角色 + 单据状态 + 审批记录 + 终态动作`。
- 不可抽象的 25% 集中在三类，改用**代码侧钩子**表达，不落配置表：
  (a) 节点特殊能力（合约初审可改目标）；
  (b) 终态副作用（签约沉淀、写指标库、同步合约）；
  (c) 子流程（双签顺序契约）。

与迁移方案的差异：方案原定 4 张表（instance/node/task/log），实际收敛为 3 张。
理由：源系统每个节点只有**单个审批人**，不存在会签/转办/加签，
待办可直接由 `node.status='pending'` 派生，独立的 task 表属于无需求的中间层。
若后续确需会签，再加 task 表不影响现有结构。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class ApprovalInstanceModel(ModelMixin, UserMixin):
    """审批流程实例（一张业务单据一条流程）。"""

    __tablename__: str = "biz_approval_instance"
    __table_args__ = (
        UniqueConstraint("biz_type", "biz_id", "round", name="uq_biz_approval_instance"),
        {"comment": "审批实例表"},
    )

    biz_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="业务类型（contract/index_change/review...）")
    biz_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="业务单据ID")
    biz_title: Mapped[str | None] = mapped_column(String(200), default=None, nullable=True, comment="单据标题快照")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending", index=True, comment="流程状态")
    current_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="当前节点序号")
    total_nodes: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="节点总数")
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="提交轮次（驳回重提 +1）")
    submitter_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="提交人ID",
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="提交时间")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="结束时间")
    payload_snapshot: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="提交时单据快照")
    payload_patch: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="变更差量（before/after）")
    resubmit_policy: Mapped[str] = mapped_column(
        String(20), nullable=False, default="allow", comment="驳回后策略（allow=可重提 / deny=驳回即终态）"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="乐观锁版本号")


class ApprovalNodeModel(ModelMixin, UserMixin):
    """审批节点实例（流程内的一级），同时充当待办来源。"""

    __tablename__: str = "biz_approval_node"
    __table_args__ = (
        UniqueConstraint("instance_id", "seq", name="uq_biz_approval_node"),
        {"comment": "审批节点表"},
    )

    instance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_approval_instance.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="审批实例ID",
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False, comment="节点序号（从 1 开始）")
    node_code: Mapped[str] = mapped_column(String(50), nullable=False, comment="节点编码（review/emt/coo/ceo/ops...）")
    node_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="节点名称")
    approver_role: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="审批角色码（按角色指派）")
    assignee_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="指定审批人ID（留空表示按角色判定）",
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True, comment="节点状态（pending/approved/rejected/skipped）")
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="处理时间")
    comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="审批意见")
    capabilities: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="节点附加能力白名单")


class ApprovalLogModel(ModelMixin, UserMixin):
    """审批全过程流水（提交、审批、驳回、撤回、代行）。"""

    __tablename__: str = "biz_approval_log"
    __table_args__ = ({"comment": "审批流水表"})

    instance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_approval_instance.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="审批实例ID",
    )
    node_code: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="发生节点编码")
    action: Mapped[str] = mapped_column(String(30), nullable=False, index=True, comment="动作（submit/resubmit/approve/reject/withdraw/admin_bypass）")
    operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="操作人ID",
    )
    operator_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="操作人姓名快照")
    comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="审批意见")
    from_status: Mapped[str | None] = mapped_column(String(30), default=None, nullable=True, comment="流转前状态")
    to_status: Mapped[str | None] = mapped_column(String(30), default=None, nullable=True, comment="流转后状态")
