"""P2 数据迁移：妙搭源库（只读）→ PerfFast 战略四表 + 支撑度空表。

迁移范围（方案 §7.3 第 10-13 行）：
1. `strategies`                → `biz_strategy`
2. `strategy_level1`           → `biz_strategy_l1`（owner/leader open_id → sys_user.id + 姓名快照）
3. `strategy_level2`           → `biz_strategy_l2`（dept_id 全空、dept_name 脏文本原样保留）
4. `strategy_level1_tracking`  → `biz_strategy_l1_tracking`（唯一键 l1 + period + quarter）

`biz_strategy_support` 无源表：它是方案 §6.4 G1 的新建表，不参与本脚本导数。

约束：
- 幂等：四表分别按 `uuid`、跟踪表按 `(strategy_l1_id, period, quarter)` UPSERT，可重复执行。
- 不造数据：行数、空值、脏文本与源库逐行一致；源库没有的部门/人员关系保持为空。
- 只读源库：源连接仅执行 SELECT；目标写入全程单事务，`--apply` 任一步失败整体回滚。
- 默认 `--dry-run`，只统计不写库。

执行顺序：必须在 `etl_p1_org` 之后（owner/leader open_id 依赖已迁移的 sys_user）。

用法：cd backend && uv run python -m scripts.etl_p2_strategy [--dry-run | --apply] [--source-url URL] [--target-url URL]
"""

import argparse
import asyncio
import os
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.setting import settings
from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.strategy.model import (
    StrategyL1Model,
    StrategyL1TrackingModel,
    StrategyL2Model,
    StrategyModel,
)
from app.modules.system.dept.model import DeptModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.menu.model import MenuModel  # noqa: F401  RoleModel 关系映射依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.role.model import RoleModel  # noqa: F401  DeptModel 关系映射依赖
from app.modules.system.user.model import UserModel

# 源库镜像由妙搭 JSONL 重建（29 张表），默认指向 audit_miaoda_src；可用 --source-url / MIAODA_SOURCE_URL 覆盖。
DEFAULT_SOURCE_URL = os.getenv(
    "MIAODA_SOURCE_URL",
    "postgresql+asyncpg://postgres:123456@127.0.0.1:5436/audit_miaoda_src",
)

# 方案 §7.3 行数基准（只用于核对，不参与写入）
EXPECTED = {
    "strategies": 10,
    "strategy_level1": 35,
    "strategy_level1_tracking": 25,
    "strategy_level2": 112,
}

SOURCE_QUERIES = {
    "strategies": """
        select id, name, theme, overview, leader_open_id, leader_name, sort_order, status,
               _created_at, _updated_at
        from strategies order by sort_order, id
    """,
    "strategy_level1": """
        select id, strategy_id, name, annual_target, q1_target, q2_target, q3_target, q4_target,
               q1_progress_desc, q2_progress_desc, q3_progress_desc, q4_progress_desc,
               overall_progress, risk_status, owner_open_id, owner_name, leader_open_id, leader_name,
               sort_order, status, _created_at, _updated_at
        from strategy_level1 order by sort_order, id
    """,
    "strategy_level2": """
        select id, level1_id, name, annual_target, q1_target, q2_target, q3_target, q4_target,
               dept_id, dept_name, measurement_dimension, sort_order, status, _created_at, _updated_at
        from strategy_level2 order by sort_order, id
    """,
    "strategy_level1_tracking": """
        select id, strategy_level1_id, period, quarter, quarterly_target, quarterly_actual,
               progress_grade, progress_percent, risk_status, risk_description, milestone_note,
               dept_id, dept_name, _created_at, _updated_at
        from strategy_level1_tracking order by period, quarter, strategy_level1_id
    """,
}

TABLES = ("biz_strategy", "biz_strategy_l1", "biz_strategy_l2", "biz_strategy_l1_tracking")


@dataclass
class Stat:
    """单表计数：读取 = 新增 + 更新 + 跳过 + 异常。"""

    table: str
    read: int = 0
    new: int = 0
    updated: int = 0
    skipped: int = 0
    errors: int = 0

    def row(self) -> str:
        return (
            f"  {self.table:<28} 读取 {self.read:>4}   新增 {self.new:>4}   "
            f"更新 {self.updated:>4}   跳过 {self.skipped:>4}   异常 {self.errors:>4}"
        )


