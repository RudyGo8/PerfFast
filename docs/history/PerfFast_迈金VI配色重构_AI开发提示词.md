# 角色与任务
你是一名拥有 10 年经验的前端 UI 架构师（精通 Vue 3 + Element Plus + Tailwind CSS + ECharts）。
请严格按照以下 **迈金（MAGENE）官方 VI 色彩体系（深浅双模旗舰 v3 版）**，对当前 PerfFast 系统的全部样式与图表配色进行重构，确保最终视觉色调 **100% 一模一样**。

---

## 一、绝对红线（必须严格遵守）
1. **只改颜色、渐变、边框色与阴影，严禁修改任何页面布局、DOM 结构、间距、字号和任何 SVG/Icon 图标**（不得替换、删减或新增任何图标与徽章）。
2. **必须同时完整实现浅色模式（默认 `html:not(.dark)`）与深色模式（`html.dark`）**，且同步更新 ECharts 图表配色，彻底消除原界面中的高饱和天蓝（`#38BDF8`）、紫罗兰（`#4F46E5`）、橙紫渐变及杂乱彩虹色。
3. **严格使用以下官方 VI 精确十六进制色值**，不得自行随意偏色：
   - 品牌识别色（VI 第 31 页）：能量橙 `#DE491D` | 性能蓝 `#0F3E4D`
   - 品牌基础色（VI 第 32 页）：黑色 `#000000` | 中灰色 `#E3E3E3` | 银灰色 `#F5F5F5` | 白色 `#FFFFFF`
   - To B 企业配色（VI 第 187 页）：黑色 `#000000` | 白色 `#FFFFFF` | 蓝绿色 `#148299` | 薄荷绿 `#9BDEC0` | 能量橙 `#DE491D`

---

## 二、浅色模式精确配色规范（默认：`html:not(.dark)` · 冰川银蓝轻奢侧栏 + VI 色彩层）

### 1. 全局基础与画布
- **主画布背景**（`#app-main`, `#app-content`, `#app-scroll-main.layout-content`）：
  `linear-gradient(180deg, #E7EDF0 0%, #EDF1F3 48%, #E9EEF1 100%)`
- **文字层级**：一级标题/大数字 `#11181C`，正文 `#2C3C44`，次要说明 `#5C6F78`，弱提示/坐标轴 `#8798A0`
- **主交互色（Element Plus）**：`--el-color-primary: #DE491D`（Hover `#C43D16`，浅底 `#FDF2EE`）

### 2. 左侧导航栏（与深色模式形成鲜明昼夜区分）
- **侧栏容器**（`.layout-sidebar .menu-left.menu-left-design`）：
  - 背景：`linear-gradient(180deg, #F5F8F9 0%, #EEF4F6 54%, #E4EFF2 100%)`
  - 顶部 3px 品牌渐变光带：`linear-gradient(90deg, #DE491D 0%, #148299 58%, #9BDEC0 100%)`
  - 右边框：`1px solid #D0DFE4`，阴影：`3px 0 14px rgba(15, 62, 77, 0.055)`
- **Logo 顶栏**（`.menu-left > .header`）：
  - 背景：`linear-gradient(90deg, rgba(255,255,255,0.88) 0%, rgba(245,248,249,0.65) 100%)`，底边 `1px solid rgba(15, 62, 77, 0.08)`
  - `MAGENE` 保持 `#DE491D`，`PerfFast` 标题文字 `#0F3E4D`（`font-weight: 600`）
- **菜单项状态**：
  - 默认文字/图标：`#2C444E`；Hover 背景：`rgba(20, 130, 153, 0.09)`，Hover 文字 `#0F3E4D`
  - **激活态（`.el-menu-item.is-active`）**：纯白浮雕胶囊 `linear-gradient(90deg, #FFFFFF 0%, #F8FCFD 100%)` + 边框 `1px solid rgba(20, 130, 153, 0.24)` + 阴影 `inset 3.5px 0 0 0 #DE491D, 0 3px 10px rgba(15, 62, 77, 0.08)` + 文字 `#0F3E4D` 加粗 + 激活项图标 `#DE491D`

### 3. 顶栏与多标签栏
- **顶栏**（`#app-header`）：`linear-gradient(90deg, #F5F5F5 0%, #F9FBFC 100%)`，底边框 `1px solid #E3E3E3`
- **多标签栏**（`.worktab-tags-shell--google`）：底色 `#E9EEF0`，底边框 `1px solid #E3E3E3`
- **激活标签**（`.worktab-tab.activ-tab`）：背景 `#FFFFFF`，文字 `#0F3E4D`，顶部 `inset 0 2px 0 0 #148299`

