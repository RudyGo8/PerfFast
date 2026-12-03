# PerfFast 组织身份与权限体系全量审计报告

- 审计日期：2026-12-03
- 审计对象：`feature` 分支源码（`backend/app`、`frontend/web`）+ 本地开发库 `perf_fast`（PostgreSQL 18，`perf-fast-dev-postgres`，端口 5436）
- 权威需求：`docs/business/` 原始资料、`docs/requirements/00-总体架构.md`（下称 `00`）及 M01/M02 文档、26H2 人员映射表
- **只读声明**：本次审计未执行任何 `INSERT/UPDATE/DELETE/Alembic`，数据库仅执行 `SELECT`；比对中间文件写在 `/tmp/perfaudit/`，未改动仓库源码与种子。

> 说明：本地开发库只有 2 份合约、12 条指标、0 条人员映射授权，属于演示/种子数据。生产库若另有数据，需在迁移前按同一口径重跑本报告附录 A 的核对脚本；本报告不把本地库的少量业务数据当作生产基线。

---

## 0. 结论摘要（P0 阻断项）

| # | 结论 | 直接后果 |
| --- | --- | --- |
| P0-1 | **26H2 考核周期在库中不存在**：`biz_period` 仅 `26H1`（当前周期）与已停用的 `2026年度`；`biz_period_org_mapping`、`biz_period_role_grant` 均为 0 行 | 26H2 的部门责任关系无法落库，所有按周期解析的责任角色只能回落到旧全局授予 |
| P0-2 | **全部 45 个真实账号的 `employee_no`、`feishu_open_id` 均为空**；飞书 Open ID 实际存在 `username`（`ou_...`），但映射导入只查 `feishu_open_id`/`employee_no` | 只上传 Excel 时，31 行全部会成为 `identity_unresolved`；且 Excel 没有 BP/EMT/甲方的身份列，**仅回填数据库列也不足以匹配**，还需补一张已核验的「行 × 角色 → Open ID」映射或改导入协议 |
| P0-3 | **部门主数据与 26H2 映射不一致**：4 个部门完全缺失、6 个已改名、3 个画像为空、1 个负责人错位 | 映射预览按部门名唯一匹配，至少 10 行无法确认；`can_confirm` 只校验部门，不校验人员，存在「确认成功但零授权」路径 |
| P0-4 | **缺少 `index_collab` / `finance` / `strategy_admin` 三个业务角色**（种子、数据库、菜单授权均无） | 三个角色登录后零权限；补建路径受限：`RoleService._is_system_admin` 只认 `SUPER_ADMIN`/`ADMIN`，持 `system_admin` 业务角色的 7 人不能在角色页创建/改状态；建议走种子/迁移，创建后还需补菜单授权 |
| P0-5 | **`contract_party_a` 与 `hrbp` 两个角色存在但持有人为 0** | 6 位签约甲方、8 位人力 BP 无法进入对应页面；甲方无法完成签署页操作（签署服务虽按 `contract.party_a_id` 校验，但没有菜单/接口权限就到不了页面） |
| P0-6 | **`USER` 角色被授予 27 个菜单节点（5 目录 + 22 页面）和 43 个按钮权限**，包含 `contract:approve/sign`、`review:approve/archive`、`strategy:edit`、`index:approve` | 与 M01 §3「普通 USER 仅工作台、无任何绩效业务接口权限」直接冲突；一旦给新员工默认挂 `USER`，再授予业务角色时身份裁剪会被 `USER` 的全量按钮权限抵消 |
| P0-7 | **服务端没有「默认身份」**：登录不写 `identity`，未切换时按全部角色聚合；`resolve_effective_scope` 对未切换用户直接放行 `FULL_SCOPE_ROLES` | 持 `system_admin` 的用户首次请求即获得全量数据与全部菜单；只有前端 `FaUserMenu` 在挂载后才自动切到非管理员身份，API 层无此保证 |
| P0-8 | **字段权限完全未生效**：`get_field_permissions()` 除定义处外全项目 0 调用；前端除配置页外 0 引用 | `biz_field_permission` 只能配置、不能裁剪；服务端读路径全部返回原始字段 |
| P0-9 | **映射「确认」不校验人员解析结果**：`can_confirm = len(rows) == len(resolved)` 只看部门；未解析身份不阻断确认 | 26H2 一旦确认，四个责任角色按「周期已确认」只认映射授权；未解析即空授权，**不会回落全局授予**，责任人会集体失去部门范围 |
| P0-10 | **`system_admin` 可越过业务节点审批/签署**（`_is_admin()` 放行合约全部节点，`_ensure_roles` 放行评价全部动作）；**总裁办运营可连续通过 EMT 与 COO 两个评审阶段**（`_admin_override` 含 ops） | 与「系统管理员权限与业务审批权限严格分离」冲突；四级/多阶段审批的「不同人把关」失效 |
| P0-11 | **部门负责人的「角色 × 部门作用域」写入不生效**：`role_dept_grants_map` 对 `dept_head` 固定取 `biz_dept_profile.head_id`，忽略 `biz_user_role_dept` 的 31 行显式授予 | 用户管理页给部门负责人配的部门范围是死数据；换负责人只能改部门画像，不能按人授权 |

---

## 1. 审计基线与现状快照

### 1.1 需求基线

| 来源 | 采用内容 |
| --- | --- |
| `00-总体架构.md` §8 | 13 个业务角色、权限分层、页面可见性基线 |
| `01-基础系统管理.md` | 身份切换、字段权限、审计、USER 最小权限 |
| `02-组织架构与身份.md` | 26H2 为唯一权威映射、四个责任角色、周期确认语义、scope 冻结接口、编辑者边界 |
| `26年战略&经营合约&组织绩效管理.xlsx`·`26年下半年-人员（部门）映射表` | 31 行 × 8 字段（本报告逐行核对） |
| `docs/plans/perffast-conformance-audit.md` §2.3 | 27 页 × 8 角色旧系统实测矩阵（种子授权依据；与 00 §8.3 冲突处在 §4 标注） |

### 1.2 数据库现状

| 对象 | 数量 | 说明 |
| --- | --- | --- |
| `sys_role` | 13 | 3 系统角色 + 10 业务角色；缺 3 个业务角色 |
| `sys_user` | 50 | 3 个系统内置 + 2 个演示账号 + 45 个飞书同步账号 |
| `sys_dept` | 36 | 含 1 个默认部门、2 个停用测试部门 |
| `biz_dept_profile` | 35 | 22 个「一级部门」+ 9 个经营体 + 4 个「特殊二级部门」（含测试部门） |
| `sys_menu` | 247 | 19 目录 + 54 页面 + 173 按钮 + 1 接口节点 |
| `sys_role_menus` | — | 按角色：system_admin 86、ops 78、USER 70、dept_head 53、coo/ceo 50、emt 48、editor 47、data_provider 29、hrbp 18、party_a 12；`SUPER_ADMIN/ADMIN` 0 |
| `biz_period` | 2 | `26H1`（`is_current=true`）、`2026年度`（停用）；**无 26H2** |
| `biz_period_org_mapping` | 0 | 从未导入/确认 |
| `biz_period_role_grant` | 0 | 从未生成周期责任授权 |
| `biz_user_role_dept` | 92 | dept_head 31、emt 31、data_provider 30 |
| `biz_editor_auth` | 0 | 编制人授权为空 |
| `biz_field_permission` | 180 | 仅 8 个角色 × 32 字段中的 180 行（应 256 行）；缺 5 个业务角色 |
| `biz_contract` | 2 | 演示数据；`biz_contract_target` 12 |
| `biz_audit_log` 中 `switch_identity` | 0 | 身份切换从未被使用 |

### 1.3 迁移版本

- `alembic_version = 20261203_review_menu_titles`。
- `alembic heads` 为单头 `20261203_review_menu_titles`，与数据库版本一致；新迁移可直接续在该版本之后。

---

## 2. 当前角色与标准角色差异表

### 2.1 标准角色 vs 数据库

