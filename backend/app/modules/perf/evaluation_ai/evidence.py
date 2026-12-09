"""P8.1 数据证据匹配与确定性质量校验。

证据来源固定为 P7 的 ``data-collection-evidence/v1``（经 ``ReviewService`` 字段裁剪后
挂在自评行上）。匹配优先级：稳定指标 UUID → 名称快照 → 需求正文结构化命中；
正文命中只产候选，不自动成为正式评分证据。单位/周期/部门/状态不满足时明确标冲突。
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from app.modules.perf.contract_ai.schema import ContractRuleResult
from app.modules.perf.demand.demand_schema import DemandEvidenceItemSchema
from app.modules.perf.review.schema import SelfEvalOutSchema

SCENARIO = "评价数据质量"
QUALITY_VERSION = "contract-evaluation-review/v1"

_NUMBER = re.compile(r"[-+]?\d[\d,，]*(?:\.\d+)?")
_UNITS = (
    "万元", "亿元", "小时", "分钟", "GB", "MB", "个", "项", "人", "天", "次",
    "分", "件", "台", "套", "份", "篇", "元", "万", "亿", "%", "％",
)
_UNIT_ALIAS = {"％": "%", "万元": "万", "亿元": "亿", "小时": "小时", "分钟": "分"}


@dataclass(frozen=True)
class Measure:
    raw: str
    value: Decimal | None
    unit: str
    parseable: bool
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "raw": self.raw,
            "value": None if self.value is None else str(self.value),
            "unit": self.unit,
            "parseable": self.parseable,
            "reason": self.reason,
        }


def _normalize_unit(unit: str) -> str:
    return _UNIT_ALIAS.get(unit, unit)


def parse_measure(raw: str | None) -> Measure:
    """从目标/实际值原文解析单一数值与单位；多值、区间、无数字一律不猜。"""
    text = (raw or "").strip()
    if not text:
        return Measure(raw="", value=None, unit="", parseable=False, reason="未填写")
    numbers = [item.replace(",", "").replace("，", "") for item in _NUMBER.findall(text)]
    if not numbers:
        return Measure(raw=text, value=None, unit="", parseable=False, reason="未识别到数值")
    if len(numbers) > 1:
        return Measure(
            raw=text,
            value=None,
            unit="",
            parseable=False,
            reason="包含多个数值（区间或多口径），无法确定单一完成值",
        )
    try:
        value = Decimal(numbers[0])
    except (InvalidOperation, ValueError):
        return Measure(raw=text, value=None, unit="", parseable=False, reason="数值格式无法解析")
    unit = ""
    for candidate in _UNITS:
        if candidate in text:
            unit = _normalize_unit(candidate)
            break
    return Measure(raw=text, value=value, unit=unit, parseable=True)


def _evidence_refs(evidence: DemandEvidenceItemSchema) -> Iterable[Any]:
    return evidence.supporting_indexes or []


def _match_one(
    item: SelfEvalOutSchema, evidence: DemandEvidenceItemSchema
) -> tuple[str, list[str], bool, bool, bool]:
    """返回 (匹配方式, 依据, 周期一致, 部门一致, 状态可用)。"""
    refs = list(_evidence_refs(evidence))
    stable = bool(item.index_library_uuid) and any(
        ref.index_uuid and ref.index_uuid == item.index_library_uuid for ref in refs
    )
    same_name = bool(item.index_name) and any(
        ref.index_name and ref.index_name == item.index_name for ref in refs
    )
    content_hit = bool(item.index_name) and item.index_name in (evidence.demand_content or "")
    method = "stable_id" if stable else "name_snapshot" if same_name else "content_overlap" if content_hit else "none"

    basis: list[str] = []
    if stable:
        basis.append(f"指标 UUID 精确匹配：{item.index_library_uuid}")
    if same_name:
        basis.append(f"指标名称快照匹配：{item.index_name}")
    if content_hit and not stable and not same_name:
        basis.append("需求正文包含指标名称（仅语义候选，需人工确认）")

    period_ok = evidence.period_id == item.period_id
    if not period_ok:
        basis.append(f"证据周期 {evidence.period_code or evidence.period_id} 与评价周期不一致")
    dept_ok = evidence.relation in {"applied", "both"} or evidence.provider_dept_id == item.dept_id
    if not dept_ok:
        basis.append("证据承接/应用部门与当前考核部门不一致")
    status_ok = evidence.status == "completed" and not evidence.is_overdue
    if not status_ok:
        basis.append(f"证据状态为 {evidence.status}，尚未形成已确认数据")
    return method, basis, period_ok, dept_ok, status_ok


def match_evidence(
    item: SelfEvalOutSchema, period_code: str
) -> tuple[str, list[str], list[dict[str, Any]]]:
    """匹配一条评价指标，返回 (匹配状态, 依据, 证据明细)。"""
    rows: list[dict[str, Any]] = []
    statuses: list[str] = []
    basis_all: list[str] = []
    for evidence in item.evidence or []:
        method, basis, period_ok, dept_ok, status_ok = _match_one(item, evidence)
        if method == "none":
            continue
        if not period_ok or not dept_ok:
            status = "conflict"
        elif method == "content_overlap":
            status = "pending"
        elif not status_ok:
            status = "pending"
        else:
            status = "confirmed"
        statuses.append(status)
        basis_all.extend(basis)
        rows.append(
            {
                "demand_id": evidence.demand_id,
                "demand_content": evidence.demand_content,
                "status": evidence.status,
                "is_overdue": evidence.is_overdue,
                "data_source": evidence.data_source or "",
                "provider_dept_name": evidence.provider_dept_name or "",
                "owner_name": evidence.owner_name or "",
                "submitted_at": evidence.submitted_at.isoformat() if evidence.submitted_at else "",
                "update_note": evidence.update_note or "",
                "period_code": evidence.period_code,
                "relation": evidence.relation,
                "attachments": [item.model_dump(mode="json") for item in evidence.attachments],
                "data_links": [item.model_dump(mode="json") for item in evidence.data_links],
                "supporting_indexes": [item.model_dump(mode="json") for item in evidence.supporting_indexes],
                "match_method": method,
                "match_basis": basis,
                "locator": f"biz_data_demand#{evidence.demand_id}（{period_code}）",
                "data_version": evidence.submitted_at.isoformat() if evidence.submitted_at else "",
            }
        )
    if "conflict" in statuses:
        overall = "conflict"
    elif "confirmed" in statuses:
        overall = "confirmed"
    elif "pending" in statuses:
        overall = "pending"
    else:
        overall = "none"
    return overall, list(dict.fromkeys(basis_all)), rows


def _rule(
    code: str,
    name: str,
    status: str,
    *,
    object_: str,
    facts: list[str],
    location: str = "",
    suggestion: str = "",
) -> ContractRuleResult:
    return ContractRuleResult(
        code=code,
        name=name,
        version=QUALITY_VERSION,
        scenario=SCENARIO,
        object=object_,
        status=status,  # type: ignore[arg-type]
        blocking=False,
        facts=facts,
        location=location,
        suggestion=suggestion,
    )


def quality_for_item(
    item: SelfEvalOutSchema,
    match_status: str,
    evidence: list[dict[str, Any]],
    *,
    period_code: str,
) -> list[ContractRuleResult]:
    """单指标确定性数据质量规则；没有明确业务口径的检查如实标 unassessed。"""
    name = item.index_name or "未命名指标"
    target = parse_measure(item.annual_target)
    actual = parse_measure(item.actual_value)
    results: list[ContractRuleResult] = []

    if not (item.actual_value or "").strip():
        results.append(
            _rule(
                "data-actual-missing", "实际完成值缺失", "warn",
                object_=name, facts=["实际完成值为空"], location=name,
                suggestion="补充实际完成值；没有数据时不要用 0 代替",
            )
        )
    if match_status == "none":
        results.append(
            _rule(
                "data-evidence-missing", "数据证据缺失", "warn",
                object_=name, facts=["未匹配到数据合集证据"], location=name,
                suggestion="补充支撑数据需求或上传可追溯证据",
            )
        )
    elif match_status == "conflict":
        conflicts = [
            basis for row in evidence for basis in row.get("match_basis", [])
            if "不一致" in basis
        ]
        results.append(
            _rule(
                "data-evidence-conflict", "数据证据冲突", "fail",
                object_=name, facts=conflicts or ["证据周期/部门与当前评价不一致"],
                location="；".join(f"biz_data_demand#{row['demand_id']}" for row in evidence),
                suggestion="核对证据周期、承接部门与应用部门后再用于评价",
            )
        )
    elif match_status == "pending":
        results.append(
            _rule(
                "data-evidence-pending", "数据证据待确认", "warn",
                object_=name, facts=["证据尚未完成/已逾期，或仅正文名称命中"],
                location="；".join(f"biz_data_demand#{row['demand_id']}" for row in evidence),
                suggestion="待数据合集确认后再引用；不得自动作为正式评分证据",
            )
        )

    demand_ids = [row["demand_id"] for row in evidence]
    if len(demand_ids) != len(set(demand_ids)):
        results.append(
            _rule(
                "data-evidence-duplicate", "数据证据重复", "warn",
                object_=name, facts=["同一数据需求被重复挂到当前指标"],
                location=name, suggestion="去重后再作为评价依据",
            )
        )

    if target.parseable and actual.parseable:
        if target.unit and actual.unit and target.unit != actual.unit:
            results.append(
                _rule(
                    "data-unit-conflict", "数据单位冲突", "warn",
                    object_=name,
                    facts=[f"目标单位 {target.unit}，实际单位 {actual.unit}"],
                    location=name, suggestion="统一单位并换算后再比较",
                )
            )
        elif target.unit and not actual.unit:
            results.append(
                _rule(
                    "data-unit-missing", "实际值缺少单位", "warn",
                    object_=name, facts=[f"目标单位为 {target.unit}，实际值未标明单位"],
                    location=name, suggestion="补充实际完成值单位",
                )
            )

    for row in evidence:
        traceable = bool(
            (row.get("data_source") or "").strip()
            or (row.get("attachments") or [])
            or (row.get("data_links") or [])
            or (row.get("update_note") or "").strip()
        )
        if not traceable:
            results.append(
                _rule(
                    "data-source-untraceable", "数据来源不可追溯", "warn",
                    object_=name,
                    facts=[f"数据需求 #{row['demand_id']} 未提供来源、附件、链接或填报说明"],
                    location=row.get("locator", ""),
                    suggestion="由数据承接方补充来源或原始记录",
                )
            )
        refs = row.get("supporting_indexes") or []
        ref_names = {str(ref.get("index_name") or "") for ref in refs if ref.get("index_name")}
        if ref_names and item.index_name and item.index_name not in ref_names:
            results.append(
                _rule(
                    "data-index-version", "指标名称快照不一致", "warn",
                    object_=name,
                    facts=[f"证据引用名称：{'、'.join(sorted(ref_names))}；当前评价名称：{item.index_name}"],
                    location=row.get("locator", ""),
                    suggestion="核对指标是否改名或引用错误；按稳定 UUID 重新关联",
                )
            )
        if row.get("period_code") and row["period_code"] != period_code:
            results.append(
                _rule(
                    "data-period-conflict", "考核周期冲突", "fail",
                    object_=name,
                    facts=[f"证据周期 {row['period_code']}，评价周期 {period_code}"],
                    location=row.get("locator", ""),
                    suggestion="只引用同一考核周期的数据",
                )
            )

    # 契约没有统计口径字段：不能按 PASS 处理，明确未评估。
    results.append(
        _rule(
            "data-scope-unassessed", "数据统计口径", "unassessed",
            object_=name, facts=["data-collection-evidence/v1 未提供结构化统计口径字段"],
            location=name, suggestion="由业务确认口径字段后再启用自动校验",
        )
    )
    # 当前没有经业务确认的异常值阈值：不擅自判定超范围。
    results.append(
        _rule(
            "data-range-unassessed", "异常值范围", "unassessed",
            object_=name,
            facts=[f"目标 {item.annual_target or '未填'} / 实际 {item.actual_value or '未填'}"],
            location=name, suggestion="业务确认异常值阈值后才可自动提示或阻断",
        )
    )
    return results


_STATUS_ORDER = {"fail": 3, "warn": 2, "pass": 1, "unassessed": 0}


def merge_quality(results: Iterable[ContractRuleResult]) -> list[ContractRuleResult]:
    """按规则编号合并多指标结论：状态取最严重，事实与位置聚合。"""
    merged: dict[str, ContractRuleResult] = {}
    for result in results:
        current = merged.get(result.code)
        if current is None:
            merged[result.code] = result.model_copy(
                update={"facts": list(result.facts), "location": result.location}
            )
            continue
        worst = result if _STATUS_ORDER.get(result.status, 0) > _STATUS_ORDER.get(current.status, 0) else current
        merged[result.code] = current.model_copy(
            update={
                "status": worst.status,
                "facts": list(dict.fromkeys([*current.facts, *result.facts])),
                "location": "；".join(filter(None, [current.location, result.location])),
            }
        )
    return list(merged.values())


def summarize_quality(results: Iterable[ContractRuleResult]) -> dict[str, int]:
    summary = {"pass": 0, "warn": 0, "fail": 0, "unassessed": 0}
    for result in results:
        summary[result.status] = summary.get(result.status, 0) + 1
    return summary
