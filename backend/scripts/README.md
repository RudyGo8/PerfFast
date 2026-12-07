# backend/scripts

妙搭 → PerfFast 一次性 ETL。脚本只读写**既有表**，不建表、不改列；默认 `--dry-run`，
`--apply` 才写库。所有脚本按业务键幂等（`uuid` 或自然键），可重复执行。

## 前置条件

- 本地 Postgres 容器 `perf-fast-dev-postgres`（宿主机 `5436`，`postgres/123456`）；后端依赖用
  `uv sync --extra postgres` 安装。
- 命令都在 `backend/` 下执行：`uv run python -m scripts.<脚本>`。
- 目标库 schema 必须是**已有结构**。隔离测试库推荐从 dev 库直接复制 DDL（不要对 `perf_fast` 跑 alembic）：

  ```bash
  docker exec perf-fast-dev-postgres pg_dump -U postgres -d perf_fast --schema-only --no-owner --no-privileges > /tmp/perf_fast_schema.sql
  docker exec perf-fast-dev-postgres psql -U postgres -c "create database perf_fast_etl"
  docker exec -i perf-fast-dev-postgres psql -U postgres -d perf_fast_etl -v ON_ERROR_STOP=1 < /tmp/perf_fast_schema.sql
  docker exec perf-fast-dev-postgres psql -U postgres -d perf_fast_etl -c "insert into alembic_version values ('aba588067bf6')"
  ```

- 源库是**镜像库** `audit_miaoda_src`（29 张表，1192 行），由 `/tmp/audit/miaoda/data/*.jsonl`
  按同目录 `columns.json` 的类型/可空性重建（JSONL 一行一个对象；`uuid`/`jsonb`/数组列按
  columns.json 的 `udt_name` 建表后用 `COPY ... FROM STDIN` 导入），并用 `constraints.json` /
  `indexes.json` 补主键、唯一键与索引。校验口径：

  ```sql
  -- 29 张表、合计 1192 行
  select count(*) from information_schema.tables where table_schema='public';
  ```

  已有镜像不要删改；P1 也可直接从 `/tmp/audit/miaoda/data` 读 JSONL。

## 执行顺序

**P1 必须最先执行**（它建部门、人员、角色和当前考核周期 `26H1`）。P2 之间按依赖排序：

| 顺序 | 脚本 | 依赖 / 写入 |
| --- | --- | --- |
| 1 | `etl_p1_org` | 无。→ `sys_dept` / `biz_dept_profile` / `biz_feishu_dept` / `sys_user` / `sys_user_roles` / `biz_user_role_dept` / `biz_field_permission` / `biz_editor_auth` / `biz_period` / `biz_schedule`，并补齐 8 个业务 `sys_role` |
| 2 | `etl_p2_contract` | 依赖部门、部门属性、周期。→ `biz_contract` / `biz_contract_target`（从 `targets_detail` JSONB 重建）/ `biz_contract_approval` |
| 3 | `etl_p2_strategy` | 依赖 `sys_user`。→ `biz_strategy` / `biz_strategy_l1` / `biz_strategy_l2` / `biz_strategy_l1_tracking` |
| 4 | `etl_p2_review` | 依赖部门、周期、用户。→ `biz_self_eval` / `biz_score_review` / `biz_cross_review` / `biz_presentation_score` / `biz_perf_summary` |
| 5 | `etl_p2_index` | 依赖部门、用户。→ `biz_index_library` / `biz_index_library_dept` / `biz_index_change` |
| 6 | `etl_p2_audit_demand` | 依赖用户、部门、周期。→ `biz_audit_log` / `biz_data_demand` |

**顺序陷阱**：`etl_p2_review` 先跑会把 `26H1` 建成 `status=1, is_current=false`，P1 再跑只会跳过，
全库没有当前周期。P1 现在会检测「无当前周期」并把目标周期扶正，`etl_p2_review --apply` 也会在
没有当前周期时直接报错退出；但正确做法仍是**先 P1**。

## 命令

```bash
cd backend
TARGET="postgresql+asyncpg://postgres:123456@127.0.0.1:5436/perf_fast_etl"

# 1. 组织/人员/角色/权限/周期（JSONL 默认目录已改为 /tmp/audit/miaoda/data）
uv run python -m scripts.etl_p1_org --apply --data-dir /tmp/audit/miaoda/data --target-url "$TARGET"

# 2-6. 均默认读取 audit_miaoda_src（5436），目标库由 --target-url 指定
uv run python -m scripts.etl_p2_contract      --apply --target-url "$TARGET"
uv run python -m scripts.etl_p2_strategy      --apply --target-url "$TARGET"
uv run python -m scripts.etl_p2_review        --apply --target-url "$TARGET"
uv run python -m scripts.etl_p2_index         --apply --target-url "$TARGET"
uv run python -m scripts.etl_p2_audit_demand  --apply --target-url "$TARGET"
```

- 目标库覆盖：`--target-url`，或环境变量 `PERFFAST_TARGET_URL`；都不传时沿用
  `app.config.settings`（`env/.env.dev`）。
- 源库覆盖：P2 用 `--source-url` / `--source-dsn`，或 `MIAODA_SOURCE_URL` / `MIAODA_SOURCE_DSN`；
  P1 用 `--data-dir` / `MIAODA_DATA_DIR`。
