# PerfFast 数据中心设计方案与实施计划

> 目标：参考 SopFast 数据中心的成熟结构，为 PerfFast 增加「数据中心」一级菜单，覆盖
> 数据同步、数据快照、数据质量、数据源配置四页；只读取/汇总 PerfFast 真实业务数据，
> 不复制业务表、不伪造同步结果、不改动现有审批与权限逻辑。
>
> 本文是开发前评审稿。评审确认后再按第四节的阶段落地。

## 一、结论摘要

- **数据中心不是第二套业务库**：它只做「数据域目录 + 同步状态 + 聚合快照 + 质量问题 + 数据源元数据」，
  业务真值仍在 `biz_index_library`、`biz_contract`、`biz_perf_summary*`、`biz_feishu_dept` 等现有表。
- **数据快照存聚合指标，不存原始行**：例如指标库总数/各类型数量、合约审批状态分布、绩效汇总版本数、
  飞书部门同步覆盖率。这样既可用于趋势和差异对比，也不会复制敏感业务数据。
- **数据源配置分两类**：系统内置数据域（只读坐标，可维护负责人/说明/同步周期）与外部飞书数据源
  （多维表格坐标 + 字段映射 + 启停/主来源）。飞书应用凭证只从环境配置读取，不入库、不回显。
- **飞书边界**：飞书组织树已有镜像与页面，数据中心只展示同步批次/覆盖率并跳转原页面，不重复建树；
  飞书多维表格的拉取能力依赖 `FEISHU_APP_ID/FEISHU_APP_SECRET`，未配置时明确返回「未配置」，
  不伪造成功结果。
- **不重复现有能力**：数据合集（`biz_data_demand`）仍是运营填报页；组织架构仍是 `sys_dept`/飞书组织树；
  业务审计仍是 `biz_audit_log`。数据中心不新增这些页面的 CRUD，只引用其结果做质量巡检。

## 二、两套系统现状对照

### 2.1 SopFast 数据中心可复用的部分

| SopFast 资产 | 位置 | 可复用点 | 在 PerfFast 的落点 |
| --- | --- | --- | --- |
| `SopSourceConfig` | `backend/app/modules/sop/models/db_source.py` | 数据源名称、业务域、飞书坐标、字段映射、主来源唯一、revision、最近成功/错误 | `biz_data_source`（增加 `is_builtin`、`config_json`） |
| `SopSourceSnapshot` | `backend/app/modules/sop/models/db_sop.py` | 域/来源/批次/快照时点/记录数/状态/明细 JSON 的同步快照结构 | `biz_data_snapshot`（明细改为聚合指标 + checksum + diff） |
| `SopDataQualityIssue` | 同上 | 域/规则/严重度/目标/明细/open-resolved 状态 | `biz_data_quality_issue`（增加首次/最近发现、处理人/备注） |
| `SopService.get_data_status` | `backend/app/modules/sop/domain/service.py` | 按域取最新快照、拼接目录、输出每个域的状态/记录数/日期范围 | `DataCenterService.status()` |
| `SourceConfigService` | `backend/app/modules/sop/domain/source_config.py` | 主来源唯一、坐标变更递增 revision、审计同事务 | `DataSourceService.save()` |
| `data_source/index.vue` | `frontend/web/src/views/module_sop/data_center/data_source/` | 顶部动作 + 域状态表 + 同步进度/失败提示 | `data_center/sync/index.vue` |
| `snapshot/index.vue` | 同目录 `snapshot/` | 列表 + 详情抽屉 + 缺项状态 + 分页 | `data_center/snapshot/index.vue` |
| `source_config/index.vue` | 同目录 `source_config/` | 数据源 CRUD、校验/同步按钮、权限裁剪、启停/主来源 | `data_center/source/index.vue` |

不直接复用的部分：SOP 的 SPU/预测/库存业务域、数仓一键同步、飞书设备授权、`sop-page` 专用样式。
PerfFast 使用自己的 `FaSearchBar/FaTable/FaTableHeader/FaPagination/FaDrawer/FaDialog/FaForm` 与
语义字号，不把 SopFast 的页面样式整套搬过来。

