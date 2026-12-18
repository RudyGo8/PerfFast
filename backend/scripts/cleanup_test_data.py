"""专项清理开发库中的 E2E / 后端回归测试数据。

清理对象全部来自可核对的测试前缀，不按时间或部门猜测：

- `合约测试周期-T…` / `合约测试部门-T…`（backend/tests/test_contract_workflow.py）
- `DTEST…` 部门与 `回归-*` 战略（backend/tests/test_strategy_index_m03_m04.py）
- `库指标-T…`、`P26…指标-…`、`回归-指标-…`、`新增指标test`、`test1`
  （backend/tests/test_index_workflow_pg.py 等）
- `P62验收-…` 数据需求与排期（frontend/web/playwright/p62-operation.spec.ts）
- `P5.2验收…` / `签约验收指标-…` 合约（P5.2 验收与
  backend/tests/test_contract_workflow_business_pg.py）
- 上述对象产生的审批实例、节点、日志、任务、通知、outbox 事件

默认只读（dry-run）；`--execute` 才在单个事务中按外键依赖顺序删除。
Redis 只按键名精确匹配测试周期编码，不执行 FLUSHALL，不清理登录会话。

用法：
    cd backend && uv run python -m scripts.cleanup_test_data
    cd backend && uv run python -m scripts.cleanup_test_data --include-legacy
    cd backend && uv run python -m scripts.cleanup_test_data --execute
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter
from dataclasses import dataclass

from app.common.enums import EnvironmentEnum
from app.config.setting import settings
from redis.asyncio import Redis
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

TEST_PERIOD_NAME = "合约测试周期-%"
TEST_DEPT_NAME = "合约测试部门-%"
TEST_DEPT_CODE = "DTEST%"
TEST_DEMAND_PREFIX = "P62验收-%"
TEST_SCHEDULE_PHASE = "P62验收%"


@dataclass
class Batch:
    """一类待删除记录。delete_sql 使用 :ids 作为主键列表。"""

    label: str
    basis: str
    rows: list[tuple[int, str]]
    delete_sql: str

    @property
    def ids(self) -> list[int]:
        return [row[0] for row in self.rows]


@dataclass
class Plan:
    batches: list[Batch]
    period_ids: list[int]
    dept_ids: list[int]
    contract_ids: list[int]
    change_ids: list[int]
    library_ids: list[int]
    summary_ids: list[int]
    legacy_dept_ids: list[int]
    legacy_dept_rows: list[tuple[int, str]]
    legacy_profile_rows: list[tuple[int, str]]
    period_codes: list[str]

    @property
    def total(self) -> int:
        return sum(len(batch.rows) for batch in self.batches)

    @property
    def all_dept_ids(self) -> list[int]:
        return self.dept_ids + self.legacy_dept_ids


async def _fetch(
    conn: AsyncConnection, sql: str, **params: object
) -> list[tuple[int, str]]:
    """执行只读查询，返回 (主键, 展示文本)。空列表由 SQLAlchemy 展开为 IN (NULL)。"""
    stmt = text(sql)
    for name, value in params.items():
        if isinstance(value, list):
            stmt = stmt.bindparams(bindparam(name, expanding=True))
    result = await conn.execute(stmt, params)
    return [(int(row[0]), str(row[1] or "")) for row in result]


async def _delete(conn: AsyncConnection, sql: str, ids: list[int]) -> int:
    if not ids:
        return 0
    stmt = text(sql).bindparams(bindparam("ids", expanding=True))
    result = await conn.execute(stmt, {"ids": ids})
    return int(result.rowcount or 0)


async def _scalar(conn: AsyncConnection, sql: str, ids: list[int] | None = None) -> int:
    stmt = text(sql)
    if ids is None:
        result = await conn.execute(stmt)
    elif ids:
        stmt = stmt.bindparams(bindparam("ids", expanding=True))
        result = await conn.execute(stmt, {"ids": ids})
    else:
        result = await conn.execute(text(sql.replace("id NOT IN :ids", "true")))
    return int(result.scalar() or 0)


async def build_plan(conn: AsyncConnection, *, include_legacy: bool) -> Plan:
    period_rows = await _fetch(
        conn,
        f"SELECT id, period_code || ' / ' || name FROM biz_period WHERE name LIKE '{TEST_PERIOD_NAME}' ORDER BY id",
    )
    dept_rows = await _fetch(
        conn,
        f"SELECT id, name || ' / ' || code FROM sys_dept WHERE name LIKE '{TEST_DEPT_NAME}' OR code LIKE '{TEST_DEPT_CODE}' ORDER BY id",
    )
    period_ids = [row[0] for row in period_rows]
    dept_ids = [row[0] for row in dept_rows]

    contract_rows = await _fetch(
        conn,
        """
        SELECT id, dept_name || ' / ' || approval_status || ' / ' || sign_status
        FROM biz_contract
        WHERE period_id IN :period_ids
           OR dept_id IN :dept_ids
           OR id IN (SELECT contract_id FROM biz_contract_approval WHERE comment LIKE 'P5.2验收%')
           OR id IN (SELECT contract_id FROM biz_contract_target WHERE index_name LIKE '签约验收指标-%')
        ORDER BY id
        """,
        period_ids=period_ids,
        dept_ids=dept_ids,
    )
    contract_ids = [row[0] for row in contract_rows]

    demand_rows = await _fetch(
        conn,
        f"SELECT id, demand_content FROM biz_data_demand WHERE demand_content LIKE '{TEST_DEMAND_PREFIX}' ORDER BY id",
    )
    demand_ids = [row[0] for row in demand_rows]

    schedule_rows = await _fetch(
        conn,
        f"SELECT id, phase || ' / ' || task_name FROM biz_schedule WHERE phase LIKE '{TEST_SCHEDULE_PHASE}' OR task_name LIKE '{TEST_DEMAND_PREFIX}' ORDER BY id",
    )

    summary_rows = await _fetch(
        conn,
        "SELECT id, dept_name || ' / ' || status FROM biz_perf_summary WHERE period_id IN :period_ids OR dept_id IN :dept_ids ORDER BY id",
        period_ids=period_ids,
        dept_ids=dept_ids,
    )
    summary_ids = [row[0] for row in summary_rows]

    strategy_rows = await _fetch(
        conn,
        """
        SELECT id, name FROM biz_strategy
        WHERE name LIKE '战略-T%' OR name LIKE '回归-战略-%' OR name LIKE '驾驶舱接口测试%'
        ORDER BY id
        """,
    )
    strategy_ids = [row[0] for row in strategy_rows]
    l1_rows = await _fetch(
        conn,
        "SELECT id, name FROM biz_strategy_l1 WHERE strategy_id IN :ids ORDER BY id",
        ids=strategy_ids,
    )
    l1_ids = [row[0] for row in l1_rows]
    l2_rows = await _fetch(
        conn,
        "SELECT id, name FROM biz_strategy_l2 WHERE level1_id IN :ids ORDER BY id",
        ids=l1_ids,
    )
    l2_ids = [row[0] for row in l2_rows]
    tracking_rows = await _fetch(
        conn,
        "SELECT id, period || ' / ' || coalesce(dept_name, '') FROM biz_strategy_l1_tracking WHERE strategy_l1_id IN :ids ORDER BY id",
        ids=l1_ids,
    )
    tracking_ids = [row[0] for row in tracking_rows]
    revision_rows = await _fetch(
        conn,
        "SELECT id, revision::text FROM biz_strategy_tracking_revision WHERE tracking_id IN :ids ORDER BY id",
        ids=tracking_ids,
    )
    map_rows = await _fetch(
        conn,
        "SELECT id, dept_id::text || ' / ' || relation FROM biz_strategy_l2_dept_map WHERE strategy_l2_id IN :ids ORDER BY id",
        ids=l2_ids,
    )

    library_rows = await _fetch(
        conn,
        """
        SELECT id, name FROM biz_index_library
        WHERE name LIKE '库指标-T%' OR name LIKE 'P26%指标-%' OR name LIKE '回归-指标-%'
           OR name LIKE 'API测试指标%' OR name LIKE 'ZZFLOW%'
           OR name IN ('新增指标test', 'PG并发收录候选', 'test1')
        ORDER BY id
        """,
    )
    library_ids = [row[0] for row in library_rows]
    library_version_rows = await _fetch(
        conn,
        "SELECT id, version::text || ' / ' || change_type FROM biz_index_library_version WHERE index_id IN :ids ORDER BY id",
        ids=library_ids,
    )
    library_dept_rows = await _fetch(
        conn,
        "SELECT id, dept_id::text FROM biz_index_library_dept WHERE index_id IN :ids ORDER BY id",
        ids=library_ids,
    )
    change_rows = await _fetch(
        conn,
        """
        SELECT id, change_no || ' / ' || index_name FROM biz_index_change
        WHERE index_name LIKE 'API测试指标%' OR index_name LIKE 'P26%指标-%'
           OR index_name LIKE '回归-指标-%' OR index_name LIKE 'ZZFLOW%'
           OR index_name IN ('新增指标test', 'PG并发收录候选', 'test1')
        ORDER BY id
        """,
    )
    change_ids = [row[0] for row in change_rows]

    instance_rows = await _fetch(
        conn,
        """
        SELECT id, biz_type || ':' || biz_id || ' / ' || biz_title
        FROM biz_approval_instance
        WHERE (biz_type = 'contract' AND biz_id IN :contract_ids)
           OR (biz_type = 'index_change' AND (biz_id IN :change_ids OR biz_title LIKE '%ZZFLOW%'))
        ORDER BY id
        """,
        contract_ids=contract_ids,
        change_ids=change_ids,
    )
    instance_ids = [row[0] for row in instance_rows]
    # aggregate_id 是 varchar，空列表会被 SQLAlchemy 推断成 integer；无实例时直接跳过。
    outbox_rows = (
        await _fetch(
            conn,
            "SELECT id, aggregate_id || ' / ' || event_type FROM biz_workflow_outbox WHERE aggregate_type = 'instance' AND aggregate_id IN :ids ORDER BY id",
            ids=[str(instance_id) for instance_id in instance_ids],
        )
        if instance_ids
        else []
    )
    outbox_ids = [row[0] for row in outbox_rows]
    notification_rows = await _fetch(
        conn,
        "SELECT outbox_id, recipient_id::text FROM biz_workflow_notification WHERE outbox_id IN :ids ORDER BY outbox_id, recipient_id",
        ids=outbox_ids,
    )
    log_rows = await _fetch(
        conn,
        "SELECT id, node_code || ' / ' || action FROM biz_approval_log WHERE instance_id IN :ids ORDER BY id",
        ids=instance_ids,
    )
    task_rows = await _fetch(
        conn,
        "SELECT id, candidate_key || ' / ' || status FROM biz_workflow_task WHERE instance_id IN :ids ORDER BY id",
        ids=instance_ids,
    )
    node_rows = await _fetch(
        conn,
        "SELECT id, node_code || ' / ' || status FROM biz_approval_node WHERE instance_id IN :ids ORDER BY id",
        ids=instance_ids,
    )

    contract_approval_rows = await _fetch(
        conn,
        "SELECT id, node || ' / ' || action FROM biz_contract_approval WHERE contract_id IN :ids ORDER BY id",
        ids=contract_ids,
    )
    contract_version_rows = await _fetch(
        conn,
        "SELECT id, version_no::text || ' / ' || version_type FROM biz_contract_version WHERE contract_id IN :ids ORDER BY id",
        ids=contract_ids,
    )
    contract_tracking_rows = await _fetch(
        conn,
        "SELECT id, quarter || ' / ' || status FROM biz_contract_tracking WHERE contract_id IN :ids ORDER BY id",
        ids=contract_ids,
    )
    contract_target_rows = await _fetch(
        conn,
        "SELECT id, index_name FROM biz_contract_target WHERE contract_id IN :ids ORDER BY id",
        ids=contract_ids,
    )

    demand_index_rows = await _fetch(
        conn,
        "SELECT id, index_name FROM biz_data_demand_index WHERE demand_id IN :ids ORDER BY id",
        ids=demand_ids,
    )
    demand_dept_rows = await _fetch(
        conn,
        "SELECT id, dept_id::text FROM biz_data_demand_dept WHERE demand_id IN :ids ORDER BY id",
        ids=demand_ids,
    )
    snapshot_rows = await _fetch(
        conn,
        "SELECT id, kind || ' / ' || version::text FROM biz_perf_summary_snapshot WHERE summary_id IN :ids ORDER BY id",
        ids=summary_ids,
    )

    legacy_dept_rows = await _fetch(
        conn,
        "SELECT id, name || ' / ' || code FROM sys_dept WHERE name IN ('测试部门-API验证', 'E2E测试部门') AND is_deleted = true ORDER BY id",
    )
    legacy_dept_ids = [row[0] for row in legacy_dept_rows]
    legacy_profile_rows = await _fetch(
        conn,
        "SELECT id, dept_id::text || ' / ' || dept_type FROM biz_dept_profile WHERE dept_id IN :ids ORDER BY id",
        ids=legacy_dept_ids,
    )
    profile_rows = await _fetch(
        conn,
        "SELECT id, dept_id::text || ' / ' || dept_type FROM biz_dept_profile WHERE dept_id IN :ids ORDER BY id",
        ids=dept_ids,
    )

    batches = [
        Batch(
            "工作流通知",
            "测试审批实例 outbox 事件的通知",
            notification_rows,
            "DELETE FROM biz_workflow_notification WHERE outbox_id IN :ids",
        ),
        Batch(
            "工作流 Outbox",
            "测试审批实例产生的事件",
            outbox_rows,
            "DELETE FROM biz_workflow_outbox WHERE id IN :ids",
        ),
        Batch(
            "审批日志",
            "测试审批实例的操作日志",
            log_rows,
            "DELETE FROM biz_approval_log WHERE id IN :ids",
        ),
        Batch(
            "工作流任务",
            "测试审批实例的任务",
            task_rows,
            "DELETE FROM biz_workflow_task WHERE id IN :ids",
        ),
        Batch(
            "审批节点",
            "测试审批实例的节点",
            node_rows,
            "DELETE FROM biz_approval_node WHERE id IN :ids",
        ),
        Batch(
            "审批实例",
            "归属测试合约 / 指标申请 / ZZFLOW 遗留实例",
            instance_rows,
            "DELETE FROM biz_approval_instance WHERE id IN :ids",
        ),
        Batch(
            "合约审批记录",
            "测试合约的审批流水",
            contract_approval_rows,
            "DELETE FROM biz_contract_approval WHERE id IN :ids",
        ),
        Batch(
            "合约版本",
            "测试合约的冻结版本",
            contract_version_rows,
            "DELETE FROM biz_contract_version WHERE id IN :ids",
        ),
        Batch(
            "合约跟踪",
            "测试合约的季度监控",
            contract_tracking_rows,
            "DELETE FROM biz_contract_tracking WHERE id IN :ids",
        ),
        Batch(
            "合约目标",
            "测试合约的目标明细",
            contract_target_rows,
            "DELETE FROM biz_contract_target WHERE id IN :ids",
        ),
        Batch(
            "经营合约",
            "测试周期/测试部门/P5.2 验收合约",
            contract_rows,
            "DELETE FROM biz_contract WHERE id IN :ids",
        ),
        Batch(
            "数据需求指标",
            "P62 验收需求的指标引用",
            demand_index_rows,
            "DELETE FROM biz_data_demand_index WHERE id IN :ids",
        ),
        Batch(
            "数据需求部门",
            "P62 验收需求的部门引用",
            demand_dept_rows,
            "DELETE FROM biz_data_demand_dept WHERE id IN :ids",
        ),
        Batch(
            "数据需求",
            "P62 验收数据需求",
            demand_rows,
            "DELETE FROM biz_data_demand WHERE id IN :ids",
        ),
        Batch(
            "考核排期",
            "P62 验收排期任务",
            schedule_rows,
            "DELETE FROM biz_schedule WHERE id IN :ids",
        ),
        Batch(
            "绩效汇总快照",
            "测试部门的汇总快照",
            snapshot_rows,
            "DELETE FROM biz_perf_summary_snapshot WHERE id IN :ids",
        ),
        Batch(
            "绩效汇总",
            "测试部门/测试周期的汇总行",
            summary_rows,
            "DELETE FROM biz_perf_summary WHERE id IN :ids",
        ),
        Batch(
            "战略跟踪版本",
            "测试战略跟踪的历史版本",
            revision_rows,
            "DELETE FROM biz_strategy_tracking_revision WHERE id IN :ids",
        ),
        Batch(
            "战略跟踪",
            "测试战略的季度监控",
            tracking_rows,
            "DELETE FROM biz_strategy_l1_tracking WHERE id IN :ids",
        ),
        Batch(
            "战略部门映射",
            "测试二级策略的部门映射",
            map_rows,
            "DELETE FROM biz_strategy_l2_dept_map WHERE id IN :ids",
        ),
        Batch(
            "二级策略",
            "测试战略的二级策略",
            l2_rows,
            "DELETE FROM biz_strategy_l2 WHERE id IN :ids",
        ),
        Batch(
            "一级策略",
            "测试战略的一级策略",
            l1_rows,
            "DELETE FROM biz_strategy_l1 WHERE id IN :ids",
        ),
        Batch(
            "战略主题",
            "测试战略主题",
            strategy_rows,
            "DELETE FROM biz_strategy WHERE id IN :ids",
        ),
        Batch(
            "指标库版本",
            "测试指标库的版本快照",
            library_version_rows,
            "DELETE FROM biz_index_library_version WHERE id IN :ids",
        ),
        Batch(
            "指标库部门",
            "测试指标库的推荐部门",
            library_dept_rows,
            "DELETE FROM biz_index_library_dept WHERE id IN :ids",
        ),
        Batch(
            "指标申请",
            "API/P26/回归/test 指标申请单",
            change_rows,
            "DELETE FROM biz_index_change WHERE id IN :ids",
        ),
        Batch(
            "指标库",
            "库指标-T / P26 / 回归 / test 指标",
            library_rows,
            "DELETE FROM biz_index_library WHERE id IN :ids",
        ),
        Batch(
            "部门属性",
            "测试部门的业务画像",
            profile_rows,
            "DELETE FROM biz_dept_profile WHERE id IN :ids",
        ),
        Batch(
            "部门",
            "合约测试部门 / DTEST 回归部门",
            dept_rows,
            "DELETE FROM sys_dept WHERE id IN :ids",
        ),
        Batch(
            "考核周期",
            "合约测试周期-T…",
            period_rows,
            "DELETE FROM biz_period WHERE id IN :ids",
        ),
    ]
    if include_legacy:
        batches[27:27] = [
            Batch(
                "遗留部门属性",
                "2026-10-27 软删除测试部门的业务画像",
                legacy_profile_rows,
                "DELETE FROM biz_dept_profile WHERE id IN :ids",
            ),
            Batch(
                "遗留部门",
                "2026-10-27 软删除测试部门",
                legacy_dept_rows,
                "DELETE FROM sys_dept WHERE id IN :ids",
            ),
        ]

    return Plan(
        batches=batches,
        period_ids=period_ids,
        dept_ids=dept_ids,
        contract_ids=contract_ids,
        change_ids=change_ids,
        library_ids=library_ids,
        summary_ids=summary_ids,
        legacy_dept_ids=legacy_dept_ids if include_legacy else [],
        legacy_dept_rows=legacy_dept_rows,
        legacy_profile_rows=legacy_profile_rows,
        period_codes=[row[1].split(" / ")[0] for row in period_rows],
    )


def protected_checks(plan: Plan) -> list[tuple[str, str, list[int] | None]]:
    dept_ids = plan.all_dept_ids
    return [
        (
            "正式考核周期",
            "SELECT count(*) FROM biz_period WHERE id NOT IN :ids",
            plan.period_ids,
        ),
        ("正式部门", "SELECT count(*) FROM sys_dept WHERE id NOT IN :ids", dept_ids),
        (
            "正式经营合约",
            "SELECT count(*) FROM biz_contract WHERE id NOT IN :ids",
            plan.contract_ids,
        ),
        (
            "正式指标库",
            "SELECT count(*) FROM biz_index_library WHERE id NOT IN :ids",
            plan.library_ids,
        ),
        (
            "正式绩效汇总",
            "SELECT count(*) FROM biz_perf_summary WHERE id NOT IN :ids",
            plan.summary_ids,
        ),
        ("工作流定义", "SELECT count(*) FROM biz_workflow_definition", None),
        ("工作流版本", "SELECT count(*) FROM biz_workflow_version", None),
        ("角色", "SELECT count(*) FROM sys_role", None),
        ("菜单", "SELECT count(*) FROM sys_menu", None),
        ("角色菜单授权", "SELECT count(*) FROM sys_role_menus", None),
        ("用户", "SELECT count(*) FROM sys_user", None),
    ]


async def protected_counts(conn: AsyncConnection, plan: Plan) -> dict[str, int]:
    return {
        label: await _scalar(conn, sql, ids)
        for label, sql, ids in protected_checks(plan)
    }


def print_plan(plan: Plan, *, execute: bool, include_legacy: bool) -> None:
    print(
        f"数据库: {settings.DATABASE_TYPE} {settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}"
    )
    print(f"环境: {settings.ENVIRONMENT.value}")
    print(f"模式: {'EXECUTE' if execute else 'DRY-RUN'}")
    print("-" * 100)
    for index, batch in enumerate(plan.batches, start=1):
        print(
            f"[{index:02d}] {batch.label:<10} {len(batch.rows):>4} 条    依据: {batch.basis}"
        )
        for row_id, label in batch.rows[:5]:
            print(f"       - {row_id}: {label}")
        if len(batch.rows) > 5:
            print(f"       ... 其余 {len(batch.rows) - 5} 条")
    print("-" * 100)
    print(f"合计待删除: {plan.total} 行 / {len(plan.batches)} 类")
    if not include_legacy and plan.legacy_dept_rows:
        print(
            f"可选未选中: 历史软删除测试部门 {len(plan.legacy_dept_rows)} 个、部门属性 {len(plan.legacy_profile_rows)} 行（加 --include-legacy 清理）"
        )


async def redis_report(*, execute: bool, period_codes: list[str]) -> None:
    """只按测试周期编码扫描键名；不碰登录会话，不执行 FLUSHALL。"""
    client = Redis.from_url(settings.REDIS_URI, decode_responses=True)
    try:
        keys = [key async for key in client.scan_iter(count=500)]
        prefixes = Counter(key.split(":", 1)[0] for key in keys)
        print(
            f"Redis db={settings.REDIS_DB_NAME}: {len(keys)} 键，前缀 {dict(prefixes)}"
        )
        matched = set()
        for code in period_codes:
            async for key in client.scan_iter(match=f"*{code}*", count=500):
                if not key.startswith(
                    ("user_session:", "access_token:", "refresh_token:")
                ):
                    matched.add(key)
        if not matched:
            print("Redis: 未发现测试数据缓存键，未删除任何键（禁止 FLUSHALL）。")
            return
        print(f"Redis: 命中 {len(matched)} 个测试周期相关键: {sorted(matched)[:10]}")
        if execute:
            await client.delete(*matched)
            print(f"Redis: 已删除 {len(matched)} 个键。")
    finally:
        await client.aclose()


async def run(args: argparse.Namespace) -> int:
    if settings.DATABASE_TYPE != "postgres":
        raise SystemExit("本脚本只支持 PostgreSQL。")
    if settings.ENVIRONMENT == EnvironmentEnum.PROD:
        raise SystemExit("拒绝在生产环境执行测试数据清理。")

    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with engine.connect() as conn:
            plan = await build_plan(conn, include_legacy=args.include_legacy)
            before = await protected_counts(conn, plan)

        mode = "EXECUTE" if args.execute else "DRY-RUN"
        print(f"PerfFast 测试数据专项清理 ({mode})")
        print_plan(plan, execute=args.execute, include_legacy=args.include_legacy)
        print("保护数据（清理前）:")
        for label, count in before.items():
            print(f"  - {label}: {count}")

        if not args.execute:
            await redis_report(execute=False, period_codes=plan.period_codes)
            print("\n干跑结束：未修改数据库、未删除 Redis 键。")
            return 0

        if plan.total == 0:
            print("没有待清理数据。")
            await redis_report(execute=False, period_codes=plan.period_codes)
            return 0

        if not args.yes:
            if not sys.stdin.isatty():
                raise SystemExit("非交互环境执行需要显式加 --yes。")
            answer = input("\n确认删除以上数据？输入 DELETE 继续：")
            if answer != "DELETE":
                raise SystemExit("已取消。")

        async with engine.begin() as conn:
            deleted: dict[str, int] = {}
            for batch in plan.batches:
                deleted[batch.label] = await _delete(conn, batch.delete_sql, batch.ids)

            after = await protected_counts(conn, plan)
            changed = {
                label: (before[label], after[label])
                for label in before
                if before[label] != after[label]
            }
            if changed:
                raise RuntimeError(f"保护数据计数发生变化，事务回滚: {changed}")

            remaining = await build_plan(conn, include_legacy=args.include_legacy)
            leftover = [
                (batch.label, len(batch.rows))
                for batch in remaining.batches
                if batch.rows
            ]
            if leftover:
                raise RuntimeError(f"清理后仍有测试数据，事务回滚: {leftover}")

        print("\n删除结果（事务已提交）:")
        for label, count in deleted.items():
            print(f"  - {label}: {count} 行")
        print("保护数据（清理后）:")
        for label, count in after.items():
            print(f"  - {label}: {count}")
        print("复检: 测试数据候选均为 0，保护数据计数未变化。")
        await redis_report(execute=True, period_codes=plan.period_codes)
        return 0
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="清理开发库中的 E2E / 后端回归测试数据"
    )
    parser.add_argument("--dry-run", action="store_true", help="只读扫描（默认行为）")
    parser.add_argument("--execute", action="store_true", help="在单个事务中执行删除")
    parser.add_argument(
        "--yes", action="store_true", help="配合 --execute 跳过交互确认"
    )
    parser.add_argument(
        "--include-legacy",
        action="store_true",
        help="同时清理 2026-10-27 遗留的软删除测试部门",
    )
    args = parser.parse_args()
    if args.dry_run and args.execute:
        parser.error("--dry-run 与 --execute 不能同时使用")
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
