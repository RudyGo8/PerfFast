# 飞书统一身份认证与人员主数据同步

> 适用范围：PerfFast `backend` 系统模块（`app/modules/system/auth`、`app/modules/system/user`）。
> 原则：**飞书负责身份认证，数仓负责人员主数据，PerfFast 负责账号管理、业务授权及数据权限。**

## 1. 原有问题与根因

| 问题 | 根因（已核验） |
| --- | --- |
| 更换飞书应用后已有用户无法登录 | 登录匹配使用 `sys_user.feishu_open_id`。飞书 `open_id` 是**应用维度**标识，换应用即变化；本地 47 名真实用户中 37 名缓存的旧值来自另一个应用（抽样调飞书通讯录接口返回 `open_id cross app`，当前应用解析出的 47 个 `open_id` 与旧值全部不一致），10 名为空 |
| 入职、离职、绑定依赖人工 SQL | 没有人员主数据同步机制；新员工需手工建账号并填 `open_id`；离职无自动停用/会话失效 |
| 登录身份与人员主数据耦合在应用级 ID 上 | `sys_user` 缺少租户级稳定身份字段；登录只认应用级缓存，不校验在职状态 |
| 旧版 token 端点失败 | 飞书授权页 PKCE 只能搭配 `open-api/authen/v2/oauth/token`；此前 v3 端点返回 20049，已在本次改造前修复 |
| 历史数据质量 | `sys_user` 中 23 个账号无工号（含 13 个真实用户以纯数字 `username == job_number` 作为历史账号）；`dw_cd_base_user_copy` 1276 条中 55 条 `staff_status='2'` 的工号为空，非空工号无重复 |

### 数据核验结论

| 核验项 | 结论 | 依据 |
| --- | --- | --- |
| 数仓 `userid` 是否等于飞书租户级 `user_id` | **是** | 对 47 名匹配用户用 `contact/v3/users/{user_id}?user_id_type=user_id` 逐个查询均成功，返回 `user_id` 与数仓一致 |
| 飞书 `user_info` 是否返回 `user_id` | 应用已开通 `contact:user.employee_id:readonly`（应用身份与用户身份），接口文档确认返回 `user_id`；**真实登录响应待迁移后联调确认**（当前代码在缺失 `user_id` 时会给出明确提示） | 飞书开放平台权限页面 + 文档；单元测试以协议级桩覆盖 |
| 当前应用权限/授权范围 | 已满足：`tenant/v2/tenant/query` 可查租户标识；通讯录用户查询可解析 `user_id → open_id`；通讯录权限范围受限时按 `user_id` 单查仍可用 | 只读 API 实测 |
| `employee_no` 重复/空值/前导零 | 本地 `sys_user` 非空工号唯一（唯一索引），无重复；`dw_cd_base_user_copy` 非空工号无重复（1276 条 / 1221 条非空 + 55 条空串在 `staff_status=2`）；前导零样例：本地测试账号 `00087`、数仓 `0号员工` 工号 `0`；代码全程按字符串处理，不转数字 | 只读 SQL + 迁移测试 |
| `staff_status` 业务含义 | 数据分布 `1`=1073、`2`=203；`2` 中 55 条无工号且均为近期入职后离开的样本。**无字段注释/字典，业务含义待 HR/数仓最终确认**。代码通过 `USER_SYNC_ACTIVE_STAFF_STATUS` / `USER_SYNC_RESIGNED_STAFF_STATUS` 配置，未知值一律跳过不改账号 | 只读 SQL（禁止按字段名猜测） |
| 增量更新时间字段 | **不存在**可靠更新时间：`dw_cd_base_user_copy` 仅有 `hired_date`（入职时间-加入飞书时间）；`dw_cd_base_department_copy` 无时间字段。同步采用全量快照读取 + 本地差异计算，不做基于缺失记录的离职推断 | `SHOW COLUMNS` |

### 葛超账号检查（不自动提权）

