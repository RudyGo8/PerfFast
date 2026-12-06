# P0.1 全局排版规范审计与优化（字体 + 表格）

- 日期：2026-12-05
- 依据：`system-ui` Skill（六级字号 + 表格规范），不另立标准
- 范围：43 个真实菜单页面（`dist/menu-prototype/data/manifest.json`）及其公共组件/全局样式
- 约束：只动排版，不改页面结构、业务逻辑、审批流程、权限；保留 Inter + Glow Sans SC 与品牌配色

## 1. 结论

| 项 | 结果 |
| --- | --- |
| 六级字号 | 已收敛为 24/20/16/14/13/12，Element Plus 档位同步（large 18 → 16） |
| 表格正文/表头 | 13/400、13/600，行高 1.5；行高 44（标准）/36（紧凑） |
| 数值列对齐 | FaTable 统一按列数据推断右对齐，文本/标识符左对齐 |
| 规范外字号 | 源码里 43 页 + 公共层共 25 处文本字号已改入六档；剩余均为图标、展示型、富文本内容 |
| 验证 | 类型检查、stylelint、Prettier、生产构建全部通过；登录页真实渲染计算样式核对通过 |

## 2. 分层改动

### 2.1 全局 Token（唯一来源）

`src/styles/core/_brand.scss`

- 六档字号改为显式 px（原先依赖 EP 变量间接取值）：`24 / 20 / 16 / 14 / 13 / 12`
- 把 EP 字号档位钉在同一套值上：`extra-large 20`、`large 16`（默认 18 属规范外）、`medium 16`、`base 14`、`small 13`、`extra-small 12`
- 产物验证：`--el-font-size-large` 的计算值为 16px（我们的 `:root` 在 EP base.css 之后加载，已确认级联顺序）

`src/styles/tailwind.css`

- 新增六级语义工具类：`text-h1/h2/h3/body/data/caption`（含配套行高），补上原先缺失的语义入口
- `.fa-card-header` 标题：`text-lg font-medium` → `text-h3 font-semibold`；副标题改 `text-data`

### 2.2 Element Plus 组件层

`src/styles/element-plus/_overrides.scss`

- 弹窗、抽屉标题补 `line-height: 1.4`
- 消息框标题：显式 16 / 600 / 1.4（原跟随 EP large 18）
- 描述列表 `label` 与 `content` 统一 Data 13
- 分页器文字 Data 13、小号 Caption 12
- 表头单元格补 `line-height: 1.5`，与正文一致

### 2.3 表格（核心）

`src/components/tables/fa-table/index.vue`

- 新增列对齐推断：未显式声明 `align` 的列，抽样前 50 行，≥80% 为数值/百分比即右对齐；标识符列（`*_id`、`*_code`、`*_no`、`version` 等）与纯文本列保持左对齐；显式 `align`（如操作列）不覆盖
- 表头对齐沿用 EP 的 `headerAlign` 默认值（继承 `align`），同列上下对齐一致
- 该改动覆盖 43 页中 30 个使用 `FaTable` 的页面，无需逐页改列配置

规则自检（样本）：`score 5/5→right`、`rate 3/3→right`、`headcount 3/3→right`、`amount 3/3→right`、`due_date 0/3→left`、`period_code 0/3→left`、`version 0/3→left`、`user_id 3/3→left`（数字编号按标识符左对齐）

### 2.4 页内写死字号

| 文件 | 修改 |
| --- | --- |
| `styles/pages/_sop.scss` | 8 处 10–11.5px 文本 → Caption 12；SOP 表格 11.5px → 13px、行高 1.45 → 1.5；区块标题 13/700 → 16/600/1.4 |
| `strategy/map/components/strategy-map-node.vue` | 5 处 10–11px → 12 |
| `strategy/map/components/strategy-map-detail.vue` | 11px → 12 |
| `workflow/WorkflowDesigner.vue` | 页面标题 18 → H2 20；侧栏区块标题 14 → H3 16；面板说明 10 → 12 |
| `layouts/fa-menus/fa-sidebar-menu/index.vue` | 菜单文字 15 → 14 |
| `strategy/management/index.vue` | 修正未定义变量 `--font-size-default` → body 14 / 1.6 |
| `components/banners/fa-basic-banner/index.vue` | 移动端标题 1.4rem(22.4) → H2 20 |
| `styles/pages/_login.scss` | 登录卡标题 clamp(22–28) / 600 → H1 24 / 700 / 1.3 |

### 2.5 公共卡片标题字重

`fa-stats-card`、`fa-data-list-card`、`fa-timeline-list-card`、`fa-comment-widget`、`fa-carousel`：
`text-lg font-medium` → `text-h3 font-semibold`（H3 = 16/600）

### 2.6 表格数值列（原生列页面，已改）

- `module_monitor/server`：总大小 / 已用 / 可用 `center` → `right`
- `module_perf/review/self`：目标 / 权重 / 赋分上限 `center` → `right`

## 3. 修改文件（25）

