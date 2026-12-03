# Phase 1 · 组织架构、身份与权限

当前交付状态见文末「Phase 1.1 数据库收尾」。前文保留上一轮整改时的基线与验收记录。

2026-12-03，`feature` 分支。本次交付覆盖可核验的代码和开发库整改。26H2 工作簿已完成真实数据预览，正式确认仍有业务数据阻断。

## 数据库迁移与整改

| 项目 | 执行结果 |
| --- | --- |
| Alembic 基线 | `20261203_review_menu_titles` |
| 第一段迁移 | `20261203_phase1_roles` 补齐 3 个职责角色和最小查询菜单。普通 USER 菜单关联由 70 降为 6，绩效入口只保留工作台 |
| 第二段迁移 | `20261203_phase1_action_grants` 清理业务管理员和辅助编辑者不应持有的工作流按钮。开发库管理员关联由 86 降为 66，辅助编辑者由 47 降为 44 |
| 账号锚点 | 从旧系统归档核验 45 个 Open ID。27 个工号由 26H2 原表、旧系统部门画像的负责人 Open ID、既有账号和姓名交叉验证，保留前导零 |
| 幂等复跑 | 第二次执行 `--apply` 时 Open ID、工号实际写入均为 0 |
| 考核周期 | 建档 26H2，日期为 2026-07-01 到 2026-12-31。当前仍为 26H1 |
| 周期关系 | 26H2 共 31 行，后端预览给出 21 条候选，确认标志为 false。实库映射及周期授权均为 0 |
| 历史数据 | 从迁移前备份恢复的独立基线库与整改后开发库逐表核对行数和整行 JSON 摘要，8 张业务表一致 |

历史数据校验范围包括经营合约 2 条、合约目标 12 条、自评 2 条、校准评审 1 条、绩效汇总 29 条、述职评分 0 条、数据需求 12 条、合约审批流水 0 条。

可复现的迁移和核对命令。

```bash
cd backend
uv run main.py upgrade --env=dev
uv run python -m scripts.phase1_org_reconcile \
  ../miaoda-db-backup-4gSuyyap.tar.gz '../docs/business/26年战略&经营合约&组织绩效管理.xlsx'
```

加 `--apply` 执行整批锚点回填。默认执行只读预览。执行以开发环境配置为准，演练时用 `DATABASE_NAME` 指定隔离副本。

## 最终统计

50 个启用账号，其中 45 个由旧系统归档核验、3 个系统内置账号、2 个既有演示账号。系统部门 36 个，其中 34 个启用。部门画像 35 个，其中 33 个关联启用部门。既有全局部门授权 92 条，字段权限配置 180 条。

| 角色（16） | 启用账号持有人 | 菜单关联 |
| --- | ---: | ---: |
| `ADMIN` | 1 | 0 |
| `ceo` | 1 | 50 |
| `contract_party_a` | 0 | 12 |
| `coo` | 1 | 50 |
| `data_provider` | 8 | 29 |
| `dept_head` | 31 | 53 |
| `editor` | 0 | 44 |
| `emt` | 8 | 48 |
| `finance` | 0 | 4 |
| `hrbp` | 0 | 18 |
| `index_collab` | 0 | 10 |
| `president_office_ops` | 5 | 78 |
| `strategy_admin` | 0 | 9 |
| `SUPER_ADMIN` | 1 | 0 |
| `system_admin` | 7 | 66 |
| `USER` | 1 | 6 |


## 统一授权规则

1. 新会话在服务端选择生效身份。多身份优先选择被考核人，其次选择其他非管理员职责。业务管理员须显式选择管理员。身份回收后请求重新校验，退出身份恢复默认。
2. 菜单和按钮以 `sys_role_menus` 为基础，并按当前职责和账号状态收敛。授权仍须同时满足业务动作、部门、考核周期和记录的工作流状态。
3. 考核数据按记录周期解析。已确认周期以对应映射授予为准，空授权为无部门范围。未确认周期沿用既有全局授予。被考核人和辅助编辑者按所选部门收敛，编辑者额外受模块和周期约束。
4. 辅助编辑者有已授予模块的编辑权限。提交、审批、签署及跨部门互评提交由参与对应流程的职责单独校验。业务管理员查询和维护权限与审批职责分离。平台内置超管的既有维护权限按平台入口保留。
5. 人员字段配置覆盖角色配置，同级取最宽，缺省沿用 `edit`。隐藏字段在服务端响应裁剪，只读和隐藏字段限制业务写入。前端按有效权限隐藏字段及禁用输入。
6. 映射确认前校验部门唯一、非空责任人的身份锚点及其已授职责。同周期确认由数据库事务和周期行锁串行化。分管 EMT、签约甲方、乙方单独记录在已确认周期的新合约，历史快照继续保留。

