"""P2.1 公共工作流协议常量。

设计来源（仅借鉴，不引入依赖）：
- Warm-Flow：定义/版本发布状态、实例引用不可变版本、节点+跳转的合法性校验；
- Flowable：`KEY + VERSION` 唯一、流程定义挂起/激活、任务候选人（identity link）与多实例计数；
- SpiffWorkflow：spec（定义）与 task（运行）分离，任务状态显式流转。

本文件只定义协议取值，不承载任何运行时逻辑。所有取值均落库为字符串，避免枚举变更引发迁移。
"""

from typing import Final

# ==================== 节点类型 ====================
NODE_START: Final = "START"
NODE_END: Final = "END"
NODE_FILL: Final = "FILL"
NODE_CONFIRM: Final = "CONFIRM"
NODE_APPROVAL: Final = "APPROVAL"
NODE_SIGN: Final = "SIGN"
NODE_CONDITION: Final = "CONDITION"
NODE_PARALLEL: Final = "PARALLEL"
NODE_JOIN: Final = "JOIN"
NODE_CC: Final = "CC"
NODE_SERVICE: Final = "SERVICE"

NODE_TYPES: Final = (
    NODE_START,
    NODE_END,
    NODE_FILL,
    NODE_CONFIRM,
    NODE_APPROVAL,
    NODE_SIGN,
    NODE_CONDITION,
    NODE_PARALLEL,
    NODE_JOIN,
    NODE_CC,
    NODE_SERVICE,
)

# 需要「处理人」的节点：填写、确认、审批、签署。
HANDLER_NODE_TYPES: Final = (NODE_FILL, NODE_CONFIRM, NODE_APPROVAL, NODE_SIGN)

# 需要显式声明 approve_mode 的节点（其余人工节点默认 ANY）。
MODE_REQUIRED_NODE_TYPES: Final = (NODE_APPROVAL, NODE_SIGN)

GATEWAY_NODE_TYPES: Final = (NODE_CONDITION, NODE_PARALLEL, NODE_JOIN)

# ==================== 审批模式 ====================
APPROVE_SINGLE: Final = "SINGLE"  # 单人处理
APPROVE_ANY: Final = "ANY"  # 或签：任一处理人通过即进入下一节点
APPROVE_ALL: Final = "ALL"  # 会签：全部处理人通过才进入下一节点
APPROVE_MODES: Final = (APPROVE_SINGLE, APPROVE_ANY, APPROVE_ALL)

# ==================== 动态处理人规则 ====================
HANDLER_USER: Final = "USER"  # 指定用户
HANDLER_ROLE: Final = "ROLE"  # 指定角色（不绑部门）
HANDLER_DEPT_ROLE: Final = "DEPT_ROLE"  # 按实例责任部门解析角色
HANDLER_PERIOD_ROLE: Final = "PERIOD_ROLE"  # 按考核周期人员映射解析角色
HANDLER_RELATION: Final = "RELATION"  # 按人员映射关系解析（如分管 EMT、人力 BP）
HANDLER_SUBMITTER: Final = "SUBMITTER"  # 发起人本人
HANDLER_BIZ_CREATOR: Final = "BIZ_CREATOR"  # 业务对象创建人（如指标创建人）
HANDLER_BUSINESS_OWNER: Final = "BUSINESS_OWNER"  # 业务责任人（如指标协同管理责任人）
HANDLER_PREVIOUS_ASSIGNEE: Final = "PREVIOUS_ASSIGNEE"  # 上一节点实际处理人
HANDLER_MODES: Final = (
    HANDLER_USER,
    HANDLER_ROLE,
    HANDLER_DEPT_ROLE,
    HANDLER_PERIOD_ROLE,
    HANDLER_RELATION,
    HANDLER_SUBMITTER,
    HANDLER_BIZ_CREATOR,
    HANDLER_BUSINESS_OWNER,
    HANDLER_PREVIOUS_ASSIGNEE,
)

# 与 P1 `PERIOD_MAPPED_ROLES` / 签约身份保持一致，只列人员映射能解析的关系。
HANDLER_RELATIONS: Final = (
    "dept_head",
    "emt",
    "hrbp",
    "contract_party_a",
)

# ==================== 节点操作白名单 ====================
OP_EDIT: Final = "edit"
OP_SUBMIT: Final = "submit"
OP_CONFIRM: Final = "confirm"
OP_APPROVE: Final = "approve"
OP_REJECT: Final = "reject"
OP_SIGN: Final = "sign"
OP_CC: Final = "cc"
OP_COMMENT: Final = "comment"
OP_TRANSFER: Final = "transfer"
OP_ADD_SIGN: Final = "add_sign"