- 本地：`id=90, username=2377, name=葛超, employee_no=2377`，`feishu_open_id`/`feishu_tenant_key`/`feishu_user_id` 为空，`sys_user_roles` 无记录。
- 数仓：`userid=e57178eg, job_number=2377, title=AI应用开发工程师, depart_id=od-b3f1...（AI创新部，父部门 AI创新中心）`，`staff_status=1`。
- 映射依据：当前周期 26H2 人员映射中 **AI创新中心** 责任角色由 刘卫涛（被考核人）、孔繁斌（分管 EMT/合约甲方）、王晓迟（人力 BP）承担；葛超未出现在人员映射中，岗位为工程师。
- 建议：**默认不授予业务角色**（可登录使用基础账号）；如需协同编辑，由管理员在用户管理中显式授予（如 `editor`）并限定部门/周期。迁移脚本只输出 `role_review` 复核清单，不写 `sys_user_roles`。

## 2. 最终架构与流程

```
浏览器               后端 FastAPI                         飞书开放平台
  │ 点击飞书登录       │                                    │
  ├──────────────────▶/oauth/feishu/login                  │
  │                   │ state+PKCE 存 Redis ──────────────▶│ authorize
  │◀── 302 ───────────┤                                    │
  │ 授权同意 ───────────────────────────────────────────────▶│
  │                   │◀── callback(code,state) ────────────┤
  │                   │ 消费 state → 换 token → user_info   │
  │                   │ 校验 tenant_key 白名单              │
  │                   │ 按 (feishu_tenant_key, feishu_user_id) 匹配 sys_user
  │                   │ 校验 未删除/未停用/在职；open_id 变化则校验冲突后回写缓存并提交
  │                   │ 签发 JWT → 存 60s 一次性票据        │
  │◀── 302 #/login?oauth_ticket=... ───────────────────────┤
  │ POST /oauth/ticket/exchange → JWT                       │

数仓 MySQL（只读）          后端同步 Service                     本地 PostgreSQL / Redis
dw_cd_base_user_copy ──▶ 拉取快照(超时+有限重试) ──▶ 差异计划(只读) ──▶ 保护阈值检查
dw_cd_base_department_copy   │                         ├─ 冲突/跳过 -> 异常清单
                             │                         └─ 新员工/信息变更/调岗/离职/复职
                             └─ 独立短事务分批写入 ──▶ sys_user / sys_user_sync_log
定时：APScheduler（复用现有调度器）每小时增量、每天 02:00 全量；Redis 分布式锁互斥
```

认证与授权解耦：飞书只解决“你是谁”；角色、菜单、数据范围仍由本地 `sys_user_roles` / `biz_user_role_dept` / 周期人员映射等既有体系决定，同步不自动分配或恢复业务角色。

## 3. 数据模型与迁移

`schema` 迁移：`backend/app/alembic/versions/2026_12_23_1200_user_feishu_identity_sync.py`（down_revision `c4473d164fb5`，支持 upgrade/downgrade，SQLite 走 batch 模式）。

### `sys_user` 新增字段与约束

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `feishu_tenant_key` | `varchar(64) NULL` | 飞书租户标识（登录稳定身份之一） |
| `feishu_user_id` | `varchar(64) NULL` | 飞书租户级 `user_id`（登录稳定身份主键之一） |
| `employment_status` | `varchar(16) NOT NULL DEFAULT 'active'` | 在职状态：`active` 在职 / `resigned` 离职；与人工停用 `status` 分离 |
| `last_sync_at` | `timestamptz NULL` | 最近一次主数据发生变更并同步的时间（无变化时不更新，避免无意义 UPDATE） |

