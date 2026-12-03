# dev/auth-org · 公共变更说明

> 分支：`dev/auth-org`（M01 + M02）。本文件只记录**需要集成分支或其他业务分支配合**的内容，模块内实现见 `docs/requirements/01-基础系统管理.md`、`02-组织架构与身份.md`。

## 1. 已冻结接口（其他分支直接使用，勿另写一套）

`app/modules/perf/org/scope.py`：

```python
EffectiveScope(role_codes: frozenset[str], dept_ids: list[int] | None, is_admin: bool, identity: EffectiveIdentity | None)

await resolve_effective_scope(auth, db, module=None, period_id=None) -> EffectiveScope
await resolve_scope_dept_ids(auth, db, module=None, period_id=None) -> list[int] | None   # 兼容壳
await get_user_role_codes(auth, db) -> set[str]        # 已按当前身份裁剪业务角色
await role_dept_grants(auth, db, role_code, module=None, period_id=None) -> set[int]
await assert_dept_readable(auth, db, dept_id, module=None, period_id=None)
```

语义要点：

- `dept_ids is None` 不限制；`[]` 表示无任何部门。
- 传入 `period_id` 且该周期已确认人员映射时，部门负责人/EMT/人力BP/签约甲方的范围**只取**该周期映射；本人无授权即为空，不回落。
- 会话中存在生效身份时，范围与业务角色码都只按该身份收敛；身份失效返回空范围，不回落。

`app/core/base_schema.AuthSchema` 新增两个透传字段：`identity: dict | None`、`session_id: str | None`；
`app/core/dependencies._authenticate` 从会话读取身份并按身份裁剪菜单/权限。

## 2. 其他分支需要配合的调用点

1. **周期维度**：`resolve_scope_dept_ids(...)` 只有传入 `period_id` 才会应用周期映射。合约、评价、数据合集、战略等列表接口若按周期展示数据，应把请求的周期传进来，否则该请求仍按全局授予计算范围（跨周期隔离不生效）。
2. **动作级角色校验**：`get_user_role_codes` 已按生效身份裁剪，服务层继续用它判断即可；不要再直接查 `sys_user_roles` 拼角色集合。
3. **13 个业务角色**：`perf/constants.ALL_ROLES` 已加入 `index_collab` / `finance` / `strategy_admin`。角色是否承担绩效职责改看 `sys_role.duty_code`（内置角色默认等于角色码，自定义角色由管理员配置），不要再按角色码枚举判断职责。
4. **当前用户信息**：`GET /system/user/current/info` 已改为按本人 ID 直取（不再套「创建人部门」数据权限），并回显生效身份对应的业务角色。依赖旧行为（拿全部角色）的前端逻辑需改为读身份列表。

## 3. 公共权限种子需求（集成分支）

写入 `backend/sql/sys_role.json` / `sys_role_menus.json`（或对应 perf 种子）：

1. 新增 3 个业务角色：`index_collab`（指标协同管理）、`finance`（财务）、`strategy_admin`（战略管理），`data_scope=1`，与现有业务角色同样的描述口径。
2. `USER` 角色补最小工作台权限：工作台菜单及 `module_perf:dashboard:query`，使其登录后不落空白页；`USER` 继续不得获得 `module_system:user:*` / `module_system:role:*`（代码侧已强制剔除）。
3. 3 个新角色的最小菜单授权（业务确认前建议只读）：
   - `index_collab`：指标管理/指标库/指标变更审批（`module_perf:index:*`）；
   - `finance`：数据合集 + 合约查看（`module_perf:demand:*`、`module_perf:contract:query`）；
   - `strategy_admin`：战略三页（`module_perf:strategy:*`）。
   以上仅为按 `00-总体架构.md` §8.3 矩阵推导的最小集，落地前请业务确认。
4. 重复入口下线：`ModulePerfUser`、`ModulePerfOrg` 两个菜单节点（与 `module_system` 的 `User`、`Dept` 重名）。页面能力已合并到系统管理页面，菜单可隐藏或删除；两者仍被 `sync_management_menus.py` 的 `MOVED` 引用，删除需同步改脚本与 `LEGACY_EQUIVALENTS`。

## 4. 数据库迁移需求

**无。** 本分支未新增/修改 ORM 模型：身份存 Redis 会话，映射授权复用 `biz_period_org_mapping` / `biz_period_role_grant`，`AuthSchema` 仅为进程内模型。

## 5. 翻译文件需求（集成分支）

前端身份切换器当前使用中文文案（`FaUserMenu.vue`）。请在 `locales/langs/{zh,en}.json` 增补并按需替换：

- `topBar.user.identityTitle`：当前身份 / Current identity
- `topBar.user.identityPlaceholder`：按角色聚合（未切换） / Aggregated roles (not switched)
- `topBar.user.identityStale`：身份已失效，请重新选择 / Identity expired, please select again
- `topBar.user.identitySwitched`：身份已切换，页面将按新身份重新加载 / Identity switched, reloading

同时 `workbench.switchIdentity` / `workbench.identityUnavailable` 已不再使用（欢迎区改为提示到右上角头像菜单切换），可清理。

## 6. 未解决问题

1. 周期隔离依赖调用方传 `period_id`（见 §2.1）；是否把「当前周期」作为缺省值需集成分支统一裁决，避免同一套接口两种口径。
2. 3 个新角色的页面职责未业务确认（§3.3）。
3. `hrbp` / `contract_party_a` 的页面级职责仍按最小只读授予，服务层无对应写路径。
4. 身份切换后前端整页重载，切换瞬间的未保存草稿会丢失；如需保留，需前端做「切换前提示」。