## 26H2 人员责任关系核对表

来自原始工作簿及开发库服务端预览。表中字段码与预览接口一致。只出现 `department` 时，服务端尚待先核对该部门，然后再校验这一行的责任人。

| 行 | 类型 | 体系 | 部门 | 部门负责人 | 分管 EMT | 人力 BP | 签约甲方 | 未匹配字段 |
| ---: | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 无战略指标-非经营体 | 运营体系 | 行政运营中心 | 宋娟 | 刘春杰 | 王晓迟 | 刘春杰 | bp、emt、contract_party_a |
| 2 | 无战略指标-非经营体 | 运营体系 | 审计部 | 宫雨田 | 于锋 | 刘琳琳 | 于锋 | bp、emt、contract_party_a |
| 3 | 无战略指标-非经营体 | 运营体系 | 工程管理部 | 陶磊 | 于锋 | 刘琳琳 | 于锋 | bp、emt、contract_party_a |
| 4 | 无战略指标-非经营体 | 运营体系 | 法律与知识产权中心 | 于锋 | 于锋 | 刘琳琳 | 于锋 | bp、emt、contract_party_a |
| 5 | 无战略指标-非经营体 | 运营体系 | 财务中心 | 张倩倩 | 韩同战 | 刘琳琳 | 韩同战 | bp、emt、contract_party_a |
| 6 | 无战略指标-非经营体 | 运营体系 | 董秘办公室 | 韩同战 | 韩同战 | 刘琳琳 | 于锋 | bp、emt、contract_party_a |
| 7 | 无战略指标-非经营体 | 营销体系 | 全球用户服务中心 | 杨坤 | 李准 | 张亭亭 | 李准 | bp、emt、contract_party_a |
| 8 | 无战略指标-非经营体 | 产研体系 | ID及体验部 | 郑丙华 | 宋晓天 | 张倩赟 | 宋晓天 | bp、emt、contract_party_a |
| 9 | 有战略指标-非经营体 | 运营体系 | 总裁办 | 孔令琨 | 于锋 | 刘琳琳 | 于锋 | bp、emt、contract_party_a |
| 10 | 有战略指标-非经营体 | 运营体系 | 人力资源中心 | 来庆凤 | 孔繁斌 | 麻双双 | 孔繁斌 | bp、emt、contract_party_a |
| 11 | 有战略指标-非经营体 | 运营体系 | 品销服管理中心 | 吕玉萍 | 李准 | 张亭亭 | 李准 | department |
| 12 | 有战略指标-非经营体 | 营销体系 | 品牌管理中心 | 王鑫 | 李准 | 张亭亭 | 李准 | bp、emt、contract_party_a |
| 13 | 有战略指标-非经营体 | 交付体系 | 制造中心 | 周长会 | 刘春杰 | 丛建章 | 刘春杰 | bp、emt、contract_party_a |
| 14 | 有战略指标-非经营体 | 交付体系 | 质量管理中心 | 梁超 | 刘春杰 | 王晓迟 | 刘春杰 | bp、emt、contract_party_a |
| 15 | 有战略指标-非经营体 | 交付体系 | 交付计划履约中心 | 王雪婷 | 刘春杰 | 王晓迟 | 刘春杰 | bp、emt、contract_party_a |
| 16 | 有战略指标-非经营体 | 交付体系 | 战略采购中心 | 李睿 | 刘春杰 | 王晓迟 | 刘春杰 | bp、emt、contract_party_a |
| 17 | 有战略指标-非经营体 | 产研体系 | 产品与项目管理办公室 | 刘丽丽 | 宋晓天 | 张倩赟 | 宋晓天 | bp、emt、contract_party_a |
| 18 | 有战略指标-非经营体 | 产研体系 | AI创新中心 | 刘卫涛 | 孔繁斌 | 王晓迟 | 孔繁斌 | bp、emt、contract_party_a |
| 19 | 有战略指标-非经营体 | 产研体系 | 研发支撑平台 | 苗壮 | 孔繁斌 | 王晓迟 | 孔繁斌 | bp、emt、contract_party_a |
| 20 | 有战略指标-非经营体 | 交付体系 | 交付体系卓越运营部 | 杨丽彬 | 刘春杰 | 王晓迟 | 刘春杰 | department |
| 21 | 经营体 | 营销体系 | GEOID业务运营中心 | 魏瑞良 | 李准 | 张亭亭 | 于锋 | department |
| 22 | 经营体 | 营销体系 | 国内自行车运营中心 | 赵帅 | 李准 | 张亭亭 | 于锋 | bp、emt、contract_party_a |
| 23 | 经营体 | 营销体系 | 大客户营销中心 | 刘旸 | 牟霆 | 董梦辰 | 于锋 | bp、emt、contract_party_a |
| 24 | 经营体 | 营销体系 | 国际自行车运营中心 | 宋现旺 | 李准 | 董梦辰 | 于锋 | department |
| 25 | 经营体 | 产研体系 | 顽鹿生态BU | 马高峰 | 于锋 | 麻双双 | 于锋 | bp、emt、contract_party_a |
| 26 | 经营体 | 产研体系 | 电子变速系统业务线 | 张乐 | 于锋 | 刘琳琳 | 于锋 | department |
| 27 | 经营体 | 产研体系 | 功率计与轮组业务线 | 郑汝功 | 于锋 | 刘琳琳 | 于锋 | department |
| 28 | 经营体 | 产研体系 | 室内TOB业务线 | 张召德 | 于锋 | 王金梅 | 于锋 | department |
| 29 | 经营体 | 产研体系 | 室内TOC业务线 | 孙学斌 | 于锋 | 王金梅 | 于锋 | department |
| 30 | 经营体 | 产研体系 | 码表业务线 | 田祥 | 于锋 | 张倩赟 | 于锋 | department |
| 31 | 经营体 | 产研体系 | 智能外设业务线 | 周印伟 | 于锋 | 张倩赟 | 于锋 | department |