需求：13 个业务角色（`00` §8.1：`dept_head` / `editor` / `emt` / `contract_party_a` / `coo` / `ceo` / `president_office_ops` / `system_admin` / `data_provider` / `hrbp` / `index_collab` / `finance` / `strategy_admin`）+ 3 个基础系统角色（`SUPER_ADMIN` / `ADMIN` / `USER`）。

| # | 角色 | 标准编码 | 数据库 | 名称一致 | 种子 | 后端常量 | 前端常量 | 菜单节点 | 持有人 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | 超级管理员 | `SUPER_ADMIN` | ✅ id=1 | ✅ | ✅ | — | — | 0（超管绕过） | 1（`super`） |
| S2 | 管理员 | `ADMIN` | ✅ id=2 | ✅ | ✅ | — | — | 0（超管绕过） | 1（`admin`） |
| S3 | 普通用户 | `USER` | ✅ id=3 | ✅ | ✅ | — | — | **70** | 1（`user`） |
| B1 | 部门-被考核人 | `dept_head` | ✅ id=4 | ✅ | ✅（order 91） | ✅ | ✅ | 53 | 31 |
| B2 | 辅助编辑者 | `editor` | ✅ id=5 | ✅ | ✅ | ✅ | ✅ | 47 | **0** |
| B3 | 分管 EMT | `emt` | ✅ id=6 | ❌ 库名「EMT分管领导」 | ✅（名称「分管EMT」、order 92） | ✅ | ✅ | 48 | 7 真实 + 1 演示 |
| B4 | COO | `coo` | ✅ id=7 | ✅ | ✅ | ✅ | ✅ | 50 | 1（孔繁斌） |
| B5 | CEO | `ceo` | ✅ id=8 | ✅ | ✅ | ✅ | ✅ | 50 | 1（于锋） |
| B6 | 总裁办运营 | `president_office_ops` | ✅ id=9 | ✅ | ✅ | ✅ | ✅ | 78 | 4 真实 + 1 演示 |
| B7 | 系统管理员 | `system_admin` | ✅ id=10 | ✅ | ✅ | ✅ | ✅ | 86 | 7 |
| B8 | 数据提供人 | `data_provider` | ✅ id=11 | ⚠️「数据提供方」 | ✅ | ✅ | ✅ | 29 | 8 |
| B9 | 人力 BP | `hrbp` | ✅ id=12 | ✅ | ✅ | ✅ | ✅ | 18 | **0** |
| B10 | 经营合约甲方 | `contract_party_a` | ✅ id=13 | ⚠️「签约甲方」 | ✅ | ✅ | ✅ | 12 | **0** |
| B11 | 指标协同管理 | `index_collab` | ❌ 缺失 | — | ❌ 缺失 | ✅ | ✅ | 0 | 0 |
| B12 | 财务角色 | `finance` | ❌ 缺失 | — | ❌ 缺失 | ✅ | ✅ | 0 | 0 |
| B13 | 战略管理角色 | `strategy_admin` | ❌ 缺失 | — | ❌ 缺失 | ✅ | ✅ | 0 | 0 |

结论：

1. **3 个角色只存在于代码常量与前端枚举，未落库、未授权**。`00` §8.2 已标注「待集成」，但当前已阻塞财务/指标协同/战略管理三类业务。
2. **内置业务角色的补建权限收口在 `SUPER_ADMIN`/`ADMIN`**：`_is_system_admin` 只查 `SUPER_ADMIN`/`ADMIN` 角色码（`role/service.py:298-312`），持 `system_admin` 职责的 7 人无法在角色页创建/停用职责角色；缺失角色建议走种子/迁移，避免手工漂移。
3. **种子与数据库漂移**：`dept_head` 显示顺序 91→10、`emt` 名称「分管EMT」→「EMT分管领导」、order 92→30。说明库中存在种子之外的手工变更，重装/新建环境会得到不同结果。
4. **名称四处不一致**：`00`、`backend/sql/sys_role.json`、`sys_role` 实库、前端 `locales/langs/{zh,en}.json` 各有一套。例如 `system_admin`：需求/种子「系统管理员」、前端 i18n「绩效管理员」；`editor`：需求「辅助编辑者」、库「编制人」；`dept_head`：需求「部门-被考核人（乙方）」、库「部门负责人」、前端「部门负责人／被考核人」；`data_provider`：需求「数据提供人」、库「数据提供方」；`contract_party_a`：库「签约甲方」、前端「经营合约甲方」；`index_collab`：需求「指标协同管理」、前端「指标协作」。编码一致，不影响程序，但验收/审计无法按同一名称核对。

### 2.2 业务角色持有人 vs 26H2 映射

| 角色 | 映射应有人 | 数据库实际持有人 | 差异 |
| --- | --- | --- | --- |
| `dept_head` | 31 位部门负责人 | 27 位映射负责人 + 4 位非映射人员 | 缺：杨丽彬、郑汝功、张召德、周印伟（4 人无账号）；多：于鉴、刘炜、朱琳、高莉雯 |
| `emt` | 7 人：于锋、孔繁斌、刘春杰、宋晓天、牟霆、李准、韩同战 | 于锋、孔繁斌、刘春杰、宋晓天、李准、韩同战、周长会 | 缺：牟霆（无账号）；多：周长会 |
| `contract_party_a` | 6 人：于锋、刘春杰、孔繁斌、宋晓天、李准、韩同战 | **0** | 全部缺失 |
| `hrbp` | 8 位 BP：王晓迟、刘琳琳、张亭亭、张倩赟、麻双双、丛建章、董梦辰、王金梅 | **0** | 全部缺失 |
| `data_provider` | 需求未给固定名单（数据合集责任人） | 8 人：丛建章、刘琳琳、康丽莎、张亭亭、张倩赟、殷嘉、王金梅、麻双双 | 含 6 位映射 BP + 康丽莎/殷嘉；缺王晓迟/董梦辰；职责边界待确认 |
| `president_office_ops` | 最新导航版 3 人：孔令琨、高莉雯、李鹏飞 | 孔令琨、高莉雯、李鹏飞、刘炜 | 多 1 人（Q20：搭建版含刘炜，需求冲突） |
| `system_admin` | 最新导航版 3 人：李鹏飞、孔令琨、高莉雯 | 李鹏飞、孔令琨、高莉雯、于锋、孔繁斌、刘炜、葛超 | 多 4 人（Q20：搭建版含于锋/孔繁斌；刘炜、葛超无对应口径） |
| `ceo` / `coo` | 于锋 / 孔繁斌 | 于锋 / 孔繁斌 | ✅ |
| `editor` | 按部门授权 | 0（`biz_editor_auth` 0 行） | 未启用 |

补充：

- 45 个真实账号中 **14 个没有 `dept_id`**（多为 EMT/BP：李准、康丽莎、宋晓天、殷嘉、刘春杰、孔繁斌、丛建章、麻双双、刘琳琳、王金梅、张倩赟、张亭亭、李鹏飞、葛超）。这本身不影响责任身份解析（按画像/映射），但影响「员工所属部门」口径。
- 无同名重复账号；姓名唯一性当前成立，但**不能作为授权锚点**（需求明确禁止仅凭姓名授权）。

### 2.3 需求文档固定人员名单核对

`00` §8.1 给出的固定人员（文档快照）与账号/角色核对：

| 角色 | 需求固定人员 | 账号 | 角色持有 | 结论 |
| --- | --- | --- | --- | --- |
| `coo` | 孔繁斌 | ✅ | ✅ | 一致 |
| `ceo` | 于锋 | ✅ | ✅ | 一致 |
| `president_office_ops` | 孔令琨、高莉雯、李鹏飞 | ✅ | ✅ | 另有刘炜（Q20 冲突） |
| `system_admin` | 李鹏飞、孔令琨、高莉雯 | ✅ | ✅ | 另有于锋、孔繁斌、刘炜、葛超（Q20） |
| `finance` | 王苗苗、张倩倩 | 王苗苗 ❌；张倩倩 ✅ | 角色缺失 | 王苗苗无账号；财务角色未建 |
| `strategy_admin` | 李子超、陈玉龙 | 两人均 ❌ | 角色缺失 | 账号与角色均缺 |
| `index_collab` | 文档未给名单 | — | 角色缺失 | 名单待业务提供 |
| `emt` | 7 人（见 §2.2） | 牟霆 ❌ | 牟霆缺角色 | 其余 6 人一致 |
| `hrbp` | 8 位 BP（见 §2.2） | 王晓迟、董梦辰 ❌ | 角色 0 持有人 | 账号 + 角色均缺 |
| `contract_party_a` | 6 人（见 §2.2） | 6 人 ✅ | 角色 0 持有人 | 仅缺角色授予 |

