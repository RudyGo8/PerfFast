"""绩效业务公共常量。

所有枚举取值与旧系统一一对应，**不要自行改名或归一**——旧数据、权限配置、
前端路由名与这些取值强耦合，改名会导致迁移对不上。
"""

from typing import Final

# ==================== 角色码 ====================
# 来源：shared/api.interface.ts:1  RoleCode
ROLE_DEPT_HEAD: Final = "dept_head"
ROLE_EDITOR: Final = "editor"
ROLE_EMT: Final = "emt"
ROLE_COO: Final = "coo"
ROLE_CEO: Final = "ceo"
ROLE_PRESIDENT_OFFICE_OPS: Final = "president_office_ops"
ROLE_DATA_PROVIDER: Final = "data_provider"
ROLE_HRBP: Final = "hrbp"
ROLE_CONTRACT_PARTY_A: Final = "contract_party_a"
ROLE_INDEX_COLLAB: Final = "index_collab"
ROLE_FINANCE: Final = "finance"
ROLE_STRATEGY_ADMIN: Final = "strategy_admin"

# 平台唯一管理角色。只有它拥有系统管理权限，且不能绕过业务审批/签署资格校验。
ROLE_SUPER_ADMIN: Final = "SUPER_ADMIN"

# 12 个业务角色（00-总体架构 §8.1）。新增角色必须先落 `sys_role` 种子并由管理员授权，
# 否则登录后为零权限；代码侧只负责"认得出"，不负责自动授权。
ALL_ROLES: Final = (
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
    ROLE_EMT,
    ROLE_COO,
    ROLE_CEO,
    ROLE_PRESIDENT_OFFICE_OPS,
    ROLE_DATA_PROVIDER,
    ROLE_HRBP,
    ROLE_CONTRACT_PARTY_A,
    ROLE_INDEX_COLLAB,
    ROLE_FINANCE,
    ROLE_STRATEGY_ADMIN,
)

# 可查看全部部门的角色。旧系统用 isAdminMode 隐式放行，这里显式声明。
# 财务角色需要为「所有考核部门」录入财务指标，因此与运营/COO/CEO 一样不限制部门。
FULL_SCOPE_ROLES: Final = frozenset(
    {ROLE_PRESIDENT_OFFICE_OPS, ROLE_COO, ROLE_CEO, ROLE_FINANCE}
)

# 由人员映射表按周期确认的责任角色，取值必须与 `org_mapping.schema.RoleCode` 一致。
# 某周期一旦有确认过的映射授权，这四个角色在该周期的部门范围以映射为准（全局授予不参与），
# 否则责任人换岗后仍能用旧授予访问新周期数据。编制人不在其中：它按模块授权，与周期无关。
PERIOD_MAPPED_ROLES: Final = frozenset(
    {ROLE_DEPT_HEAD, ROLE_EMT, ROLE_HRBP, ROLE_CONTRACT_PARTY_A}
)

# ==================== 数据范围 ====================
# 来源：shared/api.interface.ts  DataScopeType
SCOPE_ALL: Final = "all"
SCOPE_NONE: Final = "none"
SCOPE_SELF_DEPT: Final = "self_dept"
SCOPE_SELF_AND_AUTHORIZED_DEPT: Final = "self_and_authorized_dept"
SCOPE_SUBORDINATE_DEPT: Final = "subordinate_dept"
SCOPE_SELF_SUBMITTED: Final = "self_submitted"
SCOPE_SELF_AND_AUTHORIZED_SUBMITTED: Final = "self_and_authorized_submitted"
SCOPE_SUBORDINATE_SUBMITTED: Final = "subordinate_submitted"
SCOPE_SELF_RESPONSIBLE: Final = "self_responsible"
SCOPE_SELF_RESPONSIBLE_OR_DEPT: Final = "self_responsible_or_dept"
SCOPE_SELF_RESPONSIBLE_OR_AUTHORIZED_DEPT: Final = "self_responsible_or_authorized_dept"

