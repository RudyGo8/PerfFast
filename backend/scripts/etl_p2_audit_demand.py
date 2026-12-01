"""P2 数据迁移：妙搭源库（只读）→ PerfFast 目标库。

迁移范围（源表 → 目标表）：
1. `audit_logs`   57 行 → `biz_audit_log`
2. `data_demands` 12 行 → `biz_data_demand`

与 `etl_p1_org.py` 的差异：**直接从源库镜像 `audit_miaoda_src` SELECT 取数**（任务要求真实取数），
不再读 `/tmp/audit/miaoda/data/*.jsonl` 导出。源库只做 SELECT，不做任何写入。

映射口径：
- `audit_logs.operator_open_id` → `sys_user.username`（P1 已把 open_id 落成 username）；
  查不到（如测试账号 1861259123509369）时 `operator_id` 为空，保留 `operator_name` 快照。
- `operation_module / operation_type` 旧值按 `LEGACY_AUDIT_*_ALIAS` 归一到新词表；
  未知值原样落库并在异常明细里登记，不丢行、不造假。
- `data_demands.period` → `biz_period.period_code` → `period_id`；
  `provider_dept_id`（旧 org_departments.uuid）→ 部门名 → `sys_dept.id`（32 个考核部门名唯一）；
  `owner_user_id`（open_id）→ `sys_user.id`。

幂等：以 `ModelMixin.uuid` = 源行 UUID 作业务键判重，重复执行只累加"跳过"。
模板数据：妙搭 `audit_logs` 中 28 行 `switch_test_identity`（测试账号切换身份的留痕，方案 §7.8
列为生产库排除项）**默认排除**；只有显式 `--include-demo` 才全量迁移（目标 57 行）。

执行顺序：必须在 `etl_p1_org` 之后（operator/provider/owner 依赖 sys_user / sys_dept / biz_period）。

用法：cd backend && uv run python -m scripts.etl_p2_audit_demand [--dry-run | --apply] [--include-demo] [--target-url URL]
"""

import argparse
import asyncio
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config.setting import settings
from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.constants import (
    ALL_AUDIT_MODULES,
    ALL_AUDIT_TYPES,
    ALL_DEMAND_STATUSES,
    AUDIT_RESULT_FAILED,
    AUDIT_RESULT_SUCCESS,
    DEMAND_PENDING_TAKEOVER,
    LEGACY_AUDIT_MODULE_ALIAS,
    LEGACY_AUDIT_TYPE_ALIAS,
)
from app.modules.perf.demand.model import DataDemandModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel  # noqa: F401  RoleModel 关系映射依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.role.model import RoleModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.user.model import UserModel

ERROR_LOG = Path(__file__).resolve().with_name("etl_p2_audit_demand.errors.log")
# 源库镜像由妙搭 JSONL 重建（29 张表），默认指向 audit_miaoda_src；可用 --source-dsn / MIAODA_SOURCE_DSN 覆盖。
DEFAULT_SOURCE_DSN = os.getenv(
    "MIAODA_SOURCE_DSN",
    "postgresql+asyncpg://postgres:123456@127.0.0.1:5436/audit_miaoda_src",
)

STAT_TABLES = ("biz_audit_log", "biz_data_demand")

# 生产库排除项（方案 §7.8）：测试账号切换身份的 28 行
DEMO_AUDIT_TYPES = frozenset({"switch_test_identity"})


@dataclass
class Stat:
    """单表计数：读取 = 新增 + 跳过 + 异常。"""

    table: str
    read: int = 0
    new: int = 0
    skipped: int = 0
    errors: int = 0

    def row(self) -> str:
        return f"  {self.table:<18} 读取 {self.read:>4}   新增 {self.new:>4}   跳过 {self.skipped:>4}   异常 {self.errors:>4}"


class Writer:
    """--apply 时执行 INSERT 并回填主键；--dry-run 只分配负数占位主键，不碰数据库。"""

    def __init__(self, session, apply: bool) -> None:
        self.session = session
        self.apply = apply
        self._placeholder = 0

    async def insert(self, obj) -> int | None:
        if not self.apply:
            self._placeholder -= 1
            if hasattr(obj, "id"):
                obj.id = self._placeholder
            return self._placeholder
        self.session.add(obj)
        await self.session.flush()
        return getattr(obj, "id", None)


def fail(stats: dict[str, Stat], errors: list[str], table: str, message: str) -> None:
    stats[table].errors += 1
    errors.append(f"[{table}] {message}")