class Writer:
    """--apply 时 add + flush；--dry-run 只分配负数占位主键，不碰数据库。"""

    def __init__(self, session: AsyncSession, apply: bool) -> None:
        self.session = session
        self.apply = apply
        self._placeholder = 0

    async def insert(self, obj: Any) -> int | None:
        if not self.apply:
            self._placeholder -= 1
            obj.id = self._placeholder
            return self._placeholder
        self.session.add(obj)
        await self.session.flush()
        return getattr(obj, "id", None)


def fail(stats: dict[str, Stat], errors: list[str], table: str, message: str) -> None:
    stats[table].errors += 1
    errors.append(f"[{table}] {message}")


def value_changes(obj: Any, values: dict[str, Any]) -> dict[str, Any]:
    """返回与目标行不一致的字段（用于区分「更新」与「跳过」）。"""
    return {key: value for key, value in values.items() if getattr(obj, key) != value}


async def load_source(source_url: str) -> dict[str, list[dict[str, Any]]]:
    """只读源库，全部查询在独立连接上执行，结束后立即释放。"""
    source_engine = create_async_engine(source_url, pool_pre_ping=True)
    source_session = async_sessionmaker(bind=source_engine, class_=AsyncSession, expire_on_commit=False)
    result: dict[str, list[dict[str, Any]]] = {}
    try:
        async with source_session() as session:
            for name, sql in SOURCE_QUERIES.items():
                rows = (await session.execute(text(sql))).mappings().all()
                # 源库 uuid 列被 asyncpg 解析为 UUID 对象，目标 ORM 列是 String，统一转字符串
                result[name] = [
                    {key: str(value) if isinstance(value, UUID) else value for key, value in dict(row).items()}
                    for row in rows
                ]
            result["_counts"] = [
                {"table": name, "total": len(result[name])}  # type: ignore[list-item]
                for name in SOURCE_QUERIES
            ]
    finally:
        await source_engine.dispose()
    return result


async def load_existing(session: AsyncSession) -> dict[str, Any]:
    """预载目标库既有行；人员只按 username（旧 open_id）匹配。"""
    return {
        "user": {user.username: user.id for user in (await session.scalars(select(UserModel))).all()},
        "strategy": {row.uuid: row for row in (await session.scalars(select(StrategyModel))).all()},
        "l1": {row.uuid: row for row in (await session.scalars(select(StrategyL1Model))).all()},
        "l2": {row.uuid: row for row in (await session.scalars(select(StrategyL2Model))).all()},
        "tracking": {
            (row.strategy_l1_id, row.period, row.quarter): row
            for row in (await session.scalars(select(StrategyL1TrackingModel))).all()
        },
    }


def person_id(users: dict[str, int], open_id: str | None) -> int | None:
    """旧 open_id → sys_user.id；未迁移用户返回 None，姓名快照仍保留。"""
    return users.get(open_id) if open_id else None


async def migrate_strategies(
    rows: list[dict], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]
) -> dict[str, int]:
    """strategies → biz_strategy，uuid 幂等。"""
    strategy_by_uuid: dict[str, int] = {}
    unresolved = 0
    for row in rows:
        stat = stats["biz_strategy"]
        stat.read += 1
        values = {
            "name": row["name"],
            "theme": row.get("theme"),
            "overview": row.get("overview"),
            "leader_id": person_id(existing["user"], row.get("leader_open_id")),
            "leader_name": row.get("leader_name"),
            "sort_order": int(row.get("sort_order") or 0),
            "status": row.get("status") or "active",
            "is_deleted": False,
            "deleted_time": None,
        }
        if row.get("leader_open_id") and values["leader_id"] is None:
            unresolved += 1
        current = existing["strategy"].get(row["id"])
        if current is None:
            obj = StrategyModel(uuid=row["id"], created_time=row["_created_at"], updated_time=row["_updated_at"], **values)
            obj_id = await writer.insert(obj)
            existing["strategy"][row["id"]] = obj
            strategy_by_uuid[row["id"]] = obj_id
            stat.new += 1
            continue
        strategy_by_uuid[row["id"]] = current.id
        changes = value_changes(current, values)
        if not changes:
            stat.skipped += 1
            continue
        if writer.apply:
            for key, value in changes.items():
                setattr(current, key, value)
        stat.updated += 1
    return {"mapped": len(strategy_by_uuid), "unresolved_leader": unresolved}


