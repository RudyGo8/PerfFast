# PerfFast 需求一致性审计与迁移差异报告

> 审计对象：`/home/rudy/projects/20_Work/PerfFast`（分支 `main`，`VERSION`=0.1.0）
> 需求基线：`docs/business/搭建需求.pdf`（21 页，含 14 轮修改记录与权限矩阵）
> 审计日期：2026-11-30
> 证据口径：每条结论附 `文件:行号` 或 SQL/HTTP/pytest 实测；无证据者标 BLOCKED，不臆断。

---

## 0. 结论摘要

### 0.1 一句话结论

**PerfFast 已完成"高覆盖率的结构性实现"，但尚不具备进入正式业务验收的条件。**
28 张 `biz_*` 业务表**全部为 0 行**、8 个业务角色**未播种**、数据迁移**未启动**；
在此之上仍存在 **11 项 P0**：应用层 10 项（6 项权限/数据/计算错误 + 4 项核心业务流程断裂）＋ 数据层 1 项（ETL 默认参数开箱不可执行）。
另有 **6 处需求自相矛盾** 与 **13 项数据口径矛盾** 必须由业务方裁决后才能定论。

### 0.2 统计（依据 §4 需求追踪矩阵逐条计数）

> 下表由脚本对 §4 的 118 行矩阵逐行解析得出，非估算。

| 状态 | 数量 | 占比 |
| --- | --- | --- |
| PASS（已实现且验收通过） | 24 | 20.3% |
| IMPLEMENTED（有实现，未充分验证） | 22 | 18.6% |
| PARTIAL（部分实现） | 27 | 22.9% |
| FAILED（存在明确错误） | 24 | 20.3% |
| MISSING（未实现） | 18 | 15.3% |
| CONFLICT（业务规则冲突待确认） | 1 | 0.8% |
| BLOCKED（环境/数据限制无法验证） | 2 | 1.7% |
| **合计** | **118** | 100% |

> 验证通过（PASS）24 条；PARTIAL+FAILED+MISSING+CONFLICT 合计 **70 条 = 59.3% 的需求存在实现缺口**。
> PASS+IMPLEMENTED 合计 46 条 = 39.0%，但**禁止把 IMPLEMENTED 计入完成率**——它表示"代码在，但没有跑通过"。
> 另：§3.1 的 6 处需求内部矛盾属跨需求的裁决项，不落在单条矩阵行上，故未计入 CONFLICT=1。

### 0.3 问题统计

| 优先级 | 数量 | 依据 |
| --- | --- | --- |
| P0 | 11 | §5.1 应用层逐条编号 10 项 + §5.5.4 的数据层 ETL-1；RTM 中标记 P0 的需求行为 12 条，三者非一一对应 |
| P1 | 38 | §4 矩阵中标记 P1 的需求行（§5.2 按域归并展开） |
| P2 | 16 | §4 矩阵中标记 P2 的需求行（§5.3 归并展开） |
| P3 | 4 | §4 矩阵中标记 P3 的需求行 |
| 未定级 | 48 | PASS 类与无缺口的 IMPLEMENTED 类，不构成问题 |

> P1/P2/P3 的计数口径是**需求行**，而非问题条目：一个需求行可能对应多个问题（见 §5.2 分域明细），
> 因此问题条目总数大于 58。此处不自造总数，以可追溯的矩阵行为准。

### 0.4 具备 / 不具备验收条件

**不具备**，三条独立理由，任一成立即不可验收：

1. **无数据可验。** 计划 §12.4 自定的目标（`sys_user`=45、`sys_dept`=32、`biz_contract_target`=12、`biz_perf_summary`=30）实测为 3 / 1 / 0 / 0。ETL 从未执行，源库 `127.0.0.1:5435` 不存在。所有端到端链路（提交→四级审批→待签约→双签→我的合约；自评→初评→得分评审→述职→汇总）**一次都没有跑通过**。
2. **权限体系不可用。** 8 个业务角色未创建，`sys_role_menus` 仅 11 行对 242 个菜单；`module_perf:schedule:*`、`module_perf:feishu:sync`、`module_perf:role:query`、`module_perf:approval:*` 等权限码在菜单种子中根本不存在，**除超管外无人能访问对应页面**。
3. **存在会写入错误结果的 P0。** `recalculate` 会取用未完成的得分评审分并覆盖旧快照，模拟迁移后 **19/30 行最终系数发生变化**；一旦执行再 `archive`，错误系数被永久冻结。

---

## 1. 审计方法与证据边界

### 1.1 已复核的事实源

| 源 | 状态 | 用途 |
| --- | --- | --- |
| `docs/business/搭建需求.pdf` | 21 页全文提取（`pypdf`），17,418 字符 | 需求基线、14 轮修改合并、两张权限矩阵 |
| 妙搭数据库导出 `miaoda-db-backup-4gSuyyap.tar.gz` | 已解包至 `/tmp/audit/miaoda/`：`schema.ts`(53KB Drizzle schema)、`columns/indexes/constraints.json`、`data/*.jsonl` | 旧数据模型、旧数据实况、新旧对账 |
| PerfFast 代码 | 后端 `app/modules/perf/` 13,124 行 / 前端 29 个 `.vue` | 实现判定 |
| 运行态 | 后端 `127.0.0.1:8001` 实测起服务；pytest 69 passed/2 skipped；`ruff check --no-fix` **67 处告警** | 工程门禁 |
| 既有方案 | `docs/plans/perffast-migration-plan.md`(67KB)、`migration-task-board.md`(40KB) | 复用其已验证结论，仅修正与事实不符处 |

### 1.2 无法在本环境验证的边界（必须声明，否则结论失真）

1. ~~原始妙搭源码不存在~~ → **已补正（2026-11-30）**：源码实际位于 `/home/rudy/projects/20_Work/code`（NestJS `server/` + React `client/` + `shared/`，20,666 行 TS）。
   本报告中"妙搭实现"列在补正前依据 Drizzle `schema.ts`、真实数据与既有方案引用；补正后正由 3 个并行任务按源码逐条复核，复核结论见 §9。
   **源码为只读**，不参与任何修改。
2. **源库默认不可用。** ETL 硬编码 `postgresql+asyncpg://postgres:postgres@127.0.0.1:5435/miaoda_perf`，实测该端口无监听、容器实际在 5436 且无 `miaoda_perf` 库；P1 脚本默认目录 `/tmp/miaoda-audit/data` 也不存在。**按 README 开箱即不可执行。**
   本次审计已用导出文件重建临时源库 `audit_miaoda_src`（29 表 / 1192 行 / 0 键漂移），6 个脚本在指定该源后全部 dry-run 通过——证明"脚本逻辑可跑"，但**默认参数必须修正后才能用于生产**。
3. **业务表全空。** 见 §0.4。
4. **浏览器级验证缺失。** 无 playwright/chromium，前端渲染态（色块、冻结列、滚轮）未运行验证。
5. **AI 端到端双重阻断。** `OPENAI_API_KEY` 为占位符 `your_api_key`，`AI_HARNESS_ENABLE=False`。

### 1.3 既有文档与事实不符之处（需更正）

| 文档位置 | 声称 | 实测 |
| --- | --- | --- |
| 任务看板 §1 | P1 公共业务能力"进行中"，P1-10~P1-25 **已完成** | 代码确已写；但其验收项 P1-A1~P1-I3 **全部"待开始"**，未执行 |
| 任务看板 P1-13 | "数据范围解析器实现 + **8 角色种子** 已完成" | `sys_role` **仅 3 行**（SUPER_ADMIN/ADMIN/USER），8 个业务角色不存在；`scope.py` 也缺 EMT 分支 |
| 任务看板 P1-18 | "飞书身份映射 `feishu_open_id` 绑定… `org/identity.py` **已完成**" | **该文件不存在**；`sys_user` **无 feishu_open_id 列** |
| 任务看板 P1-I2 | "后端 lint/type 零错误" | `ruff check --no-fix` → **67 errors** |
| 任务看板 D10 / 方案 §6.4 G1 | 要求**新建** `biz_strategy_support` 并实现读写 | 需求（一）4 明确要求**删除**【战略执行支撑度】；代码反而实现了它（`strategy_controller.py:90-112`，实测 `GET` 200） |
| 方案 §12.4 | 验收标准 45 用户/32 部门/12 目标/30 汇总 | 实测 3/1/0/0 |

---

## 2. 权限矩阵（合并两处需求来源，冲突显式标注）

需求文档给出两张角色×页面矩阵：**表A** = §四(十一)5（第 12–13 页），**表B** = §五.3 各页面详细权限管控（第 16–21 页）。
两表在 4 处直接冲突，**不得由实现方择一**。

角色：①部门-被考核人 ②编辑者 ③分管EMT ④COO ⑤CEO ⑥总裁办运营 ⑦数据提供人（⑧总裁办单纯被考核人＝(十四)1 新增，两表均无此列，权限未定义）

| 页面 | 来源 | ①被考核人 | ②编辑者 | ③分管EMT | ④COO | ⑤CEO | ⑥总裁办运营 | ⑦数据提供人 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 指标变更审批 | A | 仅自己提交 | 自己+授权 | 自己分管人员 | 全部 | 全部 | 全部 | 无 |
| | B | — | — | — | — | — | — | — |
| 经营合约目标制定 | A | 仅本部门 | 授权本部门 | 无 | 无 | 无 | 全部 | 无 |
| | B | 可见(本人一条) | 可见 | 可见(自己下属) | 可见(收敛一条) | 可见(收敛一条) | 可见(收敛一条) | 不可见 |
| 经营合约审批 | A | 仅自己提交 | 自己+授权 | 自己分管人员 | 全部 | 全部 | 全部 | 无 |
| | B | 可见 | 可见 | 审批环节可编辑 | 审批环节可编辑 | 审批环节可编辑 | 审批环节可编辑 | 不可见 |
| 总表 | A | 无 | 无 | 自己分管人员 | 全部 | 全部 | 全部 | 无 |
| | B | 不可见 | 不可见 | 可见(自己下属) | 可见 | 可见 | 可见 | 不可见 |
| **我的合约** | A | 仅本部门 | **无** | **自己分管部门** | 无 | 无 | 无 | 无 |
| | B | 可见 | **可见** | **不可见** | 不可见 | 不可见 | 不可见 | 不可见 |
| 待签约 | A | 仅本部门 | 无 | 自己分管部门 | 全部 | 全部 | 全部 | 无 |
| | B | 可见 | 不可见 | 可见(自己下属) | 可见 | 可见 | 可见 | 不可见 |
| 指标自评 | A | 仅本部门 | 授权本部门 | 自己分管部门 | 全部 | 全部 | 全部 | 无 |
| | B | 可见 | 可见 | 可见(自己下属) | 可见(收敛) | 可见(收敛) | 可见(收敛) | 不可见 |
| **指标初评** | A | 仅自己提交 | 无 | **自己分管人员** | 全部 | 全部 | 全部 | 无 |
| | B | **不可见** | **不可见** | **不可见** | **不可见** | **不可见** | **可见** | 不可见 |
| **得分评审** | A | 仅自己提交 | 无 | **自己分管人员** | 全部 | 全部 | 全部 | 无 |
| | B | 不可见 | 不可见 | 不可见(但审批环节可编辑) | 不可见(但审批环节可编辑) | 可见 | 可见 | 不可见 |
| 考核排期 | A | 全部 | 全部 | 全部 | 全部 | 全部 | 全部 | 全部 |
| | B | 可见 | 可见 | 可见 | 可见 | 可见 | 可编辑 | 不可见 |
| 数据合集 | A | 负责人=本人 | （抽取残缺） | 负责人=本人 | 负责人=本人 | 全部 | 全部 | 负责人=本人 |
| | B | 可见 | 可见 | 可见 | 可见 | 可见 | 可编辑 | 可编辑(仅本人负责行) |
| 季度跟踪 | A | 负责人或承接部门=本人 | 同上(授权) | 全部 | 全部 | 全部 | 全部 | 无 |
| 战略地图 | — | 所有角色可查看不可编辑 | | | | | | |

### 2.1 冲突清单（须业务裁决）