async def fetch_source(source: AsyncEngine) -> dict[str, Any]:
    """从源库读取两张表（只读 SELECT），保持 `_created_at` 升序以复现原始插入顺序。"""
    async with source.connect() as conn:
        audit_rows = (
            await conn.execute(
                text(
                    "SELECT id::text AS id, operator_open_id, operator_name, operation_type, operation_module, "
                    "target_type, target_id::text AS target_id, target_name, before_data, after_data, "
                    "change_summary, result, error_message, _created_at, simulated_open_id, simulated_name "
                    "FROM audit_logs ORDER BY _created_at"
                )
            )
        ).mappings().all()
        demand_rows = (
            await conn.execute(
                text(
                    "SELECT id::text AS id, period, index_name, category, status, provider_dept_id::text AS provider_dept_id, "
                    "provider_dept_name, owner_user_id, owner_user_name, deadline, submitted_at, remark, demand_content, "
                    "demand_description, supporting_indexes, attachments, data_links, dept_internal_note, update_note, "
                    "_created_at, _updated_at FROM data_demands ORDER BY _created_at"
                )
            )
        ).mappings().all()
        dept_names = {
            row.id: row.dept_name
            for row in (
                await conn.execute(text("SELECT id::text AS id, dept_name FROM org_departments"))
            ).mappings().all()
        }
    return {
        "audit_logs": [dict(row) for row in audit_rows],
        "data_demands": [dict(row) for row in demand_rows],
        "dept_names": dept_names,
    }


async def load_existing(session) -> dict:
    """预载目标库既有行；幂等判断全部在内存里做（会话 autoflush=False，反复查询看不到未提交行）。"""
    return {
        "audit_uuid": set(await session.scalars(select(AuditLogModel.uuid))),
        "demand_uuid": set(await session.scalars(select(DataDemandModel.uuid))),
        "user": {user.username: user.id for user in (await session.scalars(select(UserModel))).all()},
        "dept": {dept.name: dept.id for dept in (await session.scalars(select(DeptModel))).all()},
        "period": {period.period_code: period.id for period in (await session.scalars(select(PeriodModel))).all()},
    }


async def migrate_audit_logs(
    rows: list[dict], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str], include_demo: bool
) -> None:
    """biz_audit_log：uuid=源行 UUID；operator 走 username→id，查不到只留姓名快照。"""
    for row in rows:
        stat = stats["biz_audit_log"]
        stat.read += 1
        if not include_demo and row["operation_type"] in DEMO_AUDIT_TYPES:
            stat.skipped += 1
            continue
        if row["id"] in existing["audit_uuid"]:
            stat.skipped += 1
            continue

        raw_module = row["operation_module"] or ""
        module = LEGACY_AUDIT_MODULE_ALIAS.get(raw_module, raw_module)
        if module not in ALL_AUDIT_MODULES:
            fail(stats, errors, "biz_audit_log", f"id={row['id']} operation_module={raw_module!r} 未登记，原样落库")

        raw_type = row["operation_type"] or ""
        operation_type = LEGACY_AUDIT_TYPE_ALIAS.get(raw_type, raw_type)
        if operation_type not in ALL_AUDIT_TYPES:
            fail(stats, errors, "biz_audit_log", f"id={row['id']} operation_type={raw_type!r} 未登记，原样落库")

        result = row["result"] or AUDIT_RESULT_SUCCESS
        if result not in (AUDIT_RESULT_SUCCESS, AUDIT_RESULT_FAILED):
            fail(stats, errors, "biz_audit_log", f"id={row['id']} result={result!r} 非法，按 success 落库")
            result = AUDIT_RESULT_SUCCESS

        operator_id = existing["user"].get(row["operator_open_id"])
        log = AuditLogModel(
            uuid=row["id"],
            operator_id=operator_id,
            operator_name=row["operator_name"] or "",
            operation_module=module,
            operation_type=operation_type,
            target_type=row["target_type"],
            target_id=row["target_id"],
            target_name=(row["target_name"] or "")[:500] or None,
            change_summary=row["change_summary"],
            before_data=row["before_data"],
            after_data=row["after_data"],
            result=result,
            error_message=row["error_message"],
            operated_time=row["_created_at"],
            simulated_id=existing["user"].get(row["simulated_open_id"]) if row["simulated_open_id"] else None,
            simulated_name=row["simulated_name"],
        )
        await writer.insert(log)
        existing["audit_uuid"].add(row["id"])
        stat.new += 1