### 2.2 PerfFast 现有能力与边界

| 现有能力 | 位置 | 数据中心怎么用 | 明确不做 |
| --- | --- | --- | --- |
| 数据合集（数据需求填报） | `perf/demand`、`/ops/data-collection` | 仅作为质量规则输入（如逾期未填报）或页面跳转 | 不新增/编辑数据需求，不复制列表 |
| 组织架构与飞书组织树 | `sys_dept`、`biz_dept_profile`、`perf/org/feishu` | 取飞书同步批次/成员覆盖数；跳转 `/perf-system/feishu-dept` | 不重建组织树、不覆盖 `sys_dept` |
| 业务审计 | `biz_audit_log`、`/perf-system/audit` | 不写入；数据中心的同步/扫描记录独立存放 | 不把同步日志混入业务审计 |
| 指标版本 / 组织绩效汇总快照 | `biz_index_library_version`、`biz_perf_summary_snapshot` | 在指标/绩效域的聚合指标里统计版本数 | 不复制/替代业务版本快照 |
| 指标、合约、绩效真实数据 | `biz_index_library*`、`biz_contract*`、`biz_perf_summary*` | 聚合统计、质量巡检 | 不写回、不建影子表 |
| 只读数据质量巡检脚本 | `backend/scripts/audit_data_quality.py` | 演示常量、测试部门泄漏、假校准等真实巡检 SQL，作为规则语义来源 | 不把脚本当页面数据源，不伪造扫描结果 |

## 三、信息架构、权限与数据模型

### 3.1 菜单

| 层级 | 名称 | route_path | route_name | component_path | icon |
| --- | --- | --- | --- | --- | --- |
| 一级 | 数据中心 | `/data-center` | `ModulePerfDataCenter` | 目录（不挂组件） | `ri:database-2-line` |
| 二级 | 数据同步 | `sync` | `ModulePerfDataSync` | `module_perf/data_center/sync/index` | `ri:refresh-line` |
| 二级 | 数据快照 | `snapshot` | `ModulePerfDataSnapshot` | `module_perf/data_center/snapshot/index` | `ri:archive-drawer-line` |
| 二级 | 数据质量 | `quality` | `ModulePerfDataQuality` | `module_perf/data_center/quality/index` | `ri:shield-check-line` |
| 二级 | 数据源配置 | `source` | `ModulePerfDataSource` | `module_perf/data_center/source/index` | `ri:links-line` |

- 一级菜单 order 取 7，原「系统管理 7 / 流程管理 8」顺延为 8/9；只改排序，不改权限与页面。
- 目录路由不挂组件；`defineOptions({ name })` 必须与 `route_name` 完全一致，`keep_alive=true`。
- 菜单种子写入 `backend/sql/sys_menu.json`，由启动初始化增量补齐；不手改库内菜单。

### 3.2 权限（新增，不改旧权限）

| 权限码 | 用途 | 总裁办运营 | COO/CEO | EMT | SUPER_ADMIN |
| --- | --- | --- | --- | --- | --- |
| `module_perf:data_sync:query` | 同步状态/历史查看 | ✓ | ✓ |  | ✓ |
| `module_perf:data_sync:run` | 发起同步/刷新状态 | ✓ |  |  | ✓ |
| `module_perf:data_snapshot:query` | 快照列表/详情 | ✓ | ✓ |  | ✓ |
| `module_perf:data_snapshot:create` | 生成快照 | ✓ |  |  | ✓ |
| `module_perf:data_quality:query` | 质量问题查看 | ✓ | ✓ | ✓ | ✓ |
| `module_perf:data_quality:handle` | 扫描/解决/忽略 | ✓ |  |  | ✓ |
| `module_perf:data_source:query` | 数据源查看 | ✓ | ✓ |  | ✓ |
| `module_perf:data_source:config` | 数据源新增/编辑/校验 | ✓ |  |  | ✓ |

