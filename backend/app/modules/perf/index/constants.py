"""绩效业务 · 指标域常量（与旧系统取值一一对应，不要改名）。"""

from typing import Final

# 旧系统固定 4 类标准指标类型（`index-library.service.ts:INDEX_TYPES`）。
# 数据里目前只出现 3 类，表单仍应允许选择「战略指标」。
INDEX_TYPES: Final = (
    "战略指标",
    "团队管理与个人成长指标",
    "财务指标",
    "业务指标",
)

CHANGE_CREATE: Final = "create"
CHANGE_UPDATE: Final = "update"
CHANGE_DELETE: Final = "delete"

STATUS_PENDING: Final = "pending"
STATUS_PENDING_OPS: Final = "pending_ops"
STATUS_PENDING_EMT: Final = "pending_emt"
STATUS_PENDING_COO: Final = "pending_coo"
STATUS_APPROVED: Final = "approved"
STATUS_REJECTED: Final = "rejected"

# 审批进行中的三个状态（待办 / 轮次判断共用）
CHANGE_ACTIVE_STATUSES: Final = (STATUS_PENDING_OPS, STATUS_PENDING_EMT, STATUS_PENDING_COO)

# 待确认指标库：库内状态 → 对外 4 态（pending/in_approval/approved/rejected）
PENDING_STATUS_MAP: Final[dict[str, str]] = {
    STATUS_PENDING: STATUS_PENDING,
    STATUS_PENDING_OPS: "in_approval",
    STATUS_PENDING_EMT: "in_approval",
    STATUS_PENDING_COO: "in_approval",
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