async def migrate_data_demands(
    rows: list[dict], dept_names: dict[str, str], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]
) -> None:
    """biz_data_demand：period/dept/owner 三处外键按编码/名称/open_id 解析，保留源时间戳。"""
    for row in rows:
        stat = stats["biz_data_demand"]
        stat.read += 1
        if row["id"] in existing["demand_uuid"]:
            stat.skipped += 1
            continue

        period_id = existing["period"].get(row["period"])
        if period_id is None:
            fail(stats, errors, "biz_data_demand", f"id={row['id']} period={row['period']!r} 未映射到 biz_period，跳过")
            continue
        status = row["status"] or DEMAND_PENDING_TAKEOVER
        if status not in ALL_DEMAND_STATUSES:
            fail(stats, errors, "biz_data_demand", f"id={row['id']} status={status!r} 非法，按待承接落库")
            status = DEMAND_PENDING_TAKEOVER

        provider_dept_id = None
        if row["provider_dept_id"]:
            source_dept_name = dept_names.get(row["provider_dept_id"])
            provider_dept_id = existing["dept"].get(source_dept_name or "")
            if provider_dept_id is None:
                fail(
                    stats,
                    errors,
                    "biz_data_demand",
                    f"id={row['id']} provider_dept_id={row['provider_dept_id']} dept_name={source_dept_name!r} 未映射到 sys_dept",
                )

        owner_id = existing["user"].get(row["owner_user_id"]) if row["owner_user_id"] else None
        if row["owner_user_id"] and owner_id is None:
            fail(stats, errors, "biz_data_demand", f"id={row['id']} owner_user_id={row['owner_user_id']} 未迁移为 sys_user")

        demand = DataDemandModel(
            uuid=row["id"],
            period_id=period_id,
            demand_content=row["demand_content"] or row["index_name"] or "",
            demand_description=row["demand_description"],
            category=row["category"],
            supporting_indexes=row["supporting_indexes"] or [],
            provider_dept_id=provider_dept_id,
            provider_dept_name=row["provider_dept_name"],
            owner_id=owner_id,
            owner_name=row["owner_user_name"],
            deadline=row["deadline"],
            submitted_at=row["submitted_at"],
            status=status,
            remark=row["remark"],
            update_note=row["update_note"],
            attachments=row["attachments"] or [],
            data_links=row["data_links"] or [],
            dept_internal_note=row["dept_internal_note"],
            created_time=row["_created_at"],
            updated_time=row["_updated_at"],
        )
        await writer.insert(demand)
        existing["demand_uuid"].add(row["id"])
        stat.new += 1


async def print_summary(
    session, stats: dict[str, Stat], apply: bool, include_demo: bool, source_audit_uuids: list[str], source_demand_uuids: list[str]
) -> bool:
    """逐表行数比对（源库基准 57 / 12）。

    只统计**本脚本迁入的行**（按源 UUID 匹配）：迁移后业务侧还会真实写入新的审计/需求行，
    用全表行数会误判成迁移失败。
    dry-run 的"预计值" = 库内已有（按源 UUID）+ 本次将新增，因此重跑同样是 57/12 而不是 0。
    """
    audit_present = int(
        await session.scalar(select(func.count()).select_from(AuditLogModel).where(AuditLogModel.uuid.in_(source_audit_uuids))) or 0
    )
    demand_present = int(
        await session.scalar(select(func.count()).select_from(DataDemandModel).where(DataDemandModel.uuid.in_(source_demand_uuids)))
        or 0
    )
    if apply:
        audit_total, demand_total = audit_present, demand_present
        audit_no_operator = int(
            await session.scalar(
                select(func.count())
                .select_from(AuditLogModel)
                .where(AuditLogModel.uuid.in_(source_audit_uuids), AuditLogModel.operator_id.is_(None))
            )
            or 0
        )
        demand_no_dept = int(
            await session.scalar(
                select(func.count())
                .select_from(DataDemandModel)
                .where(DataDemandModel.uuid.in_(source_demand_uuids), DataDemandModel.provider_dept_id.is_(None))
            )
            or 0
        )
        demand_no_owner = int(
            await session.scalar(
                select(func.count())
                .select_from(DataDemandModel)
                .where(DataDemandModel.uuid.in_(source_demand_uuids), DataDemandModel.owner_id.is_(None))
            )
            or 0
        )
        title = "校验摘要（库内实际值，按源 UUID 口径）"
    else:
        audit_total = audit_present + stats["biz_audit_log"].new
        demand_total = demand_present + stats["biz_data_demand"].new
        audit_no_operator = demand_no_dept = demand_no_owner = -1
        title = "校验摘要（dry-run 预计值 = 库内已有 + 本次新增，未写库）"

    checks = [
        ("biz_audit_log（源 57 行）", audit_total, len(source_audit_uuids)),
        ("biz_data_demand（源 12 行）", demand_total, len(source_demand_uuids)),
    ]
    print(f"\n{title}")
    ok = True
    for label, actual, expected in checks:
        passed = actual == expected
        ok = ok and passed
        print(f"  {label} = {actual}   期望 {expected}   {'OK' if passed else 'FAIL'}")
    if apply:
        print(f"  biz_audit_log 中 operator_id 为空的行 = {audit_no_operator}（测试账号/非 ou_ 身份，姓名快照仍在）")
        print(f"  biz_data_demand 中 provider_dept_id 为空 = {demand_no_dept}，owner_id 为空 = {demand_no_owner}")
    if not include_demo:
        print("  默认已按方案 §7.8 排除测试数据（switch_test_identity）；如需全量用 --include-demo")
    return ok