## 未解决事项及风险

- 26H2 有 10 行部门名称未唯一命中，其中 6 行是审计推定的名称变更，4 行缺少考核部门。需要业务确认旧部门的承继关系和新增部门树位置。画像差异详见 [迁移前组织身份审计](org-identity-permission-audit.md)。
- 7 位责任人缺可用账号或锚点。王晓迟、董梦辰、牟霆、杨丽彬、郑汝功、张召德、周印伟须由真实账号来源补录。工作簿中的 BP、EMT、甲方为姓名，仍需逐行提供已核验的 Open ID 或工号。人力 BP 和签约甲方当前实库为零持有人。
- 总裁办运营与业务管理员的历史固定名单存在业务口径差异，保留既有账号与职责记录。财务、指标协同、战略管理已建角色，持有人及额外动作权限待核验。两个既有管理入口仍需要整合。
- 本次整库校验范围为本地开发库。生产库的基线、权限数据、用户影响和正式切换须独立验证。浏览器验收范围见执行记录。

## 回滚方案

备份存于 `/home/rudy/.local/state/perffast/phase1-before.dump`，SHA-256 为 `2f17c4eb617a74db662848bef36e26a2773a4cb94bef5d535e60993fc06db63c`。已用 `pg_restore -l` 打开，并成功恢复为 `perf_fast_phase1_baseline`，历史表对比以该库为基线。

1. 停止目标环境写入并另备份整改后的库，留存备份之后的新增业务记录。
2. 从原备份恢复至独立新库。核验版本 `20261203_review_menu_titles`，检查用户、菜单、业务表计数和历史摘要。
3. 用原备份中的角色菜单关联和原账号锚点作定向差异复核。已有后续业务写入时先保留并合并这些写入，再执行数据切换。
4. 切换应用到已核验的新库和对应源码，失效相关会话后重新登录检查。两个数据迁移的 `downgrade` 均显式拦截，因为旧权限随各环境而异。

