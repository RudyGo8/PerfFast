# FastAPI Admin · 前端工程（web）

基于 **Vue 3 + Vite + TypeScript + Element Plus** 的后台管理前端，与 FastAPI Admin 后端配套使用。状态管理为 **Pinia**，样式以 **Tailwind CSS 4** 与 **SCSS** 为主，接口请求使用 **Axios**。

> **与仓库根文档的关系**：项目总览、一键前后端启动、演示账号、Docker 部署等请以 [根目录 README.md](../../README.md) 为准；**本文档**侧重 `frontend/web/` 目录结构、环境变量与前端开发约定。

## 快速开始

### 环境准备

| 工具    | 版本要求                                               |
| ------- | ------------------------------------------------------ |
| Node.js | ≥ 20.19（见 `package.json` → `engines`）               |
| pnpm    | ≥ 8.8，推荐 **pnpm 9**（与 `packageManager` 字段一致） |

未安装 pnpm 时可执行：`corepack enable && corepack prepare pnpm@9.15.3 --activate`（版本可按项目 `packageManager` 调整）。

### 安装依赖并启动

```bash
cd frontend/web
pnpm install
pnpm dev
```

默认开发端口由 **`.env`** 中的 **`VITE_PORT`** 决定（当前模板为 **5180**）。

### 与后端联调

1. 先启动 **FastAPI Admin 后端**，监听地址与 **`.env.dev`** 里 **`VITE_API_BASE_URL`** 一致（模板默认为 **`http://127.0.0.1:8001`**）。
2. 前端开发时，浏览器请求发往当前页面同源路径，由 **Vite `server.proxy`** 把 **`VITE_APP_BASE_API`**（如 `/api/v1`）转发到上述后端。
3. 若页面提示「连接被拒绝」，检查后端是否启动、端口是否一致，或把 **`VITE_API_BASE_URL`** 改成你的实际后端地址。

## 架构概览

```
main.ts 启动
  └─ initPlugins(app)  ← 插件注册（Pinia → Router → 指令 → i18n → Element Plus）
      └─ mount("#app")
          └─ App.vue
              ├─ onBeforeMount: 主题初始化
              └─ onMounted: bootstrap() → 存储检查/版本升级/站点配置
                  └─ 路由守卫 beforeEach
                      ├─ 存储失效检测
                      ├─ 登录态校验
                      ├─ 动态路由注册（菜单 → addRoute）
                      └─ 标签/标题同步
```

路由采用 **Hash 模式**，静态路由（Layout/登录/404）首屏注册，业务路由由守卫根据菜单权限延迟 `addRoute`。HTTP 拦截器支持 **Token 静默续期**（401 时自动 refresh，失败后跳转登录）。

## 技术栈

| 类别   | 选型                                                   |
| ------ | ------------------------------------------------------ |
| 框架   | Vue 3（Composition API / `<script setup>`）            |
| 构建   | Vite 7                                                 |
| 语言   | TypeScript                                             |
| UI     | Element Plus                                           |
| 路由   | Vue Router 4（Hash；静态路由 + 守卫内动态 `addRoute`） |
| 状态   | Pinia + pinia-plugin-persistedstate                    |
| 样式   | Tailwind CSS 4、SCSS                                   |
| HTTP   | Axios                                                  |
| 国际化 | vue-i18n                                               |

## 常用脚本

| 命令                                          | 说明                                                          |
| --------------------------------------------- | ------------------------------------------------------------- |
| `pnpm dev`                                    | 本地开发（读取 `.env` + `.env.dev`）                          |
| `pnpm dev:force`                              | 强制预打包依赖后启动（缓存异常时）                            |
| `pnpm build`                                  | `vue-tsc` 类型检查 + 生产构建，产物在 **`dist/`**             |
| `pnpm build:dev` / `build:test` / `build:pro` | 按 mode 构建（需对应 env 文件）                               |
| `pnpm preview`                                | 本地预览构建结果                                              |
| `pnpm type-check`                             | 仅 TypeScript 检查                                            |
| `pnpm lint`                                   | ESLint + Prettier + Stylelint                                 |
| `pnpm clean:dev`                              | 执行 `scripts/clean-dev.ts`（清理演示等，使用前阅读脚本说明） |
| `pnpm clean:cache`                            | 清理 Vite 等缓存                                              |