- 测试/演示数据**默认排除**；仅测试库可加 `--include-demo`（P2 review / index / audit_demand）。
- 异常明细写各脚本同目录的 `etl_*.errors.log`（根 `.gitignore` 的 `*.log` 已覆盖，勿提交）；
  出现真实异常时脚本以非 0 退出。

## 口径与排除项

- 部门编码由源部门 `uuid` 派生：`D-<uuid>`（旧实现按行号 `D001…`，导出顺序变化会换键）。
- 源 `_created_at` / `_updated_at` 写入目标 `created_time` / `updated_time`（审计日志的源时间落
  `operated_time`；`created_time` 是 ETL 入库时间）。
- 默认排除：测试账号 `验收助手`（`1861259123509369`，1 用户 + 2 条 user_roles）、
  `cross_reviews` 中 2 条演示行、`perf_summary.special_note='测试校准E2E'` 的 1 行、
  `audit_logs` 的 28 条 `switch_test_identity`。
- 不迁移：`targets`（2 行均为孤儿，真实目标在 `contracts.targets_detail`）、
  `user_departments`（36 行冗余）、`pending_index_library`（0 行）、`system_config`（配置语义已改由
  `biz_period` / 角色成员表达）、`editor_authorizations`（唯一授权指向非 `ou_` 测试身份，预期 0 行）、
  AI 三表（当前目标 schema 无对应表）与 `quarterly_tracking`（0 行，无目标表）。

## 空库验收基线

在从 `perf_fast` 复制 schema 的干净库上，按上述顺序执行一遍后应为：

| 目标表 | 行数 | 目标表 | 行数 |
| --- | ---: | --- | ---: |
| `sys_dept` | 32 | `biz_dept_profile` | 32 |
| `biz_feishu_dept` | 280 | `sys_user` | 45 |
| `sys_user_roles` | 59 | `biz_user_role_dept` | 91 |
| `biz_field_permission` | 180 | `biz_editor_auth` | 0 |
| `biz_period` | 2 | `biz_schedule` | 13 |
| `biz_contract` | 2 | `biz_contract_target` | 12 |
| `biz_contract_approval` | 0 | `biz_strategy` | 10 |
| `biz_strategy_l1` | 35 | `biz_strategy_l2` | 112 |
| `biz_strategy_l1_tracking` | 25 | `biz_self_eval` | 2 |
| `biz_score_review` | 1 | `biz_cross_review` | 0 |
| `biz_presentation_score` | 0 | `biz_perf_summary` | 29 |
| `biz_index_library` | 161 | `biz_index_library_dept` | 250 |
| `biz_index_change` | 2 | `biz_audit_log` | 29 |
| `biz_data_demand` | 12 | `sys_role` | 8 |

`--include-demo` 会把 `biz_cross_review` 提到 2、`biz_perf_summary` 提到 30、`biz_audit_log` 提到 57。
第二次执行所有表 `新增` 应为 0（review 的 upsert 只会同值更新），`uuid` 集合与 md5 指纹不变。

## V5 指标库导入（业务 Excel）

`docs/business/经营合约指标库 v5.xlsx` 是业务确认的指标库定稿（39 条）。内部发布时
`publish-test.sh` 将定稿字段封装进镜像，服务启动自动迁移存量库或初始化空库。
源码安装默认不带公司指标数据。需要手动导入时，可用 `import_index_v5`：

```bash
cd backend
uv run python -m scripts.import_index_v5 --dry-run
uv run python -m scripts.import_index_v5 --apply
```

- 39 条成为唯一有效指标，其余旧指标**逻辑删除**；名称命中的旧行原地更新（保留主键/uuid）。
- 编号直接落 Excel 的 R01 规则（B/F/T + 3 位流水），审批新增沿用同一规则。
- Excel 无分类列，按类型映射：业务→通用业务、财务→财务经营、团队→团队建设。
- 缺的 3 个一级部门（交付计划履约中心 / 国内自行车运营中心 / 战略采购中心）自动补 `sys_dept` + `biz_dept_profile`。
- 历史使用频次不落库，页面按已签约经营合约实时统计；重复执行结果不变。

## 标准业务流程初始化

`seed_workflows` 在发布激活时由 `docker/activate.sh` 自动执行，也可手工运行。
它只补缺失的定义与已发布版本，不修改已有已发布流程：

```bash
cd backend
uv run python -m scripts.seed_workflows --dry-run
uv run python -m scripts.seed_workflows --apply
uv run python -m scripts.verify_workflows           # 只读校验，失败返回非 0
```

- 六个定义：`contract_approval`、`index_create/update/delete/inclusion`、`review_initial`。
- 指定审批人/抄送人按稳定用户名在目标库解析，缺失时整体阻断且不写库。
- 已有已发布版本一律跳过；只有草稿/归档时追加下一个版本并发布，草稿保留。
- 校验覆盖：定义启用、发布版本、文档校验、USER/ROLE/PERIOD_ROLE 处理人可解析。
- `--dry-run` 只读检查现有已发布版本及待补齐的模板。`--apply` 在提交前校验同一事务中的流程数据，失败时回滚本次流程写入。
