# PerfFast 开发与测试环境对账

采样日期为 2026 年 12 月 6 日（北京时间）。以下数据库差异以本次本地迁移前的只读快照为准。测试服务器只读，未发布本次修复。

## 运行环境与构建产物

| 项目                                    | 本地开发                                                  | 5181 测试环境                                                                            |
| --------------------------------------- | --------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| 源码或实际发布提交                      | `432bb13517aaeedbdbe85e3b630f7778e5fd5a45`                | `432bb13517aaeedbdbe85e3b630f7778e5fd5a45`                                               |
| 运行版本                                | `1.0.0`                                                   | `1.0.0`                                                                                  |
| Web 与后端                              | Vite 5180 和 Uvicorn 8001 直接运行                        | Nginx `nginx:1.25-alpine` 和 `perffast-backend:432bb13517aaeedbdbe85e3b630f7778e5fd5a45` |
| 当前数据库迁移（采样时）                | `20261206_strategy_year_backfill`                         | `20261206_strategy_year_backfill`                                                        |
| 对应源码或容器的 Alembic head（采样时） | `20261206_strategy_year_backfill`                         | `20261206_strategy_year_backfill`                                                        |
| 本次本地升级后                          | current 与工作区 head 均为 `20261206_menu_icon_reconcile` | current 与运行镜像的 head 仍为 `20261206_strategy_year_backfill`                         |

前一版测试发布是 `ee8f4e64576c4ef200849127f01913499d8de168`。23:21:22 已切到表中的版本，两次发布间只增加了战略年度回填迁移。当前服务器后端镜像与本地保存的同标签镜像 ID 均为 `sha256:662f956aa97f44aa5f54cae26cdc106bc74f6914e6323b700eb45c1ce722c7d1`。

测试服务器发布目录和本地生产构建目录共 485 个文件，逐文件 SHA-256 一致。下表记录了测试站 HTTP 响应的取样哈希。

| 资源                     | SHA-256                                                            |
| ------------------------ | ------------------------------------------------------------------ |
| `index.html`             | `449f93e2dbb779fd30dff8c5e112f2ffec5055645111c212128829a11b10eb6e` |
| `js/index.DyW_YU_g.js`   | `a7c2b496e40031910a7628bc35f8a4d324e72c5529d04b464ed1a7452db1df82` |
| `css/index.5b7UYEdP.css` | `af20f5be31cbb84dd24c3ee5ac94efe805a7138c56e5c855036f4342a778c40b` |

发布包的 `SHA256SUMS` 校验通过。旧发布清单中 `version=` 后换行再写入 `1.0.0`，原因是发布时根 `VERSION` 有前置空行。Vite 和后端读取时会去掉前后空白，所以运行版本正确。本次发布脚本在写清单前也会清理前后空白并校验版本格式。

## 根因和修复

旧图标迁移只覆盖 24 条路由。启动时的种子同步只补缺项，已有菜单的图标继续保留原值。测试库中字段权限、飞书组织树、业务审计和流程管理的 `icon` 均为空。测试站提供的 `icons-ri.Bv_p_D1Z.js` 含上述四个图标，前端资源可正常下载。

新迁移 `20261206_menu_icon_reconcile` 固定本次种子中的 84 个菜单图标，按 `route_name` 纠正现存且未删除的导航记录，只更新空值或错误值。重复执行不产生写入。降级保留已有图标值，因为原值可能因环境而异。迁移不重建菜单行，也不变更菜单层级、排序、权限、授权、用户或角色。

## 菜单对账

三处分别有 269、271、269 条记录，每处均有 84 条唯一路由。路由用 `route_name` 匹配，按钮用父级稳定键、权限标识和名称匹配。未发现种子记录缺失、悬空父级、有效路由重复或组件路径及权限标识漂移。相对种子，开发库有 9 条匹配记录存在字段差异，测试库有 26 条。表中只列有差异的字段。