## 登录态 E2E 验收

验收统一跑在本地开发环境：前端 **5180**、后端 **8001**（`./run.sh` 一键启动），复用开发 PostgreSQL 与 Redis，不再需要独立的验收后端/前端实例。

1. 所有 worktree 共用一份仓库外的私有账号配置 `~/.config/perffast/e2e/accounts.json`（目录 700、文件 600）。`E2E_ACCOUNTS_FILE` 可覆盖默认路径，未设置时读取该文件。每个键对应一个 Playwright 项目，值为 `username` / `password` / `identityKey`；`identityKey` 使用已授权的实际身份键，可从登录后的 `/api/v1/perf/user/identity/options` 响应取得。

   ```bash
   install -d -m 700 ~/.config/perffast/e2e
   umask 077 && ${EDITOR:-vi} ~/.config/perffast/e2e/accounts.json
   ```

   ```json
   {
     "operations": {
       "username": "<已有账号>",
       "password": "<现有密码>",
       "identityKey": "role:president_office_ops:0"
     },
     "department": {
       "username": "<已有账号>",
       "password": "<现有密码>",
       "identityKey": "dept:dept_head:<部门 ID>"
     }
   }
   ```

   各业务验收复用的角色别名：

   | 别名                              | 业务角色                                 |
   | --------------------------------- | ---------------------------------------- |
   | `operations` / `ops`              | 总裁办运营（`ops` 为合约链路历史别名）   |
   | `head`                            | 人力资源中心被考核人（合约编制与签署）   |
   | `department` / `other-department` | 总裁办与其他部门被考核人（数据需求隔离） |
   | `provider` / `editor`             | 数据提供人与辅助编辑者                   |
   | `emt` / `coo` / `ceo`             | 分管 EMT、COO、CEO                       |
   | `party-a` / `finance` / `hrbp`    | 经营合约甲方签署、财务与人力 BP          |

2. 首次为角色采集登录态。脚本打开有头浏览器，用正常登录界面完成一次登录（验证码照旧，需人工拖滑块），把 `storageState` 存到 Git 忽略目录：

   ```bash
   pnpm test:e2e:auth --account=operations   # 多个角色用逗号分隔；--all 采集全部
   ```

   文件为 `playwright/.auth/<角色>.json`，目录 700、文件 600，随令牌 12 小时有效。脚本只打印角色与路径，不输出密码、令牌或 Cookie；登录态仍有效时命令直接跳过，只有失效才会重新认证。

3. 运行验收：

   ```bash
   pnpm exec playwright install chromium   # 一次性安装浏览器
   pnpm test:e2e                           # 默认 http://127.0.0.1:5180
   pnpm test:e2e --project=operations      # 只跑指定角色
   ```

   `E2E_BASE_URL` 可覆盖前端地址，只接受回环 origin。业务用例从 `playwright/fixtures.ts` 导入 `test`，测试进程不再自行登录：直接复用 `playwright/.auth/<角色>.json`，启动前校验令牌与业务身份，失效时报错提示重新执行 `test:e2e:auth`。

   同一账号的多个测试上下文复用一个会话，后端会把并发使用旧 refresh token 视为重放并撤销会话，因此默认 `workers=1`；确需并行时用 `E2E_WORKERS` 显式放开。截图类用例（如 `zz-strategy-dashboard-shots.spec.ts`）同样复用该登录态，图片写到 `SHOT_DIR`（默认 `/tmp/strategy-shots`），不入库。

4. 自动登录用例（`auth.spec.ts` 的账号密码登录、`session-isolation.spec.ts`、`contract.spec.ts` 链路、`p62-operation.spec.ts`）保留原有安全校验：只允许在回环且 `CAPTCHA_ENABLE=false` 的开发实例运行，生产与非回环监听始终要求验证码。开发实例开启验证码时这些用例自动跳过，不影响视觉验收。

5. 账号文件是**只读共享配置**：任何 worktree 都不得在 `playwright/.auth/` 下另存 `accounts.json`，也不得覆盖、删除或重建共享文件。读取时会校验文件权限必须为 600。

## 目录结构（src）