# ==================== 指标类型 ====================
# 四类标准值。H2 起「团队管理指标」为简称，旧名「团队管理与个人成长指标」继续兼容。
INDEX_TYPE_STRATEGY: Final = "战略指标"
INDEX_TYPE_FINANCE: Final = "财务指标"
INDEX_TYPE_BUSINESS: Final = "业务指标"
INDEX_TYPE_TEAM: Final = "团队管理指标"
INDEX_TYPE_TEAM_LEGACY: Final = "团队管理与个人成长指标"
TEAM_INDEX_TYPES: Final = (INDEX_TYPE_TEAM, INDEX_TYPE_TEAM_LEGACY)
ALL_INDEX_TYPES: Final = (
    INDEX_TYPE_STRATEGY,
    INDEX_TYPE_FINANCE,
    INDEX_TYPE_BUSINESS,
    *TEAM_INDEX_TYPES,
)

ORG_INDEX_TYPES: Final = {
    "经营体": frozenset(ALL_INDEX_TYPES),
    "有战略指标-非经营体": frozenset(ALL_INDEX_TYPES) - {INDEX_TYPE_FINANCE},
    "无战略指标-非经营体": frozenset({INDEX_TYPE_BUSINESS, *TEAM_INDEX_TYPES}),
}

# ==================== 指标属性 ====================
# 与指标库 `biz_index_library.attribute` 同一枚举：只有「权重指标」参与权重合计，
# 底限型/红黑榜不占权重（合约目标行存 0，页面显示「不占权重」）。
ATTRIBUTE_WEIGHT: Final = "权重指标"
ATTRIBUTE_BASELINE: Final = "底限型指标"
ATTRIBUTE_RANK: Final = "红黑榜"
# 1207 评审文案把红黑榜写作「红黑榜指标」；入库前统一归一为存量值「红黑榜」。
ATTRIBUTE_ALIASES: Final = {"红黑榜指标": ATTRIBUTE_RANK}
INDEX_ATTRIBUTES: Final = (ATTRIBUTE_BASELINE, ATTRIBUTE_WEIGHT, ATTRIBUTE_RANK)

# 受限写角色：只能新增/修改指定类型的指标，其余类型只读。
# 财务角色负责经营体的财务指标，人力BP 负责责任部门的团队管理指标，
# 战略管理在合约页只核验战略指标（引入的二级策略行不允许改类型）。
RESTRICTED_INDEX_WRITE_ROLES: Final = {
    ROLE_FINANCE: frozenset({INDEX_TYPE_FINANCE}),
    ROLE_HRBP: frozenset(TEAM_INDEX_TYPES),
    ROLE_STRATEGY_ADMIN: frozenset({INDEX_TYPE_STRATEGY}),
}
# 不受指标类型限制的写角色（被考核人/编制人/运营）
FULL_INDEX_WRITE_ROLES: Final = frozenset(
    {ROLE_DEPT_HEAD, ROLE_EDITOR, ROLE_PRESIDENT_OFFICE_OPS}
)

# ==================== 字段权限 ====================
LEVEL_HIDDEN: Final = "hidden"
LEVEL_READ: Final = "read"
LEVEL_EDIT: Final = "edit"

# 权重越大权限越宽；同级合并取最大值
LEVEL_WEIGHT: Final = {LEVEL_HIDDEN: 0, LEVEL_READ: 1, LEVEL_EDIT: 2}

TARGET_TYPE_USER: Final = "user"
TARGET_TYPE_ROLE: Final = "role"

# 字段权限业务对象编码（旧系统硬编码于 permission.service.ts:271-334）
OBJECT_CONTRACT_TARGET: Final = "contract_target"
OBJECT_SELF_EVALUATION: Final = "self_evaluation"
OBJECT_SCORE_REVIEW: Final = "score_review"
OBJECT_DATA_COLLECTION: Final = "data_collection"
OBJECT_PERF_SUMMARY: Final = "perf_summary"