- 前端按钮用 `v-hasPerm`，代码内用 `useAuth().hasAuth`；后端每个接口挂 `Security(AuthPermission([...]))`。
- 授权写入 `backend/sql/sys_role_menus_perf.json` 的 `grants`，用 `seed_perf_role_menus.py --apply` 增量补齐，
  不覆盖已有授权。

### 3.3 数据域目录（代码常量，非用户造数）

| domain | 名称 | 来源 | 业务真值表 | 业务页 |
| --- | --- | --- | --- | --- |
| `index_library` | 指标库 | internal | `biz_index_library`、`biz_index_library_dept`、`biz_index_library_version`、`biz_index_change` | `/index/library` |
| `contract` | 经营合约 | internal | `biz_contract`、`biz_contract_target`、`biz_contract_version`、`biz_contract_approval` | `/contract/summary` |
| `org_performance` | 组织绩效 | internal | `biz_perf_summary`、`biz_perf_summary_snapshot`、`biz_self_eval`、`biz_score_review`、`biz_presentation_score` | `/review/summary` |
| `feishu_org` | 飞书组织 | feishu_push | `biz_feishu_dept` | `/perf-system/feishu-dept` |

- 目录只定义「域 → 表/页面/指标构造器/质量规则」，新增域必须同时补目录、规则和权限，不做动态建域。
- 数据合集、组织架构、业务审计不进入目录；只在质量规则里按需引用数据合集逾期等事实。

### 3.4 表设计

#### `biz_data_source`（数据源元数据）

| 列 | 类型 | 说明 |
| --- | --- | --- |
| id / uuid / 审计字段 | ModelMixin/UserMixin | 统一基类字段 |
| name | String(128) | 数据源名称 |
| domain | String(64) | 所属数据域（目录 key；外部源可选关联域） |
| provider | String(32) | `internal` / `feishu_push` / `feishu_bitable` |
| is_builtin | Boolean | 内置源；坐标只读，不允许删除 |
| source_url | Text | 来源链接/备注定位 |
| base_token / table_id / view_id | String(128) | 飞书多维表格坐标；内置/推送源为空 |
| field_mapping | JSONType | `{业务字段: fld 字段ID}`；仅多维表格 |
| config_json | JSONType | 扩展配置（负责人、口径说明等非敏感信息） |
| sync_interval_seconds | Integer | 计划同步周期，默认 3600 |
| enabled / is_primary | Boolean | 启停；同一域主来源唯一（部分唯一索引） |
| revision | Integer | 坐标/映射变更递增 |
| last_attempt_at / last_success_at / last_error | DateTime/String | 最近尝试/成功/错误（不含凭据） |
| note | Text | 说明 |

- 内置源由服务首次访问时幂等补齐（4 行），不是业务数据；不伪造记录数。
- 飞书应用凭证只读 `settings.FEISHU_APP_ID/FEISHU_APP_SECRET`，不入库、不返回前端。

#### `biz_data_snapshot`（同步/快照批次）

| 列 | 类型 | 说明 |
| --- | --- | --- |
| domain | String(64) | 数据域 |
| source_id | Integer FK | 来源；内置域可为空 |
| batch_no | String(64) unique | `dc_<domain>_<timestamp>_<rand>` |
| trigger | String(16) | `manual` / `sync` / `scheduled` |
| status | String(16) | `completed` / `partial` / `failed` |
| captured_at | DateTime | 快照时点 |
| record_count | Integer | 主记录数（真实查询） |
| checksum | String(64) | 指标 JSON 规范化 SHA-256 |
| metrics | JSONType | 聚合指标（见 3.5） |
| diff_json | JSONType | 与同域上一完成快照的差异（无则 `{}`） |
| max_business_at | DateTime/Date | 域内最大业务时间（适用时） |
| error | Text | 失败原因（脱敏） |
| operator_id / operator_name | Integer/String | 操作人快照 |
| duration_ms | Integer | 耗时 |

#### `biz_data_quality_issue`（质量问题）

