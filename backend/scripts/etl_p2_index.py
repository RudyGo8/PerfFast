"""P2 数据迁移：妙搭源库（只读）→ PerfFast 指标域。

迁移范围（方案 §7 第 14-16 行）：
1. `index_library`           → `biz_index_library` + `biz_index_library_dept`
2. `index_change_approvals`  → `biz_index_change`（before/after 存 JSONB）
3. `pending_index_library`   → **不建表**（旧表 0 行；候选语义由 `biz_index_change.is_pending_inclusion` 表达）

`depts` 处理口径：
- 顿号分隔且不含「等N个部门」的 155 行按名称解析，能在 `sys_dept` 匹配到的写 M:N；
- 6 行截断文本（如「… 等30个部门」）标记 `depts_truncated=True`，**只保留原文，不猜部门**；
- 解析出来但 `sys_dept` 没有的名称（如「品销服管理中心」）同样只保留在原文，不伪造部门主数据。

幂等：以目标表 `uuid`（= 源表 id）为业务键 upsert；重复执行只累加「跳过」。
源库只读：连接设置 `read_only=True`，仅执行 SELECT。

执行顺序：必须在 `etl_p1_org` 之后（部门/用户外键依赖已迁移数据）。测试数据默认排除，
显式 `--include-demo` 才迁移。

用法：
    cd backend && uv run python -m scripts.etl_p2_index --dry-run
    cd backend && uv run python -m scripts.etl_p2_index --apply
    # 目标库默认取 env/.env.dev；隔离库用 --target-url 或 PERFFAST_TARGET_URL 覆盖
"""

import argparse
import asyncio
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from sqlalchemy import func, select

from app.config.setting import settings
from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryDeptModel, IndexLibraryModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel
from scripts.etl_p1_org import Stat, Writer

# 源库镜像由妙搭 JSONL 重建（29 张表），默认指向 audit_miaoda_src；可用 --source-dsn / MIAODA_SOURCE_DSN 覆盖。
DEFAULT_SOURCE_DSN = os.getenv(
    "MIAODA_SOURCE_DSN",
    "postgresql://postgres:123456@127.0.0.1:5436/audit_miaoda_src",
)
ERROR_LOG = Path(__file__).resolve().with_name("etl_p2_index.errors.log")

TRUNCATED_RE = re.compile(r"等\s*\d+\s*个部门")
DEMO_MARKERS = ("自动化测试提交", "E2E测试提交")
DEMO_OPEN_IDS = frozenset({"1861259123509369"})  # 验收助手：测试账号

EXPECTED_LIBRARY = 161
EXPECTED_CHANGES = 2
EXPECTED_PARSEABLE = 155
EXPECTED_TRUNCATED = 6
EXPECTED_LINKS = 250

STAT_TABLES = ("biz_index_library", "biz_index_library_dept", "biz_index_change")


@dataclass
class DeptStats:
    """部门解析统计（不含入库计数）。"""

    parseable_rows: int = 0
    truncated_rows: int = 0
    unmatched_names: set[str] = field(default_factory=set)
    rows_without_link: int = 0


def parse_depts(text: str | None) -> tuple[list[str], bool]:
    """解析旧 `depts` 文本。

    返回 (部门名称列表, 是否截断)。截断文本返回空列表，由调用方保留原文。
    """
    if not text:
        return [], False
    if TRUNCATED_RE.search(text):
        return [], True
    return [part.strip() for part in text.split("、") if part.strip()], False


def load_source(dsn: str) -> dict[str, Any]:
    """只读取源库三张表。"""
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as conn:
        conn.read_only = True
        library = list(
            conn.execute(
                """
                SELECT id::text AS id, name, index_type, category, depts, definition,
                       target_ref, history, status, sort_order, creator_open_id, creator_name,
                       _created_at, _updated_at
                FROM index_library
                ORDER BY name
                """
            )
        )
        changes = list(
            conn.execute(
                """
                SELECT id::text AS id, change_type, index_id::text AS index_id, index_name,
                       before_data, after_data, status, current_round, total_rounds,
                       ops_approver_open_id, ops_approved_at, ops_reject_reason,
                       emt_approver_open_id, emt_approved_at, emt_reject_reason,
                       coo_approver_open_id, coo_approved_at, coo_reject_reason,
                       applied_at, applicant_open_id, applicant_name, _created_at, _updated_at
                FROM index_change_approvals
                ORDER BY _created_at
                """
            )
        )
        pending = list(conn.execute("SELECT id::text AS id, index_name, status FROM pending_index_library"))
    return {"index_library": library, "index_change_approvals": changes, "pending_index_library": pending}


