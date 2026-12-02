# dev/review-ops 分支变更说明（交集成分支处理）

> 分支负责：M06 排期/数据合集、M07 评价、M08 汇总。
> 以下为本分支**不能自行处理**的公共项（迁移、菜单/权限种子、翻译、路由注册、种子数据）与跨模块接口变更。

## 1. Alembic 迁移（必须由集成分支生成并执行）

本分支只改了 ORM 模型，未生成迁移文件。执行顺序建议：

```bash
cd backend
uv run main.py revision -m "review ops: stable target id, summary rule and fields"
uv run main.py upgrade --env=dev
```

### 1.1 `biz_self_eval`

| 变更 | 定义 |
| --- | --- |
| 新增列 | `contract_target_id INTEGER NULL`（索引 `ix_biz_self_eval_contract_target_id`） |
| 新增列 | `cap_score NUMERIC(8, 2) NULL` |
| 删除唯一约束 | `uq_biz_self_eval_period_dept_index`（旧：period_id + dept_id + index_name） |
| 新增唯一约束 | `uq_biz_self_eval_period_dept_target`（period_id + dept_id + contract_target_id） |

> 历史行 `contract_target_id` 为 NULL 时唯一约束不冲突（PG/SQLite 均允许多个 NULL）。
> 如需回填，可按 `period_id + dept_id + index_name` 关联 `biz_contract_target` 唯一匹配的行补齐。

### 1.2 `biz_score_review`

| 变更 | 定义 |
| --- | --- |
| 新增列 | `total_score NUMERIC(8, 2) NOT NULL DEFAULT 0`（总分） |
| 新增列 | `no_team_score NUMERIC(8, 2) NOT NULL DEFAULT 0`（不含团队管理指标得分） |

### 1.3 `biz_perf_summary`

| 变更 | 定义 |
| --- | --- |
| 新增列 | `org_score_range VARCHAR(20) NOT NULL DEFAULT ''` |
| 新增列 | `initial_rank INTEGER NULL`、`no_team_score NUMERIC(8,2) NOT NULL DEFAULT 0`、`no_team_rank INTEGER NULL` |
| 新增列 | `overall_avg_score NUMERIC(8,2) NOT NULL DEFAULT 0` |
| 新增列 | `emt_calibrated_score NUMERIC(8,4) NULL`、`coo_total_score NUMERIC(8,4) NULL` |
| 新增列 | `coo_final_score NUMERIC(8,2) NULL`、`coo_final_adjusted NUMERIC(8,4) NULL` |
| 新增列 | `org_calibrated_score NUMERIC(8,4) NULL`、`org_direct_score NUMERIC(8,4) NULL` |
| 新增列 | `pbc_adjust VARCHAR(2) NULL` |
| 新增列 | `goal_rank / team_rank / ai_rank / overall_avg_rank INTEGER NULL` |
| 新增列 | `coo_reviewer_id INTEGER NULL FK sys_user.id ON DELETE SET NULL`、`coo_reviewed_at TIMESTAMPTZ NULL` |
| 新增列 | `ceo_reviewer_id INTEGER NULL FK sys_user.id ON DELETE SET NULL`、`ceo_reviewed_at TIMESTAMPTZ NULL` |
| 放宽可空 | `performance_leveling / accelerated_score / coo_capped_score / final_score` 改为 NULL（表示口径未配置/未计算） |
| 备注列语义 | `status` 取值扩展：`not_evaluated / pending_evaluation / rule_missing / calculating / coo_reviewed / ceo_reviewed / calibrated / archived` |

### 1.4 新表 `biz_perf_summary_rule`

| 列 | 定义 |
| --- | --- |
| `period_id` | INTEGER NULL，FK `biz_period.id` ON DELETE CASCADE，唯一（NULL 表示全局默认，唯一性由应用层保证） |
| `contract_weight / goal_weight / team_weight / ai_weight` | NUMERIC(5,2) NULL |
| `leveling_mode` | VARCHAR(30) NOT NULL DEFAULT 'manual' |
| `acceleration_json / cap_json` | JSONB NULL |
| `pbc_json` | JSONB NULL |
| `coo_final_mode` | VARCHAR(30) NOT NULL DEFAULT 'manual' |
| `remark` | TEXT NULL |
| 基类列 | `ModelMixin + UserMixin`（uuid / is_deleted / created_time / updated_time / created_id / updated_id 等） |

