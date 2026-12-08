"""绩效业务 · 公共审批能力模型。

设计依据（源系统审计）：
- 仓内存在 4 套形态各异的审批：合约 4 级 + 双签、指标变更 3 级、指标收录 1 级、评审 1~2 级。
- 共通骨架约 75% 可抽象：`有序节点 + 节点角色 + 单据状态 + 审批记录 + 终态动作`。
- 不可抽象的 25% 集中在三类，改用**代码侧钩子**表达，不落配置表：
  (a) 节点特殊能力（合约初审可改目标）；
  (b) 终态副作用（签约沉淀、写指标库、同步合约）；
  (c) 子流程（双签顺序契约）。

P2.1 起补充公共工作流协议的数据模型（定义/版本/任务/可靠事件），为后续
ANY 或签、ALL 会签、串并行与动态处理人提供结构；现有 3 表运行时引擎保持不变，
新表在 P2.1 只做定义管理与协议校验，不产生运行数据：
- `biz_workflow_definition` / `biz_workflow_version`：版本化 DAG 定义，发布后不可变；
- `biz_workflow_task`：一个运行节点按候选人拆成多条任务，支撑或签/会签与快照；
- `biz_workflow_outbox`：与业务同事务写入的可靠事件；
- 既有 instance/node/log 只做可空扩展，历史数据无需回填。
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, MappedBase, ModelMixin, UserMixin


class ApprovalInstanceModel(ModelMixin, UserMixin):
    """审批流程实例（一张业务单据一条流程）。"""

    __tablename__: str = "biz_approval_instance"
    __table_args__ = (
        UniqueConstraint("biz_type", "biz_id", "round", name="uq_biz_approval_instance"),
        UniqueConstraint("active_key", name="uq_biz_approval_instance_active"),
        Index("ix_biz_approval_instance_biz_status", "biz_type", "biz_id", "status"),
        {"comment": "审批实例表"},
    )

    biz_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="业务类型（contract/index_change/review...）")
    biz_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="业务单据ID")
    biz_title: Mapped[str | None] = mapped_column(String(200), default=None, nullable=True, comment="单据标题快照")
    definition_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_workflow_definition.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="流程定义ID",
    )
    definition_version_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_workflow_version.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="流程版本ID（实例启动时锁定，版本隔离）",
    )
    period_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="考核周期ID",
    )
    dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="责任部门ID",
    )
    current_node_key: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="当前节点 key（线性流程兼容；并行以 active_node_keys/node 行为准）"
    )
    definition_snapshot: Mapped[dict | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="启动时的流程定义快照（版本隔离兜底）"
    )
    active_key: Mapped[str | None] = mapped_column(
        String(120), default=None, nullable=True, comment="进行中唯一键（pending 时=biz_type:biz_id，终态置空）"
    )
    active_node_keys: Mapped[dict | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="并行运行时活动节点 key 集合（P2.2 维护，替代单一 current_node_key）"
    )
    reject_target: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="驳回目标节点 key / previous / start / submitter"
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="归档时间（仅终态可归档）"
    )
    archived_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="归档人ID",
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending", index=True, comment="流程状态")
    current_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="当前节点序号（线性流程兼容；并行以 node 行为准）")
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
    """审批节点实例（流程内的一级），同时充当待办来源。

    并行运行时同一实例可同时存在多条 `status in (waiting, pending)` 的节点，
    以 `branch_key` + `parent_node_id` 区分分支；运行态以节点行为准，
    `instance.current_seq/current_node_key` 只保留给线性流程兼容。
    """

    __tablename__: str = "biz_approval_node"
    __table_args__ = (
        UniqueConstraint("instance_id", "seq", name="uq_biz_approval_node"),
        UniqueConstraint("instance_id", "node_key", "round", "branch_key", name="uq_biz_approval_node_exec"),
        Index("ix_biz_approval_node_instance_key", "instance_id", "node_key"),
        Index("ix_biz_approval_node_instance_status", "instance_id", "status"),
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
    node_key: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, index=True, comment="定义节点 key")
    node_type: Mapped[str | None] = mapped_column(String(20), default=None, nullable=True, comment="节点类型（START/APPROVAL/...）")
    approve_mode: Mapped[str | None] = mapped_column(String(10), default=None, nullable=True, comment="审批模式（SINGLE/ANY/ALL）")
    branch_key: Mapped[str] = mapped_column(
        String(512), nullable=False, default="", server_default=text("''"), comment="并行分支路径（线性节点为空串）"
    )
    reject_to: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="节点定义中的驳回目标快照"
    )
    parent_node_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_approval_node.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="父节点ID（并行分支的 split 节点）",
    )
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
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True, comment="节点状态（waiting/pending/approved/rejected/skipped/cancelled）")
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1", comment="执行轮次（驳回重提 +1）")
    entered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="节点激活时间")
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="处理时间")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="节点完成时间")
    comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="审批意见")
    capabilities: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="节点附加能力白名单")
    handler_snapshot: Mapped[dict | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="处理人规则与候选人快照"
    )
    operation_whitelist: Mapped[dict | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="节点操作白名单快照"
    )


class ApprovalLogModel(ModelMixin, UserMixin):
    """审批全过程流水（提交、审批、驳回、撤回、代行）。"""

    __tablename__: str = "biz_approval_log"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_biz_approval_log_idempotency"),
        {"comment": "审批流水表"},
    )

    instance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_approval_instance.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="审批实例ID",
    )
    node_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_approval_node.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="运行节点ID",
    )
    task_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_workflow_task.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="执行任务ID",
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1", comment="执行轮次")
    node_code: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="发生节点编码")
    from_node_key: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="流转前节点 key")
    to_node_key: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="流转后节点 key")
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
    detail: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="流转扩展明细（调整项/条件命中/会签结果）")
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), default=None, nullable=True, comment="请求幂等键（网络重试只生效一次）"
    )


class WorkflowDefinitionModel(ModelMixin, UserMixin):
    """流程定义（稳定身份），具体结构在版本表中不可变发布。"""

    __tablename__: str = "biz_workflow_definition"
    __table_args__ = (
        UniqueConstraint("code", name="uq_biz_workflow_definition_code"),
        {"comment": "流程定义表"},
    )

    code: Mapped[str] = mapped_column(String(64), nullable=False, comment="流程编码（稳定业务键）")
    name: Mapped[str] = mapped_column(String(100), nullable=False, comment="流程名称")
    biz_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="业务类型（contract/index_change/review...）")
    description: Mapped[str | None] = mapped_column(String(500), default=None, nullable=True, comment="说明")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", index=True, comment="定义状态（draft/enabled/disabled）"
    )


class WorkflowVersionModel(ModelMixin, UserMixin):
    """流程版本。发布后不可变；实例引用版本 ID 实现版本隔离。"""

    __tablename__: str = "biz_workflow_version"
    __table_args__ = (
        UniqueConstraint("definition_id", "version_no", name="uq_biz_workflow_version"),
        UniqueConstraint("definition_id", "version_slot", name="uq_biz_workflow_version_slot"),
        Index("ix_biz_workflow_version_def_status", "definition_id", "status"),
        {"comment": "流程版本表"},
    )

    definition_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_workflow_definition.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="定义ID",
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="版本号（从 1 递增）")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", index=True, comment="版本状态（draft/published/archived）"
    )
    version_slot: Mapped[str | None] = mapped_column(
        String(20), default=None, nullable=True, comment="唯一槽位（draft/published；archived 为空），约束单一草稿/单一发布"
    )
    schema_version: Mapped[str] = mapped_column(String(20), nullable=False, default="1.0", comment="协议版本")
    definition_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="流程定义文档（JSONB）")
    layout_json: Mapped[dict | None] = mapped_column(JSONType, nullable=True, comment="流程设计器节点布局")
    checksum: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="发布时文档 SHA-256")
    validation_result: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="最近一次校验结果")
    remark: Mapped[str | None] = mapped_column(String(500), default=None, nullable=True, comment="版本说明")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="发布时间")
    published_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="发布人ID",
    )
    published_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="发布人姓名快照")


class WorkflowTaskModel(ModelMixin, UserMixin):
    """执行任务：一个节点按候选人拆成一条或多条任务，支撑或签/会签与任务快照。"""

    __tablename__: str = "biz_workflow_task"
    __table_args__ = (
        UniqueConstraint("node_id", "candidate_key", "round", name="uq_biz_workflow_task_candidate"),
        Index("ix_biz_workflow_task_assignee_status", "assignee_id", "status"),
        Index("ix_biz_workflow_task_instance_status", "instance_id", "status"),
        {"comment": "流程执行任务表"},
    )

    instance_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_approval_instance.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="流程实例ID",
    )
    node_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_approval_node.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="运行节点ID",
    )
    candidate_key: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="候选人键（user:12 / role:emt / relation:dept_head）"
    )
    assignee_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="处理人ID（角色任务为空）",
    )
    assignee_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="处理人姓名快照")
    assignee_role: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="处理角色快照")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", index=True, comment="任务状态（pending/approved/rejected/skipped/cancelled/transferred）"
    )
    action: Mapped[str | None] = mapped_column(String(20), default=None, nullable=True, comment="实际动作")
    comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="处理意见")
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="执行轮次")
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="处理时间")
    snapshot: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="任务生成时的处理人/部门/角色快照")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="乐观锁版本号")


class WorkflowOutboxModel(ModelMixin, UserMixin):
    """可靠事件表：与业务变更同事务写入，异步投递，`dedup_key` 保证幂等。"""

    __tablename__: str = "biz_workflow_outbox"
    __table_args__ = (
        UniqueConstraint("dedup_key", name="uq_biz_workflow_outbox_dedup"),
        Index("ix_biz_workflow_outbox_status_available", "status", "available_at"),
        Index("ix_biz_workflow_outbox_aggregate", "aggregate_type", "aggregate_id"),
        {"comment": "流程可靠事件表"},
    )

    aggregate_type: Mapped[str] = mapped_column(String(50), nullable=False, comment="聚合类型（instance/definition/version）")
    aggregate_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="聚合ID")
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True, comment="事件类型")
    payload: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="事件内容")
    dedup_key: Mapped[str] = mapped_column(String(128), nullable=False, comment="幂等键")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", index=True, comment="投递状态（pending/published/failed）"
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="已尝试次数")
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), comment="下次可投递时间"
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="投递时间")
    last_error: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="最近一次失败原因")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="乐观锁版本号")


class WorkflowNotificationModel(MappedBase):
    """仅收件人可消费的站内通知，事件与收件人组合唯一。"""

    __tablename__ = "biz_workflow_notification"
    __table_args__ = {"comment": "流程事件站内通知"}

    outbox_id: Mapped[int] = mapped_column(
        ForeignKey("biz_workflow_outbox.id", ondelete="CASCADE"), primary_key=True
    )
    recipient_id: Mapped[int] = mapped_column(
        ForeignKey("sys_user.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