```bash
backup="$HOME/.local/state/perffast/phase1-before.dump"
docker exec perf-fast-dev-postgres sh -c 'createdb -U "$POSTGRES_USER" perf_fast_phase1_restore'
docker exec -i perf-fast-dev-postgres sh -c \
  'pg_restore --exit-on-error -U "$POSTGRES_USER" -d perf_fast_phase1_restore' < "$backup"
```

## 自动化验收记录

| 验收项 | 实际执行结果 |
| --- | --- |
| 后端会话安全初始化 | HTTP 登录后默认被考核人，管理员专用账号须显式选择。普通账号和未切换的管理员可取工作台，管理接口返回 403 |
| 多职责、多部门 | HTTP 切换、恢复默认、拒绝越权身份通过。多部门身份列表和选定部门范围的服务断言通过 |
| 跨部门、跨周期 | 合约详情对其他部门及已确认新周期无授权记录返回 403。跨周期列表排除该记录，即使历史记录保存了本人签约快照 |
| 字段权限 | HTTP 响应裁剪隐藏权重和聚合值，改写返回 403。Chromium 对合约目标编辑页验证权重列隐藏、年度目标只读 |
| 辅助编辑者 | 在测试副本显式配置相关按钮权限后发起 HTTP 提交及签署，业务服务返回 403 |
| 业务管理员 | 切换管理员身份可查合约详情，显式配置审批按钮后发起 HTTP 审批仍返回 403 |
| 重复导入 | 真实 PostgreSQL 上使用 HTTP 预览和确认。首次新增一条映射及授权，重复预览新增为 0，确认后行数及授权均仍为 1 |
| 归档业务数据 | 实库迁移前后 8 张表对比一致，备份已在独立库恢复验证 |
| 前端构建和静态检查 | Vue 类型检查、Vite 生产构建、变更文件 ESLint 和 Prettier 检查通过。后端 Ruff 的未定义引用和语法检查通过 |

两批回归共 80 个用例通过，其中 64 个覆盖身份、数据范围、业务流程、字段权限和映射，16 个覆盖用户授权、菜单种子及迁移。HTTP 会话使用独立 PostgreSQL 库和真实 Redis，部分服务用例使用 SQLite 验证数据库约束。浏览器验收范围为经营合约目标制定页，其他页面通过编译和针对业务 API 的回归校验。

在备份恢复的独立副本上运行，使用专用 Redis 库。

```bash
cd backend
export DEBUG=false LOGGER_LEVEL=ERROR AI_INTEGRATION_PG=1
export DATABASE_NAME=perf_fast_phase1_api_recheck
export PERFFAST_TEST_REDIS_URL=redis://127.0.0.1:6382/9
uv run pytest -q -o log_cli=false --tb=short \
  tests/test_identity_api.py tests/test_effective_permission.py \
  tests/test_period_org_mapping.py tests/test_editor_auth_periods.py \
  tests/test_role_dept_safety.py tests/test_contract_workflow.py \
  tests/test_contract_opinions.py tests/test_summary_evaluation.py \
  tests/test_review_stable_id.py tests/test_demand_applied_depts.py \
  tests/test_dashboard_workbench.py
uv run pytest -q -o log_cli=false --tb=short \
  tests/test_user_authorization.py tests/test_role_menu_seeding.py \
  tests/test_sync_management_menus.py tests/test_management_menu_migration.py \
  tests/test_unified_role_config_migration.py
```

## 实际修改文件