# ==================== 编制授权模块码 ====================
# 旧数据里出现过 `target_setting`，后端判定实际用的是 `contract`，迁移时归一到后者。
MODULE_CONTRACT: Final = "contract"
MODULE_SELF_EVALUATION: Final = "self_evaluation"
MODULE_DATA_COLLECTION: Final = "data_collection"
# P6.1：季度监控纳入编辑者授权（需求「十一次修改 4」）。授权按部门生效，
# 被考核人可把一级策略季度填报交给本部门辅助编辑者，与另外三个模块共用同一张授权表。
MODULE_QUARTERLY_TRACKING: Final = "quarterly_tracking"

ALL_EDITOR_MODULES: Final = (
    MODULE_CONTRACT,
    MODULE_SELF_EVALUATION,
    MODULE_DATA_COLLECTION,
    MODULE_QUARTERLY_TRACKING,
)

# 旧模块码 → 新模块码
LEGACY_MODULE_ALIAS: Final = {"target_setting": MODULE_CONTRACT}

# ==================== 审批 ====================
APPROVAL_PENDING: Final = "pending"
APPROVAL_APPROVED: Final = "approved"
APPROVAL_REJECTED: Final = "rejected"
APPROVAL_WITHDRAWN: Final = "withdrawn"

NODE_PENDING: Final = "pending"
NODE_APPROVED: Final = "approved"
NODE_REJECTED: Final = "rejected"
NODE_SKIPPED: Final = "skipped"

ACTION_SUBMIT: Final = "submit"
ACTION_RESUBMIT: Final = "resubmit"
ACTION_APPROVE: Final = "approve"
ACTION_REJECT: Final = "reject"
ACTION_WITHDRAW: Final = "withdraw"
ACTION_ADMIN_BYPASS: Final = "admin_bypass"

RESUBMIT_ALLOW: Final = "allow"
RESUBMIT_DENY: Final = "deny"

# 节点编码（合约 4 级 + 指标变更 3 级共用词表）
NODE_REVIEW: Final = "review"
NODE_EMT: Final = "emt"
NODE_COO: Final = "coo"
NODE_CEO: Final = "ceo"
NODE_COO_SUBMIT: Final = "coo_submit"
NODE_OPS: Final = "ops"

# ==================== 排期状态 ====================
SCHEDULE_NOT_STARTED: Final = "not_started"
SCHEDULE_IN_PROGRESS: Final = "in_progress"
SCHEDULE_COMPLETED: Final = "completed"
SCHEDULE_OVERDUE: Final = "overdue"

# ==================== 业务审计 ====================
# 模块码。旧系统 `audit_logs.operation_module` 存的是页面名（contracts/user-management/…），
# 新系统统一为业务域码，旧值由 ETL 按 LEGACY_AUDIT_MODULE_ALIAS 归一。
AUDIT_MODULE_CONTRACT: Final = "contract"
AUDIT_MODULE_REVIEW: Final = "review"
AUDIT_MODULE_SUMMARY: Final = "summary"
AUDIT_MODULE_INDEX: Final = "index"
AUDIT_MODULE_DEMAND: Final = "demand"
AUDIT_MODULE_ORG: Final = "org"
AUDIT_MODULE_PERMISSION: Final = "permission"
AUDIT_MODULE_AUTH: Final = "auth"
AUDIT_MODULE_SYSTEM: Final = "system"
AUDIT_MODULE_STRATEGY: Final = "strategy"

ALL_AUDIT_MODULES: Final = (
    AUDIT_MODULE_CONTRACT,
    AUDIT_MODULE_REVIEW,
    AUDIT_MODULE_SUMMARY,
    AUDIT_MODULE_INDEX,
    AUDIT_MODULE_DEMAND,
    AUDIT_MODULE_ORG,
    AUDIT_MODULE_PERMISSION,
    AUDIT_MODULE_AUTH,
    AUDIT_MODULE_SYSTEM,
    AUDIT_MODULE_STRATEGY,
)

# 审批实例的业务类型 → 审计模块码（approval 写入审计时使用）
AUDIT_MODULE_BY_BIZ_TYPE: Final = {
    "contract": AUDIT_MODULE_CONTRACT,
    "index_change": AUDIT_MODULE_INDEX,
    "review": AUDIT_MODULE_REVIEW,
}