| 菜单键                                                                             | 字段   | 种子                                               | 开发库                                             | 测试库                  |
| ---------------------------------------------------------------------------------- | ------ | -------------------------------------------------- | -------------------------------------------------- | ----------------------- |
| `AiAssistant`                                                                      | 重定向 | /ai-assistant/agent                                | /ai-assistant/agent                                | /ai-assistant/knowledge |
| `Cronjob`                                                                          | 状态   | 1                                                  | 0                                                  | 1                       |
| `Dept`                                                                             | 说明   | 考核组织：周期人员映射、责任角色分配与基础部门维护 | 考核组织：周期人员映射、责任角色分配与基础部门维护 | 初始化数据              |
| `Dept`                                                                             | 名称   | 考核组织                                           | 考核组织                                           | 组织架构                |
| `Dept`                                                                             | 排序   | 1                                                  | 1                                                  | 4                       |
| `Dept`                                                                             | 父级   | ModulePerfOps                                      | ModulePerfOps                                      | System                  |
| `Dept`                                                                             | 标题   | 考核组织                                           | 考核组织                                           | 组织架构                |
| `Dict`                                                                             | 排序   | 6                                                  | 6                                                  | 8                       |
| `Job`                                                                              | 状态   | 1                                                  | 0                                                  | 1                       |
| `Log`                                                                              | 排序   | 9                                                  | 9                                                  | 11                      |
| `ModulePerfAssessmentSchedule`                                                     | 排序   | 2                                                  | 2                                                  | 1                       |
| `ModulePerfAudit`                                                                  | 图标   | ri:file-search-line                                | ri:file-search-line                                | 空                      |
| `ModulePerfAudit`                                                                  | 排序   | 10                                                 | 10                                                 | 12                      |
| `ModulePerfDataCollection`                                                         | 排序   | 4                                                  | 4                                                  | 3                       |
| `ModulePerfEditorAuth`                                                             | 排序   | 3                                                  | 3                                                  | 2                       |
| `ModulePerfFeishu`                                                                 | 图标   | ri:organization-chart                              | ri:organization-chart                              | 空                      |
| `ModulePerfFeishu`                                                                 | 排序   | 1                                                  | 1                                                  | 6                       |
| `ModulePerfFeishu`                                                                 | 父级   | ModulePerfDataCenter                               | ModulePerfDataCenter                               | System                  |
| `ModulePerfFieldPerm`                                                              | 图标   | ri:file-shield-2-line                              | ri:file-shield-2-line                              | 空                      |
| `ModulePerfFieldPerm`                                                              | 排序   | 4                                                  | 4                                                  | 5                       |
| `ModulePerfIndexChangeApproval`                                                    | 标题   | 指标审批                                           | 指标审批                                           | 指标变更审批            |
| `ModulePerfIndexManagement`                                                        | 标题   | 指标申请                                           | 指标申请                                           | 指标管理                |
| `ModulePerfOrg`                                                                    | 说明   | 考核组织：周期人员映射、责任角色分配与基础部门维护 | 考核组织：周期人员映射、责任角色分配与基础部门维护 | 组织绩效业务菜单        |
| `ModulePerfOrg`                                                                    | 隐藏   | 是                                                 | 是                                                 | 否                      |
| `ModulePerfOrg`                                                                    | 排序   | 13                                                 | 13                                                 | 4                       |
| `ModulePerfQuarterlyTracking · module_perf:strategy:maintain · 维护战略与季度监控` | 说明   | 组织绩效业务菜单                                   | 空                                                 | 空                      |
| `ModulePerfSystem`                                                                 | 排序   | 8                                                  | 8                                                  | 7                       |
| `ModulePerfUser`                                                                   | 说明   | 业务管理入口，原路径保持兼容                       | 组织绩效业务菜单                                   | 组织绩效业务菜单        |
| `ModulePerfWorkflow`                                                               | 图标   | ri:flow-chart                                      | ri:flow-chart                                      | 空                      |
| `ModulePerfWorkflow`                                                               | 排序   | 9                                                  | 8                                                  | 8                       |
| `ModulePerfWorkflowDesigner · module_perf:workflow:edit · 编辑流程定义`            | 说明   | 流程定义新建、草稿与版本编辑                       | 编辑流程定义                                       | 编辑流程定义            |
| `ModulePerfWorkflowDesigner · module_perf:workflow:manage · 启停流程定义`          | 说明   | 流程定义启用与停用                                 | 启停流程定义                                       | 启停流程定义            |
| `ModulePerfWorkflowDesigner · module_perf:workflow:publish · 发布流程定义`         | 说明   | 流程版本发布                                       | 发布流程定义                                       | 发布流程定义            |
| `ModuleTicket`                                                                     | 隐藏   | 是                                                 | 是                                                 | 否                      |
| `ModuleVersion`                                                                    | 排序   | 11                                                 | 11                                                 | 13                      |
| `Notice`                                                                           | 排序   | 8                                                  | 8                                                  | 10                      |
| `Params`                                                                           | 排序   | 7                                                  | 7                                                  | 9                       |
| `Position`                                                                         | 排序   | 5                                                  | 5                                                  | 7                       |
| `Task`                                                                             | 状态   | 1                                                  | 0                                                  | 1                       |
| `User`                                                                             | 隐藏   | 是                                                 | 是                                                 | 否                      |
| `User`                                                                             | 排序   | 12                                                 | 12                                                 | 1                       |