- 联合唯一约束：`uq_sys_user_feishu_identity (feishu_tenant_key, feishu_user_id)`；空值统一 `NULL`。
- 保留 `feishu_open_id` 唯一索引，语义改为**当前应用 Open ID 缓存**，由登录成功后自愈回写。
- 保留现有主键/外键/业务关联不变；身份字段不在 `UserCreateSchema` / `UserUpdateSchema` / `CurrentUserUpdateSchema` 中，普通用户无法通过资料接口修改。
- 已有行为：`employment_status` 默认 `active`；`status=1`（人工停用）与 `resigned` 互不覆盖；`session_is_active` 同时校验 `status==0`、`employment_status=='active'`、`auth_revision`。

### `sys_user_sync_log` 同步批次表

`task_no`（唯一）、`trigger`、`mode`、`status`（running/success/failed/blocked）、`dry_run`、`started_at`、`finished_at`、`duration_ms`、`scanned_count`、`created_count`、`updated_count`、`unchanged_count`、`deactivated_count`、`skipped_count`、`conflict_count`、`failed_count`、`error`、`details(JSONB/JSON)`。不记录 Token、App Secret、授权码或明文 open_id。

## 4. 登录逻辑重构（`feishu_oauth_service.py`）

保留：OAuth2 授权码 + PKCE(S256)、state 原子一次性消费、租户白名单 fail-closed、Redis 60 秒一次性票据换 JWT、登录审计与脱敏、回跳域名白名单、禁止自动注册/自动分配角色。

调整：
1. 取 `user_info` 后先校验 `tenant_key` 白名单；
2. 缺 `user_id` → 明确提示“飞书身份信息缺少 user_id，请检查应用权限或联系管理员”；缺 `open_id` 同样拒绝；
3. 仅按 `(feishu_tenant_key, feishu_user_id)` 精确匹配本地账号（**取消 open_id 兜底**）；
4. 校验账号：未绑定 → 拒绝；已删除 → 拒绝；`status!=0` → 停用；`employment_status!='active'` → 离职；
5. 冲突检查：若 `open_id` 已绑定到其他账号 → 拒绝登录、记录脱敏告警、不覆盖任何一方；行锁 + 唯一约束兜底并发更新，唯一冲突回滚后拒绝；
6. `open_id` 变化且无冲突 → 更新缓存并 `commit` 成功后，才进入 `prepare_user_for_login` / `create_token`（身份更新事务成功先于凭证签发）；
7. 本地密码登录也补充离职态校验；`session_is_active` 增加离职态校验，离职同步时 `auth_revision += 1` 使已有会话与刷新凭证立即失效。

## 5. 历史人员身份迁移（P1）

- Service：`app/modules/system/user/identity_migration.py`；CLI：`backend/scripts/migrate_user_feishu_identity.py`（`cd backend && .venv/bin/python -m scripts.migrate_user_feishu_identity [--apply]`）。
- 默认 **dry-run**；`--apply` 才写库并先生成 `0600` 原值备份 JSON（默认 `/tmp/perffast_identity_migration_backup_*.json`，可用 `--backup-file` 指定）。
- 只写白名单字段：`feishu_tenant_key`、`feishu_user_id`、`feishu_open_id`（可选核验）、缺失的 `employee_no`；不改密码、角色、管理员标识、业务权限。
- 匹配规则：`employee_no == job_number` 精确匹配；本地缺 `employee_no` 时仅允许纯数字 `username == job_number` 这一精确历史约定（报告 `match_by=legacy_username`）；**不使用姓名/手机号/邮箱模糊匹配**。
- 冲突/异常（跳过并输出清单）：租户冲突、`user_id` 冲突、身份归属冲突、数仓重复工号/用户 ID、**本地姓名与数仓姓名不一致（疑似工号复用/测试账号，`name_mismatch`）**、`open_id` 冲突、已删除账号、停用账号、受保护管理员、数仓已离职/未知状态、数仓缺失；`--verify-open-id`（默认开启）调用飞书通讯录核验失败仅记 warning，不阻断身份字段迁移。
- 幂等：第二次 `--apply` 无变更、不产生备份；apply 后自动执行一致性校验（`consistency.pending_after`）；CLI 在仍有 pending 或失败时返回非零退出码。