# 操作类型（旧系统 8 项筛选口径，见前端审计中心筛选项；export 为 1207 评审新增）
AUDIT_TYPE_CREATE: Final = "create"
AUDIT_TYPE_UPDATE: Final = "update"
AUDIT_TYPE_DELETE: Final = "delete"
AUDIT_TYPE_SUBMIT: Final = "submit"
AUDIT_TYPE_APPROVE: Final = "approve"
AUDIT_TYPE_REJECT: Final = "reject"
AUDIT_TYPE_SIGN: Final = "sign"
AUDIT_TYPE_SWITCH_IDENTITY: Final = "switch_identity"
AUDIT_TYPE_EXPORT: Final = "export"

ALL_AUDIT_TYPES: Final = (
    AUDIT_TYPE_CREATE,
    AUDIT_TYPE_UPDATE,
    AUDIT_TYPE_DELETE,
    AUDIT_TYPE_SUBMIT,
    AUDIT_TYPE_APPROVE,
    AUDIT_TYPE_REJECT,
    AUDIT_TYPE_SIGN,
    AUDIT_TYPE_SWITCH_IDENTITY,
    AUDIT_TYPE_EXPORT,
)

# 旧 operation_module → 新模块码
LEGACY_AUDIT_MODULE_ALIAS: Final = {
    "contracts": AUDIT_MODULE_CONTRACT,
    "user-management": AUDIT_MODULE_PERMISSION,
    "editor-auth": AUDIT_MODULE_PERMISSION,
    "data-collection": AUDIT_MODULE_DEMAND,
    "index-library": AUDIT_MODULE_INDEX,
    "index-change-approval": AUDIT_MODULE_INDEX,
    "org": AUDIT_MODULE_ORG,
}

# 旧 operation_type → 新操作类型（节点级审批动作收口到 approve/reject）
LEGACY_AUDIT_TYPE_ALIAS: Final = {
    "review_approve": AUDIT_TYPE_APPROVE,
    "emt_approve": AUDIT_TYPE_APPROVE,
    "coo_approve": AUDIT_TYPE_APPROVE,
    "ceo_approve": AUDIT_TYPE_APPROVE,
    "ops_approve": AUDIT_TYPE_APPROVE,
    "admin_bypass": AUDIT_TYPE_APPROVE,
    "emt_reject": AUDIT_TYPE_REJECT,
    "coo_reject": AUDIT_TYPE_REJECT,
    "ceo_reject": AUDIT_TYPE_REJECT,
    "ops_reject": AUDIT_TYPE_REJECT,
    "resubmit": AUDIT_TYPE_SUBMIT,
    "sign_contract": AUDIT_TYPE_SIGN,
    "switch_test_identity": AUDIT_TYPE_SWITCH_IDENTITY,
}

AUDIT_RESULT_SUCCESS: Final = "success"
AUDIT_RESULT_FAILED: Final = "failed"

# ==================== 数据需求（数据合集） ====================
# 状态码来自旧库 `data_demands.status` 实际取值，**不要改名**（12 行存量数据直接落库）。
DEMAND_PENDING_TAKEOVER: Final = "pending_takeover"
DEMAND_UPDATING: Final = "updating"
DEMAND_COMPLETED: Final = "completed"
DEMAND_OVERDUE: Final = "overdue"

ALL_DEMAND_STATUSES: Final = (
    DEMAND_PENDING_TAKEOVER,
    DEMAND_UPDATING,
    DEMAND_COMPLETED,
    DEMAND_OVERDUE,
)

# 状态流转白名单。旧系统前端可任意改状态（服务层不校验），新系统按业务语义收口：
# 待承接 → 更新中/已逾期；更新中 → 已完成/已逾期；已逾期 → 更新中/已完成；已完成 → 更新中（退回补充）。
DEMAND_STATUS_TRANSITIONS: Final = {
    DEMAND_PENDING_TAKEOVER: (DEMAND_UPDATING, DEMAND_OVERDUE),
    DEMAND_UPDATING: (DEMAND_COMPLETED, DEMAND_OVERDUE),
    DEMAND_OVERDUE: (DEMAND_UPDATING, DEMAND_COMPLETED),
    DEMAND_COMPLETED: (DEMAND_UPDATING,),
}