| # | 冲突 | 表A | 表B | 影响 |
| --- | --- | --- | --- | --- |
| C1 | 我的合约 · 编辑者 | 无权限 | 可见 | 编辑者能否看到合约 |
| C2 | 我的合约 · 分管EMT | 自己分管部门 | 不可见 | EMT 能否看下属合约 |
| C3 | 指标初评 · 分管EMT | 自己分管人员 | 不可见 | EMT 能否看初评 |
| C4 | 得分评审 · 分管EMT | 自己分管人员 | 页面不可见但审批环节可编辑 | 自相矛盾 |
| C5 | 数据合集 · 表A 该行 | 列数与内容无法解析 | 表B 清晰 | 以表B为准需确认 |
| C6 | 总裁办单纯被考核人 | 无此列 | 无此列 | 角色新增但权限未定义 |

### 2.2 实现现状（对矩阵的偏离）

| # | 偏离 | 证据 | 级别 |
| --- | --- | --- | --- |
| M1 | **5 个合约页共用同一权限码与同一数据范围**，未按页差异化 → ①部门负责人在总表可见(应不可见)；②COO/CEO/运营在我的合约看到全部(应不可见)；③EMT scope=[] 在总表/待签约全不可见(应见下属) | `sys_menu.json`（5 页同 `module_perf:contract:query`）、`org/scope.py:46-85`、`contract_service.py:185-200,806-820` | **P0** |
| M2 | **`scope.py` 无 EMT 分支**：仅 `dept_head`/`editor` 两个分支 + `FULL_SCOPE_ROLES`(不含 EMT)；纯 EMT 用户解析出 `[]` | `org/scope.py:60-91`、`constants.py:27,38` | **P0** |
| M3 | 季度跟踪 `editable = scope is None or ...`，而 `scope=None` 正好是 admin/ops/COO/CEO → 这四类可编辑任意行（应只可查看） | `strategy_service.py:330-332` | P1 |
| M4 | 季度跟踪未传 `module` → 任意模块的编辑者授权都能改季度跟踪（越权） | `strategy_service.py:296,373`、`constants.py:71` | P1 |
| M5 | `get_score_review` 只校验角色、**不校验部门范围** → 任一 dept_head 可按 ID 读任意部门得分评审（IDOR） | `review/service.py:915-931` vs 列表有 scope `:881-884` | **P0** |
| M6 | **身份切换机制完全不存在**（零控件、零接口），§五.1 的"默认非管理员身份、主动切换才获权"未实现 | 全仓 grep 0 命中；`constants.py:151` 仅审计常量无生产者 | P1 |
| M7 | 字段权限 hidden/read/edit **未在服务端裁剪**：`biz_field_permission` 有表有配置页，但业务读路径未见裁剪调用 | 见 §5 A4 结论（代理审计） | P1 |
| M8 | 管理员身份要求未落实；`_admin_override` 含 `president_office_ops` → 同一运营可连续通过 EMT 与 COO 两阶段，双人审批失效 | `review/service.py:317-319,1007-1024` | P1 |

---

### 2.3 权威权限矩阵（源码实测，2026-11-30 补正）

> 真源：`shared/api.interface.ts:648-833`（27 页 × visibleRoles/dataScope），消费于 `permission.service.ts:127-145`，合约侧另有一份独立复刻 `contracts.service.ts:1739-1767`。
> 本节**取代** §2 上方由需求文档合并出的矩阵，作为修复依据。§2.1 的 6 处需求冲突仍成立（它们是"需求该是什么"的问题；本节是"旧系统实际是什么"）。

图例：`✗`=角色不可见；`—`=可见但未配 dataScope；`ALL`=all。
角色：dh=部门-被考核人 ed=编辑者 emt=分管EMT coo/ceo ops=总裁办运营 sa=系统管理员 dp=数据提供人

| # | pageKey | dh | ed | emt | coo | ceo | ops | sa | dp |
|---|---|---|---|---|---|---|---|---|---|
| 1 | dashboard | — | — | — | — | — | — | ✗ | — |
| 2 | strategy-dashboard | — | — | — | — | — | — | ✗ | — |
| 3 | strategy-map | — | — | — | — | — | — | ✗ | — |
| 4 | index-library | — | — | — | — | — | — | ✗ | — |
| 5 | index-management | — | — | — | — | — | — | ✗ | — |
| 6 | index-change-approval | self_submitted | self_and_authorized_submitted | subordinate_submitted | ALL | ALL | ALL | ✗ | ✗ |
| 7 | pending-index-library | ✗ | ✗ | ✗ | ✗ | ✗ | ALL | — | ✗ |
| 8 | contract-target | self_dept | self_and_authorized_dept | ✗ | ✗ | ✗ | ALL | — | ✗ |
| 9 | contract-approval | self_submitted | self_and_authorized_submitted | subordinate_submitted | ALL | ALL | ALL | — | ✗ |
| 10 | contract-summary | ✗ | ✗ | subordinate_dept | ALL | ALL | ALL | — | ✗ |
| 11 | my-contract | self_dept | self_and_authorized_dept | subordinate_dept | ALL | ALL | ALL | — | ✗ |
| 12 | pending-sign | self_dept | ✗ | subordinate_dept | ALL | ALL | ALL | — | ✗ |
| 13 | self-evaluation | self_dept | self_and_authorized_dept | subordinate_dept | ALL | ALL | ALL | — | ✗ |
| 14 | initial-review | self_submitted | ✗ | subordinate_submitted | ALL | ALL | ALL | — | ✗ |
| 15 | score-review | self_submitted | ✗ | subordinate_submitted | ALL | ALL | ALL | — | ✗ |
| 16 | presentation-score | — | — | — | — | — | — | — | — |
| 17 | perf-summary | ✗ | ✗ | ✗ | ALL | ALL | ALL | — | ✗ |
| 18 | cross-review | — | — | — | — | — | — | ✗ | — |
| 19 | assessment-schedule | — | — | — | — | — | — | — | — |
| 20 | data-collection | self_responsible | self_responsible | self_responsible | ALL | ALL | ALL | — | self_responsible |
| 21 | quarterly-tracking | self_responsible_or_dept | self_responsible_or_authorized_dept | ALL | ALL | ALL | ALL | — | ✗ |
| 22 | strategy-support | ✗ | ✗ | ✗ | — | — | — | — | ✗ |
| 23 | org-management | ✗ | ✗ | ✗ | ✗ | ✗ | — | — | ✗ |
| 24 | editor-auth | — | ✗ | ✗ | ✗ | ✗ | — | — | ✗ |
| 25 | audit-center | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | — | ✗ |
| 26 | user-role-mgmt | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | — | ✗ |
| 27 | field-permission | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | — | ✗ |

**矩阵本身看不出的四个实现事实（修复时必须一并考虑）**：

1. **`dataScope: {}` 不等于 all**：`permission.service.ts:138` 仅在 `!config.dataScope` 时返回 all；`{}` 为 truthy → 落到 `:144 return 'none'`。这些页能用是因为**服务层根本没调 `getDataScope`**（`perf-summary`/`index-library`/`pending-index-library` 无范围过滤）。
2. **`system_admin` 在 20 个带 dataScope 的页面没有 key → 解析为 `none`**：`review.service.ts:1120-1132` 因此给"未切换身份的管理员"返回**空列表**；`index-change-approval.service.ts:46-49` 同病，且 `:99-101` 对未识别 scope **一律不过滤（全放行）**。
3. **`getUserRoles` 无 `orderBy`**（`permission.service.ts:38-41`），`getDataScope:140-143` 取"第一个命中" → **多角色用户（dh+emt+coo）scope 不确定**。
4. **合约侧 6 个部门型 scope 只塌缩为 3 个部门集合**（head / head∪authorized / EMT）：`self_submitted` 与 `self_dept` 相同、`subordinate_submitted` 与 `subordinate_dept` 相同。故"合约 5 页共用 scope"的真实代价主要在**角色可见性**与**谁拿 all**，不在部门集合。

### 2.4 权限层修复口径（按上表）

| 修复项 | 正确口径 |
| --- | --- |
| pageKey 选择 | **由服务端按 endpoint 决定**，不接受客户端传入（妙搭让客户端传 pageKey 本身是弱点，勿复刻） |
| EMT 部门集合 | 妙搭 = `contracts.emt_open_id` 关联的 `dept_id`；PerfFast 现用 `biz_user_role_dept`。两者差一个数量级，**须先定源**（见 §3.2 Q1、§9.4） |
| 管理员 | 妙搭服务端不强制切换身份（`isAdminMode` 仅前端菜单用）→ PerfFast 不必复刻"服务端强制切换"，但**需求 §五.1 明确要求**，属需求与旧实现冲突，须业务裁决 |
| 字段权限 | 妙搭读路径同样不裁剪（`isFieldVisible` 全仓 0 调用）→ PerfFast 缺失属**保平**；真正要对齐的只有 2 条写路径（合约 targets、数据需求填报段） |
| 编制授权 | PerfFast 同时管读写且带 module，**优于妙搭**；勿回退 |

---

## 3. 需求冲突与待业务确认

### 3.1 需求内部自相矛盾（6 处，必须先裁决）

| # | 冲突 | 说法 A | 说法 B | 说法 C | 建议裁决点 |
| --- | --- | --- | --- | --- | --- |
| **Q1** | 签约甲方 | （一）8：统一展示为**于锋** | §五.2：不是于锋，是**分管EMT** | （十一）6：**必须分开**，经营体甲方≠分管EMT | 谁是甲方？经营体是否特例？ |
| **Q2** | 战略指标权重 | （二）4：权重与赋分上限**既定**（不可调） | （十二）2：战略指标**须占权重**、四类合计 100% | — | 既定值是多少？锁 0 还是可填？ |
| **Q3** | 战略指标年度目标值 | （一）e：同步创建、不可编辑 | （十一）1(1)：须展示"年度目标值" | 源表 `strategy_l2.annual_target` 存在但未同步 | 目标值从哪来？谁来填？ |
| **Q4** | 指标库按钮集 | （十一）2：取消新增，只留编辑/删除 | （十二）1：**恢复**新增按钮 | 实现：**两个都没有**（只有详情） | 确认三按钮 |
| **Q5** | 指标新建入口位置 | （九）1：不要手工新建，放到指标库弹窗 | （十一）1(2)：加"新增目标"空白行按钮 | （十一）1(3)：取消弹窗内新建 | 入口唯一化 |
| **Q6** | 战略执行支撑度 | （一）4：**删除** | 任务看板 D10 / 方案 §6.4 G1：**新建** | 实现：已建表+2 接口 | 删还是留？ |

### 3.2 旧数据口径矛盾（计算类，必须先裁决再迁移）

| # | 矛盾 | 数值 | 后果 |
| --- | --- | --- | --- |
| Q7 | 同一部门（3015实验室）三个分数互斥 | `score_reviews.final_score`=**72**；其指标明细按 `/100`=**38.00**、按归一化=**54.29**；`perf_summary.contract_final_score`=**85** | 迁移无法同时保真，必须指定权威值 |
| Q8 | 是否允许"不经指标明细直接录总分" | 72 显然是 EMT 手工整数总分 | 若允许，需保留手工覆盖字段；若不允许，72 应被废弃 |
| Q9 | 旧 `perf_summary` 30 行是种子数据 | `_created_by` 同一验收账号、`_created_at` 全同、四输入分各只有一种取值 | **不能作为"新旧一致性"验收基线** |
| Q10 | PBC 分档 ceil vs floor | 方案 §9.4 写 `ceil(n*0.1)`；代码与旧数据是 `floor`（n=19 只 1 个 A） | 以旧数据为准（floor）；方案文档需更正 |
| Q11 | 封顶上限 1.15 vs 1.2/1.3 | 方案与模型注释 1.0~1.15；代码 `_cap_limit` 经营体 1.3 / 有战略 1.2 / 其他 1.1 | 旧数据最大 1.15 且恰好=1.03+0.12，无法反证 |
| Q12 | 拉平系数是否 clamp | 方案 1.0~1.03；代码无 clamp，模拟值 0.9105 | 是否允许 <1.0 |
| Q13 | 综合得分权重 | 代码 0.6/0.2/0.1/0.1，**不在需求与方案中**；旧数据方程组欠定无法验证 | 需业务给出口径 |
| Q14 | 述职与得分评审先后 | 方案 §2.5：得分评审→述职；旧 `schedule` 第 5 阶段：述职→得分评审 | 两者相反，当前系统不强制顺序 |
| Q15 | 述职三维上限 150 但汇总按 20/10/10 当 0-100 用 | 可致综合分 >100 | 上限与权重需对齐 |
| Q16 | 跨部门互评是否有计算规则 | 模板权重 30/30/20/20 已定义但从未使用；需求只列了页面名 | 是否进汇总？ |
| Q17 | 测试数据隔离口径自相矛盾 | 方案 §7.8 要求"测试/演示数据不进生产库"；§12.4 又要求 `sys_dept=32`（含 `E2E测试部门`、`测试部门-API验证` 两个测试部门） | 以哪个为准？现有 2 个测试部门迁还是不迁 |
| Q18 | `cross_reviews` 2 行是否迁移 | 2 行 comment 均为"自动化测试提交/E2E测试提交"；方案 §7.3 写保留 2，ETL 默认排除为 0 | 迁 0 还是 2 |
| Q19 | `sys_user_roles` 目标行数 | 方案 §7.2 写 61；实测 61 个去重 (user,role) 中 2 个属测试账号 → 生产口径 **59** | 确认 59 |