### 预检结果（基于 dev 库只读数据 + 数仓只读快照，经临时 SQLite 副本执行 dry-run，不写任何业务库）

- 扫描候选本地账号：**50**；匹配：**47**（`employee_no` 34 人 + 历史纯数字 `username` 13 人）；待写入：**47**；冲突：**1**；跳过：**2**（`00087 审计测试员工`、`PHASE1-70001 phase1_mapping_actor` 不在数仓）。
- 冲突 1 条为 `name_mismatch`：本地测试账号 `测试责任权限人员`（id=89，employee_no `1234`）与数仓当前工号 `1234` 的真实员工姓名不一致（数仓已出现同名工号），已跳过不绑定、不改名，避免真实员工登录到高权限测试账号；需数据治理后人工处理。
- 47 人中：13 人将回填缺失 `employee_no`；47 人旧 `feishu_open_id` 与当前应用解析值全部不一致（其中 10 人原本为空）；47 人将写入 `feishu_tenant_key` 与 `feishu_user_id`；`open_id_unverified` 告警 0。
- 葛超（id=90）在待写入清单中，`role_review` 输出建议“不自动授予业务角色”，依据见上文。

## 6. 人员生命周期规则（P2 同步 Service）

Service：`app/modules/system/user/user_sync_service.py`；数据源：`user_sync_source.py`（MySQL 只读）；CLI：`backend/scripts/sync_users_from_dw.py`（`cd backend && .venv/bin/python -m scripts.sync_users_from_dw [--mode incremental|full|single|batch] [--apply]`）。

| 场景 | 处理 |
| --- | --- |
| 新员工入职 | 仅当 `USER_SYNC_AUTO_CREATE=True` 且工号或数仓部门 ID 命中显式范围配置时创建；`username=employee_no=job_number`（保留前导零）；随机不可用密码哈希；无角色、`is_superuser=False`、`status=0`、`employment_status=active`；与飞书登录自动注册完全隔离 |
| 信息变更 | 仅更新实际变化的受管字段：`name`、`employee_no`（缺失回填）、`dept_id`（显式绑定或数仓部门树向上精确名称匹配到本地启用部门）、`feishu_tenant_key`、`feishu_user_id`、`employment_status`；`last_sync_at` 仅在发生变更时更新；重复同步 0 条 UPDATE |
| 调岗 | 更新基础组织 `sys_user.dept_id`；不触碰 `sys_user_roles` / `biz_user_role_dept` / 周期映射 / 编制授权；对可能失效的原部门授权输出 `review_grants` 复核清单（角色部门授予、周期责任授予、编制授权）供人工处理 |
| 离职 | 仅依据数仓 `staff_status == USER_SYNC_RESIGNED_STAFF_STATUS`（默认 `2`，待业务确认）置 `employment_status='resigned'` 并 `auth_revision += 1`；不改写 `status`；不物理删除；保留合约/审批/评价/审计数据；登录与刷新凭证立即失效 |
| 重新入职 | 仅当历史无任何角色且非超管时恢复 `employment_status='active'`；有历史角色则跳过并输出 `rehire_review_required`，由管理员复核授权；**绝不修改人工停用 `status`** |
| 人工停用保护 | 同步永远不写 `status`；停用账号可同步基础信息/离职态，但保持 `status=1` |
| 管理员保护 | `is_superuser`、`username=super`、持有生效 `SUPER_ADMIN` 角色的账号一律受保护跳过 |
| 非数仓托管账号 | 仅按 `employee_no` / 已绑定身份匹配，不按姓名；工号未命中数仓的本地/测试账号不会被修改或停用 |
| 异常数据保护 | 数仓空结果阻断；全量/增量快照人数低于受管在职人数×(1-阈值) 阻断；拟停用人数超过在职受管人数×`USER_SYNC_MAX_DEACTIVATE_RATIO`（默认 0.2）整批阻断；`full` 模式下快照缺失的受管账号只报 `warehouse_missing` 跳过，不推断离职；数仓拉取失败有限重试后失败留痕 |
| 范围默认保守 | `USER_SYNC_ENABLED=False` 默认关闭定时；`USER_SYNC_AUTO_CREATE=False` 默认不建号；创建范围配置为空时不创建任何新账号 |