> 王苗苗、李子超、陈玉龙属于需求文档中的固定名单，但本地库无账号；是否仍在职、是否仍承担该职责需业务确认，不能凭姓名自动建号/赋权。

### 2.4 角色删除与保护

- `RoleService.delete` 只保护 `SUPER_ADMIN`/`ADMIN`/`USER`/`system_admin`（`role/service.py:33,206-223`），**13 个业务内置角色在无人引用时可被删除**；删除会一并丢失其菜单授权与部门授予，重建后需重新配置（`_check_new_code` 对内置业务编码不触发，因此可由 `SUPER_ADMIN`/`ADMIN` 重建）。
- 迁移/验收前建议把 `ALL_ROLES` 一并纳入删除保护，或至少禁止通过 UI 删除内置职责角色。

---

## 3. 26H2 人员及部门映射差异表

### 3.1 总览

| 分类 | 行数 | 行号 |
| --- | --- | --- |
| 部门名、负责人、BP、甲方全部一致 | 12 | 2,3,4,5,6,7,8,9,10,12,13,17 |
| 部门已改名（按工号 + 负责人可推断同一部门） | 6 | 11,21,24,26,29,30 |
| 映射部门在 `sys_dept` 完全缺失 | 4 | 20,27,28,31 |
| 部门存在但 `biz_dept_profile` 为空 | 3 | 15,16,22 |
| 负责人存在但错位 | 1 | 19 |
| BP 与画像不一致 | 11 | 1,11,14,15,16,18,19,22,23,24,25 |
| 甲方与画像不一致 | 4 | 11,15,16,22 |
| 组织类型口径错误 | 21 | 20 个非经营体行 + 行 22（经营体被标为「一级部门」）；11 个经营体行中 7 个匹配、3 个部门缺失、1 个错标 |

### 3.2 逐行差异表

图例：✅ 一致；🔁 改名匹配；❌ 缺失；⬜ 画像空；⚠️ 字段差异。

| # | 映射·部门 | DB 部门（id） | 结论 | 负责人 | BP | 甲方 | 备注 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 行政运营中心 | 行政运营中心(3) | ⚠️ | 宋娟 ✅ | 康丽莎 ≠ 王晓迟 | 刘春杰 ✅ | BP 错 |
| 2 | 审计部 | 审计部(4) | ✅ | 宫雨田 | 刘琳琳 | 于锋 | |
| 3 | 工程管理部 | 工程管理部(7) | ✅ | 陶磊 | 刘琳琳 | 于锋 | |
| 4 | 法律与知识产权中心 | 法律与知识产权中心(8) | ✅ | 于锋 | 刘琳琳 | 于锋 | |
| 5 | 财务中心 | 财务中心(9) | ✅ | 张倩倩 | 刘琳琳 | 韩同战 | |
| 6 | 董秘办公室 | 董秘办公室(25) | ✅ | 韩同战 | 刘琳琳 | 于锋 | |
| 7 | 全球用户服务中心 | 全球用户服务中心(12) | ✅ | 杨坤 | 张亭亭 | 李准 | |
| 8 | ID及体验部 | ID及体验部(27) | ✅ | 郑丙华 | 张倩赟 | 宋晓天 | |
| 9 | 总裁办 | 总裁办(2) | ✅ | 孔令琨 | 刘琳琳 | 于锋 | |
| 10 | 人力资源中心 | 人力资源中心(5) | ✅ | 来庆凤 | 麻双双 | 孔繁斌 | |
| 11 | 品销服管理中心 | 流程与IT管理中心(6) | 🔁⚠️ | 吕玉萍 ✅ | 康丽莎 ≠ 张亭亭 | 孔繁斌 ≠ 李准 | 部门名、BP、甲方均错 |
| 12 | 品牌管理中心 | 品牌管理中心(13) | ✅ | 王鑫 | 张亭亭 | 李准 | |
| 13 | 制造中心 | 制造中心(15) | ✅ | 周长会 | 丛建章 | 刘春杰 | |
| 14 | 质量管理中心 | 质量管理中心(16) | ⚠️ | 梁超 ✅ | 康丽莎 ≠ 王晓迟 | 刘春杰 ✅ | BP 错 |
| 15 | 交付计划履约中心 | 交付计划履约中心(37) | ⬜ | 空 ≠ 王雪婷 | 空 ≠ 王晓迟 | 空 ≠ 刘春杰 | 画像业务字段为空；负责人账号 dept=17 计划管理中心 |
| 16 | 战略采购中心 | 战略采购中心(39) | ⬜ | 空 ≠ 李睿 | 空 ≠ 王晓迟 | 于锋 ≠ 刘春杰 | 画像空；账号 dept=32 供应链管理中心 |
| 17 | 产品与项目管理办公室 | 产品与项目管理办公室(21) | ✅ | 刘丽丽 | 张倩赟 | 宋晓天 | |
| 18 | AI创新中心 | AI创新中心(22) | ⚠️ | 刘卫涛 ✅ | 康丽莎 ≠ 王晓迟 | 孔繁斌 ✅ | BP 错 |
| 19 | 研发支撑平台 | 研发支撑平台(28) | ⚠️ | 于鉴 ≠ 苗壮 | 康丽莎 ≠ 王晓迟 | 孔繁斌 ✅ | 负责人错位；苗壮账号 dept=29 电助力BU |
| 20 | 交付体系卓越运营部 | **无** | ❌ | 杨丽彬（无账号） | 王晓迟（无账号） | 刘春杰 | 部门与两人账号均缺 |
| 21 | GEOID业务运营中心 | 线上新业务(10) | 🔁 | 魏瑞良 | 张亭亭 | 于锋 | 仅名称不同 |
| 22 | 国内自行车运营中心 | 国内自行车运营中心(38) | ⬜ | 空 ≠ 赵帅 | 空 ≠ 张亭亭 | 空 ≠ 于锋 | 画像空；类型「一级部门」≠ 经营体 |
| 23 | 大客户营销中心 | 大客户营销中心(14) | ⚠️ | 刘旸 ✅ | 刘琳琳 ≠ 董梦辰 | 于锋 ✅ | BP 错；董梦辰无账号 |
| 24 | 国际自行车运营中心 | 迈金国际区(18) | 🔁⚠️ | 宋现旺 ✅ | 张亭亭 ≠ 董梦辰 | 于锋 ✅ | 名称 + BP |
| 25 | 顽鹿生态BU | 顽鹿生态BU(24) | ⚠️ | 马高峰 ✅ | 殷嘉 ≠ 麻双双 | 于锋 ✅ | BP 错 |
| 26 | 电子变速系统业务线 | 智能驱动BU(19) | 🔁 | 张乐 | 刘琳琳 | 于锋 | 仅名称不同 |
| 27 | 功率计与轮组业务线 | **无** | ❌ | 郑汝功（无账号） | 刘琳琳 | 于锋 | 部门与账号均缺 |
| 28 | 室内TOB业务线 | **无** | ❌ | 张召德（无账号） | 王金梅 | 于锋 | 部门与账号均缺 |
| 29 | 室内TOC业务线 | 室内BU(23) | 🔁 | 孙学斌 | 王金梅 | 于锋 | 仅名称不同 |
| 30 | 码表业务线 | 室外BU(20) | 🔁 | 田祥 | 张倩赟 | 于锋 | 仅名称不同 |
| 31 | 智能外设业务线 | **无** | ❌ | 周印伟（无账号） | 张倩赟 | 于锋 | 部门与账号均缺 |

### 3.3 人员账号缺口

映射中出现、但 `sys_user` 无同名账号的 **7 人**：

