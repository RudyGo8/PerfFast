# PerfFast 迁移执行看板

> 本文件只记录**任务分解、责任分配、验收矩阵与进度**。总体设计与事实依据见 [perffast-migration-plan.md](perffast-migration-plan.md)，不在此重复。
> 状态图例：`待开始` / `进行中` / `待验证` / `已完成` / `阻塞`

## 状态校正（2026-11-30，依据 [perffast-conformance-audit.md](perffast-conformance-audit.md) 实测）

本节修正此前与事实不符的状态标记。**以本节为准**，下方历史标记保留用于追溯，但不得再作为进度依据。

| 原标记                                         | 事实                                                                                                                       | 证据                                                             |
| ---------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| P1-13 "数据范围解析器 + **8 角色种子** 已完成" | **8 个业务角色从未落库**，`sys_role` 仅 3 行（SUPER_ADMIN/ADMIN/USER）；`sys_role_menus` 11 行对 242 菜单                  | `select count(*) from sys_role`                                  |
| P1-18 "飞书身份映射 `org/identity.py` 已完成"  | **该文件不存在**；`sys_user` 无 `feishu_open_id` 列                                                                        | `ls backend/app/modules/perf/org/`、`information_schema.columns` |
| P1-I2 "后端 lint/type 零错误"                  | `ruff check --no-fix` → **67 errors**                                                                                      | 命令输出                                                         |
| §1 P2–P7 全部"待开始"                          | 实际**代码已按 P2–P5 范围写完**（strategy/index/contract/review/summary 共 13k 行、29 前端页），状态应为"实现完成，待验证" | `app/modules/perf/**`                                            |
| §3.1 D10 "新建 `biz_strategy_support`"         | 与《搭建需求》一次修改#4"**删除**战略执行支撑度"直接冲突，需业务裁决后定                                                   | 需求 PDF 第 2 页                                                 |
| §12.4 验收目标 45 用户/32 部门/12 目标/30 汇总 | 实测 **3 / 1 / 0 / 0**，ETL 从未执行                                                                                       | SQL                                                              |

**新增/变更任务**（详见审计报告 §6 分阶段修复顺序）：

- 阶段 A：8 角色播种、补 5 个缺失权限码（已完成，见下）、`feishu_open_id` 列、ETL 默认值修正。
- 阶段 B：EMT 数据范围、合约 5 页范围拆分、评分详情越权、数据合集状态越权、重算取数口径。
- 阶段 C：审批待办写入、四列意见、驳回回写自评、战略指标权重与目标值、待确认指标库打通。

**本次已修复**（2026-11-30）：

1. `org/scope.py`：`ScopeDeniedError` 改为继承 `CustomException`（403）。
   **更正**：此前记为"影响全部 10 处调用点"有误——`scope.py:assert_dept_readable` 实际**无任何调用方**，合约模块用的是它自己的私有 `_assert_dept_readable`（`contract_service.py:794`，直接抛 CustomException 403）。故该修复属"让公共解析器可用"的预防性改动，**不改变当前 API 行为**；真正的 500→403 收益为零。可观测的越权响应实测为：合约详情 403、评分评审详情 404（统一"不存在"文案）。
2. `review/service.py:get_score_review`：补部门数据范围校验 → 修复按 ID 越权读取他部门得分评审（IDOR）。
3. `demand_service.py:change_status`：补身份/归属校验 → 修复任意有权限账号可改任意数据需求状态。
4. `sql/sys_menu.json` + 线上 `sys_menu`：补 `schedule:query/add/edit`、`feishu:sync`、`role:query` 共 5 个按钮节点 → 非超管可被授予考核排期/同步/角色查询。
5. **角色权限播种安全修复**：`sql/sys_role_menus.json` 原按数字 `role_id` 绑定，在迁移库中 `role_id=3` 是 `emt`，导致 EMT 凭空获得 `module_system:user:delete/import`、`role:permission` 等 11 项系统权限（横向提权）。已改为按 `role_code` + `permission` 绑定，并在 `initialize.py` 新增 `__create_role_menu_objs` 按业务键解析；迁移库中被误授的 11 行已删除。
6. **`review/service.py:calibrate`**：重排名时补 `status != 'archived'` 过滤 → 不再改写已归档行的 rank/PBC（落实"禁止覆盖历史绩效结果"）。
7. **ETL 六个脚本修复并跑通**（隔离库 `perf_fast_etl`，两遍幂等、83/83 外键零孤儿、汇总公式 29 行零偏差）：默认源库 `5435/miaoda_perf` → `5436/audit_miaoda_src`；P1 部门主键由行序 `D001…` 改为 `D-<源uuid>`；补回源时间戳；退出码纳入 `errors`；`--exclude-demo` 统一为生产安全默认；review 增加"无当前周期拒绝 apply"顺序守卫；新增 `--target-url` 使目标库可隔离；README 补齐 6 个脚本与执行顺序。

**待验证**：迁移数据下的核心业务流程测试；EMT 数据范围（P0-1）待业务定数据源。

**开发库现状（2026-11-30，已获业务方授权写入 `perf_fast`）**：
`perf_fast` 已执行完整 ETL + 业务角色授权，当前 48 用户 / 11 角色 / 33 部门 / 2 合约 / 12 目标 / 161 指标库 / 29 绩效汇总 / 450 条角色菜单；`module_system:*` 误授 = 0。
前端 `http://127.0.0.1:5180` 代理到 8001 → `perf_fast`，用 `super / 123456` 可登录并看到上述真实数据。
隔离库 `perf_fast_etl`（8003）保留为回归测试环境。45 个迁移用户的密码为不可用哈希，需单独设置后才能按角色登录。

8. **用户名校验与库结构不一致（阻断 45/46 个迁移用户登录）**：`sys_user.username` 列为 `varchar(64)`，而 `user/schema.py` 限 `max_length=32` 且正则 `{2,31}`，迁移来的 35 位 `ou_...` 账号读 `GET /system/user/current/info` 直接 400。已将四处 `username` 限制与正则统一放宽到 64，实测 EMT 账号由 400 转为 200。
9. **指标变更审批第 2/3 轮无法执行**：`ROUND_ROLE` 要求第2轮=emt、第3轮=coo，但 `module_perf:index:approve` 仅授予 `president_office_ops` → 审批卡在第 2 轮（与妙搭"卡在分管EMT审批"同症）。已为 emt/coo 补授该权限并重放种子；实测 三轮链路 ops(初审) → emt(第2轮) → approved 全部通过，指标库 161→162。
10. **业务角色授权种子**：新增 `sql/sys_role_menus_perf.json`（165 条按 `role_code`+`permission` 绑定）+ `scripts/seed_perf_role_menus.py`（幂等、默认 dry-run），隔离库写入 437 行，8 角色可正常访问各自页面，`module_system:*` 误授为 0。
11. **P0-1 EMT 数据范围**：`org/scope.py:resolve_scope_dept_ids` 补 EMT 分支——按 `biz_user_role_dept` 且限定 `role_id=emt`，避免把数据提供人的部门授予也算进可见范围。实测：EMT 账号（管辖部门 2）在 `/perf/contract/list` 由 **0 条 → 1 条**（总裁办），并正确排除部门 3。
12. **P0-7 得分评审驳回回写自评**：`reject_score_review` 在 EMT/COO 两阶段驳回时同步把该部门本期 `biz_self_eval` 置 `rejected` 并写入 `reject_reason`，恢复"回自评重新编辑并重发"的闭环（此前自评停在 `approved` 不可编辑，链路断死）。实测：驳回后 2 条自评由 `submitted → rejected` 并带原因；已还原基线。
13. **P0-8 工作台待办聚合**：`dashboard_service` 原先只查通用引擎表 `biz_approval_*`（无任何写入方）导致待办恒 0；新增 `_load_business_todos` 直接聚合合约审批 / 指标变更 / 得分评审三类真实待办（按角色映射节点状态，EMT 仅本人分管合约）。实测：运营账号 `/perf/todos` 与工作台"待我审批"由 **0 → 2**。