# 每种人工节点允许声明的操作；未列出的操作视为协议冲突。
NODE_TYPE_OPERATIONS: Final = {
    NODE_FILL: frozenset({OP_EDIT, OP_SUBMIT, OP_COMMENT}),
    NODE_CONFIRM: frozenset({OP_CONFIRM, OP_REJECT, OP_COMMENT}),
    NODE_APPROVAL: frozenset({OP_APPROVE, OP_REJECT, OP_COMMENT, OP_TRANSFER, OP_ADD_SIGN}),
    NODE_SIGN: frozenset({OP_SIGN, OP_REJECT, OP_COMMENT}),
    NODE_CC: frozenset({OP_CC}),
}

# 节点必须至少声明一个核心操作；缺失时按「业务规则未明确」处理，只能存草稿。
NODE_REQUIRED_OPERATIONS: Final = {
    NODE_FILL: frozenset({OP_EDIT, OP_SUBMIT}),
    NODE_CONFIRM: frozenset({OP_CONFIRM}),
    NODE_APPROVAL: frozenset({OP_APPROVE, OP_REJECT}),
    NODE_SIGN: frozenset({OP_SIGN}),
    NODE_CC: frozenset({OP_CC}),
}

NODE_OPERATIONS: Final = frozenset().union(*NODE_TYPE_OPERATIONS.values())

# 重复审批跳过只允许显式声明在会重复出现的审批/签署节点上。
SKIP_DUPLICATE_NODE_TYPES: Final = (NODE_APPROVAL,)

# 条件分支：数值越小越先匹配；default 边必须最后匹配。
CONDITION_DEFAULT_PRIORITY: Final = 9999

