# backend/scripts

P1 试迁移：部门 / 人员 / 角色 / 字段权限 / 编制授权 / 周期排期，源数据只读，目标只写既有表。

```bash
cd backend && uv run python -m scripts.etl_p1_org --dry-run   # 默认，只统计不写库
cd backend && uv run python -m scripts.etl_p1_org --apply     # 写库；幂等，可重复执行
```

源数据默认 `/tmp/miaoda-audit/data`（`--data-dir` 改）；目标库读 `env/.env.dev`；异常明细写 `scripts/etl_p1_org.errors.log`（根 `.gitignore` 的 `*.log` 已覆盖，勿提交）。

P2 合约迁移：直读源库 `miaoda_perf.contracts`，`targets_detail` JSONB 逐行重建 `biz_contract_target`（旧 `targets` 表两行均为孤儿，不读取不迁移）。

```bash
cd backend && uv run python -m scripts.etl_p2_contract --dry-run   # 默认，只统计不写库
cd backend && uv run python -m scripts.etl_p2_contract --apply     # 写库；按源 UUID 幂等，可重复执行
```

默认源库 `postgresql+asyncpg://postgres:postgres@127.0.0.1:5435/miaoda_perf`（`--source-url` 改）；异常明细写 `scripts/etl_p2_contract.errors.log`。