| 人员 | 映射角色 | 涉及行 | 影响 |
| --- | --- | --- | --- |
| 王晓迟 | 所属BP | 1,14,15,16,18,19,20 | 7 个部门的 BP 授权无法落地 |
| 董梦辰 | 所属BP | 23,24 | 2 个部门的 BP 授权无法落地 |
| 牟霆 | 分管EMT | 23 | 大客户营销中心 EMT 审批链断裂 |
| 杨丽彬 | 部门负责人 | 20 | 交付体系卓越运营部无负责人身份 |
| 郑汝功 | 部门负责人 | 27 | 功率计与轮组业务线无负责人身份 |
| 张召德 | 部门负责人 | 28 | 室内TOB业务线无负责人身份 |
| 周印伟 | 部门负责人 | 31 | 智能外设业务线无负责人身份 |

此外，在只上传 Excel、不手工填写 `identities` 的情况下，映射中的 44 名责任人、124 个责任格（31 行 × 4 角色）的身份锚点全部无法按现有规则解析（预览面板支持逐行补 Open ID，但 124 格人工维护不可持续）：

- 45/45 真实账号 `employee_no` 为空 —— 部门负责人列携带的 31 个工号无法匹配；
- 45/45 真实账号 `feishu_open_id` 为空 —— 而 `org_mapping._plan` 只查这一列；
- **Excel 只有姓名列，没有 BP/EMT/甲方的 Open ID 列**：即使把 `feishu_open_id` 回填到 `sys_user`，导入器也没有「行内身份键」可查（`row.identities` 为空）；必须由预览面板逐行补，或随导入提交一张已核验的身份映射；
- 账号 `username` 是 `ou_...`（旧系统把 open_id 放在 username），`user_schema.py` 的注释也承认「旧系统的 open_id 已映射为 username」，但导入器没有读 `username`。

### 3.4 周期与确认状态

- **26H2 周期不存在**：`biz_period` 只有 `26H1`（当前）和停用的 `2026年度`，且两者 `start_date/end_date` 均为空。`00` §3 明确当前考核周期为 26H2（2026-07-01 ~ 2026-12-31）。
- `biz_period_org_mapping` = 0：26H2 从未导入。
- `biz_period_role_grant` = 0：从未产生周期责任授权。
- 因此当前所有责任角色的范围都走「未确认 → 回落全局授予」：dept_head 取 `biz_dept_profile.head_id`，emt 取 `biz_user_role_dept`，hrbp/party_a 无任何来源（持有人为 0）。

---

## 4. 页面、按钮、数据、字段权限差异表

### 4.1 菜单结构差异

需求最终菜单见 `00` §9；数据库实际结构：

| 差异 | 证据 | 影响 |
| --- | --- | --- |
| 两个根级「系统管理」：`System`(id=1) 与 `ModulePerfSystem`(id=18) | `sys_menu` | 侧栏出现两个同名目录 |
| 两个「用户管理」：`User`(25, system) 与 `ModulePerfUser`(65, perf) | 同上 | 同一功能双入口，权限码不同（`module_system:user:*` vs `module_perf:user:*`），用户看到哪一个是随机的 |
| 两个「组织架构」：`Dept`(22, system) 与 `ModulePerfOrg`(64, perf) | 同上 | 同上；且「运营管理」下没有需求要求的「组织架构」节点（§9 把它列在运营管理） |
| 合约目录名称「经营合约编制」，页面「合约审核」「合约签署」「合约总表」 | `sys_menu` 50-54 | 与 §9「经营合约审批」「目标制定」「待签约」「总表」不一致 |
| 5 个合约页面共用 `module_perf:contract:query` | `sys_menu` 50-54 | 菜单权限无法表达页面级可见性（种子文件已自认） |
| 4 个指标页面共用 `module_perf:index:query` | 46-49 | 同上；「待确认指标库」无法只给运营 |
| 3 个战略页面共用 `module_perf:strategy:query` | 43-45 | 同上 |
| 6 个评价页面共用 `module_perf:review:query` | 55-60 | 同上 |
| `module_perf:approval:query/submit/approve` 在代码中使用，但菜单树无此权限 | `approval_controller.py:32-101` vs `sys_menu` | 非超管无人能调用通用审批接口；前端也未使用（0 引用），属死接口 |
| `USER` 角色拥有 27 个业务菜单节点 | `sys_role_menus` | 与 M01 §3 直接冲突 |

### 4.2 页面可见性差异（对照 `00` §8.3 已填矩阵）

| 页面 | 需求可见角色 | 数据库多授 | 数据库少授 |
| --- | --- | --- | --- |
| 工作台 | 全部角色 | `USER`（矩阵无此列） | — |
| 战略仪表盘/地图/季度跟踪 | 管理员、运营 √；CEO/COO、EMT、被考核人、编辑者、甲方、指标协同、数据提供、财务、人力BP、战略管理 △ | — | `hrbp`、`contract_party_a` 无页面（应 △ 只读） |
| 指标管理 | 管理员、运营、CEO/COO、EMT、被考核人、指标协同 √；编辑者、甲方、数据提供、财务、人力BP、战略管理 ✗ | `editor`、`data_provider`、`USER` | — |
| 指标库 | 全部角色 △ 或 √ | — | `hrbp`、`contract_party_a` 无页面（应 △） |
| 指标变更审批 | 被考核人本人提交、编辑者本人及授权人、EMT、COO/CEO、运营、管理员、指标协同；甲方/数据提供/财务/人力BP/战略管理 ✗ | `data_provider`、`USER` | — |
| 用户与角色管理 | 管理员、运营 | — | 当前仅 `system_admin` 有 `module_perf:user:*`/`role:query`；`president_office_ops` 无用户页权限 |
| 字段权限 | 管理员 | — | `USER` 无（正确），但 `system_admin` 之外无人可配 |
| 审计中心 | 管理员 | — | `USER` 无（正确） |

> 说明：`00` §8.3 与种子依据的 27 页旧系统矩阵（`perffast-conformance-audit.md` §2.3）本身存在冲突：旧矩阵给 `data_provider` 指标库/指标管理 `—`（可见），`00` §8.3 给 ✗。本报告按 `00`（最新正式需求）判差异，旧矩阵冲突单列为 C-R1（§8）。

### 4.3 按钮级差异

| 角色 | 页面/按钮数 | 关键写权限 | 差异 |
| --- | --- | --- | --- |
| `USER` | 27 / 43 | `contract:approve`、`contract:sign`、`review:approve`、`review:archive`、`review:calibrate`、`strategy:edit`、`index:approve`、`index:edit/delete`、`period:add/edit` | 普通用户拥有几乎全部业务写权限，**最严重** |
| `dept_head` | 27 / 26 | `contract:edit/submit/sign`、`review:save/submit/launch`、`index:add/edit/delete`、`demand:add/edit/status`、`editor_auth:add/delete` | 与矩阵基本一致；`index:*` 为种子自认的待确认项 |
| `editor` | 26 / 21 | `contract:edit`、**`contract:submit`**、`review:save`、`index:add/edit/delete`、`demand:add/edit/status` | **`contract:submit` 违反 M02 §5「编辑者不获得签署/提交权」**；`index:*` 与矩阵「编辑者 ✗ 指标管理」冲突 |
| `emt` | 26 / 22 | `contract:approve/sign`、`review:approve/reject/edit/present`、`demand:*` | `contract:sign` 与矩阵「EMT 待签约可见」不冲突，但服务层按 `party_a_id` 校验，实际签不了 |
| `coo` / `ceo` | 26 / 24 | `contract:approve/sign`、`review:*`、`strategy:edit` | 与矩阵基本一致 |
| `president_office_ops` | 31 / 47 | 全部业务写权限 + `dept:*` + `editor_auth:*` + `feishu:*` + `index:approve` | **无 `module_perf:user:assign`**，因此无法执行 26H2 映射导入（`_require_editor` 强制要求） |
| `system_admin` | 34 / 52 | `module_perf:*` 全量 + 用户/角色/字段权限/审计 | 与业务审批未分离（见 P0-10） |
| `data_provider` | 20 / 9 | `demand:add/edit/status`、`review:cross` | 与「仅本人负责行」的服务层校验配合；但 `review:query` 会点亮其余评价页 |
| `hrbp` | 16 / 2 | **无写权限** | 需求要求「团队管理指标初审与录入」，当前只能只读 |
| `contract_party_a` | 9 / 3 | `contract:sign` | 持有人 0，页面不可达 |