```
frontend/web/src/styles/core/_brand.scss
frontend/web/src/styles/tailwind.css
frontend/web/src/styles/element-plus/_overrides.scss
frontend/web/src/styles/pages/_sop.scss
frontend/web/src/styles/pages/_login.scss
frontend/web/src/components/tables/fa-table/index.vue
frontend/web/src/components/cards/fa-stats-card/index.vue
frontend/web/src/components/cards/fa-data-list-card/index.vue
frontend/web/src/components/cards/fa-timeline-list-card/index.vue
frontend/web/src/components/display/fa-carousel/index.vue
frontend/web/src/components/others/fa-comment-widget/index.vue
frontend/web/src/components/banners/fa-basic-banner/index.vue
frontend/web/src/layouts/fa-menus/fa-sidebar-menu/index.vue
frontend/web/src/views/module_monitor/server/index.vue
frontend/web/src/views/module_perf/review/self/index.vue
frontend/web/src/views/module_perf/strategy/management/index.vue
frontend/web/src/views/module_perf/strategy/map/components/strategy-map-node.vue
frontend/web/src/views/module_perf/strategy/map/components/strategy-map-detail.vue
frontend/web/src/views/module_perf/workflow/WorkflowDesigner.vue
frontend/web/src/views/module_ai/chat/components/SopChatPanel.vue
frontend/web/src/views/module_ai/memory/index.vue
frontend/web/src/views/module_task/storage/workflow/components/FaDynamicNode.vue
frontend/web/src/views/module_task/storage/workflow/components/FaDynamicEdge.vue
frontend/web/src/views/module_generator/gencode/components/FaGencodeHelpPanel.vue
frontend/web/src/views/module_perf/strategy/dashboard/index.vue
```

未触碰本轮开始前已存在的未提交改动（`workflow.py`、`test_contract_invariants.py`、两个语言包、`ConditionEditor.vue`、`docs/flows/*`、docx）。

> 注：审查期间有另一并发会话在改 `router/`、`menu.store.ts`、`dashboard/home/*`、`module_perf/dashboard` 等 9 个文件（23:08–23:25），不属本报告改动；其 diff 未新增字号声明，复审扫描结果不受影响。

## 4. 验收结果

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 类型检查 | `pnpm ts:check` | 通过（无输出） |
| 样式检查 | `pnpm exec stylelint <改动文件>` | 通过（exit 0） |
| 格式检查 | `pnpm exec prettier --check <改动文件>` | All matched files use Prettier code style |
| 生产构建 | `pnpm build:prod` | ✓ built in 28.13s |
| 编译产物 | 检查 `dist/css/index.*.css` | 六档 token、`.text-h3`、表格/分页/描述列表/标题规则均在；`--el-font-size-large` 计算为 16px |

真实渲染（Chromium 1440×900，`http://127.0.0.1:5180/#/login`）：

```
font-family : Inter, "Glow Sans SC", "Glow Sans", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif
body        : 14px / 22.4px (1.6)
tokens      : h1 24 · h2 20 · h3 16 · body 14 · data 13 · caption 12
EP 档位     : large 16 · base 14 · small 13
button      : 14px / 400      input: 14px / 400
字号分布    : 12(6) · 13(4) · 14(8) · 20(1) · 24(1)
```

截图：`dist/p01-typography/login-after.jpg`（优化后，登录页）。
优化前基线：`dist/menu-prototype/shots/*.jpg`（今日 22:07 采集的 43 页原型截图）。

## 5. 例外与未覆盖项

1. **43 页优化后截图**：需要登录态，按本轮指示跳过登录采集；基线图在 `dist/menu-prototype/shots/`。补采集只需可登录后重跑 `dist/menu-prototype` 的采集脚本。
2. **9 个只用原生 `ElTableColumn` 的页面**（目标制定、跨部门互评、完成情况录入、经营合约初审、经营合约校准、述职情况汇总、组织绩效汇总、服务器监控、缓存监控）：FaTable 的自动对齐不生效；已手改 2 个明确数值列，其余需逐列确认（部分列已显式 `align`）。
3. **按用途保留的字号**（system-ui 第 6 条）：
   - 图标：48/30/22/20/18px（空状态、通知、菜单、工作台图标）
   - 展示型：登录页左侧品牌标题 `clamp(26–34px)`、锁屏时钟 `1.875rem/3rem`、仪表盘 KPI `clamp(16–24px)`
   - 富文本内容：wangEditor 正文标题 `2em/1.5em/1.25em/1.125em/1em/0.875em`（文档内容，非界面字号）
4. **策略地图节点标题行高 18/19/16px**：固定尺寸节点内两行截断的几何需要，字号已入六档，行高未改。
5. **`--el-font-size-large` 18 → 16**：少数使用 EP large 字号的组件文字会小 2px，属规范内收敛。

## 6. 复现