| 列 | 类型 | 说明 |
| --- | --- | --- |
| domain | String(64) | 数据域 |
| rule_code | String(64) | 规则码（见 3.6） |
| severity | String(8) | `high` / `medium` / `low` |
| target_type / target_id / target_name | String | 问题对象（index/contract/dept/snapshot/domain 等） |
| detail | Text | 可核对的说明，不写推测 |
| status | String(16) | `open` / `resolved` / `ignored` |
| first_seen_at / last_seen_at | DateTime | 首次/最近发现 |
| resolved_at / resolved_id / resolved_name / resolution_note | | 处理留痕 |

- 唯一键 `(domain, rule_code, target_type, target_id)`；同一问题重复扫描只更新 `last_seen_at`。
- 扫描未再命中的 `open` 问题自动置 `resolved`（备注「最新扫描未再发现」）；`ignored` 不自动改。

#### `biz_data_quality_scan`（扫描批次）

| 列 | 说明 |
| --- | --- |
| domain | 扫描的数据域；`all` 表示全量 |
| status | `completed` / `failed` |
| scanned_at / duration_ms | 扫描时点/耗时 |
| issue_count / new_count / resolved_count | 问题统计 |
| operator_id / operator_name / error | 操作人/失败原因 |

### 3.5 快照指标（按域）

- `index_library`：总数、启用/停用数、按类型/属性/分类计数（分类取前 20）、版本数、在途变更数。
- `contract`：合约总数、审批状态分布、签约状态分布、目标行数、无目标合约数、版本数。
- `org_performance`：汇总行数/状态分布、快照版本数、覆盖部门数、自评/评审状态分布。
- `feishu_org`：部门数、成员数已同步/未同步部门数、最大层级、最近同步批次/时间。
- 只输出聚合值；空域输出 0 或 null 并明确状态，不生成示例行。
- `checksum` 用规范化 JSON（sort_keys、紧凑分隔符）的 SHA-256；`diff_json` 只比较同域上一完成快照的数值/新增键。

### 3.6 质量规则（初版）

规则语义与 `backend/scripts/audit_data_quality.py` 保持一致；脚本保留为只读 CI 巡检。

| rule_code | 域 | 严重度 | 判定（真实 SQL/查询） |
| --- | --- | --- | --- |
| `index_missing_required` | index_library | high | 启用指标缺少名称/类型/定义/取数源 |
| `index_duplicate_name` | index_library | high | `name_norm` 相同的启用指标 > 1 |
| `index_source_dept_invalid` | index_library | medium | `source_dept_id` 为空或不是有效一级部门 |
| `contract_missing_targets` | contract | high | 生效合约无目标行 |
| `contract_target_missing_index_ref` | contract | medium | `source='library'` 但无指标库 UUID/快照 |
| `summary_calibrated_without_review` | org_performance | high | 汇总 `calibrated` 但同周期同部门无 finalized 评审 |
| `summary_without_snapshot` | org_performance | medium | 汇总已核定/归档但无对应绩效快照 |
| `demo_summary_leak` | org_performance | medium | 仍存在的 85/80/82/78→83 演示汇总常量 |
| `test_dept_leak` | org_performance | low | 生效合约/自评/评审挂在名称含「测试」的部门 |
| `feishu_member_count_missing` | feishu_org | low | 最近批次中 `member_count_synced=false` 的部门 |
| `feishu_sync_stale` | feishu_org | medium | 最近飞书同步超过 7 天（阈值可配） |

- 每条规则返回 `target_type/target_id/target_name/detail`；不命中返回空列表。
- 质量页展示规则说明与命中依据；不提供「AI 质量评分」或凭空生成的分数。

## 四、API 与服务