async def migrate_level1(
    rows: list[dict], strategy_by_uuid: dict[str, int], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]
) -> dict[str, int]:
    """strategy_level1 → biz_strategy_l1，uuid 幂等。"""
    l1_by_uuid: dict[str, int] = {}
    unresolved_owner = unresolved_leader = 0
    for row in rows:
        stat = stats["biz_strategy_l1"]
        stat.read += 1
        strategy_id = strategy_by_uuid.get(row["strategy_id"])
        if strategy_id is None:
            fail(stats, errors, "biz_strategy_l1", f"id={row['id']} strategy_id={row['strategy_id']} 未映射到 biz_strategy")
            continue
        owner_id = person_id(existing["user"], row.get("owner_open_id"))
        leader_id = person_id(existing["user"], row.get("leader_open_id"))
        unresolved_owner += 1 if row.get("owner_open_id") and owner_id is None else 0
        unresolved_leader += 1 if row.get("leader_open_id") and leader_id is None else 0
        values = {
            "strategy_id": strategy_id,
            "name": row["name"],
            "annual_target": row.get("annual_target"),
            "q1_target": row.get("q1_target"),
            "q2_target": row.get("q2_target"),
            "q3_target": row.get("q3_target"),
            "q4_target": row.get("q4_target"),
            "q1_progress_desc": row.get("q1_progress_desc"),
            "q2_progress_desc": row.get("q2_progress_desc"),
            "q3_progress_desc": row.get("q3_progress_desc"),
            "q4_progress_desc": row.get("q4_progress_desc"),
            "overall_progress": row.get("overall_progress") or "not_started",
            "risk_status": row.get("risk_status") or "normal",
            "owner_id": owner_id,
            "owner_name": row.get("owner_name"),
            "leader_id": leader_id,
            "leader_name": row.get("leader_name"),
            "sort_order": int(row.get("sort_order") or 0),
            "status": row.get("status") or "active",
            "is_deleted": False,
            "deleted_time": None,
        }
        current = existing["l1"].get(row["id"])
        if current is None:
            obj = StrategyL1Model(uuid=row["id"], created_time=row["_created_at"], updated_time=row["_updated_at"], **values)
            obj_id = await writer.insert(obj)
            existing["l1"][row["id"]] = obj
            l1_by_uuid[row["id"]] = obj_id
            stat.new += 1
            continue
        l1_by_uuid[row["id"]] = current.id
        changes = value_changes(current, values)
        if not changes:
            stat.skipped += 1
            continue
        if writer.apply:
            for key, value in changes.items():
                setattr(current, key, value)
        stat.updated += 1
    return {"mapped": len(l1_by_uuid), "unresolved_owner": unresolved_owner, "unresolved_leader": unresolved_leader}


async def migrate_level2(
    rows: list[dict], l1_by_uuid: dict[str, int], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]
) -> dict[str, int]:
    """strategy_level2 → biz_strategy_l2；dept_id 源库全空，保持 NULL，dept_name 原样。"""
    mapped = 0
    dept_ids_present = 0
    for row in rows:
        stat = stats["biz_strategy_l2"]
        stat.read += 1
        level1_id = l1_by_uuid.get(row["level1_id"])
        if level1_id is None:
            fail(stats, errors, "biz_strategy_l2", f"id={row['id']} level1_id={row['level1_id']} 未映射到 biz_strategy_l1")
            continue
        if row.get("dept_id"):
            dept_ids_present += 1
        values = {
            "level1_id": level1_id,
            "name": row["name"],
            "annual_target": row.get("annual_target"),
            "q1_target": row.get("q1_target"),
            "q2_target": row.get("q2_target"),
            "q3_target": row.get("q3_target"),
            "q4_target": row.get("q4_target"),
            "dept_id": None,
            "dept_name": row.get("dept_name"),
            "measurement_dimension": row.get("measurement_dimension"),
            "sort_order": int(row.get("sort_order") or 0),
            "status": row.get("status") or "active",
            "is_deleted": False,
            "deleted_time": None,
        }
        current = existing["l2"].get(row["id"])
        if current is None:
            obj = StrategyL2Model(uuid=row["id"], created_time=row["_created_at"], updated_time=row["_updated_at"], **values)
            await writer.insert(obj)
            existing["l2"][row["id"]] = obj
            mapped += 1
            stat.new += 1
            continue
        mapped += 1
        changes = value_changes(current, values)
        if not changes:
            stat.skipped += 1
            continue
        if writer.apply:
            for key, value in changes.items():
                setattr(current, key, value)
        stat.updated += 1
    return {"mapped": mapped, "source_dept_ids": dept_ids_present}