开发库额外有两个停用的 AI 助手历史按钮，分别是 Agent 对话（`module_ai:agent:query`）和 Agent 任务（`module_ai:agent:task`）。在两端非删除的角色和 `ModulePerf*` 一、二级导航中，按「角色编码、路由名」比对，开发库 321 对，测试库 290 对。开发库独有 32 对，测试库独有 1 对（`hrbp`、`ModulePerfQuarterlyTracking`）。本次保留这些环境差异。

测试库将 `Dept` 保留在「系统管理」，所以有效路由为 `/system/dept`，开发库和种子则是「运营管理」下的 `/ops/dept`。测试库有两组同级重名记录，分别是「用户管理」和「组织架构」，它们的 `hidden` 均为 `false`。前端对管理员的「用户管理」入口另有归并规则。侧栏不同还受任务管理三项状态、AI 助手默认重定向以及用户的实际授权影响。

开发后端以 `dev` 运行，启用调试、向量检索和 AI Harness，回环登录禁用验证码。测试后端以 `prod` 运行，启用验证码，关闭调试、向量检索和 AI Harness。两端都使用 PostgreSQL。这些配置也会造成页面功能差异，本次图标修复保留各环境的配置。

## 菜单缓存与界面状态

登录和整页刷新均可重新调用当前用户信息接口。后端直接查 `sys_menu`，前端按返回值重建动态路由和侧栏。两套 Redis 均未发现匹配菜单或路由的缓存键，服务器迁移后无需清理 Redis。浏览器按访问地址保存主题和打开的页签。重新登录会重新拉取菜单，两个地址的深浅主题仍可分别选择。按最新要求跳过 Playwright CLI。

## 发布前置检查与失败处理

后端启动原本就会执行 `alembic upgrade head`，迁移异常会使启动失败。原激活脚本先停止旧环境，再同时启动后端和 Nginx，后端失败时直接启动旧镜像。Alembic 逐个迁移提交，旧镜像可能已无法识别新的数据库版本。

现在构建前离线校验 Alembic 图和唯一 head，并运行激活脚本的专项测试。激活前核对 Web 产物，再用候选镜像的连接配置开启 PostgreSQL 只读事务，核对当前版本和升级路径。已有发布时，若目标库为空或版本不可核对，立即停止激活。通过预检后先启动后端，再启动 Nginx。两个容器均健康且 Nginx 的 HTTP 首页与发布产物一致后才切换发布记录。候选失败时先停止候选。自动恢复旧版仅适用于新旧镜像期望同一 head，且前后核对的数据库版本一致的情况。待执行迁移失败则保留上次成功的发布指针，由人工核对数据库状态后恢复服务。

## 专项验证

- 本地 PostgreSQL 已应用新迁移，用户、角色、角色菜单关联和菜单记录数量仍分别为 49、16、644、271。
- 使用本地 PostgreSQL 临时表复现缺失及错误图标。四条样本修复成功，重跑时行版本不变，验证后回滚临时事务。
- 84 条迁移映射与当前种子一致，Iconify 本地图标集中均可解析。开发环境的超级管理员菜单 API 返回了四项预期图标。
- 后端菜单迁移、授权和当前用户 API 专项测试 10 项通过，前端菜单、路由和用户菜单组件专项测试 16 项通过。
- 发布激活与迁移图专项测试 15 项通过，覆盖已发布环境误指向空库、未知版本、前端产物损坏、Nginx 首页不匹配、候选失败及安全恢复。另用隔离 PostgreSQL 验证空库、匹配版本、未知版本和缺失版本四种预检结果。