---

## 4. 需求追踪矩阵（RTM）

> 状态：PASS / IMPLEMENTED / PARTIAL / FAILED / MISSING / CONFLICT / BLOCKED
> 「妙搭实现」受 §1.2 限制：源码缺失，"旧库/方案"表示依据 Drizzle schema 与既有方案引用，非直接复核。
> 详细证据见 §5 问题清单；此处给结论。

### 4.1 战略管理（10 条）

| 编号 | 最终需求 | 妙搭实现 | PerfFast 实现 | 代码证据 | 测试证据 | 状态 | 优先级 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| STR-01 | 战略→一级→二级三级树 | 有独立三表 | 三表 + 树查询 | `strategy_service.py:235-275` | 读接口 200，空数据 | IMPLEMENTED | — |
| STR-02 | 外部战略系统定时同步 | 旧库有数据 | **仅一次性 ETL 脚本**，无 API/job/webhook | `scripts/etl_p2_strategy.py`；`apscheduler_jobs`=0 行 | 无 | MISSING | P1 |
| STR-03 | 战略地图树形 + 4 切片器 | 仅基础筛选 | 树/缩放/平移/自动换行有；**4 切片器在仪表盘，地图没有** | `map/index.vue:29-62` vs `dashboard/index.vue:44-131` | 未运行 | FAILED | P1 |
| STR-04 | 全部战略分支 + 等宽不等高自动换行 | 只显示一条分支 | `buildLayoutNode/measureLines` 实现等宽不等高、分级字号、行数上限 | `map/index.vue:505-518` | 未运行 | IMPLEMENTED | — |
| STR-05 | 战略仪表盘面向管理者 | — | 有独立看板页 | `dashboard/index.vue` | 未运行 | IMPLEMENTED | — |
| STR-06 | 关键风险预警 | 有风险字段 | 战略风险=下属 L1 最高严重度；L2 无进度/风险 | `strategy_service.py:84-89,235-275` | 未运行 | IMPLEMENTED | — |
| STR-07 | 季度跟踪可填 季度目标/达成/进度/风险 | 缺编辑按钮 | 4 列可编辑 textarea + 脏行追踪 + 批量保存 | `tracking/index.vue:97-145` | 未运行 | IMPLEMENTED | — |
| STR-08 | 季度跟踪横滚/列宽/多行换行 | 无横滚 | 横滚✅、4 列多行✅；**3 列仍单行截断**、无冻结列 | `tracking/index.vue:255-352` | 未运行 | PARTIAL | P2 |
| STR-09 | 战略执行支撑度 | 有 | **需求要求删除，实现已建表+2 接口** | `strategy_controller.py:90-112` | `GET /perf/strategy/support/list` 实测 **200** | CONFLICT | P1 |
| STR-10 | 二级策略同步到目标制定、不可编辑 | 有 | 只读锁定✅；带入仅前端内存态，且依赖脏 `dept_name` 精确匹配 | `contract_service.py:641-647`、`target/index.vue:942-970` | 未运行 | PARTIAL | P1 |

### 4.2 指标管理（15 条）

| 编号 | 最终需求 | 妙搭实现 | PerfFast 实现 | 代码证据 | 测试证据 | 状态 | 优先级 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| IDX-01 | 指标库；战略指标不需创建 | 有 161 行 | 表/接口/页面齐全，**但库为 0 行** | `index/library/index.vue`、DB 实测 | 空 | IMPLEMENTED | — |
| IDX-02 | AI 按部门/业务类型沉淀公司级指标库 | 旧库是其产物 | **无任何派生工具/prompt/脚本** | `etl_p2_index.py` 仅 1:1 搬运 | 无 | MISSING | P1 |
| IDX-03 | 依据历史两半年数据梳理首版指标库 | 已产出 161 行 | 仅 ETL 搬运，未执行 | `etl_p2_index.py:57 EXPECTED_LIBRARY=161` | DB 0 行 | BLOCKED | — |
| IDX-04 | 指标类型严格四类；目标制定不生成战略指标 | — | 手动行类型下拉**含"战略指标"**；后端 `index_type` 无枚举校验 | `target/index.vue:647`、`contract_schema.py:73`、DB `String(50)` | 未运行 | FAILED | P1 |
| IDX-05 | 指标库/AI 来源的 名称+衡量维度 锁定 | 有 | 前端 LOCK_MATRIX + 服务端 `_assert_target_mutable` 双层 | `target/index.vue:724-736`、`contract_service.py:640-660` | 未运行 | PASS | — |
| IDX-06 | 新增指标三轮审批（运营→EMT→COO），否决必填原因 | 卡在 EMT | `ROUND_ROLE` + 逐轮角色校验 + 驳回必填 reason | `index/constants.py:38-48`、`change_service.py:151-195` | 未运行 | IMPLEMENTED | — |
| IDX-07 | 取消指标库弹窗内的新建按钮 | — | 弹窗确无新建按钮 | `target/index.vue:467-545` | — | PASS | — |
| IDX-08 | 指标库支持 新增/编辑/删除 且都走审批 | 有 | 后端三按钮齐全（生成 create/update/delete 审批单） | `library_service.py:116-204` | 未运行 | IMPLEMENTED | — |
| IDX-09 | 恢复新增按钮 + 指标创建人字段 | — | **前端只有「详情」，无任何三按钮**；创建人字段已实现 | `library/index.vue:352-360,324-329` | — | FAILED | P1 |
| IDX-10 | 待确认指标库：合约审批通过后自动沉淀 | — | **完全未打通**：合约审批通过不写 `biz_index_change` | `contract_service.py:394-440`、`pending_service.py:106-121` | 无 | MISSING | P1 |
| IDX-11 | 收录→变更审批一轮→入库并移出候选 | — | 一轮审批✅；但通过后候选行仍留库（未删除） | `pending_service.py:167-169`、`change_service.py:299-328` | 未运行 | PARTIAL | P2 |
| IDX-12 | 指标管理页 + 三按钮 + 同审批流 | — | 完整实现 | `management/index.vue:216-247` | 未运行 | IMPLEMENTED | — |
| IDX-13 | 指标变更审批按角色可见 | — | 由 scope 提供，但同 §2 M1 缺陷 | `scope.py` | 未运行 | PARTIAL | P1 |
| IDX-14 | 审批通过不得在库中重复建两条 | 会建两条 | `with_for_update` + `(name,status=0)` 查重 | `change_service.py:245-254,330-336` | 单测未覆盖 | IMPLEMENTED | — |
| IDX-15 | 创建新指标须填【创建新指标原因】 | — | **无该字段** | `index/schema.py:56-68` | — | MISSING | P3 |

### 4.3 经营合约制定（16 条）

| 编号 | 最终需求 | 妙搭实现 | PerfFast 实现 | 代码证据 | 测试证据 | 状态 | 优先级 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CON-01 | 目标制定页 7 字段 | 有 | 字段齐全 | `target/index.vue:221-395` | — | PASS | — |
| CON-02 | 赋分上限由初审填、默认 100 | — | 新增固定 100，目标页保存忽略入参，仅初审可改 | `contract_service.py:152,554,649-668,706-711` | 未运行 | PASS | — |
| CON-03 | 审批意见由审核人填 | — | `improvement_note` 仅初审可写 | `contract_service.py:726-727` | — | PASS | — |
| CON-04 | AI 生成按钮（部门+指标库） | 有但覆盖 | **按钮 disabled，后端显式拒绝** | `target/index.vue:60-66`、`contract_service.py:548,601` | `grep modules.ai` in perf = 0 | MISSING | P1 |
| CON-05 | AI 为增量去重、不得覆盖 | 会覆盖 | 无实现；且 `_sync_targets` 是整表替换，易复现覆盖 | `contract_service.py:508-540` | 无 | MISSING | P1 |
| CON-06 | 5 态目标状态标识 | 有 | 只有 7 态 `approval_status`；无"已签约"；i18n 无"制定中/未审核通过/审核通过" | `target/index.vue:645-654,19` | — | FAILED | P1 |
| CON-07 | 提交后顶部应显示"待初审" | 显示错误 | 提交后为 `pending_review`（语义等价） | `contract_service.py:360-390` | — | PASS | — |
| CON-08 | 发起审批确认提示（指定文案） | — | 有确认，文案不同 | `zh.json contractTarget.submitConfirm` | — | PARTIAL | P3 |
| CON-09 | 部门/负责人/分管EMT 身份识别 + 人员字段 | 有串码问题 | 部门✅、乙方取画像负责人(只读文本)；**EMT 只读文本** | `target/index.vue:112-123`、`contract_service.py:482-506` | — | PARTIAL | P1 |
| CON-10 | 分管EMT 默认直属上级且可改选、人员单选 | 有 | **不可选不可改**；部门画像无 emt 列 | `org/model.py:53-61` | — | FAILED | P1 |
| CON-11 | 战略指标自动承接、不可编辑、色块区分 | 有遗漏 | 只读✅；带入靠前端内存态；色块可能被 EP 样式覆盖 | `target/index.vue:942-970,811-813` | 未验证 | PARTIAL | P1 |
| CON-12 | 战略指标权重参与计算 | — | **前端锁 locked、toStrategyRow 强制 "0"、后端 Decimal("0")** | `target/index.vue:791,952-961`、`contract_service.py:581` | — | FAILED | **P0** |
| CON-13 | 四类合计权重=100% 才能提交 | 未强制 | 三道服务端闸：保存/提交/初审通过 | `contract_service.py:676-691,376,410,738` | 单测未覆盖 | IMPLEMENTED | — |
| CON-14 | 页面横向拖动条 | 无 | 宽表 + 横滚（未运行验证） | `target/index.vue` | 未验证 | IMPLEMENTED | — |
| CON-15 | 四条指标后加 4 列审批意见 | 未体现 | **完全不存在**；zh.json 四词条各 0 命中 | `target/index.vue:221-395`、`contract/model.py:118` | — | MISSING | **P0** |
| CON-16 | 顶部展示驳回意见 | 无 | 有驳回原因回显 | `target/index.vue` | — | IMPLEMENTED | — |

### 4.4 经营合约审批与签约（20 条）