async def load_existing(session) -> dict[str, Any]:
    libraries = (await session.scalars(select(IndexLibraryModel))).all()
    changes = (await session.scalars(select(IndexChangeModel))).all()
    return {
        "library": {row.uuid: row for row in libraries},
        "change": {row.uuid: row for row in changes},
        "dept": {name: dept_id for dept_id, name in (await session.execute(select(DeptModel.id, DeptModel.name))).all()},
        "user": {username: user_id for user_id, username in (await session.execute(select(UserModel.id, UserModel.username))).all()},
        "link": {(row.index_id, row.dept_id) for row in (await session.scalars(select(IndexLibraryDeptModel))).all()},
    }


def is_demo_change(row: dict[str, Any]) -> bool:
    """§7.8 测试数据排除规则：命中「自动化测试提交 / E2E测试提交」的行不进生产库。"""
    payload = json.dumps(
        {
            "index_name": row.get("index_name"),
            "before": row.get("before_data"),
            "after": row.get("after_data"),
        },
        ensure_ascii=False,
        default=str,
    )
    return any(marker in payload for marker in DEMO_MARKERS)


def resolve_user_id(existing: dict[str, Any], open_id: str | None) -> int | None:
    if not open_id or open_id in DEMO_OPEN_IDS:
        return None
    return existing["user"].get(open_id)


async def migrate_library(source, existing, writer, stats, dept_stats, apply: bool) -> None:
    stat = stats["biz_index_library"]
    link_stat = stats["biz_index_library_dept"]
    for row in source["index_library"]:
        stat.read += 1
        uuid = row["id"]
        dept_names, truncated = parse_depts(row.get("depts"))
        target = existing["library"].get(uuid)

        if target is None:
            creator_id = resolve_user_id(existing, row.get("creator_open_id"))
            obj = IndexLibraryModel(
                uuid=uuid,
                name=row["name"],
                index_type=row["index_type"],
                category=row["category"],
                depts=row.get("depts"),
                depts_truncated=truncated,
                definition=row.get("definition"),
                target_ref=row.get("target_ref"),
                history=row.get("history"),
                status=0 if row.get("status") == "active" else 1,
                sort_order=int(row.get("sort_order") or 0),
                creator_id=creator_id,
                creator_name=row.get("creator_name"),
                created_id=creator_id,
                updated_id=creator_id,
                created_time=row.get("_created_at"),
                updated_time=row.get("_updated_at"),
            )
            await writer.insert(obj)
            stat.new += 1
            index_id = obj.id
            existing["library"][uuid] = obj
        else:
            stat.skipped += 1
            index_id = target.id

        if truncated:
            dept_stats.truncated_rows += 1
            continue
        if dept_names:
            dept_stats.parseable_rows += 1

        linked = 0
        for name in dept_names:
            dept_id = existing["dept"].get(name)
            if dept_id is None:
                dept_stats.unmatched_names.add(name)
                continue
            pair = (index_id, dept_id)
            link_stat.read += 1
            if pair in existing["link"]:
                link_stat.skipped += 1
                linked += 1
                continue
            if apply:
                writer.session.add(IndexLibraryDeptModel(index_id=index_id, dept_id=dept_id))
            existing["link"].add(pair)
            link_stat.new += 1
            linked += 1
        if linked == 0 and dept_names:
            dept_stats.rows_without_link += 1


async def migrate_changes(source, existing, writer, stats, include_demo: bool) -> None:
    stat = stats["biz_index_change"]
    for row in source["index_change_approvals"]:
        stat.read += 1
        if not include_demo and is_demo_change(row):
            stat.skipped += 1
            continue
        uuid = row["id"]
        if uuid in existing["change"]:
            stat.skipped += 1
            continue

        after = row.get("after_data") or {}
        index_uuid = row.get("index_id")
        index_id = existing["library"][index_uuid].id if index_uuid and index_uuid in existing["library"] else None
        applicant_id = resolve_user_id(existing, row.get("applicant_open_id"))
        obj = IndexChangeModel(
            uuid=uuid,
            change_type=row["change_type"],
            index_id=index_id,
            index_name=row.get("index_name"),
            before_data=row.get("before_data"),
            after_data=row.get("after_data"),
            status=row["status"],
            current_round=int(row.get("current_round") or 1),
            total_rounds=int(row.get("total_rounds") or 3),
            is_pending_inclusion=bool(after.get("isPendingIndexInclusion")),
            ops_approver_id=resolve_user_id(existing, row.get("ops_approver_open_id")),
            ops_approved_at=row.get("ops_approved_at"),
            ops_reject_reason=row.get("ops_reject_reason"),
            emt_approver_id=resolve_user_id(existing, row.get("emt_approver_open_id")),
            emt_approved_at=row.get("emt_approved_at"),
            emt_reject_reason=row.get("emt_reject_reason"),
            coo_approver_id=resolve_user_id(existing, row.get("coo_approver_open_id")),
            coo_approved_at=row.get("coo_approved_at"),
            coo_reject_reason=row.get("coo_reject_reason"),
            applied_at=row.get("applied_at"),
            applicant_id=applicant_id,
            applicant_name=row.get("applicant_name"),
            created_id=applicant_id,
            updated_id=applicant_id,
            created_time=row.get("_created_at"),
            updated_time=row.get("_updated_at"),
        )
        await writer.insert(obj)
        existing["change"][uuid] = obj
        stat.new += 1