## 7. 定时调度、可靠性与审计

- 复用现有 APScheduler（`SchedulerUtil._start_scheduler_local` 中懒加载注册 `register_user_sync_jobs()`）；仅调度器持有者进程注册任务，任务内再用 Redis 锁 `perffast:user_sync:lock`（TTL 900s）做分布式互斥；未抢到锁跳过本次（CLI 返回 exit code 2）。
- 默认配置（均可环境变量覆盖）：

| 配置 | 默认 | 说明 |
| --- | --- | --- |
| `USER_SYNC_ENABLED` | `False` | 定时同步总开关，核验后开启 |
| `USER_SYNC_INCREMENTAL_CRON` | `0 * * * *` | 每小时一次（标准 5 段 cron） |
| `USER_SYNC_FULL_CRON` | `0 2 * * *` | 每天 02:00 全量对账 |
| `USER_SYNC_TIMEZONE` | `Asia/Shanghai` | 调度时区 |
| `USER_SYNC_TENANT_KEY` | 空 | 留空回退到 `FEISHU_TENANT_WHITELIST` 唯一租户；多租户必须显式配置 |
| `USER_SYNC_ACTIVE_STAFF_STATUS` / `USER_SYNC_RESIGNED_STAFF_STATUS` | `1` / `2` | 数仓在职/离职状态值（待业务确认后固化） |
| `USER_SYNC_AUTO_CREATE` | `False` | 是否允许同步创建新账号 |
| `USER_SYNC_SCOPE_DEPARTMENT_IDS` / `USER_SYNC_SCOPE_EMPLOYEE_NOS` | `[]` | 自动建号范围（部门 ID / 工号），默认空=不建号 |
| `USER_SYNC_MAX_DEACTIVATE_RATIO` | `0.2` | 批量停用保护比例 |
| `USER_SYNC_TIMEOUT_SECONDS` / `USER_SYNC_FETCH_RETRIES` | `120` / `2` | 拉取超时与有限重试 |
| `USER_SYNC_DW_HOST/PORT/USER/PASSWORD/DATABASE` | 空 / 3306 | 数仓 MySQL 只读连接 |

- 拉取阶段与本地写库分离：先完成数仓快照（含超时/重试，不占用本地事务），再开短事务写入；每批 200 条 IN 查询与分批加锁；写入使用嵌套 savepoint 隔离单行唯一约束冲突，整批失败回滚并记录失败。
- 无可靠增量时间字段：`incremental` 同样读取全量快照后做差异写入，且不因快照缺少记录停用账号；`full` 额外输出 `warehouse_missing` 复核清单；如后续数仓提供更新时间字段，可在 source 层扩展游标（当前不引入无意义复杂度）。
- 审计：`sys_user_sync_log` 记录每次真实执行（dry-run 不写库/不写日志）的全部统计、触发方式、耗时、失败/阻断原因、跳过原因聚合及冲突/复核明细（最多保留 200 条明细，汇总仍完整）。日志只记录异常类型，不记录凭据与原始数据。
- 预留 Service 入口：`UserSyncService.sync(mode=full|incremental|single|batch, ...)`、`sync_single(employee_no)`、`list_runs(limit)`；后续管理端/CLI/Worker 复用，不重复实现业务逻辑。

## 8. 修改文件清单

后端：

