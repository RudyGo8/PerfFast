# PerfFast 工作台验收记录

改动位于 `feature`。通过真实 API 和本地 PostgreSQL 副本验收超级管理员、部门负责人及数据提供人。测试账号只在副本中准备，页面统计使用副本里的已有业务记录。

## 页面截图

| 角色   | 1920×1080                   | 2560×1440                            | 完整内容                             |
| ------ | --------------------------- | ------------------------------------ | ------------------------------------ |
| 管理员 | [截图](admin-1920x1080.png) | [截图](admin-2560x1440.png)          | [含登录及操作统计](admin-full.png)   |
| 用户   | [截图](user-1920x1080.png)  | [完整用户工作台](user-2560x1440.png) | [完整用户工作台](user-2560x1440.png) |

与提供的 SopFast 部署截图对照了 MAGENE 字标、导航选中态、工具栏、页签、欢迎栏、管理员统计卡和用户快捷卡。SopFast 的管理员截图采用 50% 缩放，尺寸以源码中的 CSS 为准。PerfFast 的页面内容来自真实绩效数据。

## 公共组件复用

| 项目       | 复用内容                                                                         |
| ---------- | -------------------------------------------------------------------------------- |
| 品牌和布局 | 现有 Layout、FaLogo、侧边栏、工具栏、页签、深浅主题、Inter / Glow Sans SC 字体栈 |
| 欢迎栏     | SopFast 的橙红至紫色渐变、16px 圆角、问候及实时日期逻辑                          |
| 用户门户   | SopFast BusinessPortal 横向快捷卡、最近访问列表与按账号存储的访问记录            |
| 业务图表   | FaRingChart、FaHBarChart、FaLineChart 及其 ECharts 生命周期                      |
| 反馈组件   | FaDashboardSkeleton、FaSvgIcon 与 Element Plus 的提示、按钮、抽屉和标签          |
| 监控       | 原有 DataStatistics、LoginStatistics、OperationStatistics                        |

## 数据口径与缺口

- 管理员当前周期合约数包含草稿。签约使用实际双签状态，分母为当前周期全部合约。目标类型统计取合约目标，空分类显示为未分类。
- 管理员待审批统计当前周期合约的四级待审批状态。逾期统计当前周期已过截止日且未完成的排期。评价分布使用现有得分评审状态。
- 五步进度来自考核排期与真实审批、签约状态。合约最终审批采用 `ceo_approved`。目标制定阶段内的初审和审批任务归入审批阶段。
- 用户合约概览使用「我的合约」的部门和签约方可见范围。待我签约仅统计当前用户对应的签署顺位。部门自评复用现有自评列表口径，包含合约目标产生的未提交草稿。
- 达成分布使用已有自评进度档位。趋势在有至少两个可比较周期时绘制，各点为该周期有记录的指标中「已完成」和「超额完成」的占比。验收库没有足够周期，当前显示空态。验收库也没有双签完成日期，所以签约趋势显示空态。
- 欢迎栏可查看已授予的业务身份和部门。现有接口没有会话身份切换能力，切换按钮保持禁用。
- 待办继续使用现有审批待办接口。审批节点未提供截止时间时，条目省略日期。

## 修改文件

- `backend/app/modules/perf/dashboard/` 下的 `dashboard_schema.py`、`dashboard_service.py`，以及 `backend/tests/test_dashboard_workbench.py`。
- `frontend/web/src/api/module_perf/dashboard.ts`、`views/module_perf/dashboard/index.vue`。
- `frontend/web/src/views/dashboard/home/` 下的 `index.vue`、`workbench.ts`、`workbench.scss`，以及 `modules/` 下的 `welcome-banner.vue`、`AdminWorkbench.vue`、`BusinessPortal.vue`、`WorkbenchSection.vue`、`WorkbenchMetrics.vue`、`WorkbenchCycle.vue`、`WorkbenchRing.vue`、`WorkbenchTodos.vue`。
- `frontend/web/src/components/charts/` 下的 `fa-h-bar-chart/index.vue`、`fa-line-chart/index.vue`。
- `frontend/web/src/layouts/` 下的 `fa-header-bar/index.vue`、`fa-menus/fa-sidebar-menu/index.vue`。
- `frontend/web/src/router/guards.ts`、`store/index.ts`、`store/modules/recent-visits.store.ts`、`locales/langs/zh.json`、`locales/langs/en.json`。

## 验证结果

- 前端 TypeScript、ESLint、Stylelint、Prettier、生产构建通过。Vitest 17 项通过。
- 后端 Ruff 通过。工作台阶段和评价计算共 28 项通过。另行运行的原有合约意见集成测试在临时 SQLite 测试环境阻塞，已中止。
- Playwright 使用生产构建验证双角色页面、两种分辨率、权限入口、最近访问与清除、英文切换、深色模式、缩放等效视口、加载失败与重试。管理员完整页包含登录及操作图表。
- 默认开发端口上的验证码保持开启。Playwright 分别在 1920×1080、390×844 打开登录拼图并验证拖柄跟随指针移动。