### 4.4 数据范围差异

| 来源 | 当前实现 | 现状 | 问题 |
| --- | --- | --- | --- |
| `FULL_SCOPE_ROLES` | `system_admin`/`president_office_ops`/`coo`/`ceo` → `dept_ids=None` | ✅ 与 `00` §4 规则 1 一致 | — |
| 部门负责人 | `biz_dept_profile.head_id` | 24/31 有画像负责人（23 匹配、1 错位：于鉴/苗壮） | **忽略 `biz_user_role_dept` 的 31 行显式授予**（`scope.py:286-290,312-313`） |
| 分管 EMT | `biz_user_role_dept` | 31 行覆盖 6 位真实 EMT（+1 演示） | 周长会持角色但无部门授予；牟霆无账号/角色 |
| 人力 BP | `biz_user_role_dept` | 0 行、0 持有人 | 完全不可用 |
| 签约甲方 | `biz_user_role_dept` | 0 行、0 持有人 | 完全不可用 |
| 编制人 | `biz_editor_auth` | 0 行 | 未启用；模块/周期维度代码已实现 |
| 周期映射 | `biz_period_role_grant` | 0 行 | 26H2 未创建，映射未导入 |
| 管理员身份 | 会话 `identity.kind=admin` + `system_admin` 职责 | 前端自动切换；服务端未切换时聚合放行 | 首次请求越权窗口（P0-7） |
| 当前周期 | `is_current=true` 的 `26H1` | 与需求 26H2 不符 | identity options 默认按 26H1 解析 |
| 周期切换 | 前端 `options()` 不传 `period_id` | 无周期选择器 | 不满足「多考核周期切换」 |

补充：

- `get_user_role_codes` 未切换身份时返回全部角色职责；切换后才按 `identity.role_code` 裁剪（`scope.py:195-204`）。因此多角色用户首次登录即拥有角色并集。
- 身份结构非法时，`resolve_effective_scope` 返回空范围（`scope.py:390-393`），但 `_collect_permissions` 的 `identity_role_code=None` 会退回全量菜单聚合（`auth/service.py:151-155` + `dependencies.py:204`）。两者语义不一致，若会话被写入畸形 identity，会出现「数据空、按钮全」的组合。
- `assert_dept_readable` 在列表/详情共用的主路径已落地；`get_score_review` 已补详情范围校验（`review/service.py:1038-1042`），旧的 M5 IDOR 已修复。

### 4.5 字段权限差异

| 对象 | 字段数 | 已配置行/字段 | 缺失字段 | 服务端裁剪 |
| --- | --- | --- | --- | --- |
| `contract_target` | 8 | 8（部分角色仅 2） | 无 | ❌ 无调用 |
| `self_evaluation` | 4 | 8 | `indexName`、`selfEvalDesc` | ❌ |
| `score_review` | 4 | 8 | `indexName`、`reviewComment` | ❌ |
| `data_collection` | 10 | 10 | 无 | ❌ |
| `perf_summary` | 6 | 8 | `deptName`、`deptHead`、`ranking`、`specialNote` | ❌ |

- 配置维度只覆盖 8 个角色：`ceo/coo/dept_head/editor/emt/president_office_ops` 各 24 行，`data_provider/system_admin` 各 18 行；**缺 `hrbp`、`contract_party_a` 与 3 个未建角色**。
- 未配置字段默认 `edit`（`field_perm_service.py:214`），所以即使接上裁剪，默认也是全可见可编辑。
- `get_field_permissions()` 是唯一解析函数，**全项目 0 调用**；前端除配置页外 0 引用。
- `init_defaults` 的注释写「8 个业务角色」，实现却遍历 `ALL_ROLES`（13），与现状不一致。

### 4.6 身份切换

| 需求 | 现状 | 结论 |
| --- | --- | --- |
| 多角色、多部门身份列出 | `IdentityService.list` 支持；dept_head/editor 按部门拆分，其余按角色聚合 | ✅ |
| 管理员身份默认不生效 | 服务端无默认身份；未切换时聚合放行 `FULL_SCOPE_ROLES` | ❌ 仅前端 `FaUserMenu` 挂载后自动切，API 无保证 |
| 身份失效拒绝访问、不回落 | `resolve_effective_scope` 对失效 identity 返回空范围 | ✅（但菜单权限退回聚合，见 4.4） |
| 多考核周期切换 | `options(periodId?)` 支持参数，但前端不传、无选择器；默认取 `is_current`（26H1） | ❌ |
| 切换留痕 | `switch` 写 `biz_audit_log`（`switch_identity`） | ✅（当前 0 条，功能未被使用） |
| 越权身份键 403 | `switch` 只在 `list()` 结果中匹配 | ✅ |

---

## 5. 源码架构缺陷清单

