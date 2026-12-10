# P0.1 第三轮：全站文字渲染统一（web + app）

- 日期：2026-12-09
- 依据：`system-ui` Skill（六级字号 + 表格规范），不另立标准
- 承接：`docs/history/p01-typography.md`（第一、二轮已完成 Token 层与 43 页收敛）
- 约束：只动排版，不改页面结构、业务逻辑、权限；字体族与品牌配色不动

## 1. 结论

| 项 | 结果 |
| --- | --- |
| web 写死字号 | 180 处声明全部改为六档 Token（规范外的文本值按用途归入六档） |
| web 写死字重 | 72 处 → `--font-weight-*`；650 → 600、800 → 700 |
| 模板任意值字号 | `text-[10px…14px]` 30 处 → `text-caption` / `text-data` / `text-body` |
| 标题行高 | 14 处 H1/H2/H3 规则补 `1.3` / `1.4` |
| KPI 大数字 | 22/26/28px 共 4 处收敛到 H1 24 + 1.3 |
| 表格 | `ElTableV2` 纳入与 `ElTable` 相同的 Data 层排版（13/600、13/400、1.5、等宽数字） |
| app（uni-app） | 新增 rpx 六档 Token；页面写死字号 20 处、字重 8 处 → Token |

## 2. 分层改动

### 2.1 Token（唯一来源）

- `frontend/web/src/styles/core/_brand.scss`：六档 `24/20/16/14/13/12` 与字重、行高已在第一轮建立，本轮无改动，作为唯一取用点。
- `frontend/app/src/styles/theme.scss`（新增）：`page {}` 上定义与 web 同序的 rpx 六档 `48/40/32/28/26/24`、行高与字重，并把 `page` 基准字号设为 Body 28rpx / 1.6。
- app 内原先的 `var(--font-xl, 36rpx)`、`var(--font-md, 28rpx)` 等**从未定义**的变量（只能吃到回退值）一并删除，改用语义 Token。

### 2.2 归入六档的映射

| 原值 | 层级 | 典型内容 |
| --- | --- | --- |
| 8.8/10/11/11.5/12/12.5px | Caption 12 | 注释、标签、徽标 |
| 13px | Data | 表格、列表、密集数据 |
| 14/15px | Body | 正文、表单、按钮 |
| 16/18px | H3 | 卡片与区块标题（18px 仅剩图标） |
| 20px | H2 | 页面标题 |
| 22/24/26/28px | H1 24 | 页面主标题与 KPI 大数字 |

app 侧同序：20rpx → Caption 24、24rpx → Data 26、28/30rpx → Body 28、36rpx → H2 40、40rpx → H2、48rpx → H1。

### 2.3 表格

`frontend/web/src/styles/element-plus/_overrides.scss` 新增 `.el-table-v2` 规则：表头 13/600、正文 13/400、行高 1.5、`tabular-nums`。指标库等虚拟滚动表此前只靠页面内写死类名，现与 `ElTable` 一致。

## 3. 保留的例外（按用途，不进六档）

1. **图标字形**：空状态 48px、通知 22px、菜单箭头 18px、工作台图标 18/22/30px、拼图验证码 22px、指标库状态图标等。
2. **展示型**：锁屏时钟 220px / 3rem / 1.875rem / 1.5rem，登录页左侧品牌标题 `clamp(26px, 2vw, 34px)`。
3. **富文本内容**：wangEditor 正文 `h1–h6` 的 `2em…0.875em`，随正文相对缩放。
4. **SVG 文本**：`AgentAvatar` 的 `ai-label-text` 8.8px 在 SVG 坐标系内，与界面字号无关。
5. **布局技巧**：侧栏 `font-size: 0`（消除行内间隙）、`font: inherit`、`line-height: 1`。

## 4. 验收

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 样式检查 | `pnpm exec stylelint <改动文件>` | 通过（exit 0） |
| 脚本检查 | `pnpm exec eslint <改动文件>` | 通过（无输出） |
| 类型检查 | `pnpm exec vue-tsc --noEmit --skipLibCheck` | 通过（无输出） |
| 构建 | `pnpm vite build --mode development` | ✓ built in 29.15s |
| 编译产物 | `dist/css/*.css` | `--font-size-*`、`.text-caption/data/body` 均已生成 |

真实渲染（只读回环实例：后端 8018 跳过 init_db、前端 5198，editor 账号，Chromium 1440×900）：

| 页面 | 结果 |
| --- | --- |
| `/#/login` | body 14/22.4；品牌标题 24/700、卡片标题 20/600；分布 12/13/14/20/24 |
| `/#/dashboard` | body 14/22.4；KPI 24/700；区块标题 16/600 |
| `/#/index/library` | 表头 13/600、正文 13/400、行高 19.5、行高 44px、`tabular-nums` |
| `/#/index/pending`、`/#/workflow/inbox`、`/#/strategy/dashboard` | 表格 13/600 + 13/400；无 11/15px 残留 |
| `/#/review/initial`、`/#/review/self`、`/#/contract/my`、`/#/ops/schedule` | 12/13/14/16 四档，无规范外字号 |
| `/#/ai-assistant/agent` | 12/13/14（原 15px 标题已归 Body） |
| `/#/system/user`、`/#/perf-system/user`、`/#/index/change-approval` | editor 账号无权限（403 空壳），未做视觉核对 |

窄视口（720×900，约等于 200% 缩放）下字号分布不变；三个页面出现横向滚动，属后台框架固定侧栏 + 宽表格的既有布局，与字号无关。

**未验证**：`frontend/app` 在本工作区没有 `node_modules`，未跑 eslint / type-check / 构建；改动为纯样式声明替换，风险面在构建期。

**既有格式问题**：`AgentResultRenderer.vue`、`AgentTrace.vue`、`module_perf/contract/{approval,my,summary,target}` 6 个文件 Prettier 检查不过，差异均落在本轮之前就已存在的未提交改动（HEAD 版本检查为 clean，Prettier 差异行不含字号/字重）。

## 5. 复现

```bash
cd frontend/web
pnpm exec stylelint "src/**/*.{vue,scss,css}"
pnpm exec vue-tsc --noEmit --skipLibCheck
pnpm vite build --mode development
```

只读渲染核对：后端用跳过 `InitializeData.init_db` 的启动器（回环 8018、`CAPTCHA_ENABLE=false`，数据库连接参数读 `docker/compose.dev.yaml`），前端
`BROWSER=none VITE_PORT=5198 VITE_API_BASE_URL=http://127.0.0.1:8018 pnpm exec vite --mode development --port 5198 --strictPort --no-open`，
Playwright 从 `~/.config/perffast/e2e/accounts.json`（600）取账号登录后统计可见文本的计算字号分布。