| 编号 | 最终需求 | 妙搭实现 | PerfFast 实现 | 代码证据 | 测试证据 | 状态 | 优先级 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| APR-01 | 审批列表横向、一人一条 | 有 | 左卡片列表 + 右主从详情；非横向表格 | `approval/index.vue:105-165` | — | PARTIAL | P2 |
| APR-02 | 列表字段：负责人/分管EMT/提交时间/提交次数/状态 | 有 | 缺 负责人、分管EMT、提交时间 | `approval/index.vue:105-140` | — | PARTIAL | P2 |
| APR-03 | 查看详情用抽屉、2/3 宽、点蒙版自动保存 | 有 | **无抽屉**，改内联分栏 | `approval/index.vue:189` | — | FAILED | P2 |
| APR-04 | 抽屉内逐条 + 每行评审意见 | 有 | 调整表有逐行 note | `approval/index.vue:321-345` | — | IMPLEMENTED | — |
| APR-05 | 通过/驳回二次确认 | 无 | 通过有 confirm，**驳回无** | `approval/index.vue:668-681` vs `:706-731` | — | FAILED | P1 |
| APR-06 | 四级线性审批，通过即入下一级 | 卡住 | `NODE_NEXT_STATUS` 逐级推进 | `contract_service.py:103-127,394-423` | — | PASS | — |
| APR-07 | **审批阶段 + 审批状态 双字段** | 单字段 | **只有一个 7 态字段**，界面看不到"初审通过" | `contract/model.py:50`、`contract_schema.py:211` | — | FAILED | P1 |
| APR-08 | 任一驳回→审批不通过 | 停留原阶段 | 任意 pending_* → `rejected` + reason | `contract_service.py:425-440` | — | PASS | — |
| APR-09 | 重提→初审中且提交次数+1 | — | `submit` 从 rejected 进 pending_review + `submit_count+1` | `contract_service.py:360-390,384` | — | PASS | — |
| APR-10 | 初审可调权重 + 赋分上限 + 改善意见 | 部分 | 三者都有 | `contract_service.py:706-711,725-727` | — | PASS | — |
| APR-11 | **战略指标权重/赋分上限 审批中不可调** | — | 调整表对**所有行**无条件下发输入框 | `approval/index.vue:321-345` | — | FAILED | P1 |
| APR-12 | 四轮通过自动进【待签约】 | **反复失败** | **CEO 通过同事务同时置 `sign_status=sign_initiated`** → 待签约立即出现，避开旧缺陷 | `contract_service.py:412-414,210-225` | 未运行 | IMPLEMENTED | — |
| APR-13 | 并发双击只生效一次 | 无 | CAS `UPDATE ... WHERE status=:from` + `rowcount!=1→409` | `contract_service.py:743-764` | 未运行 | PASS | — |
| APR-14 | 审批提醒/待办 | 有提醒 | **无任何通知**；且审批不写 `biz_approval_instance` → 工作台待办**恒 0** | `dashboard_service.py:285-305`；`ApprovalInstanceModel(` 全仓仅 `engine.py:196` 构造 | grep 复核 | FAILED | **P0** |
| SIG-01 | 待签约字段 4 列 | 有 | 缺独立"当前节点"列 | `pending-sign/index.vue:172-229` | — | PARTIAL | P3 |
| SIG-02 | 查看详情 + 确认签署 + 抽屉内签约 | 无签约按钮 | **完全没有详情入口**，只有签署按钮 | `pending-sign/index.vue:143-159` | — | MISSING | P1 |
| SIG-03 | 先乙方后甲方 | 有 | 状态机强制顺序 + 身份到人 | `contract_service.py:444-478` | — | PASS | — |
| SIG-04 | 双方签约后进我的合约、只读 | **曾丢失** | `my()` 无状态过滤，含签约中+已签；详情只读 | `contract_service.py:185-200`、`my/index.vue:76-177` | — | IMPLEMENTED | — |
| SIG-05 | 总表 5 态制定状态 + 签约状态 | — | 用 7 态 `approval_status`；**无查看详情** | `summary/index.vue:216-284` | — | FAILED | P1 |
| SIG-06 | 签署防重复提交 | — | **无 loading 标志**，双击可发两次 | `pending-sign/index.vue:253-278` | — | PARTIAL | P2 |

### 4.5 经营合约评价（21 条）

| 编号 | 最终需求 | 妙搭实现 | PerfFast 实现 | 代码证据 | 测试证据 | 状态 | 优先级 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| REV-01 | 自评页顶部显示考核期间，罗列已通过审批目标 | 有 | 有 | `self/index.vue` | 未运行 | IMPLEMENTED | — |
| REV-02 | 四类目标完成情况+进度可编辑 | 有 | 有；7 档固定单选（前后端 Literal 对齐） | `self/index.vue:176-190,255-270`、`schema.py:13-24` | `test_review_calc.py` 26 passed | PASS | — |
| REV-03 | 发起评审后=评审中且锁定 | 未锁 | 锁定✅；**状态只写 `submitted`**，`reviewing` 从不写入 | `service.py:630,91-99` | 26 passed | PARTIAL | P2 |
| REV-04 | 初评按人收敛一条，列为 部门/负责人/提交时间/提交次数 | 有 | 有分组；**缺负责人、提交次数** | `schema.py:160-169`、`initial/index.vue:63-98` | — | PARTIAL | P2 |
| REV-05 | 初评抽屉展示 8 字段 | 有 | 缺 指标类型/衡量维度/目标值/赋分上限 | `schema.py:152-169`、`initial/index.vue:160-240` | — | PARTIAL | P1 |
| REV-06 | 初审情况说明（非必填）+ 单项得分 | 有 | 有；但**无逐项 note**，只有一个部门级 reason | `schema.py:138-143` | — | PARTIAL | P2 |
| REV-07 | 加权得分 + 总分 | 有 | `calculate_weighted_score` 实现 | `service.py:178-185` | 26 passed | PASS | — |
| REV-08 | 初评通过/不通过 + 二次确认 | 无 | 有 confirm | `initial/index.vue:262-280` | — | PASS | — |
| REV-09 | 初审通过后从待初审消失 | **未消失** | 列表只查 `submitted`，通过置 `approved` | `service.py:675,777` | 未运行 | PASS | — |
| REV-10 | 初评加 3 列意见 | 无 | **无** | `initial/index.vue:154-232` | — | MISSING | P1 |
| REV-11 | 得分评审两次（EMT→COO），均可校正，含总体校正+原因必填 | 有 | 阶段推进✅；**总体校正原因不强制** | `schema.py:183-187`、`service.py:970-982` | — | PARTIAL | P1 |
| REV-12 | 分数 2 位小数 | 整数 | 后端 Decimal ROUND_HALF_UP ✅；前端 `toFixed` 有 0.01 偏差 | `service.py:161-163`、`score/index.vue:497-530` | 26 passed | PARTIAL | P2 |
| REV-13 | 最终分联动并显示"80+2" | 无联动 | 6 行拆解等价展示，非字面连写 | `score/index.vue:283-320` | — | PARTIAL | P2 |
| REV-14 | 评审通过后阶段推进 | 不推进 | emt→coo→finalized | `service.py:1007-1024` | 26 passed | PASS | — |
| REV-15 | 全通过后自评显示"已完成评审" | — | **`finalized` 自评状态从不写入** | `service.py:1019-1020` | — | FAILED | P2 |
| REV-16 | 任一轮驳回后可回自评重发并再次推进 | 卡初审 | **得分评审驳回不写 SelfEval** → 自评保持 approved 不可编辑，链路断 | `service.py:1042-1072`、`schema.py:26-27` | — | FAILED | **P0** |
| REV-17 | 驳回意见体现具体驳回人 | 一律"初审驳回意见" | 自评页只显示"驳回原因"，**不显示是谁驳回**；逐项意见缺失 | `self/index.vue:291-295`、`service.py:844-846` | — | PARTIAL | P2 |
| REV-18 | 述职打分（去极值） | 有 | 去极值实现（≤2 均值/≥3 去一高一低）；三维等权 1/3 | `service.py:166-175,1114` | 9 条 passed | IMPLEMENTED | — |
| REV-19 | 跨部门互评 | 2 行测试数据 | 只存四维等级，**无计算、不进汇总**；允许只交 1 维、可评自己部门、并发撞唯一约束未捕获 | `service.py:1254-1310`、`schema.py:349-355` | — | MISSING | P2 |
| REV-20 | 绩效汇总/校准/归档 + A/B+/B 分档 | 有 30 行 | 计算链完整，对旧 30 行**逐值吻合**；但 rank/PBC 同分由输入顺序决定 | `service.py:1463-1475,1479,1579-1582` | `/tmp/audit/calc/compare.py` 0 mismatch | IMPLEMENTED | — |
| REV-21 | 半年维度周期 | `26H1` | 有 `biz_period`；但 `_get_period` 不校验 status/is_current | `service.py:363-373` | — | PARTIAL | P3 |

### 4.6 运营管理与工作台（12 条）

| 编号 | 最终需求 | 妙搭实现 | PerfFast 实现 | 代码证据 | 测试证据 | 状态 | 优先级 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OPS-01 | 考核排期：运营可编辑所有字段 + 拖动排序 | 有 | 后端 update + reorder 齐备，前端拖拽有；**但权限码 `module_perf:schedule:*` 不在菜单种子** → 非超管整页 403 | `schedule_controller.py:25,41,51,60,70`、`sys_menu.json` 计数 0 | grep | FAILED | **P0** |
| OPS-02 | 编辑者授权 4 字段 + 增加【季度跟踪】模块 | 有 | 4 字段齐全；**模块码只有 3 个，无季度跟踪** | `constants.py:71`、`editor_auth/index.vue:129-131` | — | PARTIAL | P2 |
| OPS-03 | 数据合集 10 字段 | 有 | 后端 model 10 字段齐全；**前端缺 支撑指标/数据附件/数据连接** | `demand/model.py:37,63,64` vs `demand/index.vue:387-483` | — | PARTIAL | P1 |
| OPS-04 | 运营段/承接段字段编辑权分离 | 运营填不了 | `PROVIDER_EDITABLE_FIELDS` + `_assert_can_edit` 严格实现 | `demand_service.py:54-56,285-298` | 未运行 | PASS | — |
| OPS-05 | 数据合集编辑弹页不得过大/可滚动 | 过大 | 未运行验证 | `demand/index.vue` | BLOCKED | BLOCKED | — |
| OPS-06 | 部门负责人/分管EMT 为人员选择器 | 串码+姓名 | 负责人✅ head_id 人员单选；**分管EMT 无字段** | `org/dept/index.vue:498-533` | — | PARTIAL | P1 |
| OPS-07 | 分管EMT 与签约甲方分开 | — | 合同表有 `emt_id`/`party_a_id` 两列，**但建约时写同一值** | `contract_service.py:492-495,1030-1035` | — | FAILED | P1 |
| OPS-08 | 数据合集状态流转 | 前端任意改 | 白名单 `DEMAND_STATUS_TRANSITIONS` | `demand_service.py:181-213` | 未运行 | PASS | — |
| OPS-09 | 数据合集状态变更仅运营/负责人 | 无校验 | **`change_status` 只校验流转表，不校验身份与部门范围** | `demand_service.py:181-213` | 代码 | FAILED | **P0** |
| DASH-01 | 工作台 KPI 真实统计（旧为硬编码 mock） | 硬编码假值 | 全部按真实表统计，无数据返回 0 | `dashboard_service.py:17` 注释、`:160-175` | 未运行 | PASS | — |
| DASH-02 | 待办事项 | 有 | 读 `biz_approval_instance`，**但无任何写入方** → 恒 0 | `dashboard_service.py:293-305` | grep | FAILED | **P0** |
| DASH-03 | 考核进度（6 阶段） | 有 | 合约审批阶段取审批实例（无 period_id，混合全周期）；缺失阶段标 pending 不臆造 | `dashboard_service.py:109-127,134-138` | — | PARTIAL | P2 |

### 4.7 系统管理 / 权限 / AI / 集成（24 条）