统一前缀 `/perf/data-center`，全部走 `AuthPermission`；读接口不写业务审计。

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/status` | data_sync:query | 总览卡片 + 四域状态（最新快照、问题数、新鲜度、来源） |
| GET | `/sync/history` | data_sync:query | 同步/快照批次分页（域/状态/时间筛选） |
| POST | `/sync` | data_sync:run | 发起域同步：内置域生成快照；飞书域刷新状态；未配置返回明确错误 |
| GET | `/snapshots` | data_snapshot:query | 快照分页 |
| GET | `/snapshots/{id}` | data_snapshot:query | 快照详情（metrics/diff/checksum） |
| POST | `/snapshots` | data_snapshot:create | 手工生成内置域快照（外部源只允许走同步） |
| GET | `/quality/issues` | data_quality:query | 问题分页（域/规则/严重度/状态/关键词） |
| GET | `/quality/summary` | data_quality:query | 按域/严重度/状态计数 + 最近扫描 |
| POST | `/quality/scan` | data_quality:handle | 全量或单域扫描，写 scan 批次与问题 |
| POST | `/quality/issues/{id}/resolve` | data_quality:handle | 解决（备注） |
| POST | `/quality/issues/{id}/ignore` | data_quality:handle | 忽略（备注） |
| GET | `/sources` | data_source:query | 内置 + 外部数据源列表（凭证永不返回） |
| POST/PUT/DELETE | `/sources...` | data_source:config | 外部源 CRUD；内置源只允许改说明/周期/启停 |
| POST | `/sources/{id}/validate` | data_source:config | 内置源查表；飞书源真实调用 API 校验坐标/字段 |

服务拆分保持最小：

- `constants.py`：域目录、规则目录、provider/状态枚举、阈值。
- `service.py`：状态、快照/同步、数据源、内置源幂等补齐。
- `quality_rules.py`：规则函数注册表（纯查询，便于测试）。
- `controller.py`：只做权限、参数和响应组装，业务在 service。

### 同步/快照流程

```text
POST /sync {domain}
  ├─ 校验权限/域存在/来源启用
  ├─ 插入 biz_data_snapshot(status=completed 前的 running 中间态，事务内完成)
  ├─ 按域构造 metrics（真实 COUNT/GROUP BY）
  ├─ 取同域上一完成快照 → diff_json
  ├─ 计算 checksum，写 completed/failed
  └─ 更新数据源 last_attempt/last_success/last_error
```

- 内置域为毫秒级聚合，同步请求内完成；不做假进度。
- `feishu_org` 的「同步」= 刷新现有镜像状态（不触发飞书推送），页面按钮文案为「刷新状态」并链接组织树。
- 飞书多维表格（Phase 2）需要真实凭证；未配置时返回 `not_configured`，不生成快照。

### 质量扫描流程

```text
POST /quality/scan {domain?}
  ├─ 写 biz_data_quality_scan(running)
  ├─ 逐规则执行 → 命中列表
  ├─ upsert issue（唯一键），更新 last_seen_at
  ├─ 本次未命中的 open issue → resolved（自动关闭备注）
  └─ 写 scan completed + 统计