### 1.5 `biz_data_demand`

| 变更 | 定义 |
| --- | --- |
| 新增列 | `applied_depts JSONB NULL DEFAULT '[]'`（`[{dept_id, dept_name}]`） |

## 2. 菜单与权限

- **未新增权限码**。新增接口复用现有权限：
  - `GET /perf/summary/rule` → `module_perf:review:query`
  - `PUT /perf/summary/rule` → `module_perf:review:recalculate`
  - `POST /perf/summary/coo-review` → `module_perf:review:calibrate`
  - `POST /perf/summary/ceo-review` → `module_perf:review:archive`
- 路由未新增 Router：`ReviewRouter` / `SummaryRouter` 已在 `app/api/v1/routers.py` 注册，仅在同一 controller 内新增端点，**无需改 routers.py**。
- 若后续要为「计算规则」单独做页面，需再申请权限码 `module_perf:summary:rule`（当前不必要）。

## 3. 翻译词条（`locales/langs/zh.json` + `en.json` 同步新增）

此次前端新增一个可见文案键：

```json
// zh.json
"module_perf": { "demand": { "appliedDepts": "涉及应用部门" } }
// en.json
"module_perf": { "demand": { "appliedDepts": "Applied Departments" } }
```

在合并前，页面会显示该键名而不是中文；请与分支合并时一并补齐。

## 4. 跨模块接口变更

| 变更 | 方向 | 说明 |
| --- | --- | --- |
| 评价域读取 `biz_contract_target.id` 作为稳定定位键 | 合约 → 评价 | **只读**；不建外键、不复制合约业务逻辑；合约目标删除不级联删除已发生评价 |
| `GET /perf/review/self-evaluation` 返回 `contract_target_id` / `cap_score` | 评价 → 前端 | 前端已按稳定 ID 提交 |
| `POST /perf/review/initial-review/approve` 入参 `scores[]` 支持 `contract_target_id` | 评价 → 前端 | `index_name` 作为旧客户端兜底 |
| 「不含团队管理指标得分」以指标类型关键词识别 | 评价内部 | 关键词：团队管理 / 团队建设 / 个人成长；若 M04/M05 调整指标类型枚举需同步 |
| 汇总「组织绩效赋分区间」按组织类型派生 | M02 → M08 | 依赖 `biz_dept_profile.dept_type` 的三值口径（经营体 / 非经营体-有战略指标 / 非经营体-无战略指标），见总体架构 §11.1 |

## 5. 种子与数据（集成分支/ETL）

1. 26H2 考核周期在开发库中不存在（`biz_period` 只有 `2026年度`、`26H1`，当前周期为 `26H1`）；
   考核启动前需新增 `26H2` 并设为 `is_current`。
2. 26H2 考核排期 13 行（XLSX·下半年经营合约考核工作排期）未落库；排期种子/导入由集成侧执行。
3. 历史自评行回填 `contract_target_id`（§1.1 备注）为可选步骤，未回填时按名称兜底仍可展示。

## 6. 已知问题 / 未解决问题

1. **跨部门互评问卷与业务实证不一致**：现有统一 4 维等级模板 vs. H1 三份部门专属问卷（维度 4–5 个、档位分值不同）。本轮未编造 19 个部门问卷，见 `docs/requirements/07-经营合约评价.md` §6。
2. **财务/团队管理指标独立录入入口缺失**（排期第 5/7 行），需业务确认角色与字段后实现。
3. **绩效拉平/加速/封顶/PBC/综合权重**无正式口径，已改为规则配置；未配置时汇总不产出派生系数（`rule_missing`）。
4. 前端汇总页尚未接入新增字段、规则配置与 COO/CEO 按钮（后端接口与类型已就绪，页面需配合 i18n 词条一起做）。
5. 数据合集「已逾期」状态仍为人工流转，未按截止时间派生。