# ==================== 条件协议 ====================
CONDITION_OPS: Final = frozenset(
    {"eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "exists", "empty"}
)
# 条件只能读取实例上下文或已声明的业务变量，禁止任意表达式/代码。
CONDITION_CONTEXT_FIELDS: Final = frozenset(
    {
        "period_id",
        "dept_id",
        "biz_type",
        "biz_id",
        "submitter_id",
        "initiator_id",
        "initiator_role",
        "initiator_dept_id",
        "business_creator_id",
        "business_owner_id",
        "previous_assignee_id",
    }
)
MAX_CONDITION_DEPTH: Final = 5
MAX_CONDITION_ITEMS: Final = 50
MAX_NODES: Final = 200
MAX_EDGES: Final = 500

# ==================== 流程状态 ====================
INSTANCE_PENDING: Final = "pending"
INSTANCE_APPROVED: Final = "approved"
INSTANCE_REJECTED: Final = "rejected"
INSTANCE_WITHDRAWN: Final = "withdrawn"
INSTANCE_TERMINATED: Final = "terminated"
INSTANCE_STATUSES: Final = (
    INSTANCE_PENDING,
    INSTANCE_APPROVED,
    INSTANCE_REJECTED,
    INSTANCE_WITHDRAWN,
    INSTANCE_TERMINATED,
)
INSTANCE_TERMINAL_STATUSES: Final = frozenset(
    {INSTANCE_APPROVED, INSTANCE_REJECTED, INSTANCE_WITHDRAWN, INSTANCE_TERMINATED}
)

NODE_STATUS_WAITING: Final = "waiting"
NODE_STATUS_PENDING: Final = "pending"
NODE_STATUS_APPROVED: Final = "approved"
NODE_STATUS_REJECTED: Final = "rejected"
NODE_STATUS_SKIPPED: Final = "skipped"
NODE_STATUS_CANCELLED: Final = "cancelled"
NODE_STATUSES: Final = (
    NODE_STATUS_WAITING,
    NODE_STATUS_PENDING,
    NODE_STATUS_APPROVED,
    NODE_STATUS_REJECTED,
    NODE_STATUS_SKIPPED,
    NODE_STATUS_CANCELLED,
)

TASK_PENDING: Final = "pending"
TASK_APPROVED: Final = "approved"
TASK_REJECTED: Final = "rejected"
TASK_SKIPPED: Final = "skipped"
TASK_CANCELLED: Final = "cancelled"
TASK_TRANSFERRED: Final = "transferred"
TASK_STATUSES: Final = (
    TASK_PENDING,
    TASK_APPROVED,
    TASK_REJECTED,
    TASK_SKIPPED,
    TASK_CANCELLED,
    TASK_TRANSFERRED,
)

VERSION_DRAFT: Final = "draft"
VERSION_PUBLISHED: Final = "published"
VERSION_ARCHIVED: Final = "archived"
VERSION_STATUSES: Final = (VERSION_DRAFT, VERSION_PUBLISHED, VERSION_ARCHIVED)

DEFINITION_DRAFT: Final = "draft"
DEFINITION_ENABLED: Final = "enabled"
DEFINITION_DISABLED: Final = "disabled"
DEFINITION_STATUSES: Final = (DEFINITION_DRAFT, DEFINITION_ENABLED, DEFINITION_DISABLED)

OUTBOX_PENDING: Final = "pending"
OUTBOX_PUBLISHED: Final = "published"
OUTBOX_FAILED: Final = "failed"
OUTBOX_STATUSES: Final = (OUTBOX_PENDING, OUTBOX_PUBLISHED, OUTBOX_FAILED)

# ==================== 动作 ====================
ACTION_SUBMIT: Final = "submit"
ACTION_EDIT: Final = "edit"
ACTION_CONFIRM: Final = "confirm"
ACTION_RESUBMIT: Final = "resubmit"
ACTION_APPROVE: Final = "approve"
ACTION_REJECT: Final = "reject"
ACTION_WITHDRAW: Final = "withdraw"
ACTION_TERMINATE: Final = "terminate"
ACTION_SKIP: Final = "skip"
ACTION_CANCEL: Final = "cancel"
ACTION_TRANSFER: Final = "transfer"
ACTION_SIGN: Final = "sign"
ACTION_CC: Final = "cc"
ACTION_COMMENT: Final = "comment"
ACTION_ARCHIVE: Final = "archive"

# ==================== 事件 ====================
EVENT_INSTANCE_STARTED: Final = "workflow.instance.started"
EVENT_NODE_ENTERED: Final = "workflow.node.entered"
EVENT_NODE_COMPLETED: Final = "workflow.node.completed"
EVENT_TASK_CREATED: Final = "workflow.task.created"
EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED: Final = "contract.party_a.sign_requested"
EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED: Final = "contract.party_b.sign_requested"
# 目标制定：财务/人力BP/战略管理「提交给乙方」后提示部门负责人汇总（不进审批流）
EVENT_CONTRACT_SECTION_SUBMITTED: Final = "contract.section.submitted"
# 合约总表：运营/管理员「发起考核」后提醒自评人（乙方）录入完成情况
EVENT_CONTRACT_EVALUATION_LAUNCHED: Final = "contract.evaluation.launched"
EVENT_TASK_COMPLETED: Final = "workflow.task.completed"
EVENT_INSTANCE_FINISHED: Final = "workflow.instance.finished"
EVENT_INSTANCE_TERMINATED: Final = "workflow.instance.terminated"
EVENT_CC_SENT: Final = "workflow.cc.sent"
EVENT_SERVICE_COMPLETED: Final = "workflow.service.completed"

# ==================== 权限码（与业务审批权限完全隔离） ====================
PERM_WORKFLOW_QUERY: Final = "module_perf:workflow:query"
PERM_WORKFLOW_EDIT: Final = "module_perf:workflow:edit"
PERM_WORKFLOW_PUBLISH: Final = "module_perf:workflow:publish"
PERM_WORKFLOW_MANAGE: Final = "module_perf:workflow:manage"
WORKFLOW_PERMISSIONS: Final = (
    PERM_WORKFLOW_QUERY,
    PERM_WORKFLOW_EDIT,
    PERM_WORKFLOW_PUBLISH,
    PERM_WORKFLOW_MANAGE,
)

# ==================== 协议版本与格式 ====================
DEFINITION_SCHEMA_VERSION: Final = "1.0"
SUPPORTED_SCHEMA_VERSIONS: Final = (DEFINITION_SCHEMA_VERSION,)

NODE_KEY_PATTERN: Final = r"^[A-Za-z][A-Za-z0-9_]{0,63}$"
DEFINITION_CODE_PATTERN: Final = r"^[a-z][a-z0-9_]{1,63}$"
FIELD_PATH_PATTERN: Final = r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$"

REJECT_PREVIOUS: Final = "previous"
REJECT_START: Final = "start"
REJECT_SUBMITTER: Final = "submitter"
REJECT_SPECIAL_TARGETS: Final = (REJECT_PREVIOUS, REJECT_START, REJECT_SUBMITTER)

# 节点 `config` 允许的键；未知键按「业务规则未明确」处理。
NODE_CONFIG_KEYS: Final = {
    NODE_SERVICE: frozenset({"service", "params"}),
    NODE_SIGN: frozenset({"sign_party", "require_all"}),
    NODE_APPROVAL: frozenset({"comment_required"}),
    NODE_FILL: frozenset({"form_key"}),
    NODE_CONFIRM: frozenset({"form_key"}),
    NODE_CC: frozenset({"message_template"}),
    NODE_CONDITION: frozenset(),
    NODE_PARALLEL: frozenset(),
    NODE_JOIN: frozenset(),
    NODE_START: frozenset(),
    NODE_END: frozenset(),
}