| ID | 级别 | 位置 | 缺陷 | 影响 | 修复方向 |
| --- | --- | --- | --- | --- | --- |
| A1 | P0 | `org_mapping/service.py:237-247,306-307,332-342` | 确认只校验部门解析，不校验人员身份；`can_confirm` 与 `issues` 解耦 | 未解析身份也能确认，确认后四角色空范围且不回落 | 确认门槛加入「无 `identity_unresolved`」；或在预览明确列出「将清空的责任授权」并二次确认 |
| A2 | P0 | `org_mapping/service.py:188-204,238-277` | 身份锚点只查 `employee_no`/`feishu_open_id`，不查 `username`；全部账号两列为空；Excel 无 BP/EMT/甲方身份列 | 仅上传 Excel 无法解析任何责任格；回填数据库列也只能解决部门负责人，BP/EMT/甲方仍缺行内身份键 | 回填两列 + 生成已核验的「行 × 角色 → Open ID」身份表随映射提交；导入器增加 `username` 兜底需业务确认后启用 |
| A3 | P0 | `org_mapping/service.py:270-277` | 用户未持有职责角色时，回退到「编码相同的角色」并写入授权 | 预览显示已授权，实际因用户不持有该角色而不生效，形成静默空授权 | 未持角色直接报 `role_unassigned`，阻断确认 |
| A4 | P0 | `org/scope.py:286-318` | `dept_head` 固定取 `biz_dept_profile.head_id`，忽略 `biz_user_role_dept` | 用户管理页的部门作用域对负责人无效 | 明确唯一来源：要么只用画像，要么只用显式授予；迁移前定口径 |
| A5 | P0 | `system/auth/service.py:397`、`core/dependencies.py:198-204`、`org/scope.py:396-400` | 登录不写默认身份；未切换时按全部角色聚合；`FULL_SCOPE_ROLES` 直接全量 | 管理员/多角色用户首请求越权 | 登录时写入 `default_key`（非管理员优先）；无 identity 时按默认身份解析，而非聚合 |
| A6 | P0 | `system/auth/service.py:151-169` | 身份裁剪只过滤 `duty_code` 角色；`USER` 等系统角色全量保留 | `USER` 的 70 菜单/43 按钮在切换后仍然生效 | `USER` 收敛为工作台最小集；系统角色只保留基础入口 |
| A7 | P0 | `perf/org/field_perm_service.py:145-215` | `get_field_permissions` 无调用点 | 字段权限形同虚设 | 在 contract/review/demand/summary 读路径统一裁剪；写路径按 `edit` 校验 |
| A8 | P1 | `contract/contract_service.py:1251-1254`、`review/service.py:348-359` | `system_admin` 可越过全部审批/签署；`president_office_ops` 可跨 EMT/COO 阶段 | 审批分离失效 | 管理员仅代操作入口 + 留痕，或明确禁止业务审批；运营不得跨阶段 |
| A9 | P1 | `sys_role_menus_perf.json:351-362` | `editor` 被授予 `module_perf:contract:submit` | 编辑者可代被考核人提交审批，违反 M02 §5 | 收回 `contract:submit`；服务层 `submit` 增加 `dept_head` 本人校验 |
| A10 | P1 | `system/role/service.py:206-223` | 内置业务角色可被删除（未被引用时）；删除会丢失菜单授权与部门授予 | 误删后需重建并重新授权，期间业务角色不可用 | 把 `ALL_ROLES` 加入删除保护 |
| A11 | P1 | `perf/org/user_service.py:240-254`、`user_schema.py:74-80` | 用户详情只回 `role_code + dept_ids` | 不满足「展示授权来源及考核周期」 | 增加 `source`（manual/period/editor/profile）与 `period_id/period_name` |
| A12 | P1 | `perf/org/identity_service.py:75-81`、`frontend/.../FaUserMenu.vue:179-213` | 身份列表固定当前周期；前端无周期选择 | 不满足多考核周期切换 | 身份切换器增加周期选择；`options` 透传 `period_id` |
| A13 | P1 | `sys_role_menus_perf.json` + `initialize.py:258-308` | 3 个缺失角色在种子中无任何菜单授权；即使建角色也零权限 | 角色不可用 | 补角色 + 补最小菜单授权 + 服务层角色分支 |
| A14 | P1 | `perf/strategy/strategy_service.py`、`demand_service.py:298-316`、`index/change_service.py:73-77` | `index_collab`/`finance`/`strategy_admin` 在服务层无任何分支 | 即使补角色/菜单也无法工作 | 明确三类角色的动作入口与范围，再补服务层 |
| A15 | P1 | `perf/index/change_service.py:73-77` | 指标变更审批轮次固定 ops→emt→coo；`index_collab` 未参与 | 指标协同角色无实际职责 | 按 Q21 裁决后调整轮次 |
| A16 | P2 | `approval/approval_controller.py:32-101` | 通用审批接口的 `module_perf:approval:*` 不在菜单树 | 非超管不可用；前端 0 引用 | 删除死接口或补菜单权限 |
| A17 | P2 | `perf/org/editor_auth_service.py:170-205` | 授权不校验被授权人是否为负责人下属，也不禁止授权给负责人本人 | 可把编辑权授给任意人（含负责人本人/非下属）；签署仍由合约服务按 party 身份拒绝 | 增加「同部门/下属」校验；签署、提交仍按角色拒绝 |
| A18 | P2 | `perf/org_mapping/service.py:127-132` | 映射导入要求 `module_perf:dept:edit` + `user:assign`；运营只有前者 | 运营无法执行映射变更 | 改为 `dept:edit` 或给运营补 `user:assign`（按 Q-N14 裁决） |
| A19 | P2 | `sql/sys_role_menus.json` 为空数组；权限种子拆两处 | 角色菜单无法从种子完整重建；DB 有种子外变更 | 新环境与现网不一致 | 合并为单一可复现种子；增加 DB/seed 漂移检查 |
| A20 | P2 | `sys_menu` | 双系统管理、双用户、双组织架构；运营管理下无组织架构 | 入口重复、权限码分裂 | 菜单下线与合并（M01/M02 待集成项） |
| A21 | P2 | `system/role/service.py:164-204` | 内置角色名称可改（只锁编码） | 名称漂移（已发生 EMT） | 内置角色名称纳入保护，或种子校正 |
| A22 | P3 | `field_perm_service.py:100-134` | `init_defaults` 注释 8 角色、实现 13 角色；现库仅 8 角色 180 行 | 文档/实现/数据三方不一致 | 统一口径并补缺行 |
| A23 | P3 | `perf/org/user_service.py:157-176` | 非超管可把 `coo/ceo/ops` 等高职责角色授予他人（`assert_delegation` 对 code==duty 放行） | 系统管理员可扩散业务审批权 | 高职责角色授予限超级管理员，或双人复核 |
| A24 | P2 | `system/role/service.py:298-312,344-352` | `_is_system_admin` 只认 `SUPER_ADMIN`/`ADMIN`，不认 `system_admin` 职责；`system_admin` 角色持有人无法配置/停用绩效角色 | 与「系统管理员」角色定义冲突，实际只有超级管理员/ADMIN 能管角色 | 明确口径：`_is_system_admin` 纳入 `system_admin` 职责，或改名为 `_is_super_admin` 并调整文档 |
| A25 | P3 | `sql/sys_role.json`、`sys_role`、`locales/langs/{zh,en}.json` | 同一角色在需求/种子/数据库/前端 i18n 四套名称 | 验收与审计口径不一致；`system_admin` 显示为「绩效管理员」易误解 | 以 `00` §8.1 为唯一名称表，四处同步；DB 名称与 i18n 至少在 P4 前统一 |

---

## 6. 数据迁移方案

### 6.1 原则

1. **先备份、后迁移**：`pg_dump -Fc` 全库 + 记录 `alembic_version`；在副本库先演练。
2. **业务历史只增不删；权限授予可显式收回并留痕**：不物理删除历史合约/评价/映射；角色/部门只做新增、改名、补画像；错误授权（如 `USER` 全量按钮、编辑者提交权）按阶段收回，不改写历史业务数据。
3. **幂等**：所有脚本按自然键 upsert（`sys_role.code`、`sys_dept.name`、`sys_user.employee_no`/`feishu_open_id`、`biz_period.period_code`、`biz_period_org_mapping(period_id,row_number)`）。
4. **分阶段可回滚**：每个阶段单独事务/迁移版本；失败只回滚本阶段。
5. **不动审批业务规则**：本轮只修身份、角色、部门、授权、权限，不改合约/评价流程。

### 6.2 阶段 M0：备份与基线

| 步骤 | 操作 | 验收 |
| --- | --- | --- |
| M0-1 | `pg_dump -Fc` 全库到备份目录；校验 `pg_restore -l` 可读 | 备份文件存在、可列出对象 |
| M0-2 | 记录 `alembic_version`、角色/用户/部门/菜单计数 | 与本报告 §1.2 一致 |
| M0-3 | 在副本库跑附录 A 脚本 | 差异表与本报告一致 |

### 6.3 阶段 M1：角色归一

| 步骤 | 操作 | 幂等键 | 验收 |
| --- | --- | --- | --- |
| M1-1 | 插入 `index_collab`/`finance`/`strategy_admin` 三行（`duty_code=code`、`system_scope_enabled=false`、`data_scope=1`、`status=0`） | `sys_role.code` | 16 个标准角色齐全 |
| M1-2 | 校正 `emt` 名称/顺序、`data_provider`/`contract_party_a` 名称（与前端文案、i18n 一并确认） | `sys_role.code` | 与需求名称一致 |
| M1-3 | 补 3 个新角色的最小菜单授权（先写进 `sys_role_menus_perf.json`，再跑 seed 脚本，仅增不删） | `(role_id, menu_id)` | 三角色登录不再零权限 |
| M1-4 | `USER` 角色收回全部业务菜单，仅保留工作台（`module_perf:dashboard:query`）与系统基础入口 | `sys_role_menus` | 业务页面仅工作台；无业务按钮 |
| M1-5 | 把 `ALL_ROLES` 加入服务层删除保护（代码变更，M1 之后版本） | — | UI 无法删除内置角色 |

> 注意：M1-1 建议通过迁移/种子完成。角色管理页虽允许 `SUPER_ADMIN`/`ADMIN` 创建缺失的职责角色，但会产生与种子不一致的手工数据，且无法保证幂等；`system_admin` 业务角色持有人本身也无此权限（见 A24）。

### 6.4 阶段 M2：人员身份锚点