### 4. 首页 Hero Banner（`.welcome-banner`）
- 背景：
  ```css
  radial-gradient(circle at 90% 18%, rgba(222, 73, 29, 0.34) 0%, transparent 42%),
  radial-gradient(circle at 14% 96%, rgba(155, 222, 192, 0.22) 0%, transparent 40%),
  linear-gradient(122deg, #0F3E4D 0%, #12586C 52%, #148299 100%)
  ```
- 边框：`1px solid rgba(155, 222, 192, 0.24)`；角色徽章（`.el-tag--danger`）：实心 `#DE491D` 底 + `#FFFFFF` 字

### 5. 首页 4 张 KPI 卡片（`.home-stats .fa-stats-card`）
统一外边框 `1px solid #DCE3E7` + 阴影 `0 2px 10px rgba(15, 62, 77, 0.05)`，按 4 种 tone 分别赋予极浅微渐变与顶部 `3px` 色条：
1. `.fa-card-tone-danger`（已发布通知）：底色 `linear-gradient(145deg, #FFFFFF 34%, #FDF1EC 100%)`，顶条 `#DE491D`，图标底 `#FDE8E0` / 图标色 `#DE491D`
2. `.fa-card-tone-warning`（全部通知）：底色 `linear-gradient(145deg, #FFFFFF 34%, #F2F5F7 100%)`，顶条 `#0F3E4D`，图标底 `#E4EDF0` / 图标色 `#0F3E4D`
3. `.fa-card-tone-primary`（今日登录）：底色 `linear-gradient(145deg, #FFFFFF 34%, #EAF6F9 100%)`，顶条 `#148299`，图标底 `#D9F0F5` / 图标色 `#148299`
4. `.fa-card-tone-success`（今日操作）：底色 `linear-gradient(145deg, #FFFFFF 34%, #ECF9F3 100%)`，顶条 `#9BDEC0`，图标底 `#DAF4E8` / 图标色 `#0F5243`

### 6. 统计分析大卡片与数据表格
- **大卡片**（`article.home-chart-card`）：
  - 背景：`linear-gradient(180deg, #FFFFFF 0%, #FFFFFF 55%, #F5F5F5 100%)`，边框 `1px solid #DCE3E7`，顶边 `2px solid #148299`
  - **标题区**（`.fa-card-heading`）：背景 `linear-gradient(90deg, rgba(15,62,77,0.075) 0%, rgba(20,130,153,0.045) 60%, rgba(222,73,29,0.055) 100%)`，底边 `1px solid #E3E3E3`，左竖标 `3px solid #DE491D`
  - **子图表容器**：背景 `#F5F5F5`，边框 `1px solid #E3E3E3`，圆角 `12px`
- **表格表头**（`.el-table th.el-table__cell`）：底色 `#F5F5F5`，文字 `#0F3E4D`，底边框 `1px solid #E3E3E3`
- **浅色 ECharts 5 色序列**：`['#148299', '#DE491D', '#0F3E4D', '#9BDEC0', '#8A9BA3']`；登录地区柱状图渐变 `#0F3E4D → #148299 → #DE491D`；登录趋势线 `#148299`（面积 `rgba(20,130,153,0.14)`）；操作趋势线 `#DE491D`（面积 `rgba(222,73,29,0.14)`）。

---

## 三、深色模式精确配色规范（`html.dark` · 极简秩序旗舰版）

**核心设计原则**：深色模式必须**做减法、立秩序**——右侧工作区保持舒适护眼的**暗钛灰**（严禁过黑压抑），左侧保持纯粹**性能蓝**形成清晰分区；**严禁在深色卡片上使用 4 种彩色顶条、4 种角落染色渐变、多色标题渐变和刺眼亮边线**！

### 1. 全局基础与画布
- **右侧主画布**（`#app-main`, `#app-content`, `#app-scroll-main.layout-content`）：纯净 `#292F34`
- **文字层级**：一级标题/大数字 `#F5F7F8`，正文 `#D8E1E5`，次要说明 `#9FB0B8`，弱提示/坐标轴 `#7C8F99`
- **主交互色**：`--el-color-primary: #E85A2C`

### 2. 左侧导航栏（纯粹官方性能蓝，与右侧暗钛灰天然分区）
- **侧栏容器**（`.layout-sidebar .menu-left.menu-left-design`）：
  - 背景：`linear-gradient(180deg, #0F3E4D 0%, #0A2D38 100%)`（无顶部彩条）
  - 右边框：`1px solid rgba(227, 227, 227, 0.16)`，投影：`4px 0 18px rgba(0, 0, 0, 0.24)`