- `app/config/setting.py`、`backend/env/.env.example`：新增人员同步/数仓配置项
- `app/modules/system/user/model.py`：`sys_user` 稳定身份字段与 `sys_user_sync_log`
- `app/alembic/versions/2026_12_23_1200_user_feishu_identity_sync.py`：结构迁移（upgrade/downgrade）
- `app/modules/system/auth/feishu_oauth_service.py`：按 `(tenant_key, user_id)` 登录、缺失提示、冲突保护、open_id 自愈、通讯录 open_id 核验函数
- `app/modules/system/auth/service.py`：密码登录/通用登录与 `session_is_active` 增加离职态校验
- `app/modules/system/user/user_sync_source.py`：数仓 MySQL 只读数据源、超时重试（无匹配/写入逻辑）
- `app/modules/system/user/user_sync_service.py`：差异计划、生命周期、保护阈值、审计、定时任务注册与分布式锁
- `app/modules/system/user/identity_migration.py`：历史身份迁移 Service（预演/备份/幂等/一致性校验/角色复核）
- `app/core/ap_scheduler.py`：启动时按开关注册人员同步任务
- `scripts/migrate_user_feishu_identity.py`、`scripts/sync_users_from_dw.py`：仅参数解析与调用 Service 的 CLI

测试：`tests/test_feishu_oauth.py`（扩展 5 个用例，共 20）、`tests/test_user_sync.py`（新增 14，含未绑定账号姓名不一致保护）、`tests/test_identity_migration.py`（新增 7，含迁移 upgrade/downgrade 与姓名不一致冲突）。

文档：`docs/architecture/feishu-identity-sync.md`（本文）。

未改前端代码（P3 管理端预留）；未新增第三方依赖（数仓 MySQL 驱动复用现有 `mysql` extra `aiomysql`）。

## 9. 测试与验证结果

| 范围 | 结果 |
| --- | --- |
| `tests/test_feishu_oauth.py` | 20 passed：渠道开关/回跳校验/PKCE/state 一次性/票据一次性、租户白名单（含空）、user_id 正常登录、open_id 缓存自愈、缺失 user_id、取消 open_id 兜底、身份冲突、并发更新、停用/离职/删除/未绑定、飞书错误码、审计脱敏 |
| `tests/test_user_sync.py` | 14 passed：范围内建号与前导零、默认不建号、重复工号/user_id 冲突、重复同步零 UPDATE、离职失效会话且保留数据角色、人工停用保护、管理员保护、调岗复核清单、复职权限保护、失败/空/骤降/批量停用保护、单双人同步与 dry-run、调度互斥、身份字段不可经用户 schema 写入 |
| `tests/test_identity_migration.py` | 7 passed：dry-run 只读、精确对账（含历史 username 回填、拒绝姓名匹配）、apply 备份/幂等/权限密码不变、各类冲突异常、open_id 核验告警、角色复核输出、迁移 upgrade/downgrade 与唯一约束 |
| `tests/test_migrations.py` | 2 passed（模型 metadata 与自举库零漂移） |
| 既有回归 `test_captcha_policy / test_user_authorization / test_role_dept_safety / test_role_menu_seeding` | 45 passed |
| `tests/test_identity_api.py` | 8 passed / 1 failed（`test_contract_authorization_uses_identity_period_and_field_controls` 在未改动的 clean HEAD 上同样失败，属既有问题，与本次改动无关） |
| 静态检查 | 改动文件 `ruff check` 全通过 |
| 合计（新/改动测试 + 迁移守卫） | **43 passed**（最终一轮） |

## 10. 上线步骤与回滚方案

### 上线前（需授权，当前未执行任何真实库写入/迁移）