| 步骤 | 操作 | 前置/风险 |
| --- | --- | --- |
| M2-1 | 用 `username` 回填 `feishu_open_id`（仅 `ou_[A-Za-z0-9_-]{1,61}` 格式，45 人） | 需管理员抽样核验；回填后可供导入器按 `identities` 中的 Open ID 查询 |
| M2-2 | 按 26H2 映射的「部门负责人.工号」回填 27 位有账号负责人的 `employee_no`（前导零保留） | 工号来自权威映射；需与 HR 核对 |
| M2-3 | 为 7 名缺失人员建账号（或先标记 `pending` 不建）：王晓迟、董梦辰、牟霆、杨丽彬、郑汝功、张召德、周印伟 | 需要飞书 open_id/工号；未确认前不得凭姓名建授权 |
| M2-4 | 修正 14 个无部门账号的 `dept_id`（EMT/BP 按映射部门或保留空，需业务确认「员工所属部门」口径） | 不影响责任范围，但影响用户列表筛选 |
| M2-5 | 输出「未匹配人员清单」并留空其授权 | 显式报告，不自动赋权 |
| M2-6 | 生成已核验的「映射行 × 角色 → Open ID」身份表（BP/EMT/甲方 3 列 × 31 行），作为 `identities` 随映射提交；或改导入模板增加身份列（代码变更，需评审） | **仅回填 `sys_user` 两列不足以让 BP/EMT/甲方匹配**，因为 Excel 行内没有身份键 |

### 6.5 阶段 M3：部门主数据

| 步骤 | 操作 | 说明 |
| --- | --- | --- |
| M3-1 | 改名 6 个部门（11→流程与IT、21→GEOID、24→迈金国际区、26→智能驱动BU、29→室内BU、30→室外BU） | **必须先确认改名 vs 新建**；改名保留 `dept_id`，历史合约不受影响 |
| M3-2 | 新建 4 个缺失部门：交付体系卓越运营部、功率计与轮组业务线、室内TOB业务线、智能外设业务线 | 需确认体系/父级/编码 |
| M3-3 | 补齐 3 个空画像（37/39/38），写负责人/甲方/BP/体系/legacy_no | 负责人需账号先建 |
| M3-4 | 修正研发支撑平台负责人（于鉴→苗壮，或按 Q-N2 确认哪个部门对应哪条业务线） | 当前 DB 的「研发支撑平台/电助力BU」与映射存在交叉，需业务裁决 |
| M3-5 | 把 `dept_type` 从「一级部门/特殊二级部门/经营体」改为需求三值：`经营体` / `有战略指标-非经营体` / `无战略指标-非经营体` | 需同步修改 `biz_dept_profile` 的枚举、前端下拉、i18n；历史值做映射 |
| M3-6 | 校正 BP/甲方快照（11 个部门，其中 4 个同时涉及甲方） | 以映射为准 |

### 6.6 阶段 M4：26H2 周期

| 步骤 | 操作 | 验收 |
| --- | --- | --- |
| M4-1 | 插入 `biz_period(period_code='26H2', name='26H2', start_date='2026-07-01', end_date='2026-12-31', status=0, is_current=true)` | 周期可选 |
| M4-2 | 把 `26H1` 的 `is_current` 置 false（保留历史） | 当前周期唯一 |
| M4-3 | 不修改 `26H1` 的任何责任关系/合约数据 | 历史不变 |

### 6.7 阶段 M5：26H2 映射导入与确认

| 步骤 | 操作 | 门禁 |
| --- | --- | --- |
| M5-1 | 上传/提交 31 行映射 + 已核验的 `identities`（31×4），跑 `preview` | 必须 **0 个 `identity_unresolved`**、0 个部门冲突；否则停止，回 M2/M3 |
| M5-2 | 校验 `added/removed` 差异，人工确认删除项 | 不允许静默移除历史授权 |
| M5-3 | `confirm`（带 preview_token） | 成功后 `biz_period_org_mapping=31`、`biz_period_role_grant` = 31×4 = 124（四角色均有值，且持有人已具备对应角色） |
| M5-4 | 重复导入同一份文件 | 幂等：mapping 行数不变、grant 不增减 |
| M5-5 | 抽查 5 个部门四角色 | 与映射逐字段一致 |

> **前置顺序**：M5 确认前必须先完成 M6-1~M6-4（甲方/BP/负责人/EMT 的角色持有人校正）。否则 `_plan` 会把授权写到一个用户并不持有的角色 ID 上，预览显示「已授权」但 scope 解析取不到（A3），124 条授权中相应部分为空转。

> 若 M2 未完成（无账号/无锚点），M5 **不得执行**；否则会触发 P0-9（确认后空授权、不回落）。

### 6.8 阶段 M6：业务角色授予

| 步骤 | 操作 | 验收 |
| --- | --- | --- |
| M6-1 | 给 6 位甲方授予 `contract_party_a`（部门范围 = 映射中该人为签约甲方的部门集合） | 6 人可进入合约签署页，且只能签本人为甲方的合约 |
| M6-2 | 给 8 位 BP 授予 `hrbp`（部门范围 = 映射「所属BP」列对应的部门集合） | 8 人可进入合同/评价只读页 |
| M6-3 | 修正 `dept_head`：补 4 人、移除 4 名非映射人员（于鉴/刘炜/朱琳/高莉雯按 Q-N3 决定） | 31 位映射负责人一一对应 |
| M6-4 | 修正 `emt`：补牟霆、移除周长会（按 Q-N4 决定） | 7 位 EMT 与映射一致 |
| M6-5 | 复核 `system_admin`/`president_office_ops` 名单（Q20） | 按业务确认名单收敛 |
| M6-6 | 编辑者授权：按需导入 `biz_editor_auth` | 每条记录有部门/模块/周期；不授签署/提交流程 |

### 6.9 阶段 M7：权限修复（代码 + 种子）

| 项 | 内容 | 验收 |
| --- | --- | --- |
| M7-1 | `USER` 最小化（同 M1-4） | 业务接口 403、工作台可进 |
| M7-2 | 服务端默认身份 | 持 `system_admin` 用户首请求不是全量数据 |
| M7-3 | 字段权限接入读/写路径 | hidden 字段不出现在响应；read 字段写入 403 |
| M7-4 | `editor` 收回 `contract:submit`，服务层限制提交人 | 编辑者提交 403 |
| M7-5 | `system_admin` 与审批/签署分离 | 管理员不能直接过业务节点（代操作需显式入口 + 留痕） |
| M7-6 | 页面级权限码拆分（合约 5 页/指标 4 页/战略 3 页/评价 6 页） | 页面可见性与矩阵逐项一致 |
| M7-7 | 菜单去重：双系统管理、双用户、双组织架构下线；运营管理补组织架构 | 侧栏唯一入口 |
| M7-8 | 3 个新角色的服务层分支 | 财务/指标协同/战略管理可完成各自动作 |

### 6.10 未匹配人员与待确认规则的显式清单

**未匹配人员（不得自动赋权）**：王晓迟、董梦辰、牟霆、杨丽彬、郑汝功、张召德、周印伟。

**需求固定名单中无账号的人员（角色本身也未建立，需先确认是否仍在职）**：王苗苗（finance）、李子超（strategy_admin）、陈玉龙（strategy_admin）。

**待确认业务规则**：

| 编号 | 事项 | 现状/冲突 | 需要谁裁决 |
| --- | --- | --- | --- |
| Q-N1 | 6 个改名部门：改名还是新建 | DB 名称与 26H2 不一致 | 业务 + 数据 owner |
| Q-N2 | 研发支撑平台/电助力BU 与映射行的对应关系 | 负责人/工号/画像交叉 | 业务 |
| Q-N3 | 于鉴、刘炜、朱琳、高莉雯的 `dept_head` 是否保留 | 不在 26H2 映射 | 业务 |
| Q-N4 | 周长会的 `emt` 是否保留；牟霆补账号 | 映射只列 7 位 EMT | 业务 |
| Q-N5 | `system_admin` / `president_office_ops` 最终名单 | Q20 两版文档冲突 | 业务/管理层 |
| Q-N6 | `hrbp` 的「初审与录入」具体页面与动作 | 当前 0 写权限、服务层无分支 | 业务 |
| Q-N7 | `contract_party_a` 页面职责 | 只有签署，是否需查看评价/合同 | 业务 |
| Q-N8 | `index_collab` / `finance` / `strategy_admin` 的菜单与动作 | 代码常量存在、无实现 | 业务 |
| Q-N9 | 编辑者是否可提交合约 | 种子给了 `contract:submit`，M02 §5 禁止 | 业务 |
| Q-N10 | 系统管理员是否可代审批/代签 | 现实现允许，需求要求分离 | 业务/审计 |
| Q-N11 | 26H2 起止日期与 `is_current` | 现库无 26H2，26H1 为当前 | 业务 |
| Q-N12 | `data_provider` 与 `hrbp` 是否应为同一批 BP | 当前 data_provider 8 人（含 6 位映射 BP） | 业务 |
| Q-N13 | `dept_type` 三值改造的历史值映射 | 现库为结构标签 | 业务/技术 |
| Q-N14 | 映射导入权限：运营是否补 `module_perf:user:assign` | 现仅系统管理员可导入，与「管理员/运营执行映射变更」冲突 | 业务/技术 |

