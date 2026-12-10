"""同类组织合约对标（总裁办运营审核视角）。

可比口径（不新增业务规则）：
- 同一考核周期 + 同一部门类型（`biz_contract.dept_type` 快照）的其他部门合约；
- 只比较提交过的合约（`submit_count > 0`），草稿不参与；
- 只读取当前身份数据范围内的部门：EMT 一般只有本部门，对标为空并明确说明原因，
  不能因为「运营视角」而突破跨部门权限；
- 全部输出都是描述性统计（中位数 / 区间 / 同名指标目标值差异），``flags`` 是启发式
  差异提示（倍数阈值 2 倍），缺少正式业务阈值时只提示、不阻断审批。
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from statistics import median
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.perf.constants import ATTRIBUTE_RANK, ATTRIBUTE_WEIGHT
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.period.model import PeriodModel

from .schema import ContractAiTargetIn

MAX_PEER_ORGS = 30
MAX_TARGET_DIFFS = 8
# 启发式提示倍数：只用于生成「差异较大」提示，不是业务规则，也不参与阻断。
DEVIATION_RATIO = 2.0


def _normalized(name: str | None) -> str:
    return (name or "").strip().lower()


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _attribute(value: str | None) -> str:
    if value == "红黑榜指标":
        return ATTRIBUTE_RANK
    return value or ATTRIBUTE_WEIGHT


def _median(values: Sequence[float]) -> float:
    return round(float(median(values)), 2) if values else 0.0


def _share(targets: list[dict[str, Any]], key: str) -> dict[str, float]:
    total = len(targets)
    counts: dict[str, int] = {}
    for target in targets:
        name = str(target.get(key) or "未填写")
        counts[name] = counts.get(name, 0) + 1
    return {name: round(count * 100 / total, 1) for name, count in counts.items()} if total else {}


def _duplicates(targets: list[dict[str, Any]]) -> int:
    seen: dict[str, int] = {}
    for target in targets:
        name = _normalized(target.get("index_name"))
        if name:
            seen[name] = seen.get(name, 0) + 1
    return sum(1 for count in seen.values() if count > 1)


def _non_weight_with_weight(targets: list[dict[str, Any]]) -> int:
    return sum(
        1
        for target in targets
        if _attribute(target.get("attribute")) != ATTRIBUTE_WEIGHT
        and (target.get("weight") or Decimal("0")) != 0
    )


def _missing_definition(targets: list[dict[str, Any]]) -> int:
    return sum(1 for target in targets if not str(target.get("measure_dimension") or "").strip())


def _max_weight(targets: list[dict[str, Any]]) -> float:
    values = [
        float(target["weight"])
        for target in targets
        if _attribute(target.get("attribute")) == ATTRIBUTE_WEIGHT and target.get("weight") is not None
    ]
    return round(max(values), 2) if values else 0.0


def _profile(targets: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "count": len(targets),
        "types": _share(targets, "index_type"),
        "attributes": _share(targets, "attribute"),
        "max_weight": _max_weight(targets),
        "duplicates": _duplicates(targets),
        "non_weight_with_weight": _non_weight_with_weight(targets),
        "missing_definition": _missing_definition(targets),
    }


def _distribution(current: dict[str, float], peers: list[dict[str, float]]) -> list[dict[str, Any]]:
    keys = sorted(set(current) | {key for share in peers for key in share})
    rows = []
    for key in keys:
        values = [share.get(key, 0.0) for share in peers]
        rows.append(
            {
                "key": key,
                "current": round(current.get(key, 0.0), 1),
                "median": _median(values),
                "average": round(sum(values) / len(values), 1) if values else 0.0,
            }
        )
    return rows


def _target_diffs(
    current_targets: list[dict[str, Any]],
    peers: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """同名指标的目标值差异；只比较双方都有的指标，不同名的不硬凑。"""
    peer_index: dict[str, list[tuple[str, str]]] = {}
    peer_names: dict[str, str] = {}
    for peer in peers:
        for target in peer["targets"]:
            name = _normalized(target.get("index_name"))
            if name:
                peer_index.setdefault(name, []).append((peer["dept_name"], target.get("annual_target") or ""))
                peer_names.setdefault(name, target.get("index_name") or "")
    rows: list[dict[str, Any]] = []
    peers_only: list[str] = []
    current_names = {_normalized(target.get("index_name")) for target in current_targets if target.get("index_name")}
    for target in current_targets:
        name = _normalized(target.get("index_name"))
        values = peer_index.get(name)
        if not name or not values:
            continue
        distinct = sorted({value for _, value in values if value != ""})
        current_value = target.get("annual_target") or ""
        rows.append(
            {
                "index_name": target.get("index_name") or "",
                "current": current_value,
                "peers": [{"dept_name": dept, "target": value} for dept, value in values[:5]],
                "distinct": len(distinct),
                "differs": bool(distinct) and bool(current_value) and any(value != current_value for value in distinct),
            }
        )
        if len(rows) >= MAX_TARGET_DIFFS * 2:
            break
    for name in peer_index:
        if name not in current_names:
            peers_only.append(peer_names.get(name, name))
        if len(peers_only) >= MAX_TARGET_DIFFS:
            break
    return rows, sorted(set(peers_only))


def _history(peers: list[dict[str, Any]], previous: dict[str, Any] | None) -> dict[str, Any]:
    """按部门配对上一周期合约，统计同类组织指标名称的增减。"""
    if not previous or not previous.get("peers"):
        return {"available": False, "reason": "同类组织在上一个周期没有可对比的合约"}
    previous_names = {
        int(peer["dept_id"]): {_normalized(target.get("index_name")) for target in peer["targets"] if target.get("index_name")}
        for peer in previous["peers"]
    }
    added = removed = compared = 0
    counts: list[float] = []
    for peer in peers:
        before = previous_names.get(int(peer["dept_id"]))
        if before is None:
            continue
        names = {_normalized(target.get("index_name")) for target in peer["targets"] if target.get("index_name")}
        compared += 1
        counts.append(float(len(before)))
        added += len(names - before)
        removed += len(before - names)
    return {
        "available": compared > 0,
        "reason": "" if compared else "同类组织在上一个周期没有可对比的合约",
        "period_code": previous.get("period_code", ""),
        "orgs": compared,
        "median_count": _median(counts),
        "added": added,
        "removed": removed,
    }


def _flags(
    current: dict[str, Any],
    peer_profiles: list[dict[str, Any]],
    targets: list[dict[str, Any]],
    counts: dict[str, Any],
) -> list[str]:
    flags: list[str] = []
    if len(peer_profiles) >= 2 and counts["median"] > 0:
        if current["count"] >= DEVIATION_RATIO * counts["median"]:
            flags.append(f"指标数量 {current['count']} 条，同类组织中位数 {counts['median']} 条，差异超过 {DEVIATION_RATIO:g} 倍")
        elif current["count"] * DEVIATION_RATIO <= counts["median"]:
            flags.append(f"指标数量 {current['count']} 条，低于同类组织中位数 {counts['median']} 条的一半")
    for row in targets:
        if row["differs"] and len(flags) < MAX_TARGET_DIFFS:
            values = "、".join(f"{item['dept_name']} {item['target']}" for item in row["peers"][:3])
            flags.append(f"「{row['index_name']}」目标值与同类组织不一致：同类 {values}；当前 {row['current']}")
    peer_duplicates = _median([float(profile["duplicates"]) for profile in peer_profiles])
    if current["duplicates"] > peer_duplicates:
        flags.append(f"重复指标 {current['duplicates']} 组，同类组织中位数 {peer_duplicates:g} 组")
    peer_max = _median([profile["max_weight"] for profile in peer_profiles])
    if peer_max > 0 and current["max_weight"] >= DEVIATION_RATIO * peer_max:
        flags.append(f"单一指标最高权重 {current['max_weight']:g}%，同类组织中位数 {peer_max:g}%")
    peer_abnormal = _median([float(profile["non_weight_with_weight"]) for profile in peer_profiles])
    if current["non_weight_with_weight"] > peer_abnormal:
        flags.append(f"非权重指标填写权重 {current['non_weight_with_weight']} 行，同类组织中位数 {peer_abnormal:g} 行")
    return flags


def _unavailable(
    reason: str,
    *,
    period_code: str = "",
    dept_type: str = "",
    scope_note: str = "",
    history_reason: str = "没有同类组织，无法对比历史变化",
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """没有可比组织时的统一结构：明确原因，不返回任何统计值。"""
    return {
        "available": False,
        "reason": reason,
        "period_code": period_code,
        "dept_type": dept_type,
        "scope": scope_note,
        "orgs": [],
        "counts": {},
        "types": [],
        "attributes": [],
        "weights": {},
        "targets": [],
        "peers_only": [],
        "duplicates": {},
        "abnormal": {},
        "history": {"available": False, "reason": history_reason},
        "flags": [],
        "warnings": warnings or [],
    }


def compare_peers(
    *,
    period_code: str,
    dept_type: str,
    current_targets: list[dict[str, Any]],
    peers: list[dict[str, Any]],
    previous: dict[str, Any] | None = None,
    scope_note: str = "",
) -> dict[str, Any]:
    """纯函数：由当前合约与同类组织合约计算对标结果（无数据库、无模型调用）。"""
    if not peers:
        return _unavailable(
            scope_note or f"{period_code} 没有其他同类型（{dept_type}）部门已提交的合约",
            period_code=period_code,
            dept_type=dept_type,
            scope_note=scope_note,
            warnings=[scope_note] if scope_note else [],
        )

    current = _profile(current_targets)
    profiles = [_profile(peer["targets"]) for peer in peers]
    counts = {
        "current": current["count"],
        "median": _median([float(profile["count"]) for profile in profiles]),
        "min": min(profile["count"] for profile in profiles),
        "max": max(profile["count"] for profile in profiles),
        "average": round(sum(profile["count"] for profile in profiles) / len(profiles), 2),
    }
    targets, peers_only = _target_diffs(current_targets, peers)
    warnings: list[str] = []
    if len(peers) < 2:
        warnings.append("可比组织少于 2 个，对标只作参考")
    if scope_note:
        warnings.append(scope_note)
    return {
        "available": True,
        "reason": "",
        "period_code": period_code,
        "dept_type": dept_type,
        "scope": scope_note,
        "orgs": [
            {
                "dept_id": int(peer["dept_id"]),
                "dept_name": peer["dept_name"],
                "target_count": len(peer["targets"]),
                "approval_status": peer.get("approval_status", ""),
            }
            for peer in peers
        ],
        "counts": counts,
        "types": _distribution(current["types"], [profile["types"] for profile in profiles]),
        "attributes": _distribution(current["attributes"], [profile["attributes"] for profile in profiles]),
        "weights": {
            "current_max": current["max_weight"],
            "median_max": _median([profile["max_weight"] for profile in profiles]),
            "current_rows": current["count"],
        },
        "targets": targets,
        "peers_only": peers_only,
        "duplicates": {
            "current": current["duplicates"],
            "median": _median([float(profile["duplicates"]) for profile in profiles]),
        },
        "abnormal": {
            "current_non_weight_weighted": current["non_weight_with_weight"],
            "median_non_weight_weighted": _median([float(profile["non_weight_with_weight"]) for profile in profiles]),
            "current_missing_definition": current["missing_definition"],
            "median_missing_definition": _median([float(profile["missing_definition"]) for profile in profiles]),
        },
        "history": _history(peers, previous),
        "flags": _flags(current, profiles, targets, counts),
        "warnings": warnings,
    }


def _row(target: Any) -> dict[str, Any]:
    """草稿行与库内目标行字段同构，统一成对标用的最小结构。"""
    return {
        "index_name": target.index_name or "",
        "index_type": target.index_type or "",
        "attribute": _attribute(target.attribute),
        "measure_dimension": target.measure_dimension or "",
        "annual_target": target.annual_target or "",
        "weight": _decimal(target.weight),
    }


def current_rows(rows: Sequence[ContractAiTargetIn]) -> list[dict[str, Any]]:
    return [_row(row) for row in rows]


async def _load_targets(db: AsyncSession, contract_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not contract_ids:
        return {}
    rows = (
        await db.execute(
            select(ContractTargetModel).where(
                ContractTargetModel.contract_id.in_(contract_ids),
                ContractTargetModel.is_deleted.is_(False),
            )
        )
    ).scalars()
    grouped: dict[int, list[dict[str, Any]]] = {}
    for target in rows:
        grouped.setdefault(int(target.contract_id), []).append(_row(target))
    return grouped


async def peer_benchmark(
    db: AsyncSession,
    *,
    period_id: int,
    period_code: str,
    dept_id: int,
    dept_type: str,
    rows: Sequence[ContractAiTargetIn],
    scope: list[int] | None,
) -> dict[str, Any]:
    """读取同类组织合约并对标；数据范围由调用方按现有合约口径解析。"""
    if not dept_type:
        return _unavailable(
            "当前合约缺少部门类型快照，无法选择同类组织",
            period_code=period_code,
            history_reason="缺少部门类型",
            warnings=["合约没有部门类型快照；补齐后可选择同类组织对标"],
        )
    scope_note = "当前身份的数据范围只覆盖本部门，未做跨部门对标" if scope is not None else ""
    stmt = select(ContractModel).where(
        ContractModel.period_id == period_id,
        ContractModel.dept_type == dept_type,
        ContractModel.dept_id != dept_id,
        ContractModel.is_deleted.is_(False),
        ContractModel.submit_count > 0,
    )
    if scope is not None:
        stmt = stmt.where(ContractModel.dept_id.in_(scope or [-1]))
    contracts = list((await db.execute(
        stmt.order_by(ContractModel.dept_id, ContractModel.id).limit(MAX_PEER_ORGS)
    )).scalars())
    peer_ids = [int(contract.id) for contract in contracts]
    peer_targets = await _load_targets(db, peer_ids)
    peers = [
        {
            "dept_id": int(contract.dept_id),
            "dept_name": contract.dept_name or "",
            "approval_status": contract.approval_status or "",
            "targets": peer_targets.get(int(contract.id), []),
        }
        for contract in contracts
    ]

    previous: dict[str, Any] | None = None
    previous_period = (
        await db.execute(
            select(PeriodModel)
            .where(
                PeriodModel.period_code < period_code,
                PeriodModel.is_deleted.is_(False),
            )
            .order_by(PeriodModel.period_code.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if previous_period is not None and peers:
        prev_stmt = select(ContractModel).where(
            ContractModel.period_id == previous_period.id,
            ContractModel.dept_type == dept_type,
            ContractModel.dept_id.in_([peer["dept_id"] for peer in peers]),
            ContractModel.is_deleted.is_(False),
            ContractModel.submit_count > 0,
        )
        prev_contracts = list((await db.execute(prev_stmt.limit(MAX_PEER_ORGS))).scalars())
        prev_targets = await _load_targets(db, [int(contract.id) for contract in prev_contracts])
        # 同一部门在上一周期只取一份合约（多份时按 id 取最新）
        latest: dict[int, ContractModel] = {}
        for contract in prev_contracts:
            latest[int(contract.dept_id)] = contract
        previous = {
            "period_code": previous_period.period_code or "",
            "peers": [
                {
                    "dept_id": int(contract.dept_id),
                    "dept_name": contract.dept_name or "",
                    "targets": prev_targets.get(int(contract.id), []),
                }
                for contract in latest.values()
            ],
        }

    return compare_peers(
        period_code=period_code,
        dept_type=dept_type,
        current_targets=current_rows(rows),
        peers=peers,
        previous=previous,
        scope_note=scope_note,
    )