1. 备份目标库（至少 `sys_user`、`alembic_version`）。
2. 应用结构迁移：`cd backend && uv run main.py upgrade --env=dev`（生产/测试按部署流程 `docker compose ...` 执行迁移）。
3. 配置数仓只读与同步参数：安装 MySQL extra（`uv sync --extra mysql`），在环境文件配置 `USER_SYNC_DW_*`、`USER_SYNC_TENANT_KEY`；核对 `staff_status` 含义后确认 `USER_SYNC_ACTIVE/RESIGNED_STAFF_STATUS`；**保持 `USER_SYNC_ENABLED=false`、`USER_SYNC_AUTO_CREATE=false`**。
4. 执行历史身份迁移预演：`cd backend && .venv/bin/python -m scripts.migrate_user_feishu_identity`（默认 dry-run，可加 `--no-verify-open-id` 跳过飞书通讯录核验）；核对 `diffs`/`exceptions`/`role_review`。
5. 显式执行迁移：`... migrate_user_feishu_identity --apply --backup-file <备份路径>`；确认 `consistency.pending_after == 0`。
6. 手工验证：1 个已迁移账号真实飞书登录（确认 `user_info` 返回 `user_id`、自动进入原页面）、未绑定账号拒绝、离职/停用拒绝、密码登录回归；核对 `sys_login_log` 新记录。
7. 人员同步预演：`... sync_users_from_dw --mode full`（dry-run）核对创建/更新/跳过/复核清单；确认无误后再 `--apply` 验证单人或范围账号；按需显式配置创建范围与开启 `USER_SYNC_ENABLED`；首次全量建议人工触发确认真实同步日志。
8. 运营/代码类管理端：待后续接入 `UserSyncService`/`list_runs`（本轮未改前端）。

### 回滚方案

- 数据回滚：迁移 `--apply` 前已生成原值备份 JSON（`0600`），可按 `user_id` 恢复 `feishu_tenant_key/feishu_user_id/feishu_open_id/employee_no` 原值；结构回滚执行 `alembic downgrade c4473d164fb5`（会删除新列与 `sys_user_sync_log`，不影响其他业务表）。
- 代码回滚：回滚本次提交即可；新字段/表可保留（旧代码不读取），不影响既有登录与业务；若已下线旧版本，恢复旧代码后 `feishu_open_id` 原值可通过备份恢复。
- 人员同步回滚：同步只更新受管字段并保留 `updated_time`；不物理删除、不改密码/角色；如误停用可在管理端恢复 `employment_status`/角色，或查 `sys_user_sync_log` 定位批次。

## 11. 未完成事项与真实风险

1. **未写入真实业务库**：结构迁移、历史身份迁移 `--apply`、人员同步均未对 dev/线上执行（按执行边界仅做只读核验与 dry-run）；dev 后端进程已停止以避免启动自动迁移。
2. **`user_info.user_id` 真实返回未联调**：应用权限已开通、文档确认返回；首次真实登录需确认并观察 `sys_login_log`。
3. **`staff_status` 业务含义待确认**：当前默认 `1=在职、2=离职` 来自数据分布推断，无字段注释/字典；上线前须由 HR/数仓确认或通过环境变量覆盖。
4. **数仓连接与驱动**：本地 `.venv` 未安装 `mysql` extra，也未配置 `USER_SYNC_DW_*`；真实数仓同步/迁移脚本的实际 MySQL 连接待配置后验证（dry-run 使用只读查询快照验证业务逻辑）。
5. **部门映射覆盖**：`biz_dept_profile.feishu_dept_id` 当前 40 条全为空，同步通过数仓部门树**向上精确名称匹配**到 `sys_dept`；无法映射的部门只计数不写 `dept_id`，需运营补映射；调岗复核清单不代表自动撤销授权。
6. **新增员工建号范围**：默认关闭建号且范围为空，符合保守原则；实际启用前需明确允许自动建号的部门/工号清单与初始无角色策略。
7. **无增量时间字段**：`incremental` 仍读取全量人员快照（1276 行规模可接受）；数据量增长后可基于数仓新增更新时间字段演进游标。
8. **系统角色数据范围**：调岗同步会更新 `sys_user.dept_id`（基础组织信息），FastStack 系统角色的 `data_scope` 若按部门计算可能随之变化；业务数据范围走授权表不受影响，复核清单已提示原部门授权。上线前若需严格冻结需确认哪些系统角色参与该逻辑。
9. **P3 管理端未做**：绑定状态、单人/批量同步、同步记录、异常处理页面待后续接入现有 Service。