def write_error_log(errors: list[str], apply: bool) -> None:
    if not errors:
        ERROR_LOG.unlink(missing_ok=True)
        return
    header = f"# ETL P2 {'apply' if apply else 'dry-run'} 异常明细（{datetime.now():%Y-%m-%d %H:%M:%S}）"
    ERROR_LOG.write_text("\n".join([header, *errors]) + "\n", encoding="utf-8")


async def run(apply: bool, include_demo: bool, source_dsn: str, target_url: str | None = None) -> int:
    target_engine, target_session = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    print(f"源库：{source_dsn}")
    print(f"目标库：{target_url or f'{settings.DATABASE_TYPE} {settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}'}")
    print(f"模式：{'--apply（写库）' if apply else '--dry-run（只统计，不写库）'}；{'包含' if include_demo else '排除'}测试行")

    source = create_async_engine(source_dsn, echo=False)
    stats = {table: Stat(table) for table in STAT_TABLES}
    errors: list[str] = []
    try:
        source_data = await fetch_source(source)
        print(f"源数据：audit_logs {len(source_data['audit_logs'])} 行 / data_demands {len(source_data['data_demands'])} 行")

        async with target_session() as session:
            existing = await load_existing(session)
            writer = Writer(session, apply)

            print("[1/2] audit_logs → biz_audit_log")
            await migrate_audit_logs(source_data["audit_logs"], existing, writer, stats, errors, include_demo)
            print("[2/2] data_demands → biz_data_demand")
            await migrate_data_demands(
                source_data["data_demands"], source_data["dept_names"], existing, writer, stats, errors
            )

            if apply:
                await session.commit()
            else:
                await session.rollback()

            print("\n表计数（读取 = 新增 + 跳过 + 异常）")
            for table in STAT_TABLES:
                print(stats[table].row())
            ok = await print_summary(
                session,
                stats,
                apply,
                include_demo,
                [
                    row["id"]
                    for row in source_data["audit_logs"]
                    if include_demo or row["operation_type"] not in DEMO_AUDIT_TYPES
                ],
                [row["id"] for row in source_data["data_demands"]],
            )
    finally:
        await source.dispose()
        if target_engine is not None:
            await target_engine.dispose()

    write_error_log(errors, apply)
    print(f"\n异常明细：{ERROR_LOG}（{len(errors)} 条）" if errors else "\n异常明细：无，未生成 etl_p2_audit_demand.errors.log")
    for line in errors:
        print(f"  - {line}")
    return 0 if ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="PerfFast P2 数据迁移（audit_logs + data_demands），默认 --dry-run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只统计不写库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入目标库")
    parser.add_argument("--source-dsn", default=DEFAULT_SOURCE_DSN, help="源库 DSN（只读）")
    parser.add_argument("--include-demo", action="store_true", help="连同方案 §7.8 点名的测试审计一起迁移（默认排除，仅测试库用）")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings（env/.env.dev）",
    )
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(
            run(apply=args.apply, include_demo=args.include_demo, source_dsn=args.source_dsn, target_url=args.target_url)
        )
    )


if __name__ == "__main__":
    main()
