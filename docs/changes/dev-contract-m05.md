# dev/contract · M05 集成分支变更说明

> 本文件只记录需要集成分支统一处理的事项；M05 已实现内容见
> `docs/requirements/05-经营合约审批.md`。分支独占 `backend/app/modules/perf/contract/`
> 与 `frontend/web/src/views/module_perf/contract/`、`src/api/module_perf/contract.ts`。

## 1. Alembic 迁移（必须由集成分支生成）

`biz_contract_target` 新增 2 列（用于指标库稳定引用与版本快照）：

| 列                   | 类型                            | 可空 | 说明                                                                                         |
| -------------------- | ------------------------------- | ---- | -------------------------------------------------------------------------------------------- |
| `index_library_uuid` | `varchar(64)`                   | 是   | 指标库条目 UUID，跨模块稳定引用；建普通索引                                                  |
| `index_snapshot`     | `jsonb`（SQLite/MySQL 为 JSON） | 是   | `library_id/library_uuid/version/name/index_type/category/definition/target_ref/captured_at` |

要求：只 `add_column` + `create_index`，不修改/删除既有列；存量行留空，M05 在下次保存时
按 `index_library_id` 自动回填（找不到库条目则保持空，不影响已签约合约）。

## 2. 公共路由 / 菜单种子

- 未修改 `app/api/v1/routers.py`：新接口挂在已注册的 `/perf` 域合同路由下。
- 未新增权限码：新接口复用 `module_perf:contract:query`；`sys_menu.json` 无需变更。

## 3. 新增接口（M07 取数契约）

`GET /perf/contract/signed-snapshot`

- 参数：`dept_id`（必填）+ `period_id` 或 `period_code`（二选一）。
- 返回：`contract_id/contract_uuid/period_id/period_code/dept_* /party_*/signed_time/frozen_time`
  - `targets[]`（`uuid/seq/source/strategy_name/index_name/index_type/measure_dimension/
annual_target/weight/cap_score/excess_score/strategy_level2_id/index_library_uuid/index_snapshot`）。
- 仅 `sign_status=both_signed`；未签署完成返回 404。
- 权限：`module_perf:contract:query` + 部门数据范围（按合约所属周期解析）。

## 4. 需 M07 配合修改（不属本分支）

`backend/app/modules/perf/review/service.py::_contract_targets` 当前：

- 取数条件包含 `sign_status in (party_b_signed, both_signed)` 且 `approval_status in
(coo_approved, ceo_approved)`；`coo_approved` 在合约状态机中不存在，`party_b_signed`
  仅乙方签署、合约尚未生效。
- 仍以指标名称字符串匹配 `biz_self_eval`；同名指标会串行。

建议改为消费 `signed-snapshot`：只认 `both_signed`，`biz_self_eval` 增加/改用
`contract_target_uuid` 关联（M07 自有表，由 M07 分支处理迁移与写入）。

## 4.1 需 M03 配合（战略承接部门）

M05 当前按 `biz_strategy_l2.dept_id == 部门` 或 `dept_name == 部门名称` 匹配承接关系（与 HEAD 一致）。
若 M03 分支引入 `biz_strategy_l2_dept`（承接部门/签约部门多值），集成后 M05 的
`_strategy_rows` 应改为按该表 `relation='contract'` 取部门，`dept_id/dept_name` 仅作兼容兜底。
此外 M03 新增的 `StrategyL2Model.version` 可作为 `strategy_level2_id + version` 的冻结引用，
当前 M05 只冻结 `strategy_level2_id` 与字段快照。

## 5. i18n（本分支未改共享翻译文件）

未新增词条；以下既有词条文本已与实际规则不符，集成分支合并后可删除或改写：

- `module_perf.contractTarget.footerStrategy` / `footerOthers` / `footerNote` /
  `strategyAutoHint` / `strategyRowStyle`：仍描述「战略权重锁定 0、其余 = 100 − 战略权重」，
  现规则为四类指标（含战略）合计 100。
- 新增 UI 文案均复用既有词条（`myContract.*`、`contractTarget.col.*`、`pendingSign.*`）。

## 6. 其他

- M05 写操作开始调用 `app.modules.perf.audit.audit_service.record_audit_log`
  （`operation_module=contract`，类型 create/update/submit/approve/reject/sign），未改公共常量。
- 前端 `PerfContractItem` 新增可选 `team_weight_total`，`PerfContractTargetItem` 新增
  `index_library_uuid/index_snapshot/excess_score`；均为可选字段，兼容旧响应。