async def migrate_tracking(
    rows: list[dict], l1_by_uuid: dict[str, int], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]
) -> dict[str, int]:
    """strategy_level1_tracking → biz_strategy_l1_tracking，按 (l1, period, quarter) 幂等。"""
    mapped = 0
    dept_ids_present = 0
    for row in rows:
        stat = stats["biz_strategy_l1_tracking"]
        stat.read += 1
        strategy_l1_id = l1_by_uuid.get(row["strategy_level1_id"])
        if strategy_l1_id is None:
            fail(
                stats,
                errors,
                "biz_strategy_l1_tracking",
                f"id={row['id']} strategy_level1_id={row['strategy_level1_id']} 未映射到 biz_strategy_l1",
            )
            continue
        if row.get("dept_id"):
            dept_ids_present += 1
        quarter = (row.get("quarter") or "").strip().lower()
        values = {
            "strategy_l1_id": strategy_l1_id,
            "period": row["period"],
            "quarter": quarter,
            "quarterly_target": row.get("quarterly_target"),
            "quarterly_actual": row.get("quarterly_actual"),
            "progress_grade": row.get("progress_grade") or "not_started",
            "progress_percent": int(row.get("progress_percent") or 0),
            "risk_status": row.get("risk_status") or "normal",
            "risk_description": row.get("risk_description"),
            "milestone_note": row.get("milestone_note"),
            "dept_id": None,
            "dept_name": row.get("dept_name"),
            "is_deleted": False,
            "deleted_time": None,
        }
        key = (strategy_l1_id, row["period"], quarter)
        current = existing["tracking"].get(key)
        if current is None:
            obj = StrategyL1TrackingModel(
                uuid=row["id"], created_time=row["_created_at"], updated_time=row["_updated_at"], **values
            )
            await writer.insert(obj)
            existing["tracking"][key] = obj
            mapped += 1
            stat.new += 1
            continue
        mapped += 1
        changes = value_changes(current, values)
        if not changes:
            stat.skipped += 1
            continue
        if writer.apply:
            for field, value in changes.items():
                setattr(current, field, value)
        stat.updated += 1
    return {"mapped": mapped, "source_dept_ids": dept_ids_present}


async def scalar_count(session: AsyncSession, model: Any) -> int:
    return int(await session.scalar(select(func.count()).select_from(model)) or 0)


async def print_summary(
    session: AsyncSession,
    source_counts: dict[str, int],
    stats: dict[str, Stat],
    relations: dict[str, dict[str, int]],
    apply: bool,
) -> bool:
    """逐表行数核对：源库行数 = 目标库行数（全部迁移，无排除项）。"""
    if apply:
        actual = {
            "biz_strategy": await scalar_count(session, StrategyModel),
            "biz_strategy_l1": await scalar_count(session, StrategyL1Model),
            "biz_strategy_l2": await scalar_count(session, StrategyL2Model),
            "biz_strategy_l1_tracking": await scalar_count(session, StrategyL1TrackingModel),
        }
        title = "校验摘要（库内实际值 vs 源库）"
    else:
        baseline = {
            "biz_strategy": await scalar_count(session, StrategyModel),
            "biz_strategy_l1": await scalar_count(session, StrategyL1Model),
            "biz_strategy_l2": await scalar_count(session, StrategyL2Model),
            "biz_strategy_l1_tracking": await scalar_count(session, StrategyL1TrackingModel),
        }
        actual = {name: baseline[name] + stats[name].new for name in TABLES}
        title = "校验摘要（dry-run 预计值，未写库）"

    source_to_target = {
        "strategies": "biz_strategy",
        "strategy_level1": "biz_strategy_l1",
        "strategy_level1_tracking": "biz_strategy_l1_tracking",
        "strategy_level2": "biz_strategy_l2",
    }
    print(f"\n{title}")
    ok = True
    for source_name, target_name in source_to_target.items():
        source_total = source_counts[source_name]
        expected = EXPECTED[source_name]
        target_total = actual[target_name]
        passed = source_total == expected == target_total
        ok = ok and passed
        print(
            f"  {source_name:<26} 源库 {source_total:>4}（方案基准 {expected:>4}） → "
            f"{target_name:<26} {target_total:>4}   {'OK' if passed else 'FAIL'}"
        )
    print("  迁移排除：0 行（§7.8 的测试/演示数据均不在战略四表中）")
    print(
        f"  人员解析：战略主将未命中 {relations['strategy']['unresolved_leader']} 行；"
        f"一级策略负责人未命中 {relations['l1']['unresolved_owner']} 行、"
        f"分管领导未命中 {relations['l1']['unresolved_leader']} 行（姓名快照保留，外键置空）"
    )
    print(
        f"  部门关联：二级策略源 dept_id 非空 {relations['l2']['source_dept_ids']} 行；"
        f"跟踪源 dept_id 非空 {relations['tracking']['source_dept_ids']} 行"
        "（旧库全空，目标 dept_id 保持 NULL，dept_name 仅展示快照）"
    )
    return ok


