# PerfFast 品牌视觉迁移清单（源：SopFast）

> 目标：以 `21_SopFast` 的迈金 VI 实现为视觉标准，统一 PerfFast 前端品牌、排版与公共 UI；
> 保留 PerfFast 的系统名称、业务页面、接口、权限与路由。

## 迁移原则

1. 只迁移视觉层：品牌 Token、品牌资源、公共组件样式、登录页与布局壳外观。
2. 功能以 PerFast 为准：SopFast 删除的快捷账号、拼图验证码、第三方登录、AI 助手、全局搜索、
   礼花弹窗等功能必须保留，不得因移植视觉而丢失。
3. 禁止引入 SOP 业务：`module_sop/*`、`sop-ai/*`、`_sop*.scss`、`isSopWorkspace`、
   `reportPdf`、S&OP 文案与 i18n key 一律不进入 PerFast。
4. 源项目只读，任何文件不得在 `21_SopFast` 内修改。
5. 不整目录覆盖，不提交、不推送。

## 文件归属（并行执行，互不重叠）

### A 设计基座（主线程）

| 文件 | 动作 |
| --- | --- |
| `src/styles/core/_brand.scss` | 新增：品牌色、字体栈、六级字号 Token、导航蓝限定 |
| `src/styles/index.scss` | 引入 `core/brand` |
| `src/styles/core/_fa-tokens.scss` | primary → `#de491d` |
| `src/styles/tailwind.css` | `--font-sans` + `--text-*` 映射六级字号；移除失效的 `--font-size-*` |
| `src/styles/element-plus/_theme.scss` | 注释与主色来源对齐 |
| `src/styles/element-plus/_overrides.scss` | 组件字号 Token 化；表格密度 Token；link 按钮修正 |
| `src/styles/core/_app.scss` | 空态/错误态/表单分区标题 Token 化 |
| `src/config/index.ts` | `systemMainColor` → 能量橙（保留 PerfFast 名称） |
| `src/config/setting.ts` | `themeColor` 取 `systemMainColor[0]`（保留 PerfFast 独有字段） |
| `src/layouts/fa-settings-panel/widgets/FaColorSettings.vue` | 单一主色时隐藏色板 |

### B 品牌资源与 Logo

| 文件 | 动作 |
| --- | --- |
| `src/assets/brand/*` | 新增 3 套官方 SVG + README（名称改 PerfFast） |
| `public/magene-wordmark.svg` | 新增 |
| `index.html` | favicon 指向官方字标 |
| `src/assets/images/user/avatar.png`、`backend/static/image/avatar.png` | 替换官方默认头像 |
| `src/components/base/fa-logo/index.vue` | 移植 SopFast 版本（compact/dark/默认图），保持现有调用兼容 |

### C 登录页

| 文件 | 动作 |
| --- | --- |
| `src/styles/pages/_login.scss` | 整文件移植（同选择器集，纯视觉） |
| `.../backdrops/FaLoginLeftView.vue` | 移植品牌式布局；去掉 S&OP 眉标与能力列表等 SOP 文案 |
| `.../backdrops/FaLoginCenterBackdrop.vue` | 移植中性底，去掉插画 |
| `.../widgets/FaAuthTopBar.vue` | 图标色板条件显隐、小屏版本徽章、字号 Token；版本号仍取 PerFast 配置 |

保留：快捷账号、拼图验证码、第三方登录、配置化标题/版本。

### D 布局壳

| 文件 | 动作 |
| --- | --- |
| `layouts/fa-menus/fa-sidebar-menu/index.vue` | Logo compact、菜单字号 Token、展开态标题截断 |
| `layouts/fa-header-bar/index.vue` | Logo compact（**保留全局搜索**） |
| `layouts/fa-fast-enter/index.vue` | 无应用时的窄布局（**保留礼花弹窗**） |
| `layouts/fa-screen-lock/index.vue` | 字号 Token |
| `layouts/fa-global-search/index.vue` | 图标统一 ri 系列 + 字号 Token |
| `layouts/fa-settings-panel/index.vue` | 字号 Token |

### E 公共组件与图表

| 文件 | 动作 |
| --- | --- |
| `components/charts/fa-echarts/index.vue` | 移植主题继承与 resize/keep-alive 实现，删除 `reportPdf` |
| `components/banners/fa-basic-banner/index.vue` | 字号 Token |
| `components/display/fa-calendar/index.vue` | 字号 Token |
| `components/media/fa-cutter-img/index.vue` | 字号 Token |
| `components/forms/fa-wang-editor/index.vue` | 字号 Token |
| `components/forms/fa-drag-verify/index.vue` | 图标统一 |

明确不迁移：通知抽屉重构、导出对话框、菜单树勾选逻辑、App.vue 权限轮询、config.store
缓存策略、utils 差异、`fa-table` size 逻辑。

## 验证

1. 目标文件定向 ESLint / Stylelint。
2. `pnpm ts:check`、`pnpm build`。
3. Playwright：登录页、首页、perf 列表页、暗色主题，比对品牌色/字体/字号/表格行高。
4. 回归：登录（账号 + 拼图验证码）、菜单折叠、全局搜索、快速入口、主题切换。

## 执行结果

已完成：

- 设计基座：品牌 Token、Tailwind 六级字号映射、EP 组件/表格 Token 化，主色能量橙、导航性能蓝。
- 品牌资源：官方 SVG 字标、方形字标、favicon、默认头像；FaLogo 支持 `compact` / `dark`；
  `backend/static/image/` 的 favicon / logo / background / avatar 同步替换。
- 登录页：品牌化左侧栏、中性底、品牌标题、无玻璃拟态；保留快捷账号、拼图验证码、第三方登录、
  配置化标题与版本号。
- 布局：侧栏 Logo/菜单排版、顶栏 Logo；保留全局搜索与快速入口礼花弹窗。
- 图表：FaECharts 主题继承与 keep-alive/resize 处理（已删除 `reportPdf`）。
- 表格规范：表头/正文 13px、行高 44px；系统页「序号/数值」列右对齐、超长列省略提示；
  顶栏头像 44px、列表头像 40px、移动端机器人头像 40px。
- 主题纠偏：`useTheme` 启动时把旧缓存主色替换为品牌色，避免老用户继续沿用脚手架蓝。
- 移动端：品牌 PNG、登录品牌图与标题、中性主题背景、单体能量橙色板。

刻意未迁移：

- SOP 专属：`module_sop/*`、`sop-ai/*`、`AnalysisWorkspace`、`isSopWorkspace`、SOP 报表与文案。
- 功能差异：通知抽屉重构、导出对话框 blob 逻辑、菜单树勾选逻辑、App.vue 权限轮询、
  config.store 缓存策略、`fa-table` size 逻辑。
- 移动端 `frontend/app/pnpm-lock.yaml` 与 `package.json` 本身已不同步，未改动锁文件；
  依赖未安装，移动端未执行 type-check / build。

待确认：

- `src/assets/fa_imgs/`（旧 logo/背景/favicon/头像）已被新品牌资源替代且无引用，
  但删除需用户确认后再执行。
- 浏览器 favicon 使用完整字标缩小显示，VI 手册指出该场景仍需品牌方提供获批的小尺寸图标。

