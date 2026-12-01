"""P2 数据迁移：妙搭经营合约 → PerfFast。

迁移范围（只读源库镜像 `audit_miaoda_src`，目标库由 `--target-url` 指定，默认读 env/.env.dev）：
1. `contracts`                      → `biz_contract`（uuid 存旧合约 id 作迁移键）
2. `contracts.targets_detail` JSONB → `biz_contract_target`（**不读 `targets` 表**：两行全是孤儿，
   `contract_id` 指向不存在的 `6509b812…`，见迁移方案 §7.4 #1）
3. `contracts.approval_records`     → `biz_contract_approval`（旧数据为空，有则按 uuid 幂等迁移）

幂等口径：合约按 `uuid=旧合约 id` upsert；目标行按 `uuid=targets_detail[].id` upsert，
旧数据缺失 id 时用 `target_<合约id>_<序号>` 兜底。迁移脚本只清理自己写入的目标行
（uuid 以 `target_` 开头），不会删除业务侧后来新增的目标。

执行顺序：必须在 `etl_p1_org` 之后（依赖已迁移的部门/周期/部门属性）。

用法：
    cd backend && uv run python -m scripts.etl_p2_contract --dry-run   # 默认，只统计不写库
    cd backend && uv run python -m scripts.etl_p2_contract --apply     # 写库，可重复执行
    # 目标库默认取 env/.env.dev；隔离库用 --target-url 或 PERFFAST_TARGET_URL 覆盖
"""

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.contract.model import ContractApprovalModel, ContractModel, ContractTargetModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel  # noqa: F401  RoleModel 关系映射依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.role.model import RoleModel  # noqa: F401  DeptModel.roles 关系映射依赖
from app.modules.system.user.model import UserModel, UserRolesModel  # noqa: F401  UserModel 关系映射依赖

# 源库镜像由妙搭 JSONL 重建（29 张表），默认指向 audit_miaoda_src；可用 --source-url / MIAODA_SOURCE_URL 覆盖。
DEFAULT_SOURCE_URL = os.getenv(
    "MIAODA_SOURCE_URL",
    "postgresql+asyncpg://postgres:123456@127.0.0.1:5436/audit_miaoda_src",
)
TARGET_SOURCES = frozenset({"strategy", "library", "ai", "manual"})
MIGRATED_TARGET_PREFIX = "target_"
MIGRATED_APPROVAL_PREFIX = "approval_"
ERROR_LOG = Path(__file__).resolve().with_name("etl_p2_contract.errors.log")


@dataclass
class Stat:
    """单类对象计数。"""

    read: int = 0
    new: int = 0
    updated: int = 0
    deleted: int = 0
    errors: int = 0
    error_messages: list[str] = field(default_factory=list)

    def line(self, label: str) -> str:
        return f"  {label:<22} 读取 {self.read:>4}   新增 {self.new:>4}   更新 {self.updated:>4}   清理 {self.deleted:>4}   异常 {self.errors:>4}"