- `CHANGELOG.md`
- `backend/app/alembic/versions/2026_12_03_phase1_action_grants.py`
- `backend/app/alembic/versions/2026_12_03_phase1_roles.py`
- `backend/app/core/base_schema.py`
- `backend/app/core/dependencies.py`
- `backend/app/modules/perf/approval/approval_service.py`
- `backend/app/modules/perf/audit/audit_service.py`
- `backend/app/modules/perf/contract/contract_schema.py`
- `backend/app/modules/perf/contract/contract_service.py`
- `backend/app/modules/perf/dashboard/dashboard_service.py`
- `backend/app/modules/perf/demand/demand_service.py`
- `backend/app/modules/perf/index/change_service.py`
- `backend/app/modules/perf/org/field_perm_controller.py`
- `backend/app/modules/perf/org/field_perm_service.py`
- `backend/app/modules/perf/org/identity_schema.py`
- `backend/app/modules/perf/org/identity_service.py`
- `backend/app/modules/perf/org/scope.py`
- `backend/app/modules/perf/org/user_controller.py`
- `backend/app/modules/perf/org_mapping/service.py`
- `backend/app/modules/perf/review/schema.py`
- `backend/app/modules/perf/review/service.py`
- `backend/app/modules/system/auth/oauth_service.py`
- `backend/app/modules/system/auth/service.py`
- `backend/app/modules/system/auth/wx_mini_service.py`
- `backend/app/modules/system/user/service.py`
- `backend/scripts/phase1_org_reconcile.py`
- `backend/sql/sys_role.json`
- `backend/sql/sys_role_menus_perf.json`
- `backend/tests/conftest.py`
- `backend/tests/test_effective_permission.py`
- `backend/tests/test_identity_api.py`
- `backend/tests/test_period_org_mapping.py`
- `docs/plans/phase1-org-identity-permission.md`
- `docs/requirements/01-基础系统管理.md`
- `docs/requirements/02-组织架构与身份.md`
- `frontend/web/src/api/module_perf/contract.ts`
- `frontend/web/src/api/module_perf/field_perm.ts`
- `frontend/web/src/api/module_perf/identity.ts`
- `frontend/web/src/api/module_perf/review.ts`
- `frontend/web/src/layouts/fa-header-bar/widgets/FaUserMenu.vue`
- `frontend/web/src/views/module_perf/contract/target/index.vue`
- `frontend/web/src/views/module_perf/demand/index.vue`
- `frontend/web/src/views/module_perf/review/initial/index.vue`
- `frontend/web/src/views/module_perf/review/score/index.vue`
- `frontend/web/src/views/module_perf/review/self/index.vue`
- `frontend/web/src/views/module_perf/review/summary/index.vue`

工作区另有 `VERSION` 的变更及既有组织权限审计文档，此处保留其原有来源。

## Phase 1.1 数据库收尾

2026-12-03，在 `feature` V0.1.7 的开发库 `perf_fast` 执行。以 26H2 工作簿为花名册和责任关系来源，以系统内部 ID 作为确认后的关联键。

| 项目 | 实库结果 |
| --- | ---: |
| 标准角色 | 16（13 个业务角色、3 个系统角色） |
| 目标账号 | 47（44 名业务人员、3 个系统账号） |
| 实库启用账号 | 57（含保留的 10 个映射外账号） |
| 26H2 考核部门 | 31 |
| 正式映射 | 31 |
| 有效周期责任授权 | 124 |
| 责任授权对应的用户与角色组合 | 52 |
| 字段权限配置 | 416（保留 180 项显式配置，增补 236 项职责基线） |

26H2 为唯一保留且已激活的考核周期。系统账号为 `super`（ID 1）、`admin`（ID 2）、`user`（ID 3）。44 名业务人员中，37 名复用既有用户 ID，7 名从权威名册建立本地账号。新账号已启用，首次登录由管理员重置密码。

| 新建本地账号 | 用户 ID |
| --- | ---: |
| 周印伟 | 63 |
| 张召德 | 64 |
| 杨丽彬 | 65 |
| 牟霆 | 66 |
| 王晓迟 | 67 |
| 董梦辰 | 68 |
| 郑汝功 | 69 |

6 个改名部门以工作簿的负责人及工号与归档部门负责人锚点交叉核验，再用旧导入部门编码定位既有 ID。4 个新增部门按原表建档。保留既有部门树位置及映射外部门。

| 部门 ID | 旧名称 | 26H2 名称 |
| ---: | --- | --- |
| 6 | 流程与IT管理中心 | 品销服管理中心 |
| 10 | 线上新业务 | GEOID业务运营中心 |
| 18 | 迈金国际区 | 国际自行车运营中心 |
| 19 | 智能驱动BU | 电子变速系统业务线 |
| 20 | 室外BU | 码表业务线 |
| 23 | 室内BU | 室内TOC业务线 |
| 40 | 新建 | 交付体系卓越运营部 |
| 41 | 新建 | 功率计与轮组业务线 |
| 42 | 新建 | 室内TOB业务线 |
| 43 | 新建 | 智能外设业务线 |