```bash
cd frontend/web
pnpm ts:check
pnpm exec stylelint "src/styles/**/*.{scss,css}" "src/components/**/*.vue" "src/views/**/*.vue"
pnpm build:prod
node /tmp/p01/render.mjs        # 需 5180 dev 服务；输出计算样式 + dist/p01-typography/login-after.jpg
```

## 7. 第二轮：全量六档合规审查（2026-12-05 续）

范围：`frontend/web/src` 全部模块（含未启用的 ai / task / generator / ticket），不只是 43 个菜单页。

### 7.1 扫描口径

- CSS/SCSS/Vue `<style>` 中的 `font-size` 声明
- 模板中的 Tailwind 字号类（`text-xs`…`text-9xl`、任意值 `text-[Npx]`）
- JS/TS 内联 `fontSize`（图表/水印配置）
- 模板 `<small>`、无 class 的 `h1–h6`（Tailwind preflight 已把标题重置为继承父级，不会出现 2em 默认值）
- 非 400/500/600/700 的字重

### 7.2 结果

| 项 | 数量 |
| --- | --- |
| `font-size` 声明总数 | 217 |
| 使用六档 token（`var(--font-size-*)`） | 109 |
| 写死但在六档内 | 67 |
| 写死且规范外 | 22（全是图标/展示/文档内容） |
| Tailwind 字号类 | 613（xs 229 / sm 217 / base 51 / 2xl 48 / lg 37 / xl 22 / 3xl 6 / 4xl 1 / 5xl 2 / 6xl 1） |
| 内联 `fontSize` | 11（图表 + 水印，13/12/14/16/18） |
| 异常字重 | 2 → 已归零（650 改 600；800 为图标字形） |

Tailwind 侧全部落在六档：`xs=12`、`sm=13`、`base=14`、`lg=16`、`xl=20`、`2xl/3xl=24`；`4xl/5xl/6xl` 只用于图标容器（内部 svg 自带 width/height，字号不参与文字渲染）。

### 7.3 本轮修复（15 处文字字号 + 2 处字重/层级）

| 文件 | 修改 |
| --- | --- |
| `module_ai/chat/components/SopChatPanel.vue` | 11px ×5 → Caption 12；12.5px ×3 → Data 13；13.5px ×2 → Body 14（气泡行高 1.7 → 1.6）；欢迎标题 18/700 → H2 20/600 |
| `module_task/.../FaDynamicNode.vue` | 10px ×4 → Caption 12 |
| `module_task/.../FaDynamicEdge.vue` | 11px → Caption 12 |
| `module_generator/.../FaGencodeHelpPanel.vue` | `code` 11 → 12；规则表格 12 → 13（表格正文必须是 Data 档） |
| `module_perf/strategy/dashboard/index.vue` | 区块标题字重 650 → 600，补 1.4 行高 |
| `module_ai/memory/index.vue` | 标题写死 20px → H2 token + 600 + 1.4 |

### 7.4 仍不在六档的 22 处（按用途保留，均非界面文字）

| 类别 | 位置 | 值 |
| --- | --- | --- |
| 图标字形（13） | 语言菜单箭头、拼图验证码箭头/遮罩、SOP 标题图标、聊天头像 15/19、欢迎 logo 30、混合菜单箭头 18、工作台门户图标 18、工作台标题图标 18、指标图标 22、通知图标 22、空状态/错误图标 48×2、空列表图标 30 | 10–48px |
| 展示型（4） | 锁屏时钟：时分 220px ×2、时间 48px、上下午 30px | 30–220px |
| 文档内容（6） | wangEditor 正文 h1–h6：`2em/1.5em/1.25em/1.125em/1em/0.875em` | 相对正文 |

另有 4 处 `clamp()`：登录页左侧品牌标题（26–34px）、登录顶栏站点标题（16–20px）、仪表盘快捷入口图标（16–24 / 12–15）。除站点标题外均为品牌/图标；站点标题按品牌标识保留流式字号。

### 7.5 移动端

`frontend/app` 使用 rpx + wot-ui 设计变量，自有 `$uni-font-size-*` 档位（12/14/16/18/20/15），与 Web 六级不是同一体系（项目 CLAUDE.md 明确其独立约定）。本轮未改动；若要统一需单独确认，其中 15/18 两档在六级之外。

### 7.6 结论

- **界面文字 100% 落在六档**（24/20/16/14/13/12），无规范外字号。
- 例外只剩图标字形、锁屏时钟、富文本正文、品牌标识四类，属 system-ui 第 6 条"按实际用途处理"。
- 67 处写死的六档值未 token 化：值合规；不做全量机械替换（避免无关 diff），后续触碰对应文件时再替换。

### 7.7 二次验收

| 项 | 结果 |
| --- | --- |
| `pnpm ts:check` | 通过（exit 0） |
| `pnpm exec stylelint <本轮 6 个文件>` | 通过（无输出） |
| `pnpm build:prod` | ✓ built in 8m 2s |
| 复审扫描 | 规范外声明 39 → 22，剩余全部为图标/展示/文档内容 |