**演示账号（仅 `perf_fast`，口令 `Audit@12345`）**：`super`（超管）、`demo_ops`（总裁办运营）、`demo_emt`（分管EMT，管辖部门 2）。用于在 UI 上对比不同角色的可见范围。

## 0. 执行机制

| 项            | 约定                                                                                                                                |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| 主 Agent 职责 | 架构约束、DB 模型、接口契约、模块边界、冲突管理、代码审查、集成验收                                                                 |
| 子 Agent 分工 | A1 后端业务逻辑 · A2 前端页面 · A3 数据模型/迁移/ETL · A4 权限安全核验 · A5 测试验证                                                |
| 文件所有权    | 同一时刻同一文件只允许一个 Agent 修改；跨 Agent 依赖的公共文件（`routers.py`、`sys_menu.json`、共享 schema）**只能由主 Agent 修改** |
| 串行约束      | 模型与契约未冻结前，后端与前端不得并行开工                                                                                          |
| 完成标准      | 每阶段按方案 §12 + 本看板验收矩阵逐项取证，禁止用 mock/占位接口冒充已实现                                                           |

## 1. 阶段总览

| 阶段                | 范围                                                                         | 状态                  |
| ------------------- | ---------------------------------------------------------------------------- | --------------------- |
| P0 配置核查与独立化 | 目录修复、Git、库名、端口、标识                                              | **已完成**（方案 §5） |
| P0.5 迁移基座       | Alembic 基线迁移、模块骨架、表名前缀约定                                     | **已完成**            |
| P1 公共业务能力     | 组织、人员、角色、数据权限、字段权限、编制授权、考核周期、公共审批、飞书映射 | **进行中**            |
| P2 战略与指标       | 战略地图/看板/跟踪、指标库、候选库、变更审批                                 | 待开始                |
| P3 绩效合约         | 目标制定、合约、多级审批、签署、汇总详情                                     | 待开始                |
| P4 绩效考核         | 自评、初审、得分评审、述职、交叉评审、排期                                   | 待开始                |
| P5 汇总与工作台     | 绩效计算、PBC 分档、排名、汇总、数据采集、工作台                             | 待开始                |
| P6 AI 与外部集成    | AI 助手、指标建议、文档解析、通讯录同步、附件、消息                          | 待开始                |
| P7 数据迁移与验收   | 29 表 ETL、新旧结果对比、全量回归、性能与并发                                | 待开始                |

## 2. P1 任务清单

### 2.1 底座（主 Agent，串行，先行冻结）

| ID    | 任务                                             | 产出                                        | 状态                                                                                       |
| ----- | ------------------------------------------------ | ------------------------------------------- | ------------------------------------------------------------------------------------------ |
| P1-01 | Alembic 基线迁移（36 张 ORM 表 + pgvector 扩展） | `app/alembic/versions/2026_11_29_2113_*.py` | **已完成**                                                                                 |
| P1-02 | 冻结 P1 数据库模型：10 张 `biz_*` 表             | model 文件 + 2 个 revision                  | **已完成**：组织域 `5dc778cdd2b1`（5 表）+ 周期与审批 `a36ba78a9a6a`（5 表），共 18 个外键 |
| P1-03 | 冻结接口契约                                     | 本看板 §4                                   | **已完成**（路径/权限码/分页/枚举/并发约束）                                               |
| P1-04 | 数据范围解析器                                   | `app/modules/perf/org/scope.py`             | **已完成**（三态返回 + `assert_dept_readable` + `apply_dept_scope`）                       |
| P1-05 | 菜单与权限种子                                   | `sys_menu.json` + 幂等补齐                  | **已完成**：18 节点（162→180），既有节点 ID 不变                                           |

### 2.2 并行任务（契约冻结后启动）

| ID    | 任务                                                  | 负责 | 依赖     | 文件范围                                                   | 状态       |
| ----- | ----------------------------------------------------- | ---- | -------- | ---------------------------------------------------------- | ---------- |
| P1-10 | 部门管理后端：CRUD、树、排序、状态、负责人            | A1   | P1-02/03 | `app/modules/perf/org/{controller,service,crud,schema}.py` | **已完成** |
| P1-11 | 飞书部门镜像：同步、只读查询、parent 推导             | A1   | P1-02    | `app/modules/perf/org/feishu_*.py`                         | **已完成** |
| P1-12 | 用户与角色后端：列表、角色分配（含部门作用域）、状态  | A1   | P1-02/03 | `app/modules/perf/org/user_*.py`                           | **已完成** |
| P1-13 | 数据范围解析器实现 + 8 角色种子                       | A1   | P1-04    | `app/modules/perf/org/scope.py`                            | **已完成** |
| P1-14 | 字段权限后端：对象/字段元数据、增删改、**服务端裁剪** | A1   | P1-02    | `app/modules/perf/org/field_perm_*.py`                     | **已完成** |
| P1-15 | 编制人授权后端                                        | A1   | P1-02    | `app/modules/perf/org/editor_auth_*.py`                    | **已完成** |
| P1-16 | 考核周期后端：周期 CRUD、排期任务、排序、状态、统计   | A1   | P1-02    | `app/modules/perf/period/*`                                | **已完成** |
| P1-17 | 公共审批能力：实例/节点/任务/日志 + 幂等与乐观锁      | A1   | P1-02    | `app/modules/perf/approval/*`                              | **已完成** |
| P1-18 | 飞书身份映射：`feishu_open_id` 绑定、按 open_id 查人  | A1   | P1-02    | `app/modules/perf/org/identity.py`                         | **已完成** |
| P1-20 | 前端 API 层 `src/api/module_perf/`                    | A2   | P1-03    | `frontend/web/src/api/module_perf/**`                      | **已完成** |
| P1-21 | 组织架构页（部门树 + 飞书树双 Tab）                   | A2   | P1-10/11 | `views/module_perf/org/**`                                 | **已完成** |
| P1-22 | 用户角色页                                            | A2   | P1-12    | `views/module_perf/user/**`                                | **已完成** |
| P1-23 | 字段权限页（对象 × 字段 × 角色矩阵）                  | A2   | P1-14    | `views/module_perf/field-perm/**`                          | **已完成** |
| P1-24 | 编制授权页                                            | A2   | P1-15    | `views/module_perf/editor-auth/**`                         | **已完成** |
| P1-25 | 考核周期页（时间轴 + 排序 + 状态）                    | A2   | P1-16    | `views/module_perf/period/**`                              | **已完成** |
| P1-30 | P1 权限与越权测试（8 角色 × 5 页面）                  | A4   | P1-2x    | 独立测试脚本                                               | 待开始     |
| P1-31 | P1 接口测试 + 前端构建/类型检查 + Playwright 截图     | A5   | P1-2x    | `tests/`、截图产物                                         | 待开始     |