def parse_decimal(value: Any) -> Decimal | None:
    """旧 JSONB 里的权重/赋分上限是字符串，空串表示未填；非法值记 0 前的 None 并上抛。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"无法解析为数字: {value!r}") from exc


def normalize_json(value: Any) -> Any:
    """asyncpg 的 JSONB 默认返回字符串，这里统一成 Python 对象。"""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return value


def target_items(contract_row: dict[str, Any]) -> list[dict[str, Any]]:
    """解析 targets_detail：支持数组或 `{targets: [...]}` 两种历史形态。"""
    payload = normalize_json(contract_row.get("targets_detail"))
    if isinstance(payload, dict):
        payload = payload.get("targets")
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def approval_items(contract_row: dict[str, Any]) -> list[dict[str, Any]]:
    payload = normalize_json(contract_row.get("approval_records"))
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def status_of(value: Any) -> str:
    """旧审批状态 → 新 7 态；旧库的中间态（submitted/review_approved…）归一到对应待办态。"""
    mapping = {
        "submitted": "pending_review",
        "review_approved": "pending_emt",
        "emt_approved": "pending_coo",
        "coo_approved": "pending_ceo",
    }
    text = str(value or "draft")
    if text in {"draft", "pending_review", "pending_emt", "pending_coo", "pending_ceo", "ceo_approved", "rejected"}:
        return text
    return mapping.get(text, "draft")


def sign_status_of(value: Any) -> str:
    text = str(value or "unsigned")
    return text if text in {"unsigned", "sign_initiated", "party_b_signed", "both_signed"} else "unsigned"


async def load_source(source_url: str) -> list[dict[str, Any]]:
    """从源库只读合约主表；`targets` 表刻意不读（已成孤儿）。"""
    engine = create_async_engine(source_url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    """
                    SELECT id::text AS id, dept_name, period, approval_status, sign_status,
                           emt_open_id, emt_name, party_a_open_id, party_a_name,
                           party_b_open_id, party_b_name, targets_detail, approval_records,
                           submitted_at, signed_at, party_b_signed_at, party_a_signed_at,
                           submit_count, _created_at AS created_at, _updated_at AS updated_at
                    FROM contracts
                    ORDER BY _created_at, id
                    """
                )
            )
            rows = [dict(row) for row in result.mappings()]
    finally:
        await engine.dispose()
    return rows


async def load_target_maps(db: AsyncSession) -> tuple[dict[str, DeptModel], dict[int, DeptProfileModel], dict[str, int], dict[str, PeriodModel]]:
    """目标库映射：部门按名称、用户按 open_id（username）、周期按编码。"""
    depts = {dept.name: dept for dept in (await db.execute(select(DeptModel).where(DeptModel.is_deleted.is_(False)))).scalars().all()}
    profiles = {
        profile.dept_id: profile
        for profile in (await db.execute(select(DeptProfileModel).where(DeptProfileModel.is_deleted.is_(False)))).scalars().all()
    }
    users = {user.username: user.id for user in (await db.execute(select(UserModel).where(UserModel.username.is_not(None)))).scalars().all()}
    periods = {period.period_code: period for period in (await db.execute(select(PeriodModel))).scalars().all()}
    return depts, profiles, users, periods


async def upsert_contract(
    db: AsyncSession,
    row: dict[str, Any],
    *,
    dept: DeptModel,
    profile: DeptProfileModel | None,
    period: PeriodModel,
    users: dict[str, int],
    apply: bool,
    stat: Stat,
) -> ContractModel | None:
    """按 uuid 幂等写入合约主体。dry-run 不写库，只按是否存在计数。"""
    existing = await db.scalar(select(ContractModel).where(ContractModel.uuid == str(row["id"])))
    values = {
        "period_id": period.id,
        "dept_id": dept.id,
        "dept_name": dept.name,
        "dept_type": profile.dept_type if profile else "",
        "owner_name": profile.head_name if profile else "",
        "approval_status": status_of(row.get("approval_status")),
        "sign_status": sign_status_of(row.get("sign_status")),
        "submit_count": int(row.get("submit_count") or 0),
        "emt_id": users.get(str(row.get("emt_open_id") or "")),
        "emt_name": str(row.get("emt_name") or ""),
        "party_a_id": users.get(str(row.get("party_a_open_id") or "")),
        "party_a_name": str(row.get("party_a_name") or ""),
        "party_b_id": users.get(str(row.get("party_b_open_id") or "")),
        "party_b_name": str(row.get("party_b_name") or ""),
        "submitted_time": row.get("submitted_at"),
        "party_b_signed_time": row.get("party_b_signed_at"),
        "party_a_signed_time": row.get("party_a_signed_at"),
        "signed_time": row.get("signed_at"),
        "created_time": row.get("created_at") or datetime.now(),
        "updated_time": row.get("updated_at") or datetime.now(),
    }
    if existing is None:
        stat.new += 1
        if not apply:
            return None
        contract = ContractModel(uuid=str(row["id"]), is_deleted=False, **values)
        db.add(contract)
        await db.flush()
        return contract
    stat.updated += 1
    if not apply:
        return existing
    for key, value in values.items():
        setattr(existing, key, value)
    await db.flush()
    return existing


def target_values(item: dict[str, Any], *, contract_id: int, seq: int) -> dict[str, Any]:
    """JSONB 一行 → 目标行字段；字段名兼容旧前端两次改名（strategy / strategyLevel2Name）。"""
    source = str(item.get("source") or "manual")
    return {
        "contract_id": contract_id,
        "seq": seq,
        "source": source if source in TARGET_SOURCES else "manual",
        "strategy_name": item.get("strategyLevel2Name") or item.get("strategy") or None,
        "index_name": item.get("indexName") or None,
        "index_type": item.get("indexType") or None,
        "measure_dimension": item.get("measurementDimension") or None,
        "annual_target": item.get("annualTargetValue") or None,
        "weight": parse_decimal(item.get("weight")),
        "cap_score": parse_decimal(item.get("capScore")),
        "strategy_level2_id": str(item["strategyLevel2Id"]) if item.get("strategyLevel2Id") else None,
        "index_library_id": str(item["indexLibraryId"]) if item.get("indexLibraryId") else None,
        # 旧 JSONB 的 improvementNote 就是初审对单条指标的意见，落到四列意见的初审列
        "review_opinion": item.get("improvementNote") or None,
    }


async def upsert_targets(db: AsyncSession, contract: ContractModel, row: dict[str, Any], *, apply: bool, stat: Stat) -> int:
    """按 uuid 幂等重建目标行；返回本源合约的目标条数。"""
    items = target_items(row)
    existing_rows = (
        (await db.execute(select(ContractTargetModel).where(ContractTargetModel.contract_id == contract.id))).scalars().all()
    )
    existing = {target.uuid: target for target in existing_rows}
    kept: set[str] = set()
    for seq, item in enumerate(items, start=1):
        target_uuid = str(item.get("id") or f"{MIGRATED_TARGET_PREFIX}{row['id']}_{seq}")
        kept.add(target_uuid)
        values = target_values(item, contract_id=contract.id, seq=seq)
        current = existing.get(target_uuid)
        if current is None:
            stat.new += 1
            if apply:
                db.add(ContractTargetModel(uuid=target_uuid, is_deleted=False, **values))
        else:
            stat.updated += 1
            if apply:
                for key, value in values.items():
                    setattr(current, key, value)
    # 清理迁移脚本自己写过、但源数据已不存在的目标行（业务侧新增的 uuid4 不受影响）
    for target_uuid, target in existing.items():
        if target_uuid.startswith(MIGRATED_TARGET_PREFIX) and target_uuid not in kept:
            stat.deleted += 1
            if apply:
                await db.delete(target)
    if apply:
        await db.flush()
    return len(items)


async def migrate_approvals(db: AsyncSession, contract: ContractModel, row: dict[str, Any], *, apply: bool, stat: Stat) -> int:
    """迁移旧 approval_records（当前源数据为空；有则按 uuid 幂等写入时间轴）。"""
    items = approval_items(row)
    contract_uuid = str(row["id"])
    existing = {
        record.uuid: record
        for record in (await db.execute(select(ContractApprovalModel).where(ContractApprovalModel.contract_id == contract.id))).scalars().all()
    }
    kept: set[str] = set()
    for index, item in enumerate(items, start=1):
        record_uuid = f"{MIGRATED_APPROVAL_PREFIX}{contract_uuid}_{index}"
        kept.add(record_uuid)
        role = str(item.get("role") or "")
        stage = str(item.get("stage") or "review")
        conclusion = str(item.get("conclusion") or "approved")
        action = "submit" if role == "submitter" else ("approve" if conclusion == "approved" else "reject")
        operated_time = item.get("time")
        values = {
            "contract_id": contract.id,
            "round": int(item.get("round") or 1),
            "node": "submit" if role == "submitter" else stage,
            "action": "resubmit" if role == "submitter" and int(item.get("round") or 1) > 1 else action,
            "operator_id": None,
            "operator_name": str(item.get("approverName") or ""),
            "comment": item.get("comment") or None,
            "adjustments": item.get("targetAdjustments") or None,
            "operated_time": datetime.fromisoformat(str(operated_time).replace("Z", "+00:00")) if operated_time else datetime.now(),
        }
        current = existing.get(record_uuid)
        if current is None:
            stat.new += 1
            if apply:
                db.add(ContractApprovalModel(uuid=record_uuid, is_deleted=False, **values))
        else:
            stat.updated += 1
            if apply:
                for key, value in values.items():
                    setattr(current, key, value)
    for record_uuid, record in existing.items():
        if record_uuid.startswith(MIGRATED_APPROVAL_PREFIX) and record_uuid not in kept:
            stat.deleted += 1
            if apply:
                await db.delete(record)
    if apply:
        await db.flush()
    return len(items)


async def verify(db: AsyncSession, expected: dict[int, int], errors: list[str]) -> None:
    """逐合约核对：迁移写入的目标行数 = targets_detail 条数。"""
    for contract_id, count in expected.items():
        migrated = (
            await db.execute(
                select(func.count())
                .select_from(ContractTargetModel)
                .where(
                    ContractTargetModel.contract_id == contract_id,
                    ContractTargetModel.uuid.like(f"{MIGRATED_TARGET_PREFIX}%"),
                    ContractTargetModel.is_deleted.is_(False),
                )
            )
        ).scalar() or 0
        flag = "PASS" if migrated == count else "FAIL"
        print(f"  [{flag}] 合约 {contract_id}: targets_detail {count} 条 → biz_contract_target {migrated} 条")
        if migrated != count:
            errors.append(f"合约 {contract_id} 目标行数不一致：期望 {count}，实际 {migrated}")


async def run(source_url: str, apply: bool, target_url: str | None = None) -> int:
    target_engine, target_session = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    print(f"源库：{source_url}")
    print(f"目标库：{target_url or 'app.config.settings（env/.env.dev）'}")
    print(f"模式：{'APPLY（写目标库）' if apply else 'DRY-RUN（只统计，不写库）'}")
    source_rows = await load_source(source_url)
    print(f"源 contracts 行数：{len(source_rows)}；targets_detail 目标总数：{sum(len(target_items(row)) for row in source_rows)}")

    contracts = Stat()
    targets = Stat()
    approvals = Stat()
    errors: list[str] = []
    expected: dict[int, int] = {}

    async with target_session() as session, session.begin():
        depts, profiles, users, periods = await load_target_maps(session)
        for row in source_rows:
            contracts.read += 1
            dept = depts.get(str(row.get("dept_name") or ""))
            period = periods.get(str(row.get("period") or ""))
            if dept is None:
                contracts.errors += 1
                errors.append(f"合约 {row['id']}：目标库找不到部门「{row.get('dept_name')}」")
                continue
            if period is None:
                contracts.errors += 1
                errors.append(f"合约 {row['id']}：目标库找不到周期「{row.get('period')}」")
                continue
            try:
                contract = await upsert_contract(
                    session,
                    row,
                    dept=dept,
                    profile=profiles.get(dept.id),
                    period=period,
                    users=users,
                    apply=apply,
                    stat=contracts,
                )
                if contract is None:
                    # dry-run 新建：按源目标数计入「待新增」，不写库
                    targets.read += len(target_items(row))
                    targets.new += len(target_items(row))
                    approvals.read += len(approval_items(row))
                    approvals.new += len(approval_items(row))
                    continue
                targets.read += len(target_items(row))
                count = await upsert_targets(session, contract, row, apply=apply, stat=targets)
                expected[contract.id] = count
                approvals.read += len(approval_items(row))
                await migrate_approvals(session, contract, row, apply=apply, stat=approvals)
            except Exception as exc:  # noqa: BLE001 —— 迁移脚本需要逐条收集异常，不中断其它合约
                contracts.errors += 1
                errors.append(f"合约 {row['id']}：{type(exc).__name__}: {exc}")

    print(contracts.line("biz_contract"))
    print(targets.line("biz_contract_target"))
    print(approvals.line("biz_contract_approval"))
    if apply and not errors:
        async with target_session() as session:
            await verify(session, expected, errors)
            total = await session.scalar(select(func.count()).select_from(ContractModel).where(ContractModel.is_deleted.is_(False)))
            total_targets = await session.scalar(select(func.count()).select_from(ContractTargetModel).where(ContractTargetModel.is_deleted.is_(False)))
            print(f"  目标库现状：biz_contract {total} 行 / biz_contract_target {total_targets} 行")
    if target_engine is not None:
        await target_engine.dispose()
    if errors:
        ERROR_LOG.write_text("\n".join(errors) + "\n", encoding="utf-8")
        print(f"\n存在 {len(errors)} 条异常（明细见 {ERROR_LOG}）：")
        for message in errors:
            print(f"  - {message}")
        return 1
    print("\n迁移完成，行数核对全部通过。")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="妙搭经营合约 → PerfFast P2 数据迁移")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="只统计不写库（默认）")
    group.add_argument("--apply", action="store_true", help="写目标库；幂等，可重复执行")
    parser.add_argument("--source-url", default=DEFAULT_SOURCE_URL, help="源库 SQLAlchemy 异步连接串（只读）")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings（env/.env.dev）",
    )
    args = parser.parse_args()
    sys.exit(asyncio.run(run(source_url=args.source_url, apply=args.apply, target_url=args.target_url)))


if __name__ == "__main__":
    main()