| 编号 | 最终需求 | 妙搭实现 | PerfFast 实现 | 代码证据 | 测试证据 | 状态 | 优先级 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SYS-01 | 部门管理 CRUD/树/排序/状态 | 有 | 有 | `dept_service.py` | 未运行 | IMPLEMENTED | — |
| SYS-02 | 用户与角色管理（一人多角色带部门作用域） | 有 | 有 `biz_user_role_dept` | `user_service.py` | 未运行 | IMPLEMENTED | — |
| SYS-03 | 字段权限 hidden/read/edit 服务端生效 | 服务端从未生效 | 有表/配置页；**业务读路径未见服务端裁剪调用** | `field_perm_service.py`；调用面待复核 | — | FAILED | P1 |
| SYS-04 | 审计中心：所有写操作留痕，仅管理员可看 | 57 行 | `record_audit_log` 在 demand/contract/index/review 写路径调用；日志页有 | `audit_service.py`、`audit/index.vue` | 未运行 | IMPLEMENTED | — |
| PRM-01 | 管理员须主动切换身份才获权、默认非管理员 | 通过切换 | **完全未实现** | 全仓 grep 0 | — | MISSING | P1 |
| PRM-02 | 8 个业务角色 | 有 user_roles | **库里仅 3 个系统角色**；ETL 脚本可补齐但未执行 | `sql/sys_role.json`、DB 实测 | SQL | FAILED | **P0** |
| PRM-03 | 总裁办单纯被考核人角色 | — | **未定义**（`ALL_ROLES` 8 个，无此角色） | `constants.py:10-19` | grep | MISSING | P1 |
| PRM-04 | 权限码前后端一致、全部可授予 | — | **多个权限码在菜单种子中不存在**：`schedule:{query,add,edit}`、`feishu:sync`、`role:query`、`approval:{query,submit,approve}` | `sys_menu.json` 对 `grep` 计数 0 | grep | FAILED | **P0** |
| PRM-05 | 页面级差异化数据范围（§2 矩阵） | 逐页配置 | **5 个合约页共用同一 range**；EMT 无分支 | `sys_menu.json`、`scope.py:46-85` | 代码 | FAILED | **P0** |
| PRM-06 | 按部门归属过滤（非创建人部门） | 创建人部门 | `apply_dept_scope` 用业务 `dept_id` 列，语义正确 | `scope.py:100-103` | 代码 | PASS | — |
| PRM-07 | 越权直连返回 403 不泄露存在性 | — | `assert_dept_readable` 对不存在与无权限同一错误 | `scope.py:93-98` | 代码 | PASS | — |
| PRM-08 | 得分评审按 ID 查询防 IDOR | — | **`get_score_review` 不校验部门范围** | `review/service.py:915-931` | 代码 | FAILED | **P0** |
| PRM-09 | 编辑者授权严格限部门+模块 | 越权 | 读/写均按 module 校验；但季度跟踪未传 module | `scope.py:78-83`、`strategy_service.py:296,373` | 代码 | PARTIAL | P1 |
| PRM-10 | 数据提供人仅可操作本人负责数据 | — | 列表按 scope∪本人；**写状态无身份校验** | `demand_service.py:241-249,181-213` | 代码 | PARTIAL | **P0** |
| AI-01 | AI 指标推荐/目标建议 | 有(AI 生成) | 按钮 disabled + 后端拒绝；perf 从不 import ai 模块 | `target/index.vue:60-66`、`contract_service.py:601` | grep 0 | MISSING | P1 |
| AI-02 | AI 增量追加去重 | 覆盖 | 无实现，无去重基础设施 | `contract_service.py:508-540` | — | MISSING | P1 |
| AI-03 | AI 行名称/维度锁定 | — | 防护层完整（前端矩阵+服务端校验） | `contract_service.py:640-660` | — | PASS | — |
| AI-04 | AI 按部门生成公司级指标库 | 旧库是产物 | 无工具 | — | — | MISSING | P1 |
| EXT-01 | 飞书通讯录拉取 | 有 | **从未调用开放平台**；`sync` 是"客户端 POST 数组入库" | `feishu_service.py:50-87` | 代码 | FAILED | P1 |
| EXT-02 | 飞书镜像不覆盖考核部门 | — | 结构性强隔离（只写 `biz_feishu_dept`） | `org/model.py:82-104` | 代码 | PASS | — |
| EXT-03 | 飞书同步幂等 + 陈旧行清理 | — | upsert 幂等✅；**无陈旧行清理**；前端 sync 不带 body 必 422；响应字段 7 vs 3 错配 | `feishu_service.py:63-84`、`api/module_perf/feishu.ts:32-36` | 代码 | PARTIAL | P1 |
| EXT-04 | 飞书身份 open_id 绑定 | 有 | **`sys_user` 无该列**；任务板声称的 `org/identity.py` 不存在 | `information_schema` 实测 | SQL | MISSING | P1 |
| EXT-05 | 外部战略系统定时/实时同步 | 有 | **零入站通道** | `strategy_controller.py` 端点清单 | 代码 | MISSING | P1 |
| EXT-06 | 审批/驳回/签约通知 | 有提醒 | 三渠道全无 | perf 内 grep 0 | 代码 | MISSING | P1 |

---

### 4.8 增量需求（来源：项目任务书 + 2026-11-26 会议纪要）

> 这两份文档晚于《搭建需求》14 轮修改，带来**搭建需求中完全没有的**需求。本节独立计数，不并入 §4.1–4.7 的 118 条基线，避免污染已完成的需求统计。
> 「范围」列：**系统** = 需要 PerfFast 实现；**业务** = 总裁办在多维表格/制度侧完成，非软件需求；**待确认** = 需业务方决定是否纳入系统。