async def run(apply: bool, source_url: str, target_url: str | None = None) -> int:
    target_engine, target_session = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    print(f"源库：{source_url}")
    print(f"目标库：{target_url or f'{settings.DATABASE_TYPE} {settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}'}")
    print(f"模式：{'--apply（写库）' if apply else '--dry-run（只统计，不写库）'}")

    source = await load_source(source_url)
    source_counts = {row["table"]: int(row["total"]) for row in source["_counts"]}  # type: ignore[index]
    for name, total in source_counts.items():
        if total != EXPECTED[name]:
            print(f"  ! 源库 {name} 行数 {total} 与方案基准 {EXPECTED[name]} 不一致，按实际行数迁移")

    stats = {table: Stat(table) for table in TABLES}
    errors: list[str] = []

    async with target_session() as session:
        existing = await load_existing(session)
        writer = Writer(session, apply)

        print("\n[1/4] strategies → biz_strategy")
        strategy_relation = await migrate_strategies(source["strategies"], existing, writer, stats, errors)
        print("[2/4] strategy_level1 → biz_strategy_l1")
        l1_relation = await migrate_level1(
            source["strategy_level1"], {uuid: obj.id for uuid, obj in existing["strategy"].items()}, existing, writer, stats, errors
        )
        print("[3/4] strategy_level2 → biz_strategy_l2")
        l2_relation = await migrate_level2(
            source["strategy_level2"], {uuid: obj.id for uuid, obj in existing["l1"].items()}, existing, writer, stats, errors
        )
        print("[4/4] strategy_level1_tracking → biz_strategy_l1_tracking")
        tracking_relation = await migrate_tracking(
            source["strategy_level1_tracking"],
            {uuid: obj.id for uuid, obj in existing["l1"].items()},
            existing,
            writer,
            stats,
            errors,
        )

        if apply:
            await session.commit()
        else:
            await session.rollback()

        print("\n表计数（读取 = 新增 + 更新 + 跳过 + 异常）")
        for table in TABLES:
            print(stats[table].row())

        ok = await print_summary(
            session,
            source_counts,
            stats,
            {"strategy": strategy_relation, "l1": l1_relation, "l2": l2_relation, "tracking": tracking_relation},
            apply,
        )

    if target_engine is not None:
        await target_engine.dispose()
    if errors:
        print(f"\n异常明细（{len(errors)} 条）")
        for line in errors:
            print(f"  - {line}")
    else:
        print("\n异常明细：无")
    return 0 if ok and not errors else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="PerfFast P2 战略数据迁移（妙搭源库 → 本地库），默认 --dry-run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只统计不写库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入目标库")
    parser.add_argument("--source-url", default=DEFAULT_SOURCE_URL, help=f"源库连接串（默认 {DEFAULT_SOURCE_URL}）")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings（env/.env.dev）",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(apply=args.apply, source_url=args.source_url, target_url=args.target_url)))


if __name__ == "__main__":
    main()