```
src/
├── api/              # 按业务模块划分的接口封装
├── assets/           # 图片、字体、全局样式等
├── components/       # 通用与业务组件
├── config/           # 应用配置（fastEnter、headerBar 等）
├── enums/            # 枚举
├── hooks/            # 组合式函数
├── layouts/          # 布局壳（art-* 顶栏、侧栏、Tab、设置抽屉等）
├── locales/          # i18n（如 langs/zh.json）
├── plugins/          # Vue 插件注册（入口：plugins/index.ts → initPlugins）
├── router/           # staticRoutes、动态路由、守卫、MenuProcessor
├── store/            # Pinia 模块
├── types/            # TypeScript 类型
├── utils/            # 工具（含 `@utils`）
├── views/            # 页面（module_* / dashboard 等）
├── App.vue
└── main.ts           # 入口
```

## 路径别名

| 别名               | 指向         |
| ------------------ | ------------ |
| `@`                | `src/`       |
| `@views`           | `src/views`  |
| `@stores`          | `src/store`  |
| `@utils`           | `src/utils`  |
| `@styles`          | `src/styles` |
| `@imgs` / `@icons` | 图片与 SVG   |

与 **`vite.config.ts`**、`tsconfig.json` 中 `paths` 保持一致。

## 环境变量

只有以 **`VITE_`** 开头的变量会注入前端代码：

| 变量                   | 作用                                             |
| ---------------------- | ------------------------------------------------ |
| `VITE_PORT`            | 开发服务器端口                                   |
| `VITE_BASE_URL`        | 部署基础路径（子目录部署时形如 `/admin/`）       |
| `VITE_APP_BASE_API`    | 接口路径前缀，与 Vite 代理匹配                   |
| `VITE_API_URL`         | 浏览器侧发出的 API 根前缀（开发时常为 `/`）      |
| `VITE_API_BASE_URL`    | **代理目标**：后端 HTTP 根地址                   |
| `VITE_ACCESS_MODE`     | `frontend` / `backend` / `mixed`，菜单与路由来源 |
| `VITE_APP_WS_ENDPOINT` | WebSocket（如 AI 对话）                          |
| `VITE_APP_TITLE`       | 页面标题（可被后端参数配置覆盖）                 |

完整列表以仓库内 **`.env`**、**`.env.dev`** 为准；模板说明见 **`.env.example`**。修改任一 env 后需 **重启** `pnpm dev`。

## 路由与菜单

| 文件                          | 职责                                              |
| ----------------------------- | ------------------------------------------------- |
| `src/router/staticRoutes.ts`  | 静态路由、`dashboardLayoutChildren`、壳层菜单合并 |
| `src/router/dynamicRoutes.ts` | 菜单驱动的动态路由                                |
| `src/router/beforeEach.ts`    | 权限与动态挂载                                    |
| `src/router/MenuProcessor.ts` | 后端菜单 → 前端路由记录                           |

新增业务页：一般需要 **视图 +（可选）静态或动态路由 + 后端菜单/i18n**，三者路径与 **name** 保持一致。

## 常见问题

| 现象                      | 建议                                                                                    |
| ------------------------- | --------------------------------------------------------------------------------------- |
| `ECONNREFUSED` / 网络错误 | 后端未启动或 **`VITE_API_BASE_URL`** 端口错误                                           |
| 接口 401 / 频繁跳转登录   | Token 失效或未登录；清除站点本地存储后重新登录                                          |
| 修改 `.env` 不生效        | 必须 **重启** `pnpm dev`                                                                |
| 依赖异常、热更新怪异      | 尝试 **`pnpm clean:cache`** 后再 **`pnpm dev`**；仍不行可 **`pnpm dev:force`**          |
| 类型报错                  | 运行 **`pnpm type-check`**；自动生成类型见 `src/types/import/`（勿手改自动生成的 d.ts） |

## 构建与部署

- 输出目录：**`dist/`**
- 部署在子路径时配置 **`VITE_BASE_URL`**，并配置网关/Nginx 将前端资源与 `/api` 等转发到后端
- 生产构建可能移除部分 `console`（见 **`vite.config.ts`** 中 `terserOptions`）

## 代码规范与 Git

- **格式化与校验**：`pnpm lint`
- **提交**：husky、lint-staged、commitlint；可使用 **`pnpm commit`**（Commitizen / cz-git）