## 3. P1 业务功能验收矩阵

> 判定一律以**实际运行结果**为准，每项须附证据（接口返回、截图、SQL 结果）。

| #     | 功能点   | 验收项                                | 判定标准                                                                       | 证据类型        |
| ----- | -------- | ------------------------------------- | ------------------------------------------------------------------------------ | --------------- |
| P1-A1 | 部门管理 | 新增/编辑/删除/排序/停用              | 与妙搭 `org` 接口行为一致：字段、校验、错误码                                  | 接口对比表      |
| P1-A2 | 部门管理 | 删除前置校验                          | 存在关联用户/合约时拒绝删除，提示与旧系统一致                                  | 用例记录        |
| P1-A3 | 部门树   | 32 个考核部门迁移后层级正确           | `parent_id` 由飞书链推导，23 条可匹配、其余挂根                                | SQL 结果        |
| P1-A4 | 飞书镜像 | 280 条部门只读展示、可同步            | 同步幂等；改名不覆盖本地考核部门                                               | 用例 + 行数     |
| P1-B1 | 人员     | 用户列表、搜索、状态切换              | 字段与旧 `users` 一致（姓名/工号/部门/状态）                                   | 接口对比        |
| P1-B2 | 角色     | 一人多角色、角色带部门作用域          | `sys_user_roles` 61 条 + `biz_user_role_dept` 91 条迁移正确                    | SQL 结果        |
| P1-B3 | 角色     | 8 角色码不变                          | `dept_head/editor/emt/coo/ceo/president_office_ops/system_admin/data_provider` | 字典核对        |
| P1-C1 | 数据权限 | 11 种 `DataScopeType` 全部可表达      | 逐角色逐页面返回的部门集合与 `PAGE_PERMISSION_CONFIG` 一致                     | 对照表          |
| P1-C2 | 数据权限 | 按**数据归属部门**过滤                | 构造"他部门创建"数据，验证不可见（区别于 FastStack 原生的创建人过滤）          | 越权用例        |
| P1-C3 | 数据权限 | 越权直连接口                          | 返回 403 且不泄露记录是否存在                                                  | 越权用例        |
| P1-D1 | 字段权限 | hidden/read/edit 三级                 | 服务端裁剪出参：hidden 字段不出现在响应中                                      | 接口返回        |
| P1-D2 | 字段权限 | 优先级                                | 人员级 > 角色级（多角色取最高）；未配置按可见可编辑                            | 用例            |
| P1-D3 | 字段权限 | 180 条配置迁移                        | 按新字段模型重映射后播种，数量与对象分布可对账                                 | SQL 结果        |
| P1-E1 | 编制授权 | 授权后编辑器可代录                    | 仅对授权 module 生效，其他模块仍不可编辑                                       | 用例            |
| P1-F1 | 考核周期 | 周期 CRUD                             | 周期编码不再硬编码，可新增新年份                                               | 用例            |
| P1-F2 | 考核周期 | 排期任务                              | 13 条任务迁移后 phase/task/日期/责任角色正确                                   | SQL 结果        |
| P1-F3 | 考核周期 | 排序与状态                            | 拖拽排序持久化；状态流转与旧系统一致                                           | 用例 + 截图     |
| P1-G1 | 公共审批 | 实例/节点/任务/日志四表可用           | 能创建实例、推进节点、记录意见                                                 | 单测            |
| P1-G2 | 公共审批 | 幂等与并发                            | 同一 `(instance,node,operator)` 重复提交只生效一次；乐观锁阻止覆盖             | 并发用例        |
| P1-H1 | 飞书身份 | open_id 绑定与查人                    | 同一 open_id 唯一；未绑定用户可识别并提示                                      | 用例            |
| P1-I1 | 回归     | 既有系统功能不受影响                  | 登录、用户/角色/菜单/字典/参数页、AI 页面全部可用                              | 回归清单        |
| P1-I2 | 构建     | 后端 lint/type、前端 type-check/build | 零错误                                                                         | 命令输出        |
| P1-I3 | 视觉     | 5 个新页面截图                        | 复用 FastStack 布局与组件，无自定义公共样式                                    | Playwright 截图 |

### 3.1 旧系统缺陷记录（P1 相关，影响验收口径）

| #   | 缺陷                                                                                                                                 | 事实依据                                                                                      | 对 P1 的影响                                                                           |
| --- | ------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| D1  | **字段权限在服务端从未生效**：`isFieldVisible` 全仓 0 调用；`getFieldPermissions` 仅 2 个写路径调用                                  | `permission.service.ts:406-425`、`contracts.service.ts:600`、`data-collection.service.ts:273` | 新系统按**文档化语义**在服务端强制裁剪，属行为变更，需业务确认（Q10）                  |
| D2  | 前端口径与后端口径相反：前端合并取"最严格"，后端取"最宽松"                                                                           | `permission.service.ts:366-399`                                                               | 新系统统一为"人员级 > 角色级，同级取最宽松"                                            |
| D3  | 人员级覆盖受行顺序影响（无 `ORDER BY`），角色行可能覆盖已写入的人员行                                                                | 同上                                                                                          | 新系统按权重比较，不依赖行序                                                           |
| D4  | **编制人授权从未生效**：`user_roles` 中 `role='editor'` 为 **0 行**，而 editor 是前置门槛                                            | `permission.service.ts:446-496` + 数据核对                                                    | 按设计意图实现，作为新增可用能力                                                       |
| D5  | 授权模块码不一致：数据里是 `target_setting`，后端判定用 `contract`                                                                   | `editor_authorizations` 数据 vs `contracts.service.ts:2039-2056`                              | 迁移时统一模块码字典                                                                   |
| D6  | 写权限只查 `editor_open_ids` 忽略 `authorized_modules`                                                                               | `contracts.service.ts:2039-2056`                                                              | 新系统读/写都按模块校验                                                                |
| D7  | 字段权限 PUT 为按对象全量覆盖，前端只提交差量 → 配置丢失                                                                             | user-management service                                                                       | 新系统保存语义改为显式全量，前端提交完整对象                                           |
| D8  | 180 条配置全部为 `target_type='role'`、同一时间戳批量生成，无人员级配置                                                              | `field_permissions.jsonl`                                                                     | 视为 `init-defaults` 基线，迁移后按新字段模型重播种                                    |
| D9  | **工作台 KPI 是硬编码 mock**：`contractTotal=3`、`selfEvalTotal=5`、`scoreReviewTotal=4` 为初始值，且 `catch` 吞异常后回落到这些假值 | `server/modules/summary/summary.service.ts:1528-1593`                                         | 新系统一律按真实表统计；查不到就是 0 或明确空态，禁止回落假值                          |
| D10 | **`strategy-support` 接口在服务端根本不存在**，前端仍调用 `/api/summary/strategy-support`                                            | `client/src/api/summary.ts:188-210` vs `summary.controller.ts` 无对应路由                     | G1：新系统按 `StrategySupportRecord` 的 7 个字段新建 `biz_strategy_support` 并实现读写 |

## 4. 接口契约（P1 冻结）

