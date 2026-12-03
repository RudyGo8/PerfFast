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

# 统一收件箱只读，流程处理走原业务入口。
INBOX_ACTIONS_ENABLED: Final = False
ACTION_LOCK_REASON: Final = "请前往原业务入口处理该流程"