# ==================== 战略管理 ====================
# 来源：妙搭 `summary.service.ts:94-115`、`strategy-tracking.service.ts`。
# 进度档位与百分比映射、风险严重度排序**逐字复刻**，不要自行调整。
STRATEGY_LEVEL_STRATEGY: Final = "strategy"
STRATEGY_LEVEL_L1: Final = "level1"
STRATEGY_LEVEL_L2: Final = "level2"

PROGRESS_GRADE_PERCENT: Final = {
    "not_started": 0,
    "planning": 15,
    "mid_execution": 35,
    "steady_progress": 60,
    "final_stage": 85,
    "completed": 100,
    "exceeded": 110,
}

# 旧数据里还有 ahead / severe_delay / paused，读取时按此表归一；写入只接受标准 6 档。
RISK_SEVERITY_ORDER: Final = {
    "closed": 0,
    "normal": 1,
    "ahead": 2,
    "attention": 3,
    "risk": 4,
    "warning": 5,
    "severe": 6,
    "severe_delay": 6,
    "paused": 6,
}

ALL_PROGRESS_GRADES: Final = tuple(PROGRESS_GRADE_PERCENT)
# 一级策略主表遗留字段（04 战略与策略管理维护）仍用 6 态枚举，不要改名。
ALL_STRATEGY_RISK_STATUSES: Final = (
    "normal",
    "attention",
    "warning",
    "risk",
    "severe",
    "closed",
)

# 季度监控 5 态风险状态（P4.3 1215 评审修改版）。
TRACKING_RISK_STATUSES: Final = ("ahead", "normal", "risk", "severe_delay", "paused")
TRACKING_RISKY_STATUSES: Final = frozenset({"risk", "severe_delay", "paused"})
# 旧 6 态风险 → 5 态：存量数据迁移与读取兼容共用。
LEGACY_TRACKING_RISK_ALIAS: Final = {
    "attention": "risk",
    "warning": "risk",
    "severe": "severe_delay",
    "closed": "normal",
}
# 5 态 → 仪表盘/战略地图仍沿用的 6 态展示色标（P4.1/P4.2 原型口径）。
TRACKING_RISK_DISPLAY: Final = {
    "ahead": "normal",
    "normal": "normal",
    "risk": "risk",
    "severe_delay": "severe",
    "paused": "severe",
}

# 季度监控口径：旧库 quarter 取值为 q1-q4 + year（"全年"），period 为文本（如 2026年度）。
# 不做大小写/别名归一以外的格式约束——旧前端传 "Q1"/"full_year"，服务层统一转小写。
TRACKING_QUARTERS: Final = ("q1", "q2", "q3", "q4", "year")
TRACKING_QUARTER_ALIAS: Final = {"full_year": "year", "all": "year", "annual": "year"}
# 季度序号用于取"最新一条跟踪"：q1 < q2 < q3 < q4 < year（全年汇总视为最新）
TRACKING_QUARTER_RANK: Final = {"q1": 1, "q2": 2, "q3": 3, "q4": 4, "year": 5}

# 战略支撑度（G1）：分数上限来自旧前端 StrategySupportPage.tsx 的表单约束。
SUPPORT_SCORE_LIMITS: Final = {
    "delivery_quality": 30,
    "delivery_timeliness": 30,
    "collaboration_smoothness": 20,
    "business_contract_cooperation": 20,
}
SUPPORT_BONUS_MAX: Final = 999
# 计入绩效 = 求和得分 × 3%（旧前端 `total * 0.03`，逐字复刻）
SUPPORT_PERFORMANCE_RATE: Final = 0.03

# ==================== 考核阶段（排期控制台） ====================
# 一个考核周期固定 7 个阶段，阶段码是接口与前端文案的稳定键，不要改名。
STAGE_GOAL_DRAFT: Final = "goal_draft"
STAGE_GOAL_APPROVE: Final = "goal_approve"
STAGE_CONTRACT_SIGN: Final = "contract_sign"
STAGE_QUARTERLY_TRACK: Final = "quarterly_track"
STAGE_SELF_EVAL: Final = "self_eval"
STAGE_REVIEW_CALIBRATE: Final = "review_calibrate"
STAGE_SUMMARY_APPROVE: Final = "summary_approve"