> 冻结后前后端按此实现，任何偏离必须先改本节并由主 Agent 同步两侧。

### 4.1 全局约定

| 项   | 约定                                                                                                                   |
| ---- | ---------------------------------------------------------------------------------------------------------------------- |
| 前缀 | `/api/v1/perf/<域>`，域 ∈ `dept` `feishu-dept` `user` `role` `field-perm` `editor-auth` `period` `schedule` `approval` |
| 响应 | 统一 `ResponseSchema[T]`，业务异常抛 `app.core.exceptions` 中的类型                                                    |
| 分页 | 入参 `PaginationQueryParam`（`page_no`/`page_size≤100`/`order_by` JSON 串），出参 `PageResultSchema[T]`                |
| 时间 | `DateTimeStr`，统一带时区                                                                                              |
| 删除 | 逻辑删除（`is_deleted`），物理删除不开放                                                                               |
| 权限 | 每个接口 `Security(AuthPermission(["module_perf:<资源>:<操作>"]))`                                                     |
| 主键 | 对外一律用 `int id`；`uuid` 仅作迁移键                                                                                 |

### 4.2 路由与权限码

| 域          | 方法 + 路径                    | 权限码                           | 说明                                            |
| ----------- | ------------------------------ | -------------------------------- | ----------------------------------------------- |
| dept        | `GET /dept/tree`               | `module_perf:dept:query`         | 部门树（含业务画像）                            |
|             | `GET /dept/list`               | `module_perf:dept:query`         | 分页列表                                        |
|             | `GET /dept/detail/{id}`        | `module_perf:dept:query`         | 详情                                            |
|             | `POST /dept/create`            | `module_perf:dept:add`           | 新建（含 `biz_dept_profile`）                   |
|             | `PUT /dept/update/{id}`        | `module_perf:dept:edit`          | 修改                                            |
|             | `DELETE /dept/delete`          | `module_perf:dept:delete`        | 逻辑删除，**存在子部门或关联用户时拒绝**        |
|             | `PATCH /dept/status/batch`     | `module_perf:dept:edit`          | 批量启停                                        |
| feishu-dept | `GET /feishu-dept/tree`        | `module_perf:feishu:query`       | 飞书全公司树（只读）                            |
|             | `POST /feishu-dept/sync`       | `module_perf:feishu:sync`        | 全量同步（幂等）                                |
|             | `GET /feishu-dept/sync/status` | `module_perf:feishu:query`       | 最近同步批次                                    |
| user        | `GET /user/list`               | `module_perf:user:query`         | 按数据范围过滤                                  |
|             | `GET /user/detail/{id}`        | `module_perf:user:query`         | 详情（含角色与部门作用域）                      |
|             | `PUT /user/roles/{id}`         | `module_perf:user:assign`        | **全量替换**角色授予（含部门作用域）            |
|             | `GET /user/roles/{id}`         | `module_perf:user:query`         | 查询角色授予                                    |
|             | `PATCH /user/status`           | `module_perf:user:edit`          | 启用/停用                                       |
| role        | `GET /role/list`               | `module_perf:role:query`         | 8 个业务角色（只读）                            |
| field-perm  | `GET /field-perm/objects`      | `module_perf:field_perm:query`   | 对象与字段元数据                                |
|             | `GET /field-perm/list`         | `module_perf:field_perm:query`   | 按对象查询配置                                  |
|             | `PUT /field-perm/save`         | `module_perf:field_perm:edit`    | **按对象全量覆盖**（前端提交完整对象）          |
|             | `POST /field-perm/init`        | `module_perf:field_perm:edit`    | 生成默认基线，幂等                              |
| editor-auth | `GET /editor-auth/list`        | `module_perf:editor_auth:query`  | 按部门聚合                                      |
|             | `POST /editor-auth/create`     | `module_perf:editor_auth:add`    | 授权                                            |
|             | `DELETE /editor-auth/delete`   | `module_perf:editor_auth:delete` | 撤销                                            |
| period      | `GET /period/list`             | `module_perf:period:query`       | 周期列表                                        |
|             | `POST /period/create`          | `module_perf:period:add`         | 新建周期                                        |
|             | `PUT /period/update/{id}`      | `module_perf:period:edit`        | 修改                                            |
|             | `PATCH /period/current/{id}`   | `module_perf:period:edit`        | 设为当前（全局唯一）                            |
| schedule    | `GET /schedule/list`           | `module_perf:schedule:query`     | 按周期查询排期                                  |
|             | `POST /schedule/create`        | `module_perf:schedule:add`       | 新建任务                                        |
|             | `PUT /schedule/update/{id}`    | `module_perf:schedule:edit`      | 修改                                            |
|             | `PATCH /schedule/reorder`      | `module_perf:schedule:edit`      | 批量重排（传 id 有序数组）                      |
|             | `PATCH /schedule/status/{id}`  | `module_perf:schedule:edit`      | 更新任务状态                                    |
| approval    | `GET /approval/todo`           | `module_perf:approval:query`     | 我的待办                                        |
|             | `GET /approval/instance/{id}`  | `module_perf:approval:query`     | 实例详情（含节点与流水）                        |
|             | `POST /approval/submit`        | `module_perf:approval:submit`    | 提交                                            |
|             | `POST /approval/approve`       | `module_perf:approval:approve`   | 通过                                            |
|             | `POST /approval/reject`        | `module_perf:approval:approve`   | 驳回                                            |
|             | `POST /approval/withdraw`      | `module_perf:approval:submit`    | 撤回                                            |
| dashboard   | `GET /dashboard`               | `module_perf:dashboard:query`    | 工作台聚合（欢迎区/4 KPI/快捷入口/待办/6 阶段） |
|             | `GET /todos?limit=20`          | `module_perf:dashboard:query`    | 工作台待办展开                                  |

> **列表分页口径（2026-11-29 修正）**：`/period/list`、`/schedule/list`、`/editor-auth/list` 原实现返回裸数组，与前端 `useTable` 要求的 `PageResultSchema` 不符，已统一改为分页返回。`editor-auth` 的分页单位是**部门分组**而非授权行。

### 4.3 枚举（与旧系统对齐）

| 枚举         | 取值                                                                                                                                                                                                                                | 来源                            |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------- |
| 角色码       | `dept_head` `editor` `emt` `coo` `ceo` `president_office_ops` `system_admin` `data_provider`                                                                                                                                        | `shared/api.interface.ts:1`     |
| 数据范围     | `all` `self_dept` `self_and_authorized_dept` `subordinate_dept` `self_submitted` `self_and_authorized_submitted` `subordinate_submitted` `self_responsible` `self_responsible_or_dept` `self_responsible_or_authorized_dept` `none` | `shared/api.interface.ts`       |
| 字段权限级别 | `hidden` `read` `edit`（权重 0/1/2）                                                                                                                                                                                                | `permission.service.ts:262-266` |
| 字段权限对象 | `contract_target` `self_evaluation` `score_review` `data_collection` `perf_summary`                                                                                                                                                 | `permission.service.ts:271-334` |
| 审批节点     | `review` `emt` `coo` `ceo` `ops`                                                                                                                                                                                                    | 合约 4 级 / 指标变更 3 级       |
| 审批动作     | `submit` `resubmit` `approve` `reject` `withdraw` `admin_bypass`                                                                                                                                                                    | 审计 B.3                        |
| 排期状态     | `not_started` `in_progress` `completed` `overdue`                                                                                                                                                                                   | `schedule.status`               |