- **菜单项状态**：
  - 默认文字/图标：`#C8DCE3`；Hover 背景：`rgba(255, 255, 255, 0.08)`，Hover 文字 `#FFFFFF`
  - **激活态（`.el-menu-item.is-active`）**：背景 `rgba(255, 255, 255, 0.13)`，文字/图标 `#FFFFFF`，左侧 `inset 3px 0 0 0 #DE491D`

### 3. 顶栏与多标签栏
- **顶栏**（`#app-header`）：`#323940`，底边 `1px solid rgba(227, 227, 227, 0.10)`
- **多标签栏**（`.worktab-tags-shell--google`）：`#2C3339`，底边 `1px solid rgba(227, 227, 227, 0.10)`
- **激活标签**（`.worktab-tab.activ-tab`）：背景 `#3A434B`，文字 `#FFFFFF`，顶部 `inset 0 2px 0 0 #DE491D`

### 4. 深色 Hero Banner（`.welcome-banner`）
- 纯净克制双色过渡（**去除所有额外径向光斑**）：`linear-gradient(120deg, #0F3E4D 0%, #125669 62%, #147086 100%)`
- 边框：`1px solid rgba(155, 222, 192, 0.18)`；角色徽章实心 `#DE491D` 底 + `#FFFFFF` 字

### 5. 深色 4 张 KPI 卡片（统一纯净表面，杜绝花哨）
- **4 张卡片全部统一为**：背景 `#353D44`，边框 `1px solid rgba(227, 227, 227, 0.11)`，顶边 `1px solid rgba(227, 227, 227, 0.16)`，阴影 `0 2px 10px rgba(0, 0, 0, 0.14)`（**不要彩色顶条，不要角落染色渐变**）
- **仅在图标底框做克制区分**：
  1. `.fa-card-tone-danger .fa-stats-icon`：底 `rgba(222, 73, 29, 0.16)` / 图标 `#F2744B`
  2. `.fa-card-tone-warning .fa-stats-icon`：底 `rgba(227, 227, 227, 0.10)` / 图标 `#D8E1E5`
  3. `.fa-card-tone-primary .fa-stats-icon`：底 `rgba(20, 130, 153, 0.22)` / 图标 `#6FD3E8`
  4. `.fa-card-tone-success .fa-stats-icon`：底 `rgba(155, 222, 192, 0.15)` / 图标 `#9BDEC0`

### 6. 深色统计分析大卡片与数据表格
- **大卡片**（`article.home-chart-card`）：
  - 背景 `#353D44`，边框 `1px solid rgba(227, 227, 227, 0.11)`（**不要顶部彩色粗线**）
  - **标题区**（`.fa-card-heading`）：纯净底色 `#313940`，底边 `1px solid rgba(227, 227, 227, 0.08)`，左竖标 `3px solid #148299`（**不要多色渐变背景**）
  - **子图表容器**：背景 `#2D343A`，边框 `1px solid rgba(227, 227, 227, 0.08)`
- **表格表头**（`.el-table th.el-table__cell`）：底色 `#3C454D`，文字 `#F5F7F8`，底边 `1px solid rgba(227, 227, 227, 0.12)`
- **深色 ECharts 5 色序列**：`['#1D97B2', '#E85A2C', '#9BDEC0', '#8FA3AD', '#CFD8DC']`；登录地区柱状图改为纯净单色阶 `linear-gradient(90deg, #148299 0%, #1D97B2 100%)`（不要彩虹渐变）；登录趋势线 `#9BDEC0`（面积 `rgba(155,222,192,0.16)`）；操作趋势线 `#E85A2C`（面积 `rgba(232,90,44,0.18)`）。

---

## 四、实施与自检清单
1. 新建独立的主题样式文件（例如 `src/assets/styles/magene-vi-theme.css`）并在主入口样式最后引入，同时在 ECharts 全局/首页图表配置中按当前深浅模式读取上述对应的 5 色序列与趋势图色值。
2. 完成后必须逐项自检：
   - [ ] 浅色模式左侧栏是否为「冰川银蓝渐层 + 顶部 3px 渐变光带 + 纯白浮雕激活胶囊 + 能量橙左竖条」？
   - [ ] 深色模式左侧栏是否为纯粹 `#0F3E4D` 性能蓝，右侧工作区是否为护眼暗钛灰 `#292F34` / `#353D44`，且 4 张 KPI 卡片已去掉所有彩色顶条与多色渐变？
   - [ ] 线上所有原有 SVG 图标、菜单项、间距、排版是否 100% 保持原样未改动？
   - [ ] 切换系统右上角深浅模式按钮时，CSS 主题与 ECharts 图表颜色是否同步切换且无残留杂色？