| 编号 | 需求 | 来源 | 范围 | 现状 | 状态 | 优先级 |
| --- | --- | --- | --- | --- | --- | --- |
| NW-01 | 已签署生效、考核完成的合约**自动归档**；归档内容不受后续指标库修改影响；考核全流程结果**不可逆、禁止回退修改** | 纪要 | 系统 | 有 `archive` 接口（CEO/运营），但归档后 `calibrate` 仍会改写 archived 行的 rank/pbc（§5.3） | FAILED | **P0** |
| NW-02 | 已签约合约支持**走审批流**发起内容修改 | 纪要 | 系统 | 无任何实现；已签约时 `save_targets` 直接拒绝 | MISSING | P1 |
| NW-03 | 后台**一键变更合约归属人** | 纪要 | 系统 | 无 | MISSING | P2 |
| NW-04 | 后台**一键归档** | 纪要 | 系统 | 有 `POST /perf/summary/archive`（按周期整批），非"一键单条"语义 | PARTIAL | P2 |
| NW-05 | 权限标识采用**人名+工号**唯一标识，避免同名账号冲突 | 纪要 | 系统 | 实现用 `username=旧 open_id`；`sys_user` 无工号列（`users.employee_id` 仅 1 行有值且 ETL 丢弃） | CONFLICT | P1 |
| NW-06 | 修复现有**越权访问、权限缺失**问题（作为验收要求） | 纪要 | 系统 | 本报告 §5.1 的 P0-1~P0-4、P0-10、P0-11 即此类 | FAILED | **P0** |
| NW-07 | 核查**战略指标关联的后台表单入口**，确认后续替换更新数据的操作路径 | 纪要 | 待确认 | 依赖 Q3（战略指标数据来源） | BLOCKED | P1 |
| NW-08 | 最终定稿配色调整为**品牌焕新后指定色调** | 纪要 | 系统 | 现有主题令牌为旧品牌色，未换新 | PARTIAL | P2 |
| NW-09 | 排查**密钥直接写入代码**的保密风险 | 纪要 | 系统 | 本报告 §0.4 已提示：需求 PDF 含明文飞书凭据且未被 gitignore | FAILED | **P0** |
| NW-10 | 指标库首版**约 50 条**核心指标（非旧库 161 条）；字段含 指标名称/定义/属性/推荐领域/推荐应用组织/取数源/创建时间/**溯源编号**；短位编号 + 母/子指标层级 | 纪要 | 系统+业务 | 现有模型无"溯源编号/属性/推荐领域/母指标"字段 | MISSING | P1 |
| NW-11 | 确认**战略支撑页**是否对应二级策略后台表单、是否需要接入系统 | 纪要 | 待确认 | 与 Q6（删还是留）同一问题，纪要仍未裁决 | CONFLICT | P1 |
| NW-12 | **角色化视图隔离**：部门填报 / EMT审核 / 高权限人员管理 三种视图相互隔离，普通用户不能改变他人默认视图 | 任务书 T4-01 | 系统 | 无"视图/切片器"概念；身份切换本身也缺失（§2 M6） | MISSING | P1 |
| NW-13 | **Agent MVP 1**：指标推荐 + 指标质量检查（名称完整性、衡量维度与目标一致性、基准值/目标值明确性、承诺型/挑战型标记、数据源明确性、任务描述与结果指标识别） | 任务书 T3-01 | 系统 | 无；连基础 AI 指标建议都未接入（AI-01） | MISSING | P1 |
| NW-14 | **Agent MVP 2**：合约初审（结构完整性/合理性/权重一致性/同类组织对比）+ 考核审核辅助（目标值与评分标准整理、完成数据归集、自评说明整理、证明材料归集、缺失与口径变化提示） | 任务书 T3-02 | 系统 | 无 | MISSING | P1 |
| NW-15 | **Agent MVP 3**：经营合约助手（制度问答 + 指标推荐 + 合约质量检查统一入口） | 任务书 T3-03 | 系统 | 无；FastStack 有通用 chat/RAG 但未接业务 | MISSING | P2 |
| NW-16 | **自动取数试点**：3–5 个结构化指标自动取数，验证取数源与总表关联 | 任务书 T4-02 | 系统+IT | 无 | MISSING | P3 |
| NW-17 | 指标库治理全流程：**模板-申请-审核-发布-变更-退役** | 任务书 T2-04 | 系统 | 有"新增/编辑/删除审批 + 收录"，无"模板/发布/退役"状态 | PARTIAL | P2 |
| NW-18 | 指标库**多子表 + 1 总表**数据结构 | 任务书 T2-02 | 业务 | 现为单表 + 部门关联表，与"多子表"设想不同 | CONFLICT | P2 |

**增量需求合计 18 条**：系统内 11 条、业务侧 1 条、待确认 3 条、跨两者 3 条。
其中 **P0 3 条**（NW-01 归档不可逆、NW-06 权限缺陷、NW-09 密钥风险），全部落在已有 P0 上或为其延伸。

**范围判断说明**：任务书中"历史指标清洗台账""指标库多维表格搭建""制度文档交付"等属总裁办业务交付物，不是 PerfFast 软件需求，故未列入。若业务方希望系统承载，需另行确认。

---

## 5. 问题清单（按优先级）

### 5.1 P0（应用层 10 项；数据层另见 §5.5 的 ETL-1）

| ID | 问题 | 证据 | 影响 |
| --- | --- | --- | --- |
| **P0-1** | `scope.py` 无 EMT 分支；`FULL_SCOPE_ROLES` 不含 EMT → 纯 EMT 用户 `resolve_scope_dept_ids` 返回 `[]` | `org/scope.py:60-91`、`constants.py:27,38` | EMT 在所有业务页看不到自己分管的部门/人员，四级审批链的 EMT 环节实质瘫痪 |
| **P0-2** | 5 个合约页共用同一权限码与同一数据范围，未按页差异化 | `sys_menu.json`、`contract_service.py:185-200,806-820` | COO/CEO/运营在【我的合约】看到全部（应不可见）；部门负责人在【总表】可见（应不可见） |
| **P0-3** | `get_score_review` 只校验角色不校验部门范围 | `review/service.py:915-931` | IDOR：任一 dept_head 可按 ID 读任意部门得分评审全部明细 |
| **P0-4** | `demand_service.change_status` 只校验状态流转白名单，不校验身份/部门 | `demand_service.py:181-213` | 任一持有该接口权限者可改任意数据需求状态 |
| **P0-5** | `recalculate` 取用任意 status 的得分评审分并覆盖旧快照 | `review/service.py:1482-1504,1537-1538` | 模拟迁移后 **19/30 行最终系数变化**；可被 `archive` 永久冻结 |
| **P0-6** | 四列审批意见（初审/EMT/COO/CEO）完全缺失，zh.json 连词条都没有 | `target/index.vue:221-395`、`contract/model.py:118` | "审批人→被考核人"反馈链路断裂，被考核人无从得知每条指标的修改意见 |
| **P0-7** | 得分评审驳回不写 SelfEval → 自评保持 approved 不可编辑 | `review/service.py:1042-1072`、`schema.py:26-27` | 评价链路在驳回后断死，无法按需求"回自评重新发起" |
| **P0-8** | 合约审批不写 `biz_approval_instance`，而工作台待办只读该表 | `ApprovalInstanceModel(` 全仓仅 `engine.py:196` 构造；`dashboard_service.py:293-305` | 待我审批/我的待办**恒为 0**，审批人无从发现待办 |
| **P0-9** | 战略指标权重锁 0，年度目标值永远为空 | `contract_service.py:581,573-585`、`target/index.vue:791,952-961` | 战略指标在加权评分中无分量且无法评分，与（十二）2 直接冲突 |
| **P0-10** | `module_perf:schedule:*` 等权限码不在菜单种子 → 非超管访问【考核排期】整页 403 | `schedule_controller.py:25,41,51,60,70`、`sys_menu.json` | 业务角色无法使用考核排期；同类问题还有 `feishu:sync`、`role:query`、`approval:*` |

### 5.2 P1（矩阵中 38 条需求行，按域归并展开）

| 域 | 问题 |
| --- | --- |
| 权限 | 身份切换完全未实现（PRM-01）；8 业务角色未播种（PRM-02）；字段权限未服务端裁剪（SYS-03）；`_admin_override` 让运营连过 EMT+COO（`review/service.py:317-319`）；季度跟踪未传 module 致任意模块编辑者可改（`strategy_service.py:296,373`） |
| 审批 | 缺"审批阶段/审批状态"双字段（`contract/model.py:50`）；审批页驳回无二次确认；战略指标权重/赋分上限在审批页仍可调；待签约/总表无查看详情入口；总表用 7 态而非 5 态 |
| 指标 | 指标库页无三按钮（`library/index.vue:352-360`）；待确认指标库与合约审批完全未打通（`contract_service.py:394-440`）；类型下拉含战略指标且无枚举校验；创建新指标原因字段缺失 |
| 合约 | 5 态状态标识缺失（无"已签约"）；分管EMT 只读不可选；`emt_id` 与 `party_a_id` 写同一值；战略行带入依赖脏 `dept_name` 精确匹配 |
| 评价 | 赋分上限 cap 完全未参与计算；总体校正原因不强制；`update_score_review` 信任前端 base/weight 且可增删行、可越阶段改桶；COO 阶段无法逐项校正；初评缺 8 字段中的 4 个 + 无三列意见 |
| 运营 | 数据合集前端缺 3 字段；部门无分管EMT 字段 |
| AI/集成 | AI 生成/公司级指标库/外部战略同步/通知全缺；飞书未调开放平台、无陈旧行清理、前端 422、身份绑定列不存在 |

### 5.3 P2（矩阵中 16 条需求行）与 P3（4 条）

P2 集中在：**抽屉 2/3 屏宽全项目 0 实现**（14 轮里被投诉 6 轮，固定 px 最大 980）、四列意见以外的意见列缺失、冻结列 0 实现、6 个评价页首屏重复请求、8 页无分页、`toFixed` 精度、rank/PBC 同分按输入顺序、跨部门互评无计算、归档后可被 calibrate 改写、无锁无幂等键、6 页无错误态、177 段硬编码中文、2 页组件名与 route_name 不符、`biz_strategy_support` 与需求冲突。

P3：文案不符、`score_to_grade` 死代码、`reviewing` 状态零写入、常量未抽、`pbc_grade or "B"` 默认成 B、`is_current` 无部分唯一索引、前端硬编码 `26H1`、系统管理多"飞书组织树"菜单等。

### 5.4 重复建设与未复用

| ID | 问题 | 证据 |
| --- | --- | --- |
| REUSE-1 | **审批三套并存**：通用引擎 `approval/engine.py`(584 行) / 合约自研 7 态 / 指标变更自研 3 轮。`index/model.py:9-11` 自述"引擎留给合约四级审批"，合约最终没接 | 同名文件 |
| REUSE-2 | 通用引擎是**死代码**：`register_on_approve/reject` 全仓 0 调用；前端 `/perf/approval/*` 0 调用；权限码不在菜单 | `engine.py:88-95` |
| REUSE-3 | 两套工具注册：harness `ToolSpec`(带权限/副作用/审批，0 注册) vs Agno `ReadonlyToolSpec`(无权限，直接 import 业务模块) | `ai/harness/tools/registry.py:18-119`、`ai/tools/registry.py:24-46` |
| REUSE-4 | 前端手写 `ElTable` **10 文件/15 个/108 列**、`ElDialog` 7 文件 9 个，违反 CLAUDE.md；`useTableColumns`/`useImportExport` 采用率 **0** | §A6 清单 |
| REUSE-5 | `perf` 模块目录结构偏离 CLAUDE.md 五文件约定：`crud.py` **0 个**、`service.py` 仅 1 个（其余用 `*_service.py`）、`org/` 一个目录塞 6 个功能 | `find` 实测 |

---

### 5.5 数据迁移差异（ETL / 新旧对账）

> 实证方式：由导出文件重建临时源库 `audit_miaoda_src`（29 表 / 1192 行），对 6 个 ETL 脚本全部执行 `--dry-run`，未写 `perf_fast`。

#### 5.5.1 结构层面：质量良好（正面结论）

| 项 | 结论 | 证据 |
| --- | --- | --- |
| ORM ↔ 线上 DDL | **0 漂移**（28 张 `biz_*` + 相关 `sys_*` 的列名/可空性/数值精度/长度/时区一致，仅 SQLAlchemy 类型类别名差异） | `/tmp/audit/dbload/drift.py` |
| 外键 | 抽查 18+ 个 FK 指向全部正确 | 同上 |
| NOT NULL 兜底 | 当前数据下所有目标 NOT NULL 列都有源值或 ETL 默认，不会因空值失败 | dry-run |
| 数值精度 | 系数 `numeric(8,4)`、0-100 分 `numeric(8,2)`，无截断 | DDL |
| JSONL 完整性 | 1192/1192 行、29/29 表导入成功，**0 键漂移** | `load_source.py` |

#### 5.5.2 行数差异（源 → 目标期望 → 当前）

| 源表 | 源 | 目标期望 | 当前 | 差异说明 |
| --- | ---: | ---: | ---: | --- |
| users | 46 | sys_user 45 | 3 | 排除测试账号；`employee_id` 1 个非空值无目标列 |
| user_roles | 114 | sys_user_roles 59 + biz_user_role_dept 91 | 3 / 0 | 计划写 61，实测去重后 61 含 2 个测试账号 → **59** |
| org_departments | 32 | sys_dept 32 + profile 32 | 1 / 0 | `parent_id` 全 NULL、`feishu_dept_id` 全 NULL（23 条本可匹配） |
| editor_authorizations | 1 | biz_editor_auth **0** | 0 | 唯一 editor 不在 users，2 行全跳过（计划写 1→2） |
| perf_summary | 30 | biz_perf_summary **29** | 0 | 排除 1 行 `specialNote='测试校准E2E'`（计划与 §12.4 写 30） |
| cross_reviews | 2 | biz_cross_review **0** | 0 | 2 行均为自动化/E2E 测试提交，默认排除（计划写保留 2） |
| score_reviews | 1 | biz_score_review 1（**final 72→38**） | 0 | 重算写 38，**旧值无 `legacy_final_score` 列可追溯** |
| audit_logs | 57 | biz_audit_log 29 / 57 | 1（夹具残留） | 29 = 默认排除 28 条 `switch_test_identity` |
| ai_conversations / _files / dept_profile | 27/6/1 | **无目标表** | — | **34 行无落点**，`ai_chat_*` 表与模型不存在 |
| quarterly_tracking | 0 | **无目标表** | — | 计划 §7.3 要求建 `biz_quarterly_tracking`，未建 |

其余表：strategy 10/35/112/25、index_library 161（+M:N 250）、index_change 2、contract 2（+target 12）、self_eval 2、data_demand 12、schedule 13 均与源一致。

#### 5.5.3 关系断裂（源有值、目标为空）

| 关系 | 断裂量 | 原因 |
| --- | ---: | --- |
| `biz_strategy_l1.owner_id` | **18/35** | open_id 不在 users（周印伟/孙朝阳/张雷/熊勇/王有华/程艳艳/郭佳宁），按姓名也补不齐 |
| `biz_strategy_l1.leader_id` / `biz_strategy.leader_id` | 3/35 · 1/10 | 牟霆 open_id 为伪造值 |
| `biz_audit_log.operator_id` | **21/29**（生产口径） | 验收助手/placeholder/系统恢复账号 |
| `biz_index_change.index_id` | 2/2 | 指标名称在 161 行库中不存在，未按计划 §7.4 #2 回填 |
| `biz_index_change.applicant_id` | 2/2 | 申请人为测试账号 |
| `biz_dept_profile.feishu_dept_id` | 23 可匹配 → 0 | P1 未回填 |
| `sys_dept.parent_id` | 32 全 NULL | P1 未按飞书链推导 |
| `biz_contract_target` 空字段 | 5/12 行 | 这 5 行只有 id/source/capScore，`index_name`/`weight`/`annual_target_value` 全空（只查行数会掩盖 42% 空行） |

**关键结构缺陷**：目标表只有 `*_id` + `*_name`，**没有 `legacy_open_id`**，上述断链迁移后无法再按 open_id 回填。

#### 5.5.4 ETL 缺陷

| ID | 缺陷 | 证据 | 优先级 |
| --- | --- | --- | --- |
| ETL-1 | **默认参数开箱不可跑**：4 个 `DEFAULT_SOURCE_URL` + 1 个 psycopg DSN 全指向不存在的 `5435/miaoda_perf`；P1 默认目录不存在 | `etl_p2_contract.py:41`、`etl_p2_strategy.py:43`、`etl_p2_review.py:50`、`etl_p2_audit_demand.py:58`、`etl_p2_index.py:41-44`、`etl_p1_org.py:56` | P0 |
| ETL-2 | **P1 迁移键不稳定**：部门 `code` 按 JSONL 行序生成 `D001…D032`，`uuid` 自动生成 → 源导出重排后重跑会把 profile/用户**挂错部门** | `etl_p1_org.py:217,211-231` | P1 |
| ETL-3 | **P1 丢弃全部源时间戳**：`etl_p1_org.py` 全文 0 处 `created_time`，用户/部门/权限/排期全部写迁移时刻（源 2026-10-23） | 同上 | P1 |
| ETL-4 | **失败仍返回 0**：P1 `return 0 if ok else 1` 只看 9 个计数、**不看向 errors**，实跑 6 条异常仍 exit 0；contract 逐合约异常**不回滚**，与 docstring"整体回滚"不符 | `etl_p1_org.py:605`、`etl_p2_contract.py:380` | P1 |
| ETL-5 | **`--exclude-demo` 默认不安全**：audit/demand 是 `store_true` 默认 False，按 README 跑会把 28 条 `switch_test_identity` 写入生产；而 review/index 默认排除——**两套相反口径** | `etl_p2_audit_demand.py:402` | P1 |
| ETL-6 | **执行顺序陷阱**：review 先跑会把 `26H1` 建成 `status=1,is_current=False`，随后 P1 见已存在即跳过 → 最终无当前周期、工作台空 | `etl_p2_review.py:282`、`etl_p1_org.py:446-451` | P1 |
| ETL-7 | `sys_role.data_scope=1`（=仅本人）写入 8 个业务角色，若仍有通用接口走原生 data_scope 会只见自己 | `etl_p1_org.py:206` | P2 |
| ETL-8 | 非收敛：已存在行只 `skipped` 不更新，源修正无法同步；P1 计数校验 7 项用 `>=`，既有行可掩盖少迁 | `etl_p2_index.py:181-183`、`etl_p1_org.py:534-535` | P2 |
| ETL-9 | 合约/汇总按 `dept_name` 精确匹配关联，重名或改名即挂错/跳过 | `etl_p2_contract.py:347` | P2 |
| ETL-10 | README 只写 P1 与 contract 两个脚本，缺其余 4 个、执行顺序、`--exclude-demo` 生产用法、源库重建方式 | `backend/scripts/README.md` | P2 |

#### 5.5.5 迁移后重算偏差（与 §3.2 Q7 同一问题，此处给量化）

ETL 把 `score_reviews.final_score` 重算为 **38.00**（旧值 72）。迁移后执行 `recalculate`：

| 部门 | contract | leveling | final（旧 → 新） |
| --- | --- | --- | --- |
| 3015实验室 | 85 → **38** | 1.0000 → **0.6667** | **1.015 → 0.6824** |
| 其余 18 个一级部门 | 85 | 1.0000 → **1.0408** | **1.015 → 1.0335** |
| 经营体 9 / 特殊二级 1 | 不变 | 不变 | 不变 |

若保留旧值 72 再重算，偏差略小但依然存在（3015 → 0.9242，其余 → 1.0201）。
**结论：任务书 P5 的"30 行汇总重算与快照一致"在现有数据下不可达，必须由业务方选择"冻结快照"还是"重算覆盖"。**

#### 5.5.6 对账方案（超出"比行数"）

1. **精确行数 + 指纹**：每表 `(count(*), md5(string_agg(uuid ORDER BY uuid)))`，迁移前后与重跑后各取一次。
2. **孤儿检查 0 容忍**：每个 FK 一段 `LEFT JOIN ... WHERE parent.id IS NULL`。
3. **NULL 白名单用源侧反查断言**（而非"允许 NULL"）：如 `biz_strategy_l1.owner_id IS NULL` 必须恰好 = 18。
4. **按部门/周期聚合**：`org_type` 分布须为 一级 19 / 特殊二级 1 / 经营体 9；飞书 `dept_level` 分布 19/57/138/66；index 链接 250、截断 6。
5. **计算链重推导**：`comprehensive = contract×0.6+goal×0.2+team×0.1+ai×0.1`、`accelerated = leveling × 组系数`、`final = accelerated` 三式在 29 行上 0 mismatch（已实测）。
6. **幂等**：连续两次 `--apply` 后每表 `(count, md5)` 与 `max(updated_time)` 不变。
7. **隔离**：测试账号/测试部门/`switch_identity` 在生产库计数为 0；但需先解决 F-23 的口径矛盾——§7.8 要求排除测试部门，§12.4 又要求 `sys_dept=32`（含 2 个测试部门）。

---

## 6. 分阶段修复顺序（最小改动原则）

> 排序依据：先让"数据正确"和"权限不越界"，再让"流程跑通"，最后补交互。

### 阶段 A — 让系统能跑起来（阻塞一切验收，1~2 天）
1. 建 8 个业务角色 + 角色名部门前缀；补齐 `sys_role_menus`。
2. 补菜单种子缺失权限码：`schedule:*`、`feishu:sync`、`role:query`、`approval:*`（**P0-10**）。
3. 建 `sys_user.feishu_open_id` 列 + 绑定（EXT-04）。
4. 搭源库（从 JSONL 导入，本次已用 `audit_miaoda_src` 验证 1192 行可行）；修正 ETL 默认 DSN 与 P1 数据目录（**ETL-1**），补 README 缺的 4 个脚本与执行顺序（**ETL-10**）；固定"P1 → index → strategy → contract → review → audit/demand"顺序（**ETL-6**）。
5. 修 P1 迁移键（改用旧 id 作业务键，**ETL-2**）、补源时间戳（**ETL-3**）、把 `errors` 纳入退出码（**ETL-4**）、统一 `--exclude-demo` 为默认排除（**ETL-5**）。
6. 业务方裁决 §3.2 的 Q7/Q9/Q10/Q17/Q18/Q19（旧数据权威值、种子数据不作基线、测试数据隔离口径）。

### 阶段 B — 堵权限与数据漏洞（P0，必须先于功能验收，2~3 天）
7. `scope.py` 增加 EMT 分支（下属部门集合），补 `subordinate_dept` 语义（**P0-1**）。
8. 合约 5 页按 §2 矩阵拆分数据范围（**P0-2**）。
9. `get_score_review` 加 `assert_dept_readable`（**P0-3**）。
10. `change_status` 加身份/部门校验（**P0-4**）。
11. `recalculate` 只取 `finalized` 得分评审 + 加前置完整性守卫（**P0-5**）。
12. `_admin_override` 移除 `president_office_ops` 跨阶段放行（P1）。

### 阶段 C — 打通核心业务闭环（P0/P1，3~5 天）
13. 合约审批写入 `biz_approval_instance`（或让工作台改读业务表），恢复待办（**P0-8**）。
14. 目标制定补四列意见 + 审批侧写入（**P0-6**）。
15. 得分评审驳回联动 SelfEval 回 `rejected`（**P0-7**）。
16. 战略指标：权重可填 + 年度目标值来源落地（**P0-9**，依赖 Q2/Q3 裁决）。
17. 待确认指标库与合约审批打通（IDX-10）。
18. 指标库页三按钮（IDX-09）。

### 阶段 D — 补齐功能缺口（P1，5~8 天）
19. 审批阶段/审批状态双字段 + 5 态目标标识 + 总表/待签约详情入口。
20. 分管EMT 与签约甲方拆分 + 人员选择器。
21. 赋分上限参与计算（依赖 Q 关于 cap 语义的裁决）。
22. 数据合集前端 3 字段；部门加 EMT 字段。
23. 身份切换机制（前端控件 + 后端身份上下文）。

### 阶段 E — 交互与体验（P2，可并行）
24. **抽屉统一改 2/3 屏宽**（一个公共样式/常量，全量替换固定 px）；补三处缺失抽屉。
25. 冻结列、多行换行、分页、首屏重复请求、二次确认、防重复提交。
26. 硬编码中文入 i18n；2 页组件名对齐 route_name；手写 ElTable 逐步替换为 `FaTable`。

### 阶段 F — 外部集成（可后置，但与 A 阶段角色同步为前提）
27. 飞书开放平台客户端（token、分页、限流、错误分类）+ 定时同步 + 陈旧行清理 + 前端修 body。
28. 外部战略系统入站同步。
29. 通知通道（建议先站内，复用 `sys_notice`）。
30. AI 指标建议端点（必须服务端去重追加，不得覆盖）。

### 不建议现在做的事
- 不要为"性能"改权限过滤逻辑（当前后端列表无 N+1、索引齐备）。
- 不要删 `biz_strategy_support` 之前先拿到 Q6 结论。
- 不要在 Q7/Q13/Q11 裁决前跑 `recalculate` 或 `archive`。

---

## 7. 核心业务流程闭环情况

| 流程 | 闭环? | 断点 |
| --- | --- | --- |
| 战略同步 → 战略地图 → 季度跟踪 | ✗ | 无入站同步；地图缺切片器；季度跟踪对高权限角色越权可编辑 |
| 指标库 → 目标制定 → 新增指标审批 | ✗ | 指标库 0 行；库页无三按钮；导入目标制定依赖脏 dept_name |
| 目标制定 → 四级审批 → 待签约 → 双方签约 → 我的合约 | ✗ | 审批人不产生待办；四列意见缺失；待签约无详情；总表无详情 |
| 自评 → 初评 → 得分评审 → 述职 → 汇总 → 校准 → 归档 | ✗ | 得分评审驳回不回自评；完成后自评不显示已完成；汇总重算取未完成评审 |
| 待确认指标库 → 收录 → 指标库 | ✗ | 合约审批不产生候选 |
| 数据合集：运营建需求 → 承接部门填报 → 状态流转 | △ | 字段编辑权分离✅、状态白名单✅，但 3 字段前端缺失、状态变更无身份校验 |
| 权限：角色 → 菜单 → 数据范围 → 字段权限 | ✗ | 角色未播种、菜单缺权限码、EMT 无范围、字段权限未服务端裁剪 |

**7 条主流程，0 条闭环，1 条部分可用。**

---

## 8. 最终判定

| 问题 | 结论 |
| --- | --- |
| 当前系统真实完成情况 | 有代码落地的需求行 97/118（PASS+IMPLEMENTED+PARTIAL+FAILED，82.2%），**但可验证通过率仅 20.3%（24/118）**；数据层 0%、权限配置层 0% |
| 各模块覆盖（缺口/总数） | 战略 5/10；指标 7/15；合约制定 9/16；审批 7/14；签约 4/6；评价 13/21；运营 6/9；工作台 2/3；系统 1/4；权限 8/10；AI 3/4；外部集成 5/6 |
| 已验证通过 vs 未验证 | PASS 24；IMPLEMENTED 22（代码在、未跑通）；PARTIAL 27 / FAILED 24 / MISSING 18 / CONFLICT 1 / BLOCKED 2。**端到端流程 0 条跑通** |
| 优先级分布 | P0 问题 11 项（§5.1 应用层 10 + §5.5.4 ETL-1）；矩阵中 P1 需求行 38、P2 16、P3 4 |
| 核心流程闭环 | 0/7 闭环，1/7 部分可用 |
| 需求冲突待确认 | 6 处需求内部矛盾（Q1–Q6）+ 13 项数据/计算/口径矛盾（Q7–Q19） |
| 是否具备正式业务验收条件 | **不具备。** 需先完成阶段 A+B+C（约 6~10 个工作日），并取得 Q1–Q19 裁决 |

## 9. 源码复核：关键事实修正（2026-11-30）

> 源码位于 `/home/rudy/projects/20_Work/code`（NestJS `server/` + React `client/` + `shared/`）。
> 该仓库自带 `docs/current-state-audit-report.md`（848 行）与 `docs/phase1-fix-plan.md`（876 行），是妙搭团队自己的核查报告与修复方案。
> 本节只收录**已亲自复核**的事实；其余由并行任务按源码逐条确认后再更新。

### 9.1 决定性发现：妙搭的绩效汇总是演示级实现

`server/modules/summary/summary.service.ts:462-465` **把四个输入分硬编码为常量**：

```ts
const contractFinalScore = 85;
const goalScore = 80;
const teamScore = 82;
const aiScore = 78;
const comprehensiveScore = contractFinalScore * 0.6 + goalScore * 0.2 + teamScore * 0.1 + aiScore * 0.1;
```

**后果（推翻本报告此前的一个前提）**：

1. 旧库 30 行 `perf_summary` 输入全为 85/80/82/78、综合分全为 83 —— 不是"批量种子数据"，而是**这段硬编码的必然产物**。§3.2 Q9 的表述据此更正。
2. **"与旧系统计算结果一致"作为验收标准不成立**：旧系统没有基于真实评审的计算过程，没有可对齐的旧结果。P5 验收项"30 行汇总重算与快照一致"应改为"与文档口径一致 + 业务方确认口径"。
3. PerfFast 从真实评审数据计算综合分，是**相对妙搭的实质改进**；但因此**无法**用旧数据做等价性验证。
4. §5.1 的 P0-5 依然成立，但性质变了：它会用真实计算结果覆盖**演示常量**，而非覆盖真实考核结果。

### 9.2 已复核的口径修正

| 事项 | 本报告原判断 | 复核后事实 | 依据 |
| --- | --- | --- | --- |
| 加权分分母 | CONFLICT（`/100` vs `/Σweight`） | **`/100` 是旧系统口径**；PerfFast 后端 `/100` 正确，偏差在前端预览用 `/Σweight` | 妙搭核查报告 §3.6；`review.service.ts:294-308` |
| 分管EMT 与签约甲方 | CONFLICT（需求三说） | 旧系统 `contract.emtOpenId = dept.partyAOpenId`（**取错列**），而 `org_departments` 有独立 `emt_open_id`，且该列**全库为空** | 核查报告 §3.2 + 导出数据实测 |
| 通知/催办/定时任务 | PerfFast MISSING P0 | **旧系统同样完全未实现**（无站内信、无飞书推送、无 `@Cron`）→ 属"照旧缺失"，非回归 | 核查报告 §3.9 |
| 合约撤回/删除 | PerfFast MISSING | **旧系统也未实现** → 非回归 | 核查报告 §3.8 |
| 指标改名是否改历史合约 | 未评估 | 旧系统**会**跨全部周期改写 `targetsDetail`（无 period 过滤）；**PerfFast 不继承该缺陷**——`_apply_update` 只改指标库行 | 核查报告 §3.7；`index/change_service.py:275-292` 实测 |
| 待确认指标库来源 | 本报告称"完全未打通" | 旧系统在**合约提交时**自动写入（非审批通过时）；PerfFast 无写入点 → 缺陷成立，钩子位置应为 submit | 核查报告 §3.4 |
| 赋分上限 cap | PerfFast MISSING（P1） | **旧系统同样未参与计算** → 属"照旧缺失"；是否实现需业务定 | 核查报告 §3.6 |
| 审批阶段/审批状态双字段 | PerfFast FAILED | 旧系统只有 1 个 `approvalStatus`（11 枚举实际写 6 个），**也没有双字段** | 核查报告 §3.1、§3.10 |

### 9.3 由此产生的判断原则

对"需求要求 + 旧系统未实现 + PerfFast 也未实现"的条目（通知、撤回、cap 参与计算、双字段、AI 生成指标），**不应判为 PerfFast 的回归缺陷**，而应归为"需求缺口 / 待排期实现"，优先级按其是否阻塞参赛演示重排。

### 9.4 对历史数据保护的补充结论（NW-01）

| 子项 | 结论 |
| --- | --- |
| 指标改名污染历史合约明细 | 旧系统有该缺陷，**PerfFast 无**（`_apply_update` 不改合约）→ PASS |
| 校准改写已归档行 rank/PBC | **曾存在**，已于 2026-11-30 修复（加 `status != 'archived'` 过滤） |
| 重算是否跳过归档行 | PASS（`recalculate` 已跳过 `archived`） |
| 归档后仍可改评分评审源数据 | **未拦截** → 待定：是否应在周期归档后冻结评审写入，需业务确认 |

### 9.5 源码复核对 §5.1 P0 清单的修订

> 依据：按妙搭源码逐条复核（`shared/api.interface.ts:648-833` 为权限矩阵真源；`permission.service.ts`、`contracts.service.ts`、`review.service.ts`、`data-collection.service.ts`、`audit.service.ts`）。
> **重要说明**：复核发生在 2026-11-30 的第一批修复之后，其中两条 P0 的代码已被修复。经 `git diff` 核验，两处修复均为**纯新增行**（无删除），可证明修复前确实缺少校验——因此"复核认为属错误推断"对这两条不成立，实为"两端同病、PerfFast 已修"。

| P0 | 原判定 | 复核后判定 | 依据 |
| --- | --- | --- | --- |
| P0-1 EMT 范围 | EMT 在所有业务页看不到、四级审批瘫痪 | **收窄为真实缺陷**：仅合约/数据合集/季度跟踪/编制授权四条链路缺失；**review 三页 EMT 实际可通**（`review/service.py:321-336` 额外 union `biz_user_role_dept`，源库 37 行 emt） | 源码 `permission.service.ts:161-168` |
| P0-2 五页共用范围 | COO/CEO/运营在我的合约看到全部（应不可见）等 | **结论部分错误，真实偏离改为**：①部门负责人在【总表】可见（妙搭不可见）②EMT 在 5 个合约页为空 ③编辑者在【待签约】可见（妙搭不可见）④待签约/合约审批两个**已差异化**的口径未复刻。COO/CEO/运营在我的合约看到全部 = **保平**（妙搭 `my-contract` 即给 all） | `api.interface.ts:714-733`；`contracts.service.ts:329,369` |
| P0-3 评分详情越权 | PerfFast 回归缺陷 | **非回归但确为漏洞**：妙搭同样只校验角色（`review.service.ts:1143-1173`）→ 两端同病。**修复前 PerfFast 确无 scope 校验（git diff 已证）**，已于 11-30 修复，修复后优于妙搭 | 源码 + git diff |
| P0-4 数据需求状态越权 | PerfFast 回归缺陷 | **非回归但确为漏洞**：妙搭的字段白名单包含 `status` 且写路径只判 owner；PerfFast 修复前 `change_status` 无任何鉴权（git diff 已证）。已于 11-30 修复 | 源码 `data-collection.service.ts:27-33,222-311` + git diff |
| P0-5 重算覆盖快照 | 取未完成评审分覆盖旧快照 | **成立，但性质变更**：旧快照本身是硬编码演示常量（§9.1），"与旧结果一致"不再是有效验收口径 | §9.1 |
| P0-6 四列意见缺失 | PerfFast 缺陷 | **成立**（旧系统也无逐节点意见）→ 属需求缺口 | 核查报告 §3.10 |
| P0-7 驳回不回写自评 | PerfFast 缺陷 | 待核心业务复核确认 | — |
| P0-8 审批不写待办表 | PerfFast 缺陷 | **成立**；旧系统通知亦未实现（§3.9），但工作台待办是 PerfFast 自建能力，属实现缺陷 | — |
| P0-9 战略指标权重锁 0 / 目标值为空 | PerfFast 缺陷 | 待核心业务复核确认（依赖 Q2/Q3） | — |
| P0-10 权限码不可授予 | PerfFast 缺陷 | **成立**，已修复（补 5 个菜单节点） | 本次修复 |
| P0-11 ETL 默认不可跑 | 成立 | **成立**，ETL 任务处理中 | — |

**复核新增的 PerfFast 侧真实缺陷（审计此前漏报）**：

| ID | 缺陷 | 证据 | 优先级 |
| --- | --- | --- | --- |
| NP-1 | **五个模块零审计日志**：`contract` / `index` / `org` / `period` / `strategy` 的写路径完全没有 `record_audit_log`，而需求要求"所有增删改都留日志"。故本报告 SYS-04 判 IMPLEMENTED 是**错误结论** | PerfFast `grep record_audit_log` 仅命中 approval/demand/review/audit | **P0** |
| NP-2 | **指标变更列表/详情无数据范围**（妙搭有 `buildApprovalScopeFilter:41-103`）→ 越权读取他人审批单（含 before/after 数据） | `index/change_service.py:120-150`（`page`/`detail` 无任何 scope 调用） | **P0** |
| NP-3 | **数据需求详情无数据范围**（`_get_or_404` 不校验归属） | `demand_service.py:279-286` | P1 |
| NP-4 | ~~合约审批链未按角色细分~~ → **错误推断，已证伪**：`_assert_node_role`（`contract_service.py:695-704`）按 `NODE_ROLE` 逐节点校验角色，且 EMT 额外绑定 `contract.emt_id == 当前用户`，比妙搭更严 | 代码实测 | — |
| NP-5 | 数据合集列表口径比妙搭宽：PerfFast 把 `provider_dept_id ∈ scope` 也算可见，妙搭只按 owner | `demand_service.py:243-253` | P2 |

**NP-2 的实施前置（重要）**：指标变更的可见性口径是 **submitted 型**（按申请人，而非按部门）：dh=self_submitted、ed=self_and_authorized_submitted、emt=subordinate_submitted、coo/ceo/ops=ALL。
因此不能简单地"限制为本人提交"——那会让 EMT 看不到待其审批的单据、直接卡死审批流。
它与 P0-1（EMT 范围）**同源**，必须等 §3.2 Q1「EMT 数据源」裁决、并把 scope 统一到一套解析器后再实施。**在此之前不发布半成品过滤**（宁可暂留为已知 P0，也不要用错误口径卡死审批）。

**审计已判 PASS/IMPLEMENTED 但需下调的条目**：SYS-04（审计中心）→ FAILED（NP-1）。

**妙搭侧缺陷清单（PerfFast 切勿复刻，供代码评审对照）**：
`x-user-roles`/`x-admin-mode`/`userId` 自陈身份（`pending-index-library.controller.ts:49-140`）；`x-test-identity-role` 零校验（`identity.service.ts:76`）；`contracts.controller.ts` 23 路由无 `@NeedLogin` 且 2 条匿名可达（`:139-145,372-380`）；`data-collection.getStats` 无范围（`:48-62`）；`system_admin` 在 20 个 dataScope 页面缺 key → 管理员拿到空列表；`dataScope: {}` 解析为 `none` 而非 all；`getUserRoles` 无 `orderBy` → 多角色 scope 不确定；`checkPagePermission` 全仓 0 调用 → 页面权限后端不执行；`target_setting` 与 `contract` 模块码错配 → 合约编制授权从未生效；`index-library` 注入 `PermissionService` 零调用。

### 9.6 数据迁移与角色播种实测（2026-11-30）

#### 9.6.1 ETL 已可执行并通过对账

隔离库 `perf_fast_etl`（schema 由 `perf_fast` `pg_dump --schema-only` 复制，`alembic_version=aba588067bf6`），6 个脚本按 `P1 → contract → strategy → review → index → audit_demand` 顺序执行**两遍**：

| 验收项 | 结果 |
| --- | --- |
| 退出码 | 两遍均 exit 0 |
| 幂等 | 28 张目标表 `(count, md5(sorted uuid))` 两遍**完全一致** |
| 外键孤儿 | **83/83 约束 0 孤儿** |
| NULL-FK | 与源侧 join 缺失**逐项相等**（如 `biz_strategy_l1.owner_id` 18/18、`biz_audit_log.operator_id` 21/21、`biz_strategy_l2.dept_id` 112/112） |
| 汇总公式 | 29 行 `comprehensive / leveling / accelerated / capped / final` **各 0 mismatch** |
| 时间戳 | 20 张表逐表比对 **0 mismatch**（源 `_created_at` 已保留） |
| 对 `perf_fast` 的影响 | **0 写入**（已核：D- 前缀部门 0、合约 UUID 0、index/ summary 0） |

主要行数：`sys_user` 45、`sys_dept`/`biz_dept_profile` 32/32、`biz_feishu_dept` 280、`sys_user_roles` 59、`biz_user_role_dept` 91、`biz_field_permission` 180、`biz_contract`/`target`/`approval` 2/12/0、`biz_strategy` 10/35/112/25、`biz_index_library`/`_dept`/`_change` 161/250/2、`biz_perf_summary` 29、`biz_data_demand` 12、`biz_audit_log` 29。

**仍未实现（非计数失败）**：`sys_dept.parent_id` 32/32 为 NULL、`biz_dept_profile.feishu_dept_id` 32/32 为 NULL（方案 §7.2 的飞书名称匹配与父级推导未实现，组织树仍为平铺）；`field_permission.field_code` 未重映射；2 条 `API测试指标` 变更单未按 §7.8 排除；`biz_period` 多出 1 条未被引用的 `2026年度`。

#### 9.6.2 新发现 P0：角色权限播种缺陷导致「越权 + 全员不可用」

迁移后实测：**所有非超管账号对全部 `/perf/*` 接口返回 403**。根因两条：

1. **8 个业务角色没有任何菜单授权**（`sys_role_menus` 对业务角色 0 行）。`AuthPermission` 依角色→菜单解析权限，因此业务角色等于零权限，系统对真实用户完全不可用。
2. **基础种子按数字 id 绑定，造成权限误授**：`sql/sys_role_menus.json` 原写法是 `{"role_id": 3, "menu_id": 106..116}`。在迁移库里 `role_id=3` 是 **emu/emt**（而非内置 USER），于是该角色凭空获得 `module_system:user:delete/import/export`、`module_system:role:permission` 等 11 项系统管理权限 —— **横向提权**。

**已修复**：
- 删除迁移库中被误授的 11 行；
- `sql/sys_role_menus.json` 改为按 `role_code` + `permission` 绑定；
- `initialize.py` 新增 `__create_role_menu_objs` 解析业务键，缺失即跳过并告警（沿用 `sys_dict_data` 的既有做法），从结构上杜绝编号漂移。

**进行中**：按 §2.3 权威矩阵为 8 个业务角色生成声明式授权种子并在隔离库验证。

---

### 值得肯定的部分（避免只报问题）
- **合约主状态机在代码层面是正确的**：线性四级、任一级驳回、重提计数、CAS 防双击；且 CEO 通过时**同一 UPDATE 同时置签约态**，规避了妙搭反复出现三次的"审批通过不进待签约"缺陷。
- **27 个页面全部是真实业务实现，无一退化为模板 CRUD**；`vue-tsc` 零错误；前端 102 条调用与后端 102 条路由 0 断链；27/27 菜单组件路径可解析。
- **后端列表无 N+1**、索引齐备、请求级事务边界正确。
- 绩效计算链对旧 30 行数据**逐值吻合**（综合分/拉平/加速/封顶/最终系数/PBC/rank 0 mismatch），去极值、进度档位映射 26 条单测通过。
- 赋分上限只归初审、来源锁定矩阵（前后端双层）、指标变更三轮审批、审批落库同名幂等、数据合集两段式字段权限，均为扎实实现。