async def scalar_count(session, model) -> int:
    return int((await session.execute(select(func.count()).select_from(model))).scalar() or 0)


def write_error_log(errors: list[str], apply: bool) -> None:
    if not errors:
        ERROR_LOG.unlink(missing_ok=True)
        return
    header = f"# ETL P2 {'apply' if apply else 'dry-run'} 异常明细"
    ERROR_LOG.write_text("\n".join([header, *errors]) + "\n", encoding="utf-8")


async def run(apply: bool, source_dsn: str, include_demo: bool, target_url: str | None = None) -> int:
    target_engine, target_session = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    source = load_source(source_dsn)
    print(f"源库：{source_dsn}（只读）")
    print(f"目标库：{target_url or f'{settings.DATABASE_TYPE} {settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}'}")
    print(f"模式：{'--apply（写库）' if apply else '--dry-run（只统计，不写库）'}；{'包含' if include_demo else '排除'}测试行")

    stats = {table: Stat(table) for table in STAT_TABLES}
    dept_stats = DeptStats()
    errors: list[str] = []

    async with target_session() as session:
        existing = await load_existing(session)
        writer = Writer(session, apply)

        print("\n[1/3] 指标库 index_library → biz_index_library + biz_index_library_dept")
        await migrate_library(source, existing, writer, stats, dept_stats, apply)
        print("[2/3] 指标变更 index_change_approvals → biz_index_change")
        await migrate_changes(source, existing, writer, stats, include_demo)
        print("[3/3] 待确认指标 pending_index_library → 不建表（仅核对行数）")

        if apply:
            await session.commit()
        else:
            await session.rollback()

        print("\n表计数（读取 = 新增 + 跳过 + 异常）")
        for table in STAT_TABLES:
            print(stats[table].row())

        library_count = await scalar_count(session, IndexLibraryModel)
        link_count = await scalar_count(session, IndexLibraryDeptModel)
        change_count = await scalar_count(session, IndexChangeModel)
        pending_count = len(source["pending_index_library"])
        if apply:
            title = "校验摘要（库内实际值）"
        else:
            title = "校验摘要（dry-run 预计值，未写库）"
            library_count = len(existing["library"])
            link_count = len(existing["link"])
            change_count = len(existing["change"])
        print(f"\n{title}")
        checks = [
            ("biz_index_library", library_count, EXPECTED_LIBRARY),
            ("biz_index_library_dept（可解析链接）", link_count, EXPECTED_LINKS),
            ("biz_index_change", change_count, EXPECTED_CHANGES),
            ("源表 pending_index_library（不迁移，应为 0）", pending_count, 0),
            ("可解析部门文本行", dept_stats.parseable_rows, EXPECTED_PARSEABLE),
            ("截断文本行（等N个部门）", dept_stats.truncated_rows, EXPECTED_TRUNCATED),
        ]
        ok = True
        for label, actual, expected in checks:
            passed = actual == expected
            ok = ok and passed
            print(f"  {label} = {actual}   期望 {expected}   {'OK' if passed else 'FAIL'}")
        print(f"  部门名称未匹配考核部门：{len(dept_stats.unmatched_names)} 个 → {sorted(dept_stats.unmatched_names)}")
        print(f"  可解析但无任何部门链接的行：{dept_stats.rows_without_link}（名称只保留在 depts 原文）")
        if dept_stats.unmatched_names:
            print("  说明：以上名称不在 32 个考核部门主数据内，按方案 Q8 保留原文，不硬猜、不造部门。")

    if target_engine is not None:
        await target_engine.dispose()
    write_error_log(errors, apply)
    if errors:
        print(f"\n异常明细：{ERROR_LOG}（{len(errors)} 条）")
        for line in errors:
            print(f"  - {line}")
    else:
        print("\n异常明细：无")
    return 0 if ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="PerfFast P2 指标域数据迁移（妙搭 → 本地库），默认 --dry-run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只统计不写库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入目标库")
    parser.add_argument("--source-dsn", default=DEFAULT_SOURCE_DSN, help="源库 DSN（只读连接）")
    parser.add_argument("--include-demo", action="store_true", help="包含 §7.8 标记的测试数据（默认排除，仅测试库）")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings（env/.env.dev）",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(apply=args.apply, source_dsn=args.source_dsn, include_demo=args.include_demo, target_url=args.target_url)))


if __name__ == "__main__":
    main()