### 4.4 权限与并发约束

| 项       | 规则                                                                                                           |
| -------- | -------------------------------------------------------------------------------------------------------------- |
| 数据范围 | 所有列表/详情经 `resolve_scope_dept_ids(auth, resource)`：`None`=不限制，`[]`=无权限，`list`=限定部门          |
| 角色聚合 | **多角色取并集**；任一带 `all` 则不受限；禁止用 `sys_role.data_scope` 字段做业务页过滤（该字段语义与业务不符） |
| 越权     | 详情接口必须校验记录归属部门 ∈ 可访问集合，否则 403 且不泄露存在性                                             |
| 审批幂等 | 同一 `(instance_id, node_seq, operator_id)` 重复提交只生效一次；实例 `version` 列做乐观锁                      |
| 审批事务 | 节点推进 + 流水写入 + 单据状态回写在**同一事务**内                                                             |
| 全量替换 | `PUT /user/roles/{id}`、`PUT /field-perm/save` 为显式全量覆盖，前端必须提交完整集合                            |

## 5. 业务页面映射矩阵（原系统 → PerfFast）

> 依据：妙搭源码盘点（`/tmp/perffast-audit/p2/A-ia-inventory.md`）。
> **口径修正**：`pages/` 30 个目录 → 业务页 **28**（排除 ExamplePage/NotFound）；`app.tsx` 29 个 `<Route>` = **27 个业务路由** + 首页重定向 + 通配；其中 `strategy-support` 有权限位但无路由，是死页。
> 复杂度分级：**A（复杂业务视图）11 个 / B（中等）15 个 / C（标准列表）2 个**。

### 5.1 原系统信息架构（必须保留的菜单层级）

固定左侧可折叠侧边栏（非 Flyout Dock），菜单 2 层，页面内再叠 Tab/抽屉，最大 4 层深度。

```
工作台                              /dashboard               单页直点
战略
 ├ 战略仪表盘                       /strategy-dashboard
 ├ 战略地图                         /strategy-map
 └ 季度跟踪                         /quarterly-tracking
指标管理
 ├ 指标管理                         /index-management
 ├ 指标库                           /index-library
 ├ 指标变更审批                     /index-change-approval
 └ 待确认指标库                     /pending-index-library
经营合约审批
 ├ 经营合约目标制定                 /contract-target
 ├ 目标制定                     /contract-approval
 ├ 待签约                           /pending-sign
 ├ 我的合约                         /my-contract
 └ 总表                             /contract-summary
经营合约评价
 ├ 指标自评                         /self-evaluation
 ├ 指标初评                         /initial-review
 ├ 得分评审                         /score-review
 ├ 述职打分                         /presentation-score
 ├ 绩效汇总                         /perf-summary
 └ 跨部门互评                       /cross-review
运营管理
 ├ 考核排期                         /assessment-schedule
 ├ 编辑者授权                       /editor-auth
 ├ 数据合集                         /data-collection
 └ 组织架构                         /org-management
系统管理
 ├ 用户与角色管理                   /user-role-mgmt
 ├ 字段权限                         /field-permission
 └ 审计中心                         /audit-center
（非菜单）经营合约详情               /contracts/:id            仅从总表/我的合约跳入
（死页）  战略执行支撑度             /strategy-support         有权限位无路由
```

**PerfFast 现状对照**：侧边栏当前只有「绩效管理」一个分组 6 项，缺 5 个分组、缺 21 个页面，菜单层级与原名不一致（需按上表重建）。

### 5.2 最复杂的三个页面（禁止 CRUD 化）

| 页面             | 规模    | 关键技术点                                                  |
| ---------------- | ------- | ----------------------------------------------------------- |
| 战略地图         | 1126 行 | 自研树布局 + SVG 贝塞尔连线 + 缩放平移画布 + 侧滑详情       |
| 用户与角色管理   | 2256 行 | 3 Tab（用户/角色/部门）联动，全库最大单文件                 |
| 经营合约目标制定 | 1678 行 | 行内可编辑矩阵 + 战略行锁定 + 权重校验 + 指标库/AI 三源合并 |

### 5.3 首页工作台真实构成（修正先前判断）

**5 个区块，无图表，只调 2 个接口**（`/api/summary/dashboard`、`/api/summary/todos`）：

| 区块              | 内容                                |
| ----------------- | ----------------------------------- |
| 1 欢迎区          | 问候语 + 角色 + 部门 + 考核周期提示 |
| 2 KPI 卡 ×4       | 业务指标（不可下钻）                |
| 3 快捷入口宫格 ×8 | 按角色展示的常用页面入口            |
| 4 待办清单        | 来自 `/summary/todos`               |
| 5 绩效流程步骤条  | 6 个阶段进度                        |

> 先前我以为首页是"图表看板"，错了。正确形态是**业务驾驶舱**：KPI + 待办 + 流程进度，正好对应「围绕组织绩效业务」的要求。

> 现状口径：`已完成` / `部分`（有页面但形态或功能不完整）/ `未开始` / `不需要`。
> **验收要求**：复杂页面（战略地图、合约矩阵、审批流、评分、看板）不得以普通 CRUD 表格交付。

| #   | 原路由 | 原页面 | 原页面形态 | PerfFast 现状 | 计划 | 差距说明 |
| --- | ------ | ------ | ---------- | ------------- | ---- | -------- |

