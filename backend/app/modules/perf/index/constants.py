"""绩效业务 · 指标域常量（与旧系统取值一一对应，不要改名）。"""

import unicodedata
from typing import Final

from app.modules.perf.constants import ATTRIBUTE_BASELINE, ATTRIBUTE_RANK, ATTRIBUTE_WEIGHT

# 4 类标准指标类型（导航P1：指标类型是指标库锁定字段）。
# H2 起「团队管理与个人成长指标」简称「团队管理指标」；旧库仍存旧名，
# 读取时归一为简称、写入只落简称，查询时两种写法都命中（见 INDEX_TYPE_ALIAS）。
INDEX_TYPES: Final = (
    "战略指标",
    "财务指标",
    "业务指标",
    "团队管理指标",
)
INDEX_TYPE_LEGACY: Final = "团队管理与个人成长指标"
INDEX_TYPE_ALIAS: Final = {INDEX_TYPE_LEGACY: "团队管理指标"}

# 3 类指标属性（导航P1：指标库不锁定，录入时选填）。
INDEX_ATTRIBUTES: Final = (ATTRIBUTE_BASELINE, ATTRIBUTE_WEIGHT, ATTRIBUTE_RANK)

# 指标编号：V5 定稿规则 R01（B=业务 / F=财务 / T=团队管理 + 3 位流水，总长 4 位）。
# R01 未定义战略指标，用 S；未知类型用 X，均保证不超过 4 位。
INDEX_CODE_PREFIX: Final = {
    "战略指标": "S",
    "财务指标": "F",
    "业务指标": "B",
    "团队管理指标": "T",
}
INDEX_CODE_DEFAULT_PREFIX: Final = "X"
INDEX_CODE_SEQ_WIDTH: Final = 3

# 指标申请编号：提交申请时按全局流水分配（单据号，不是指标编号）。
INDEX_CHANGE_NO_PREFIX: Final = "IC"
INDEX_CHANGE_NO_WIDTH: Final = 6

# 推荐应用组织「通用」：适用于全部考核部门，不写 biz_index_library_dept 关联。
INDEX_DEPTS_GENERAL: Final = "通用"


def normalize_index_name(value: str | None) -> str:
    """指标名称归一：全半角统一、忽略大小写/空白/标点符号，用于精确查重。

    只用于查重比对，不改变用户填写和展示的原文；同名指标经确认后仍可并存。
    """
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).strip().lower()
    return "".join(ch for ch in text if not ch.isspace() and not unicodedata.category(ch).startswith(("P", "S")))


def normalize_index_type(value: str | None) -> str:
    """指标类型归一：旧名 → 简称；未知值原样返回（迁移数据不丢原文）。"""
    if not value:
        return ""
    return INDEX_TYPE_ALIAS.get(value.strip(), value.strip())


def index_type_filter_values(value: str) -> tuple[str, ...]:
    """类型筛选要同时命中简称与旧名。"""
    normalized = normalize_index_type(value)
    legacy = [old for old, new in INDEX_TYPE_ALIAS.items() if new == normalized]
    return tuple(dict.fromkeys([normalized, *legacy]))


def index_code_prefix(index_type: str | None) -> str:
    """指标类型 → 编号前缀（未知类型落到 X，保证编号长度稳定）。"""
    return INDEX_CODE_PREFIX.get(normalize_index_type(index_type), INDEX_CODE_DEFAULT_PREFIX)


# 公共工作流的业务类型（四类指标申请共用同一个业务对象）。
INDEX_BIZ_TYPE: Final = "index_change"

CHANGE_CREATE: Final = "create"
CHANGE_UPDATE: Final = "update"
CHANGE_DELETE: Final = "delete"

# 公共工作流的业务场景。每个场景独立匹配一个启用定义，禁止改配到其它场景。
WORKFLOW_SCENE_CREATE: Final = "create"
WORKFLOW_SCENE_UPDATE: Final = "update"
WORKFLOW_SCENE_DELETE: Final = "delete"
WORKFLOW_SCENE_INCLUSION: Final = "inclusion"
WORKFLOW_SCENES: Final = (
    WORKFLOW_SCENE_CREATE,
    WORKFLOW_SCENE_UPDATE,
    WORKFLOW_SCENE_DELETE,
    WORKFLOW_SCENE_INCLUSION,
)
# 定义编码前缀：index_create / index_create_xxx
WORKFLOW_SCENE_CODE_PREFIX: Final[dict[str, str]] = {
    WORKFLOW_SCENE_CREATE: "index_create",
    WORKFLOW_SCENE_UPDATE: "index_update",
    WORKFLOW_SCENE_DELETE: "index_delete",
    WORKFLOW_SCENE_INCLUSION: "index_inclusion",
}
WORKFLOW_SCENE_LABEL: Final[dict[str, str]] = {
    WORKFLOW_SCENE_CREATE: "指标新增审批",
    WORKFLOW_SCENE_UPDATE: "指标变更审批",
    WORKFLOW_SCENE_DELETE: "指标废弃审批",
    WORKFLOW_SCENE_INCLUSION: "待确认指标收录审批",
}

STATUS_PENDING: Final = "pending"
STATUS_PENDING_OPS: Final = "pending_ops"
STATUS_PENDING_EMT: Final = "pending_emt"
STATUS_PENDING_COO: Final = "pending_coo"
# 公共工作流引擎管理的申请：实例在途时使用，旧三轮字段不再推进。
STATUS_PENDING_WORKFLOW: Final = "pending_workflow"
STATUS_APPROVED: Final = "approved"
STATUS_REJECTED: Final = "rejected"
STATUS_WITHDRAWN: Final = "withdrawn"

# 审批进行中的状态（在途查重 / 待办判断共用）
CHANGE_ACTIVE_STATUSES: Final = (
    STATUS_PENDING_OPS,
    STATUS_PENDING_EMT,
    STATUS_PENDING_COO,
    STATUS_PENDING_WORKFLOW,
)

# 存量在途申请：没有公共流程实例、仍按旧三轮字段推进的历史单据。
# 新申请一律走公共流程；旧单据允许按原规则办结，历史不做迁移或重写。
LEGACY_CHANGE_STATUSES: Final = (
    STATUS_PENDING_OPS,
    STATUS_PENDING_EMT,
    STATUS_PENDING_COO,
)

# 待确认指标库：库内状态 → 对外 4 态（pending/in_approval/approved/rejected）
PENDING_STATUS_MAP: Final[dict[str, str]] = {
    STATUS_PENDING: STATUS_PENDING,
    STATUS_PENDING_OPS: "in_approval",
    STATUS_PENDING_EMT: "in_approval",
    STATUS_PENDING_COO: "in_approval",
    STATUS_PENDING_WORKFLOW: "in_approval",
    STATUS_APPROVED: STATUS_APPROVED,
    STATUS_REJECTED: STATUS_REJECTED,
}

# 指标变更审批轮次 → 需要的业务角色码
ROUND_ROLE: Final[dict[int, str]] = {
    1: "president_office_ops",
    2: "emt",
    3: "coo",
}
ROUND_NAME: Final[dict[int, str]] = {
    1: "总裁办运营审批",
    2: "分管EMT审批",
    3: "COO审批",
}