```

## 五、前端页面

四页统一：`FaSearchBar` + `FaTableHeader` + `FaTable` + `FaPagination` + `FaDrawer`/`FaDialog`；
权限按钮 `v-hasPerm`；请求失败保留重试，不把失败渲染成空数据；无数据时按「未同步/未扫描/暂无记录」区分。

### 5.1 数据同步

```text
[数据中心 / 数据同步]                    [刷新] [全部同步]
┌ 数据集 4 ┐ ┌ 已同步 3 ┐ ┌ 待同步 1 ┐ ┌ 未闭环问题 2 ┐
│ 域       │ 来源      │ 同步方式 │ 最新成功 │ 最新批次 │ 记录数 │ 新鲜度 │ 问题 │ 操作
│ 指标库   │ 系统内置  │ 聚合     │ ...      │ ...      │ ...    │ 新鲜   │ 0    │ 同步/快照/问题/业务页
│ ...
```

- 顶部四张小卡只显示真实计数；未同步域显示「从未同步」，不显示 0 记录数。
- 行操作按权限裁剪；飞书组织行按钮为「刷新状态」并跳转组织树。

### 5.2 数据快照

- 筛选：域、状态、时间范围、批次号。
- 表格：批次、域、时点、触发方式、记录数、状态、校验和短码、操作人、详情。
- 详情抽屉：指标分组表、与上一快照的差异、完整 checksum、失败原因；空快照显示「暂无快照，请先同步」。

### 5.3 数据质量

- 顶部：未闭环/高/中/低计数 + 最近扫描时间 + 「开始扫描」（按域选择或全部）。
- 筛选：域、规则、严重度、状态、关键词。
- 表格：严重度、规则、域、问题对象、说明、首次/最近发现、状态、处理人；操作「解决/忽略」。
- 详情抽屉：规则说明、命中依据、目标跳转业务页、处理备注；无问题时不展示任何示例问题。

### 5.4 数据源配置

- 表格：名称、域、provider、内置/主来源/启停标签、坐标、同步周期、最近成功/错误、操作。
- 内置 source：坐标只读；可改说明/周期/启停，不允许删除。
- 外部飞书 source：新增/编辑弹窗（名称、域、provider、链接、base/table/view、字段映射、周期、启停、主来源、说明），
  保存前校验坐标/映射格式；「校验」真实调用飞书 API，未配置凭证时明确提示。
- 飞书组织 push 源只展示批次和覆盖率，提供「打开组织树」链接。

### 5.5 主题与字号

- 只用 Element Plus CSS 变量与项目语义 token，不写死颜色；深浅主题自动跟随。
- 页面标题 `text-h2`（20/600）、区块标题 `text-h3`（16/600）、正文 `text-body`（14/400）、
  表格/密集数据 `text-data`（13/400）、辅助说明 `text-caption`（12/400），行高用无单位/语义 token。
- 表格列对齐：数值右对齐，状态/操作按语义居中或右对齐；空状态用 `ElEmpty`，错误用 `ElAlert`。

## 六、实施计划

### Phase 1：底座 + 四页（建议本轮）

1. 后端模型/迁移：`data_center/model.py`、Alembic 迁移、内置源幂等补齐。
2. 目录/状态/同步/快照：`constants.py`、`service.py`、`controller.py`、路由注册。
3. 质量规则/扫描：`quality_rules.py` + 扫描服务 + 三张质量接口。
4. 数据源配置：内置源 + 外部源 CRUD + 校验门禁（飞书未配置明确报错）。
5. 菜单/权限种子：`sys_menu.json`、`sys_role_menus_perf.json`，执行 seed 脚本。
6. 前端 API + 四页 + i18n（zh/en）+ 共用抽屉/标签映射。
7. 测试：PG 集成测试（快照/质量/权限）+ 前端单测（diff/格式）+ Playwright 菜单/空态。
8. 验收：Playwright MCP + Edge（WSL 无 Linux Edge 时用 Windows Edge CDP），深浅主题与 1440/1920 截图。

### Phase 2：飞书多维表格外部源（需凭证）

- 增加通用飞书 Bitable 只读客户端（参考 SopFast `feishu_client.py` 的 token/重试/错误映射）。
- 外部源同步：分页读取 → 计算记录数、字段完整率、主键重复、最大更新时间、checksum；
  只存聚合指标与质量问题，不落原始行。
- 配置 `FEISHU_APP_ID/FEISHU_APP_SECRET` 后才启用；没有凭证保持 `not_configured` 状态。
- 若需要把飞书数据写回指标/合约/绩效业务表，必须另立字段映射与审批口径评审，不能在数据源配置里隐式写入。

### 预计文件

```text
backend/app/modules/perf/data_center/{__init__,constants,model,schema,service,quality_rules,controller}.py
backend/app/alembic/versions/2026_12_xx_data_center.py
backend/app/api/v1/routers.py
backend/app/config/setting.py（Phase 2 飞书凭证配置）
backend/sql/sys_menu.json
backend/sql/sys_role_menus_perf.json
backend/tests/test_data_center_*.py
frontend/web/src/api/module_perf/data_center.ts
frontend/web/src/views/module_perf/data_center/{sync,snapshot,quality,source}/index.vue
frontend/web/src/views/module_perf/data_center/components/*.vue
frontend/web/src/views/module_perf/data_center/__tests__/*.spec.ts
frontend/web/src/locales/langs/{zh,en}.json
frontend/web/playwright/data-center.spec.ts
```

### 执行命令（实施时）

```bash
cd backend
uv run main.py revision -m "data center foundation"
uv run main.py upgrade --env=dev
DATABASE_NAME=perf_fast uv run python -m scripts.seed_perf_role_menus --apply
# 菜单由启动初始化增量补齐（或重启 dev 后端）

cd frontend/web
pnpm exec vitest run src/views/module_perf/data_center
pnpm ts:check
pnpm exec playwright test playwright/data-center.spec.ts
```

## 七、验收判据

1. 四个菜单仅对授权角色可见；无权限角色直接访问返回明确拒绝/空页，不渲染数据。
2. 同步页四个域显示真实最新快照/记录数/新鲜度；未同步显示「从未同步」，失败显示错误与重试。
3. 生成快照后可在快照页看到 metrics/checksum/diff；重复生成追加新批次，不覆盖历史。
4. 质量扫描命中真实问题；解决/忽略后有处理人/备注；再次扫描未命中的 open 问题自动关闭。
5. 数据源内置行不可删、坐标只读；外部飞书源未配置凭证时校验返回明确提示，不出现假成功。
6. 数据合集、组织架构、业务审计菜单与页面行为不变；数据中心不写入 `biz_audit_log`。
7. 深浅主题、1440/1920 宽度、200% 缩放下无横向溢出；字号符合 system-ui 六级规范。
8. `eslint`、`vue-tsc`、相关 vitest、生产构建通过；PG 集成测试通过。

## 八、风险与待确认

1. **飞书多维表格凭证**：当前 `setting.py/.env.dev` 没有 `FEISHU_APP_ID/APP_SECRET`，
   Phase 2 无法在本机端到端验收；Phase 1 只做「未配置」门禁，不伪造同步。
2. **飞书组织同步是推送式**：现有 `/perf/feishu-dept/sync` 需要外部任务推送数组，数据中心不直接触发；
   若要求数据中心主动拉取飞书通讯录，需要额外的通讯录 API 凭证与分页逻辑。
3. **数据快照口径**：本文按聚合指标设计，不存原始行。如果业务要求「可回放当时每一条记录」，
   需要另建明细快照表并评估数据量与敏感字段，属于不同量级的需求。
4. **权限矩阵**：表中角色为建议值；需确认是否给 COO/CEO/EMT 只读，是否给财务/HRBP 查看数据质量。
5. **质量规则范围**：初版 11 条规则是否足够；是否要把数据合集逾期、指标版本完整性纳入。
6. **菜单排序**：数据中心放在运营管理与系统管理之间，需要把系统管理/流程管理的 order 顺延 1 位。

确认以上口径后，按 Phase 1 开始落地；Phase 2 视飞书凭证与业务映射评审结果推进。

## 九、Phase 1 实施记录（2026-12-06）

Phase 1 已按推荐口径落地：

- 后端：`app/modules/perf/data_center/`（目录、聚合指标、质量规则、服务、路由）；
  新增 `biz_data_source`、`biz_data_snapshot`、`biz_data_quality_issue`、`biz_data_quality_scan` 四表；
  迁移 `2026_12_17_data_center`（依赖 `2026_12_17_feishu_member_synced`）。
- 前端：`frontend/web/src/views/module_perf/data_center/{sync,snapshot,quality,source}/index.vue`
  与共用快照详情抽屉；API 在 `src/api/module_perf/data_center.ts`。
- 菜单：`backend/sql/sys_menu.json` 新增「数据中心 / 数据同步 / 数据快照 / 数据质量 / 数据源配置」；
  角色授权写入 `sys_role_menus_perf.json`，已用 `seed_perf_role_menus --apply` 补齐。
- Phase 1 验证：运营身份四页可读写；COO 只读；EMT 仅质量查询；财务无菜单；
  同步生成四域快照（指标 53、合约 12、绩效 40、飞书组织 280 条真实数据）；
  质量扫描基于真实数据产生问题并支持解决/忽略与再次扫描重开；
  外部飞书源在 `FEISHU_APP_ID/SECRET` 未配置时明确返回 `not_configured`。
- Phase 2 仍待飞书应用凭证与多维表格读取适配，不在 Phase 1 内伪造同步结果。
