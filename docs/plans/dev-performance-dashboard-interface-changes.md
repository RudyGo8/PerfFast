# dev/performance-dashboard 公共变更说明

> 本分支只改工作台前后端与连接池配置；以下事项需集成分支统一处理，或由其他模块知悉。

## 1. `GET /perf/dashboard` 响应变更

前端唯一消费方已同步更新；其他调用方需按新结构改造。

**删除**（无消费方、且与 `workbench` 重复或数据源无写入方）：

- `kpis`：旧 4 个 KPI，已由 `workbench.admin.summary` / `workbench.personal` 取代
- `quick_links`：前端快捷入口一直由菜单动态生成，后端字段从未被消费
- `process`：6 阶段流程；`biz_approval_instance` 无业务写入方，阶段恒为 pending，已由 `workbench.cycle` 取代

**`workbench.admin`**：

- 删除 `contract_status`、`dept_signing`、`score_status`
- 新增 `summary`（考核部门/合约指标明细/合约数/已双签数/已完成考核部门数）
- 新增 `dept_types`、`dept_systems`、`upcoming_schedule`、`rejected_reviews`

**`workbench.personal`**：

- 新增 `contract_items`（我的合约前 5 条）、`upcoming_schedule`（近期排期）

## 2. 需要集成分支补充的 i18n 词条

`locales/langs/zh.json` 与 `en.json` 的 `workbench` 节点：

| key | 中文建议 |
| --- | --- |
| `period` | 考核周期 |
| `assessmentDepartments` | 考核部门 |
| `contractTargets` | 合约指标明细 |
| `signingRate` | 合约签署率 |
| `signingRateBasis` | 已双签 / 本周期合约 |
| `assessmentCompletion` | 考核完成率 |
| `assessmentCompletionBasis` | 已完成考核 / 考核部门 |
| `assessmentDeptBasis` | 当前考核部门主数据 |
| `contractTargetBasis` | 当前周期合约目标行 |
| `assessmentOrgTypes` | 考核组织类型 |
| `indicatorTypesDistribution` | 指标类型 |
| `deptSystems` | 体系部门分布 |
| `upcomingSchedule` | 近期排期 |
| `abnormalTodos` | 异常待办 |

本分支未改翻译文件；前端暂以 `te()` 回退中文，集成后自动生效。

## 3. 连接池配置（共享）

`app/config/setting.py`：`POOL_SIZE 10→15`、`MAX_OVERFLOW 20→10`、`POOL_TIMEOUT 30→10`。
单 worker 上限 25 条连接，覆盖 20 并发工作台（每请求 1 条连接）并留后台任务余量；
生产如调整 `WORKERS`，需按 `workers × 25` 复核数据库 `max_connections`。

## 4. 索引建议（Alembic 由集成分支执行）

隔离库 `perf_fast_dash_test` 实测：合约 2 行、目标 12 行、汇总 29 行、排期 13 行，8 条工作台查询均 <1ms，
执行计划全部为顺序扫描且为当前数据量下的最优选择，**本轮不新增索引**。

数据量增长后再评估（均为覆盖工作台过滤/聚合的候选，需以届时 `EXPLAIN ANALYZE` 为准确认）：

| 表 | 候选索引 | 对应查询 |
| --- | --- | --- |
| `biz_contract` | `(period_id, dept_id, is_deleted)` | 周期 + 部门范围合约列表（现有 `uq_biz_contract_dept_period` 可部分覆盖） |
| `biz_contract_target` | `(contract_id, is_deleted, index_type)` | 指标类型分组计数 |
| `biz_schedule` | `(period_id, is_deleted, sort_order)` | 当前周期排期与逾期统计 |
| `biz_perf_summary` | `(period_id, status, dept_id)` | 考核完成率去重计数 |
| `biz_score_review` | `(period_id, dept_id, status)` | 评审状态分组 |

## 5. 未改动的公共文件

菜单种子、路由注册、翻译文件、Alembic 迁移、工作台权限码 `module_perf:dashboard:query` 均未改动。