业务角色通过 `sys_user_roles` 绑定功能权限，周期责任通过 `biz_period_role_grant` 绑定用户、职责和部门。部门负责人、分管 EMT、签约甲方、人力 BP 各有 31 条责任授权，有效持有人分别为 31、7、6、8 人。业务范围同时校验当前身份、角色、部门和考核周期。全部 124 条的本地绑定均满足启用用户、启用角色和实际角色成员关系，映射外运营账号访问 26H2 返回空范围。未确认的 26H2 拒绝业务访问及激活。人员级字段配置优先，现有显式配置优先于职责基线，无匹配基线时默认隐藏。

映射外账号为康丽莎（5）、殷嘉（7）、朱琳（40）、于鉴（42）、李鹏飞（45）、刘炜（46）、高莉雯（47）、葛超（48）、演示-总裁办运营（49）、演示-分管EMT（50）。映射外启用部门为系统部门（1）、迈金中国区（11）、计划管理中心（17）、自行车业务支持部（26）、电助力BU（29）、3015实验室（30）、供应链管理中心（32）。这些记录仍在主数据中。总裁办运营和业务管理员的固定名单沿用库内既有配置，财务、指标协同和战略管理的人员名单仍待业务确认。

### 非 26H2 业务数据清理

按确认范围，在副本演练后执行开发库清理。删除 `26H1`、`2026年度` 两个旧周期，共删除其 96 条关联业务记录，包括合约 2、目标 12、数据需求 12、绩效汇总 29、排期 13、得分评审 1、自评 2、年度战略跟踪 25 条。按外键清理旧周期记录，并按旧周期编码清理使用文本周期的战略跟踪和战略支撑数据。保留公共主数据和审计日志。

清理前后，用户、部门、部门画像、角色、用户角色关系、26H2 映射及授权共 7 张表的整行摘要一致。12 张含 `period_id` 的业务表均无残留旧周期引用，两张使用文本周期的战略表均无旧周期记录。

| 回滚点 | 本地备份 | SHA-256 |
| --- | --- | --- |
| Phase 1.1 开始前 | `/home/rudy/.local/state/perffast/phase1.1-before.dump` | `1451dba0d087e420d51f8d5587bd6ab51b6c551e6099980130400edfcc6e5c3a` |
| 26H2 激活后、删除旧周期前 | `/home/rudy/.local/state/perffast/phase1.1-before-period-purge.dump` | `7045bd9445f0b1dc800d6345b84d1971ecb43b9c10423386ab480689aa932561` |

两个备份均已恢复至独立数据库。撤销旧周期清理时从第二个备份恢复至新库，再核对 26H2 授权以及备份后的新增写入，最后切换连接。

### Phase 1.1 验收证据

- 原工作簿预演在 PostgreSQL 副本上识别出 7 个本地账号和 4 个新增部门，6 个改名部门复用既有 ID。正式预演 31 行、124 条授权全部通过。
- 开发库执行后复跑，账号、部门及周期授权新增均为 0，显式字段权限新增为 0。
- 实库逐条解析 124 条授权，返回的部门范围均与生效身份一致。名单外运营角色在 26H2 的数据范围为空。
- PostgreSQL 和 Redis 的后端回归共 **83 个通过**。覆盖真实 HTTP 认证、越权及身份范围，以及空责任拒绝确认、不完整周期拒绝激活、本地 ID 不一致拒绝授权、字段默认值和重复导入。Ruff 的语法及引用检查、`git diff --check` 均通过。

```bash
cd backend
# 省略 --apply 时只核对数据，不写入
uv run python -m scripts.phase11_local_org \
  '../docs/business/26年战略&经营合约&组织绩效管理.xlsx' \
  ../miaoda-db-backup-4gSuyyap.tar.gz
```

### 用户管理名册与部门补齐

用户管理列表及导出按 26H2 责任授权与 3 个内置系统账号计算，共 47 条。目前 8 个未删除的映射外账号保留在库中，两个演示账号已软删除。

实库按已确认的部门负责人关系补齐或更正 8 人的所属部门，31 名负责人全部匹配相应考核部门。用户管理和导出的原有部门列对 13 名未登记所属部门的职能人员显示 26H2 映射部门，多部门合并展示；所属部门字段仍保留为空。3 个内置系统账号沿用系统部门。8 人的变更前后部门 ID 已写入审计，重复执行更新 0 人。实库查询已核对列表和导出均为同一批 47 个用户 ID。