| 1 | `dashboard` | 工作台 | 看板：概览卡+待办+统计 | **未开始** | P5 | FastStack 默认工作台仍在用，业务指标未接 |
| 2 | `strategy-map` | 战略地图 | 图形化战略地图（连线/节点） | **未开始** | P2 | 核心页，禁止用表格替代 |
| 3 | `strategy-dashboard` | 战略看板 | 图表看板（多图+钻取） | **未开始** | P2 | |
| 4 | `strategy-support` | 战略支撑 | 未挂路由（原系统亦未挂） | **待定** | P2 | 确认是否废弃 |
| 5 | `index-library` | 指标库 | 列表+分类树+AI建议 | **未开始** | P2 | |
| 6 | `index-management` | 指标管理 | 列表+批量操作 | **未开始** | P2 | |
| 7 | `index-change-approval` | 指标变更审批 | 审批流页面（状态+时间轴） | **未开始** | P2 | |
| 8 | `pending-index-library` | 待入库指标 | 候选池列表+提交 | **未开始** | P2 | 原系统 0 行数据 |
| 9 | `contract-target` | 目标制定 | 指标矩阵编辑（行=指标/列=目标值权重） | **未开始** | P3 | 核心页，非普通表单 |
| 10 | `contract-approval` | 合约审批 | 审批工作台（待办+详情+流转） | **未开始** | P3 | 4 级审批 |
| 11 | `contract-summary` | 合约总表 | 汇总表+多条件筛选+导出 | **未开始** | P3 | |
| 12 | `my-contract` | 我的合约 | 列表+状态标签 | **未开始** | P3 | |
| 13 | `pending-sign` | 待签约 | 列表+签署入口 | **未开始** | P3 | |
| 14 | `contracts/:id` | 合约详情 | 详情页：目标明细+审批时间轴+签约态 | **未开始** | P3 | |
| 15 | `self-evaluation` | 指标自评 | 分组表格+行内编辑+进度档 | **未开始** | P4 | |
| 16 | `initial-review` | 初审 | 列表+打分+批量通过/驳回 | **未开始** | P4 | |
| 17 | `score-review` | 得分评审 | 左列表右详情+四类调整+实时重算 | **未开始** | P4 | 核心页 |
| 18 | `presentation-score` | 述职评分 | 评委打分表+去极值展示 | **未开始** | P4 | 原系统功能未上线 |
| 19 | `cross-review` | 交叉评审 | 模板化评审表单 | **未开始** | P4 | |
| 20 | `perf-summary` | 绩效汇总 | 汇总表+PBC分档+排名 | **未开始** | P5 | 核心页 |
| 21 | `assessment-schedule` | 考核排期 | 甘特时间轴+拖拽排序 | **未开始** | P1 未做 | 原计划在 P1，实际未实现 |
| 22 | `quarterly-tracking` | 季度跟踪 | 跟踪表+目标达成进度 | **未开始** | P4 | |
| 23 | `data-collection` | 数据合集 | 填报表单+附件+状态 | **未开始** | P5 | |
| 24 | `org-management` | 组织架构 | 双 Tab：业务部门 + 飞书部门树 | **部分** | P1 | PerfFast 已做两页，但为 CRUD 形态，非双 Tab 合一 |
| 25 | `editor-auth` | 编辑者授权 | 部门×人×模块授权 | **部分** | P1 | 已实现，形态与原型待对齐 |
| 26 | `user-role-mgmt` | 用户角色管理 | 用户列表+角色分配 | **部分** | P1 | 已实现，缺角色部门作用域可视化 |
| 27 | `field-permission` | 字段权限 | 对象×字段×角色矩阵 | **部分** | P1 | 已实现矩阵，契约分页缺陷待修 |
| 28 | `audit-center` | 审计中心 | 操作日志查询+详情 | **未开始** | P5 | |
| 29 | `NotFound` | 404 | — | **不需要** | — | |

**统计**：28 个业务页中，已完成 **0**、部分 **4**（组织架构/编辑授权/用户角色/字段权限，均为 CRUD 形态需返工）、未开始 **23**、死页 **1**（strategy-support 待确认是否废弃）。

## 6. 复杂页面实施契约（依据 `/tmp/perffast-audit/p2/B-complex-pages.md`）

### 6.1 难点排序（与直觉相反）

| 排名 | 页面                 | 规模    | 为何难                                                                                                                                                      |
| ---- | -------------------- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1    | **经营合约目标制定** | 1678 行 | 一张表内 **4 种数据来源 × 7 个字段的锁定矩阵** + 三条权重不变式（战略权重锁定、其余 = 100−战略、合计必须 =100 才可提交）+ 内联编辑 + 指标库/AI 两个追加通道 |
| 2    | **战略地图**         | 1126 行 | 布局+缩放+连线是一个整体算法，其中约 500 行可被 **VueFlow + dagre** 替代                                                                                    |
| 3    | **数据合集**         | 1287 行 | 两段字段组双权限 + 三个自研选择器                                                                                                                           |

### 6.2 必须新写的组件（16 项，约 2.0k 行）

`FaStrategyFlowCanvas`(240) · `FaStrategyNodeCard`(130) · `FaEditableTargetTable`(320) · `FaAiSuggestionPanel`(170) · `FaTargetLibraryPicker`(150) · `FaSelfEvalGroupTable`(180) · `FaScoreBoardTable`(120) · `FaApprovalMasterDetail` · `FaApprovalTimeline` · `FaReviewSheet` · `FaWeightedScoreFormula` · `FaAdjustPairCard` · `FaFixedActionBar` + 3 个跨页小件

**直接复用、禁止重写**：`views/module_perf/period/index.vue`（680 行，已含分组+拖拽）、`field-perm/index.vue`（240 行矩阵）、`editor-auth/index.vue`（396 行）、`FaTableV2`（宽表首选）、`FaEcharts`、`FaJsonPretty`。

### 6.3 十个简化陷阱（前三个致命）

| #   | 陷阱                                                | 后果                                                                                                  |
| --- | --------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| 1   | 把 `weight`/`capScore` 从 string 改成 number        | 丢失"未填"语义，权重校验失真                                                                          |
| 2   | 用一个 `editable` 布尔代替"4 来源 × 7 字段"锁定矩阵 | 战略指标可被编辑/删除、权重锁定失效                                                                   |
| 3   | 照抄自评页的三个得分列                              | 后端 `SelfEvaluationItem` 根本没这三个字段，是原系统半成品 bug，照抄即错位                            |
| 4   | 把三套权重公式当成一套                              | 初审 `w/Σw`、得分评审 `w/Σw + 4 项加减`、合约 `Σw=100` 硬约束，**必须抽成一个组件**，最终分由后端直出 |

### 6.4 后端接口缺口（14 条，前三条阻塞）

| ID      | 缺口                                                                                     | 影响                        |
| ------- | ---------------------------------------------------------------------------------------- | --------------------------- |
| G1      | `strategy-support` 接口**全仓不存在**，前端有调用                                        | 战略支撑度页 100% 不可用    |
| G2      | 战略树筛选契约错位（前端传 `ownerName`/`deptName`，后端按 `leaderOpenId`/`deptId` 比较） | 仪表盘两个筛选恒为空        |
| G3/G4   | 战略树层级数据造假（进度/风险写死，档位塞进 `progressGrade`）                            | 展示失真                    |
| G5      | 无业务审计存储（FastStack 只有 HTTP 层日志）                                             | 审计中心须新建 `perf/audit` |
| G6      | 合约初审调整不校验"调整后权重合计=100"                                                   | 可写出 105% 的合约          |
| G7      | 自评三列后端无字段                                                                       | 需后端补或前端删列          |
| G11/G14 | 授权与审计存 openId 无姓名 / 筛选参数类型不一致                                          | 页面显示 `on_xxxxx`         |

## 7. 进度记录