---

## 7. 分阶段实施与验收方案

### 7.1 阶段划分

| 阶段 | 范围 | 依赖 | 退出标准 |
| --- | --- | --- | --- |
| P0 阻断修复 | M0 备份、M1 角色、M2 身份锚点（含 M2-6 身份表）、M3 部门主数据、**M6-1~M6-4 角色持有人校正**、M4 26H2 周期、M5 映射导入（先 dry-run，业务签字后 confirm） | 业务确认 Q-N1~Q-N4、Q-N11 | 26H2 预览 0 问题；确认后 31 行、四角色 124 条授权可查且持有人具备角色 |
| P1 权限安全 | M1-4 USER 最小化、M7-2 默认身份、M7-3 字段权限、M7-4 编辑者提交、M7-5 管理员分离 | P0 | USER 仅工作台；管理员首请求非全量；字段裁剪生效；编辑者提交 403 |
| P2 角色补齐 | M1-3 三角色菜单、M6-5 名单复核、M6-6 编辑者授权、M7-8 服务层分支 | P0/P1、Q-N6~Q-N8 | 13 个业务角色均可用（`editor` 按需授权）；新三角色可完成各自动作 |
| P3 页面与菜单治理 | M7-6 页面级权限码、M7-7 菜单去重、A11 用户详情来源/周期、A12 周期切换 | P1 | 页面矩阵逐项通过；侧栏唯一入口；用户详情显示来源/周期 |
| P4 收尾 | A16 死接口、A19 种子合并、A21 名称保护、A22 字段权限补行、A25 角色名称四处统一 | P3 | 种子可重建；无死权限；字段配置完整；角色名称一致 |

### 7.2 验收用例（必须逐条执行）

| 编号 | 用例 | 预期 |
| --- | --- | --- |
| V1 | 26H2 映射导入 → 预览 → 确认 | 31 行、0 issues、124 条 grant；重复导入幂等 |
| V2 | 26H1 未确认（回落全局）与 26H2 已确认（只认映射） | 两周期各自只看到自己的部门；已确认周期的空授权不回落 |
| V3 | 部门负责人 A 读取部门 B 的合约/评审详情 | 403；列表与详情一致 |
| V4 | 负责人 + EMT 多身份切换 | 数据范围与按钮权限只按当前身份；切换留痕可查 |
| V5 | 停用账号/重置密码后下一次请求 | 401；会话失效 |
| V6 | 普通 `USER` 登录 | 只进工作台；所有业务接口 403 |
| V7 | `system_admin` 首次登录（未切身份） | 默认非管理员身份；数据范围不是全量；切换管理员身份后才全量 |
| V8 | 字段权限设为 hidden/read | 读响应不含 hidden 字段；read 字段写入 403 |
| V9 | 编辑者访问合约提交/签署 | 403；只能编辑被授权模块的目标内容 |
| V10 | 甲方签署 | 只有 `party_a_id=本人` 的合约可签；非本人 403 |
| V11 | 管理员直接调用业务审批/签署 | 按 Q-N10 裁决：拒绝，或走显式代操作入口并留痕 |
| V12 | 运营跨 EMT→COO 连续通过 | 拒绝；同一账号不能连续通过两个评审阶段 |
| V13 | 三角色（财务/指标协同/战略管理）登录 | 各自最小页面可用；未授权页面 403 |
| V14 | 用户详情 | 展示角色、责任部门、授权来源（手工/周期/画像/编制）、考核周期 |
| V15 | 菜单可见性矩阵 | 逐角色 × 逐页面与 `00` §8.3 及 C-R1 裁决结果一致 |
| V16 | 迁移回滚 | 从 M0 备份恢复后，角色/用户/部门/授权计数与本报告 §1.2 一致 |

### 7.3 回滚策略

- 每个阶段单独提交/迁移版本；失败时 `alembic downgrade` 到阶段前版本（若不可逆，用 M0 备份恢复）。
- M3 的部门改名/新建、M5 的映射确认、M6 的角色授予分别独立事务；映射确认失败不得留下半成品 `biz_period_org_mapping`。
- 所有写操作写 `biz_audit_log`（`permission`/`org` 模块），保留操作人、前后快照。

---

## 8. 与原始文档的冲突（不擅自裁决）

| 编号 | 冲突 | 文档 A | 文档 B | 本报告处理 |
| --- | --- | --- | --- | --- |
| C-R1 | 数据提供人是否可见指标管理 | `00` §8.3：✗ | `perffast-conformance-audit.md` §2.3：`—`（可见） | 列为待确认；本报告按 `00` 判为多授 |
| C-R2 | 指标变更审批的编辑者权限 | `00` §8.3：本人及授权人 | 种子：`editor` 有 `index:add/edit/delete` | 标 C-R2（页面写权限）与 Q-N9（合约提交权） |
| C-R3 | 总裁办运营/管理员名单 | 导航 12/01：运营 3 人、管理员 3 人 | 搭建 §五.2：运营含刘炜，管理员含于锋/孔繁斌 | Q20，不擅自收敛 |
| C-R4 | 甲方与 EMT 是否同一人 | 搭建历史：EMT 即甲方 | 导航/映射：独立列 | 按映射独立授权（Q1 已裁决） |
| C-R5 | 部门类型三值 vs 结构标签 | `00` §11.1：经营体/有战略/无战略 | 现库：一级部门/特殊二级/经营体 | 需改造，标 Q-N13 |

---

## 附录 A：核对脚本（只读）

以下查询可直接在目标库复跑；本地已用同一口径得到本报告数据。

```sql
-- 角色
select id,name,code,status,data_scope,"order",duty_code,system_scope_enabled
from sys_role order by "order";

-- 角色 → 菜单/按钮
select r.code, count(*) filter (where m.type<=2) pages,
       count(*) filter (where m.type=3) buttons, count(m.id) total
from sys_role r
left join sys_role_menus rm on rm.role_id=r.id
left join sys_menu m on m.id=rm.menu_id
group by r.code,r."order" order by r."order";

-- USER 的全部写权限
select m.permission
from sys_role_menus rm
join sys_menu m on m.id=rm.menu_id
join sys_role r on r.id=rm.role_id
where r.code='USER' and m.type=3 order by 1;

-- 身份锚点
select count(*) total,
       count(employee_no) with_emp,
       count(feishu_open_id) with_open
from sys_user where is_deleted=false and id>3 and username not like 'demo%';

-- 周期/映射/授权
select * from biz_period order by id;
select count(*) from biz_period_org_mapping;
select count(*) from biz_period_role_grant;

-- 部门画像
select dp.dept_id,d.name,dp.dept_type,dp.system_name,dp.head_name,dp.party_a_name,dp.bp_name,dp.legacy_no
from biz_dept_profile dp left join sys_dept d on d.id=dp.dept_id
where dp.is_deleted=false order by dp.dept_id;
```

映射逐行核对：使用 `openpyxl` 读取 `XLSX·26年下半年-人员（部门）映射表`，按 `部门名` 唯一匹配 `sys_dept.name`；未命中时再用 `部门负责人.工号 = biz_dept_profile.legacy_no` + `负责人姓名 = head_name` 推断改名，结果见 §3.2。

---

## 附录 B：本次审计未覆盖/无法确认

- 生产库实际数据（本报告只读本地 dev 库；生产迁移前需重跑附录 A）。
- 飞书通讯录当前真实 open_id 与在职状态（需飞书 API/管理员核验）。
- 财务/指标协同/战略管理三角色的业务动作细节（文档未给出页面级矩阵）。
- 26H2 之后（27H1…）的周期责任关系。
- 审批流程的具体节点时限与代办规则（本轮不修改）。
