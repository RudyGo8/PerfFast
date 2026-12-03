"""P2.5 统一审批与待办中心 · 常量。

待办中心只做**查询与展示**，不复制任何业务状态机：
- 业务表（合约 / 指标变更 / 得分评审）继续由各业务服务推进；
- 通用引擎（`biz_approval_*` / `biz_workflow_*`）继续由引擎推进；
- 本模块把两类数据投影成统一条目，审批动作仍走原业务接口或 P2.2 引擎接口。
"""

from typing import Final

# 待办中心独立权限：查看自己的待办/已办/发起/抄送，不代表可以审批。
PERM_INBOX_QUERY: Final = "module_perf:inbox:query"

KIND_TODO: Final = "todo"
KIND_DONE: Final = "done"
KIND_INITIATED: Final = "initiated"
KIND_CC: Final = "cc"
INBOX_KINDS: Final = (KIND_TODO, KIND_DONE, KIND_INITIATED, KIND_CC)

# 业务模块自维护审批状态、不写通用引擎，这些类型由业务适配器投影，引擎侧排除，
# 保证同一业务对象不会在统一列表里重复出现。
BUSINESS_OWNED_TYPES: Final = frozenset({"contract", "index_change", "review"})

# P2.2 Fix 与 P2.3 实时权限校验未完成前，不开放正式审批动作：
# 后端仍返回「当前可执行动作」供前端展示，但一律置为不可用，避免绕过原业务校验。
INBOX_ACTIONS_ENABLED: Final = False
ACTION_LOCK_REASON: Final = "审批动作待 P2.2 运行引擎整改与 P2.3 实时权限校验接入后开放"

# 抄送记录来自 P2.2 Outbox 的 `workflow.cc.sent` 事件（payload 内是收件人快照）。
# 事件量小且按主键倒序扫描，限制扫描窗口避免随历史增长无限放大。
CC_SCAN_LIMIT: Final = 1000