| 日期       | 阶段 | 内容                                                                                                                                                                                                                                                                                                                             | 结果            |
| ---------- | ---- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- |
| 2026-11-29 | P0   | 目录嵌套修复、Git 重建、配置隔离                                                                                                                                                                                                                                                                                                 | 完成，见方案 §5 |
| 2026-11-29 | P0.5 | Alembic 基线迁移生成并在空库验证（37 表 + vector 扩展）                                                                                                                                                                                                                                                                          | 完成            |
| 2026-11-29 | P1   | 组织域模型冻结：`biz_dept_profile`/`biz_feishu_dept`/`biz_user_role_dept`/`biz_field_permission`/`biz_editor_auth`，迁移 `5dc778cdd2b1` 已应用                                                                                                                                                                                   | 完成            |
| 2026-11-29 | P1   | 规格抽取：组织身份、字段权限、周期与审批 3 份全部到手                                                                                                                                                                                                                                                                            | 完成            |
| 2026-11-29 | P1   | 契约冻结、scope 解析器、菜单种子（18 节点）                                                                                                                                                                                                                                                                                      | 完成            |
| 2026-11-29 | P1   | 后端 9 域 38 接口实现并注册 `/perf`；前端 6 页 + API 层（3238 行），type-check 0 错误                                                                                                                                                                                                                                            | 完成            |
| 2026-11-29 | P1   | ETL 试迁移：45 用户 / 32 部门 / 91 部门作用域 / 180 字段权限 / 13 排期                                                                                                                                                                                                                                                           | 完成            |
| 2026-11-29 | P1   | 接口实测：12 个 GET 全 200；周期/部门/审批写路径通过；重复审批 409；非管理员 4 接口全 403                                                                                                                                                                                                                                        | 完成            |
| 2026-11-29 | P1   | Playwright：登录页渲染正常；**6 个业务页截图被前端滑块验证码阻塞**                                                                                                                                                                                                                                                               | 阻塞            |
| 2026-11-29 | P1   | P1 模型全部冻结：`biz_period`/`biz_schedule` + `biz_approval_{instance,node,log}`，迁移 `a36ba78a9a6a` 已应用（审批表由 4 张收敛为 3 张，理由见模型 docstring）                                                                                                                                                                  | 完成            |
| 2026-11-29 | P1.5 | 信息架构对齐：FastStack 6 组演示菜单（`/system` `/monitor` `/swagger` `/generator` `/ai-assistant` `/task` 共 157 节点）置 `status=1` 停用，Web 端只剩 7 组业务菜单；`sys_menu.json` 同步                                                                                                                                        | 完成            |
| 2026-11-29 | P1.5 | 路由修复三处：①`route-loader` 把 `dashboard` 当壳层路径导致工作台 404；②`handleFirstLevelLeaf` 一级叶子自引用重定向；③`HOME_PAGE_PATH` 由 `/home` 改为 `/dashboard`，并移除 FastStack 演示首页的菜单注入                                                                                                                         | 完成            |
| 2026-11-29 | P1.5 | 分页契约统一：`/period/list`、`/schedule/list`、`/editor-auth/list` 由裸数组改 `PageResultSchema`（editor-auth 分页单位为部门分组）                                                                                                                                                                                              | 完成            |
| 2026-11-29 | P1.5 | Playwright 实测：登录 → 落地 `/#/dashboard`，侧边栏 7 组，工作台 5 区块渲染真实数据（2 个 KPI 真实 0、2 个"待上线"、8 快捷入口、6 阶段），零 pageerror                                                                                                                                                                           | 完成            |
| 2026-11-29 | P2   | 并行启动 4 个全栈模块代理：战略管理 / 指标管理 / 经营合约 / 数据合集+审计中心                                                                                                                                                                                                                                                    | 进行中          |
| 2026-11-29 | P1.5 | 补齐 P1 数据缺口：`feishu_departments` 280 行已迁入 `biz_feishu_dept`（原 ETL 显式推迟到 P6）。`biz_editor_auth` 为 0 行是正确结果——源库唯一一行指向被排除的测试账号。ETL 验收断言改为"迁移基线，允许应用内新增"语义                                                                                                             | 完成            |
| 2026-11-29 | P2   | 数据合集+审计中心模型：`biz_audit_log`（before/after 行级快照 JSONB + 模拟身份，G5 缺口）与 `biz_data_demand`（周期/部门/负责人三处外键），迁移 `b278424dab64`、`e9fcc363a95a` 已应用                                                                                                                                            | 完成            |
| 2026-11-29 | P2   | `etl_p2_audit_demand.py` 直读源库 `miaoda_perf`：`audit_logs` 57 → `biz_audit_log`、`data_demands` 12 → `biz_data_demand`；重跑 0 新增、57/12 跳过（按源 UUID 核对，应用内新增行不影响断言）。默认全量 57 行，`--exclude-demo` 可按方案 §7.8 排除 28 条 `switch_test_identity`                                                   | 完成            |
| 2026-11-29 | P2   | 新增 `/perf/audit`（列表+导出 xlsx）与 `/perf/demand`（列表/新建/修改/状态流转）6 个接口并注册 `/perf`；审批提交/通过/驳回接入审计写入侧 `record_audit_log`（同事务，实测可查）                                                                                                                                                  | 完成            |
| 2026-11-29 | P2   | 前端两页接真实接口：审计中心（多条件筛选 + before/after 差异对比 + 导出）、数据合集（四态区分 + 新建/编辑 + 白名单状态流转）；`sys_menu.json` 补 4 个 type=3 按钮。接口实测 20/20 通过，两页 type-check 0 错误                                                                                                                   | 完成            |
| 2026-11-29 | P2   | 战略域模型：`biz_strategy`/`biz_strategy_l1`/`biz_strategy_l2`/`biz_strategy_l1_tracking` + G1 新建 `biz_strategy_support`，迁移 `ec147ea38f4a` 已应用；L2 `dept_id` 为 nullable FK、`dept_name` 仅展示快照                                                                                                                      | 完成            |
| 2026-11-29 | P2   | `etl_p2_strategy.py` 直读源库 `miaoda_perf`：strategies 10 / level1 35 / level2 112 / tracking 25 → 目标库逐表一致，排除 0 行（策略四表无 §7.8 测试数据）；重跑 0 新增 0 更新、182 行全部跳过                                                                                                                                    | 完成            |
| 2026-11-29 | P2   | 新增 `/perf/strategy` 域 7 个接口（tree/stats/tracking periods/tracking list/tracking save/support list/support save），修复 G2（按姓名/部门展示名筛选）与 G3/G4（L2 不再伪造进度风险），G1 支撑度接口按旧前端契约补齐                                                                                                           | 完成            |
| 2026-11-29 | P2   | 前端战略三页接真实接口：仪表盘三级树+统计、地图纯 CSS/SVG 层级画布（缩放/平移/展开/搜索高亮/详情抽屉）、季度跟踪可编辑表+脏行保存；`PERF_STRATEGY_API_READY=true`，四态真实区分                                                                                                                                                  | 完成            |
| 2026-11-29 | P2   | 接口实测：super 全 200（树 10/35/112、跟踪 35 行、支撑度空表）；跟踪保存幂等、非法档位 422、不存在 L1 404；部门负责人实测仅见本人 4 条一级策略；Playwright 三页截图零 pageerror                                                                                                                                                  | 完成            |
| 2026-11-29 | P2   | 指标域模型：`biz_index_library` + `biz_index_library_dept`（`depts` 顿号文本拆 M:N）+ `biz_index_change`（before/after JSONB）；旧 `pending_index_library` 不建表，候选语义由 `is_pending_inclusion` + 状态机表达，迁移 `dde0dfa9d896` 已应用                                                                                    | 完成            |
| 2026-11-29 | P2   | `etl_p2_index.py` 直读源库：index_library 161 → 指标库 161、部门链接 250；index_change_approvals 2 → 变更单 2；pending_index_library 0 不迁移；重跑 0 新增、163 行全部跳过                                                                                                                                                       | 完成            |
| 2026-11-29 | P2   | `depts` 解析：155 行可精确解析，6 行「等N个部门」截断文本置 `depts_truncated=true` 只保留原文；13 个名称不在 32 个考核部门主数据内（10 行无任何链接），按方案 Q8 保留原文，不造部门                                                                                                                                              | 完成            |
| 2026-11-29 | P2   | 新增 `/perf/index` 15 个接口：指标库列表/详情/选项、新增/修改/删除申请（三轮审批）、变更审批列表/详情/通过/驳回、待确认指标列表/新建/修改/删除/提交收录；权限码 `module_perf:index:*`，`sys_menu.json` 补 10 个 type=3 按钮                                                                                                      | 完成            |
| 2026-11-29 | P2   | 前端四页接真实接口：指标管理（申请+审批提示）、指标库（FaTableV2 宽表+详情抽屉）、变更审批（类型 Tab+before/after 差异+三轮时间轴+通过/驳回）、待确认指标库（候选 CRUD+收录提交）；删除「未实现」态，`module_perf.index.*` i18n zh/en 同步                                                                                       | 完成            |
| 2026-11-29 | P2   | 接口实测 15/15 通过（6 GET + 9 写路径，含三轮审批落地、重复审批 409、驳回、提交流转）；Playwright 四页截图零 pageerror、零接口失败；指标库 161 行、分类 19 个、待确认库真实空态（源表 0 行）                                                                                                                                     | 完成            |
| 2026-11-29 | P3   | 合约域模型：`biz_contract`（部门×周期唯一、审批 7 态 + 签约 4 态）+ `biz_contract_target`（`targets_detail` 逐行重建、来源决定锁定矩阵）+ `biz_contract_approval`（审批/签约流水），迁移 `d730ce9ec84b` 已应用                                                                                                                   | 完成            |
| 2026-11-29 | P3   | `etl_p2_contract.py` 直读源库 `miaoda_perf`：`contracts` 2 → `biz_contract` 2、`targets_detail` 12 → `biz_contract_target` 12（逐合约 6/6 核对 PASS）；旧 `targets` 表 2 行孤儿全程不读不迁；重跑 0 新增、2/12 更新（按源 UUID 幂等）                                                                                            | 完成            |
| 2026-11-29 | P3   | 新增 `/perf/contract` 16 个接口并注册 `/perf`：列表/我的/待审批/待签约/总表/统计/选项/目标矩阵/战略承接/指标库选项/保存/提交/通过/驳回/签署；G6 三处权重校验（保存时权重齐备必须 =100、提交必须 =100、初审调整后必须 =100）、来源锁定服务端兜底、状态流转 `UPDATE ... WHERE 状态=期望值` 防并发                                  | 完成            |
| 2026-11-29 | P3   | 前端合约五页接真实接口：目标制定（4 来源 × 7 字段逐格锁定、战略承接自动带入、指标库选择、手工新增、权重三条不变式）、审批主从工作台（待办列表 + 目标明细 + 时间轴 + 初审增量调整）、待签约（三页签 + 签署）、我的合约（列表 + 详情抽屉）、合约总表（6 张真实 KPI + CSV 导出）；`PERF_CONTRACT_API_READY=true`，type-check 0 错误 | 完成            |
| 2026-11-29 | P3   | 接口实测：16 个 GET 全 200 且返回真实数据；G6 反例（保存 105% / 初审 +5→105%）均 400 拒绝，正例（保存 100% / 初审 -5+5→100%）通过；完整链路 draft→驳回→重提→初审→EMT→COO→CEO→乙方签署 全 200，重复签署 409                                                                                                                       | 完成            |
| 2026-11-29 | P3   | `sys_menu.json` 合约五页补 7 个 type=3 按钮（保存目标/提交审批/审批通过/审批驳回/签署合约/查看详情×2）；Playwright 五页截图零 pageerror、零接口失败                                                                                                                                                                              | 完成            |
| 2026-11-29 | P3   | 待联调：AI 建议通道留待 P6（按钮明示未接入，不造假数据）；工作台 `contract_count` 仍为 `not_implemented`，且合约审批未写入 `biz_approval_instance`，工作台「待我审批」不含合约待办——需 P5 工作台与通用审批引擎统一接线                                                                                                           | 待联调          |
| 2026-11-29 | P4   | 评价域模型：`biz_self_eval`/`biz_cross_review`/`biz_score_review`/`biz_presentation_score` + `biz_perf_summary`，迁移 `aba588067bf6` 已应用。不建到 `biz_contract_target` 的外键，指标名称/权重/目标以快照落库；得分 `Numeric(8,2)`、系数 `Numeric(8,4)` 分精度                                                                  | 完成            |
| 2026-11-29 | P4   | `etl_p2_review.py` 直读源库：self 2 / score 1 / cross 2 / presentation 0 / summary 30 → 目标库一致；默认按 §7.8 排除 `自动化测试提交`/`E2E测试提交`/`测试校准E2E`（cross 0、summary 29），`--include-demo` 用于测试库；重跑 0 新增、35 行全部更新（按源 UUID 幂等）                                                              | 完成            |
| 2026-11-29 | P4   | 源库 `score_reviews.final_score=72` 与其 `indicator_details` 口径不符（(65×40+40×30)/100=38），ETL 按 §9.4 `calculateWeightedScore` 重算为 38，保证列表/详情/汇总一致；`emt_score=72` 作为历史阶段快照保留                                                                                                                       | 完成            |
| 2026-11-29 | P4   | 新增 `/perf/review` 19 个接口 + `/perf/summary` 5 个接口并注册 `/perf`：自评查询/保存/提交/发起评审、初审查/通过/驳回、得分评审查/详情/校正/通过/驳回、述职查/保存、互评模板/部门/提交、汇总列表/统计/重算/校准/存档；权限码 `module_perf:review:*`                                                                              | 完成            |
| 2026-11-29 | P4   | G7 结论：原自评页「单项得分/加权得分/封顶分」三列在后端与 `targets` 表中均无字段，原页面也只有表头无单元格（半成品错位），按看板要求**删列**而非补假字段；自评页只保留指标快照 + 进度 7 档 + 两段文字                                                                                                                            | 完成            |
| 2026-11-29 | P4   | 前端六页接真实接口：自评（分组表格+行内编辑+草稿/提交/发起评审）、初评（主从两栏+加权公式+通过/驳回）、得分评审（主从两栏+细项校正+四类调整+实时最终分）、述职（评委矩阵+去极值实时展示+新增打分）、互评（部门类型 Tab+已评/待评卡片+我的提交）、汇总（多级表头宽表+PBC 卡片+校准/重算/存档）；`PERF_REVIEW_API_READY=true`      | 完成            |
| 2026-11-29 | P4   | `sys_menu.json` 六页补 13 个 type=3 按钮（保存/提交/发起/初审通过/初审驳回/保存校正/评审通过/评审驳回/保存打分/重算/校准/存档/提交互评），DB 同批插入；i18n zh/en 同步新增键                                                                                                                                                     | 完成            |
| 2026-11-29 | P4   | 验收：`pnpm run type-check` 0 错误；12 个 GET + 13 个写路径实测 200；`pytest tests/test_review_calc.py` 26 passed（含 3/5 个分数的去极值、`/100` 加权、七档阈值边界）；Playwright 六页截图零 pageerror、零接口失败                                                                                                               | 完成            |
| 2026-11-29 | P4   | 待联调：自评指标来源已接`已签约合约目标`（无自评行时以 draft 占位，首次保存落库），但合约审批通过后未自动批量生成自评行；述职页原系统无新建入口，本轮补「新增打分」选择部门；跨部门互评源库 2 行均为测试数据且模板 `流程IT`/评价人未映射到考核部门与用户，仅作快照保留                                                           | 待联调          |