STAGE_NOT_STARTED: Final = "not_started"
STAGE_ACTIVE: Final = "active"
STAGE_CLOSED: Final = "closed"
ALL_STAGE_STATUSES: Final = (STAGE_NOT_STARTED, STAGE_ACTIVE, STAGE_CLOSED)

# 一键发起动作 → 它开启的阶段
LAUNCH_DRAFT: Final = "draft"
LAUNCH_SIGN: Final = "sign"
LAUNCH_EVAL: Final = "eval"
LAUNCH_STAGE_MAP: Final = {
    LAUNCH_DRAFT: STAGE_GOAL_DRAFT,
    LAUNCH_SIGN: STAGE_CONTRACT_SIGN,
    LAUNCH_EVAL: STAGE_SELF_EVAL,
}

# 新建周期时初始化的 7 阶段模板（名称/模块/通知对象是默认值，运营可在页面上维护）
STAGE_TEMPLATE: Final = (
    {
        "code": STAGE_GOAL_DRAFT,
        "seq": 1,
        "name": "目标编制期",
        "module": "经营合约 · 目标制定",
        "roles": "被考核人 / 财务 / 人力BP",
        "overdue_days": 1,
        "remind_time": "09:30",
    },
    {
        "code": STAGE_GOAL_APPROVE,
        "seq": 2,
        "name": "审批期",
        "module": "经营合约 · 合约审核",
        "roles": "分管EMT / 总裁办运营 / COO",
        "overdue_days": 1,
        "remind_time": "09:30",
    },
    {
        "code": STAGE_CONTRACT_SIGN,
        "seq": 3,
        "name": "签约期",
        "module": "经营合约 · 合约签署",
        "roles": "签约乙方 / 签约甲方",
        "overdue_days": 1,
        "remind_time": "10:00",
    },
    {
        "code": STAGE_QUARTERLY_TRACK,
        "seq": 4,
        "name": "季度监控",
        "module": "战略管理 · 一级策略季度监控",
        "roles": "战略管理角色 / 分管EMT",
        "overdue_days": 2,
        "remind_time": "09:30",
    },
    {
        "code": STAGE_SELF_EVAL,
        "seq": 5,
        "name": "年终自评期",
        "module": "评价考核 · 完成情况录入",
        "roles": "被考核人 / 财务 / 人力BP",
        "overdue_days": 1,
        "remind_time": "09:30",
    },
    {
        "code": STAGE_REVIEW_CALIBRATE,
        "seq": 6,
        "name": "初审校准期",
        "module": "评价考核 · 合约初审 / 校准",
        "roles": "总裁办运营 / 分管EMT",
        "overdue_days": 1,
        "remind_time": "09:30",
    },
    {
        "code": STAGE_SUMMARY_APPROVE,
        "seq": 7,
        "name": "汇总签批期",
        "module": "组织绩效汇总",
        "roles": "COO / CEO",
        "overdue_days": 1,
        "remind_time": "10:00",
    },
)

# ==================== 编制授权方式与状态 ====================
AUTH_MODE_CUSTOM: Final = "custom"
AUTH_MODE_INHERIT: Final = "inherit"
ALL_AUTH_MODES: Final = (AUTH_MODE_CUSTOM, AUTH_MODE_INHERIT)

# 0 生效 / 1 手动停用 / 2 调岗或离职自动失效。既有权限判断只认 0，后两者一律按无权限处理。
AUTH_STATUS_ACTIVE: Final = 0
AUTH_STATUS_DISABLED: Final = 1
AUTH_STATUS_REVOKED: Final = 2

# ==================== 数据合集来源 ====================
DEMAND_SOURCE_BIZ: Final = "biz"
DEMAND_SOURCE_OPS: Final = "ops"
DEMAND_SOURCE_DW: Final = "dw"
ALL_DEMAND_SOURCES: Final = (DEMAND_SOURCE_BIZ, DEMAND_SOURCE_OPS, DEMAND_SOURCE_DW)
