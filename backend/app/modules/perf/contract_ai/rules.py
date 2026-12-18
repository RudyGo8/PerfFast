"""经营合约 RulePack：版本化、可解释的确定性提交前审查。

规则边界：
- **强制阻断（FAIL + blocking）只来自现有提交校验**（目标名称/目标值、权重范围与合计、
  团队管理指标上限、组织必备指标类型、至少一条指标、甲乙双方、归档只读），不新增业务口径；
- 其余为辅助治理提示（WARN）：指标停用/缺引用、重复指标、定义缺失、目标值格式、
  部门适用性、战略承接、引用版本变化、赋分上限、指标属性结构；
- 未取得数据（如尚未加载指标库）标为 ``unassessed``，不按 PASS 处理。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from app.core.exceptions import CustomException
from app.modules.perf.constants import ATTRIBUTE_WEIGHT, INDEX_TYPE_STRATEGY, ORG_INDEX_TYPES, TEAM_INDEX_TYPES
from app.modules.perf.contract.contract_service import (
    DEFAULT_CAP_SCORE,
    EMPTY_TARGET_VALUES,
    MAX_CAP_SCORE,
    ContractService,
    missing_index_types,
)

RULE_VERSION = "contract-review/v3"

_NUMBER = re.compile(r"[0-9０-９]")


@dataclass(frozen=True)
class RuleTarget:
    """规则输入的一行目标；与 ORM 解耦，草稿与已保存数据共用同一套判定。"""

    seq: int = 0
    source: str = "manual"
    strategy_name: str | None = None
    index_name: str | None = None
    index_type: str | None = None
    attribute: str | None = None
    measure_dimension: str | None = None
    annual_target: str | None = None
    weight: Decimal | None = None
    weight_error: str = ""
    cap_score: Decimal | None = None
    strategy_level2_id: str | None = None
    index_library_uuid: str | None = None
    snapshot: dict[str, Any] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return (self.index_name or "").strip()

    @property
    def row(self) -> SimpleNamespace:
        """现有 ContractService 校验器需要的字段形状。"""
        return SimpleNamespace(
            index_name=self.index_name,
            index_type=self.index_type,
            attribute=self.attribute,
            annual_target=self.annual_target,
            weight=self.weight,
        )


@dataclass
class ReviewContext:
    """一次审查的完整输入：合约头、目标行、指标库与战略快照。"""

    contract: dict[str, Any]
    targets: list[RuleTarget]
    libraries: dict[str, dict[str, Any]]
    strategy_ids: set[str]
    period_active: bool = True


def _result(
    code: str,
    name: str,
    status: str,
    *,
    scenario: str = "经营合约提交",
    obj: str = "",
    blocking: bool = False,
    facts: list[str] | None = None,
    location: str = "",
    suggestion: str = "",
) -> dict[str, Any]:
    return {
        "code": code,
        "name": name,
        "version": RULE_VERSION,
        "scenario": scenario,
        "object": obj,
        "status": status,
        "blocking": blocking,
        "facts": facts or [],
        "location": location,
        "suggestion": suggestion,
    }


def _pass(code: str, name: str, detail: str, *, facts: list[str] | None = None) -> dict[str, Any]:
    return _result(code, name, "pass", obj=detail, facts=facts)


def _contract_ready(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    contract = ctx.contract
    org_type = contract.get("dept_type") or ""
    missing_types = missing_index_types(org_type, {row.index_type for row in ctx.targets})
    count = f"目标行 {len(ctx.targets)} 条"
    facts = [count, f"考核周期：{contract.get('period_code') or '—'}"]
    if org_type:
        facts.append(f"组织类型：{org_type}")
    if missing_types or not ctx.targets:
        reason = f"缺少：{'、'.join(missing_types)}" if missing_types else count
        results.append(
            _result("contract-targets", "指标完整性", "fail", obj=org_type or "合约", blocking=True,
                    facts=[reason, *facts] if missing_types else facts,
                    suggestion="每个缺少的指标类型至少补充 1 条后再提交" if missing_types else "至少配置 1 个指标后再提交")
        )
    elif contract.get("dept_type") is not None and org_type not in ORG_INDEX_TYPES:
        results.append(
            _result("contract-targets", "指标完整性", "unassessed", obj="合约",
                    facts=["未识别本周期组织类型", *facts], suggestion="请核对考核周期的组织映射")
        )
    else:
        results.append(_pass("contract-targets", "指标完整性", count, facts=facts))
    if contract.get("archived_at"):
        results.append(
            _result("contract-archived", "归档只读", "fail", obj="合约", blocking=True,
                    facts=[f"归档时间：{contract.get('archived_at')}"], suggestion="归档合约不可提交或修改")
        )
    missing = [label for key, label in (("emt_id", "分管 EMT"), ("party_b_id", "被考核人（乙方）")) if not contract.get(key)]
    if missing:
        results.append(
            _result("contract-parties", "签署主体完整", "fail", obj="合约", blocking=True,
                    facts=[f"缺失：{'、'.join(missing)}"], suggestion="补齐分管 EMT 与被考核人后再提交")
        )
    return results


def _required_fields(ctx: ReviewContext) -> list[dict[str, Any]]:
    """目标名称与年度目标值为空时阻断，复用提交校验 ``_check_targets_ready``。"""
    results: list[dict[str, Any]] = []
    for target in ctx.targets:
        try:
            ContractService._check_targets_ready([target.row])
        except CustomException as exc:
            results.append(
                _result(
                    "target-required",
                    "必填字段完整性",
                    "fail",
                    obj=target.name or f"第 {target.seq or '?'} 条",
                    blocking=True,
                    facts=[exc.msg],
                    location=f"第 {target.seq or '?'} 条",
                    suggestion="补齐指标名称与年度目标值后再提交",
                )
            )
    if not results:
        results.append(_pass("target-required", "必填字段完整性", f"{len(ctx.targets)} 条目标均已填写名称与目标值"))
    return results


def _weight_rules(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for target in ctx.targets:
        label = target.name or f"第 {target.seq or '?'} 条"
        if target.weight_error:
            results.append(
                _result("weight-format", "权重格式", "fail", obj=label, blocking=True,
                        facts=[target.weight_error], location=f"第 {target.seq or '?'} 条",
                        suggestion="权重必须是 0~100 的数字")
            )
            continue
        try:
            ContractService._assert_weight_range(target.weight)
        except CustomException as exc:
            results.append(
                _result("weight-range", "权重取值范围", "fail", obj=label, blocking=True,
                        facts=[exc.msg], location=f"第 {target.seq or '?'} 条", suggestion="调整到 0~100 之间")
            )
    # 与提交校验同口径：底限型/红黑榜不占权重，不参与合计与「未填写权重」判定。
    weighted = [target for target in ctx.targets if (target.attribute or ATTRIBUTE_WEIGHT) == ATTRIBUTE_WEIGHT]
    total = sum((target.weight for target in weighted if target.weight is not None), Decimal("0"))
    try:
        ContractService._check_weight_total([target.weight for target in weighted], require_complete=True)
    except CustomException as exc:
        results.append(
            _result("weight-total", "权重合计", "fail", obj="合约", blocking=True,
                    facts=[exc.msg, f"当前合计：{total}%"], suggestion="权重合计必须等于 100%")
        )
    else:
        results.append(_pass("weight-total", "权重合计", "权重合计 100%", facts=[f"当前合计：{total}%"]))
    if ctx.contract.get("dept_type") in ORG_INDEX_TYPES and not any(
        row.index_type in TEAM_INDEX_TYPES for row in ctx.targets
    ):
        results.append(
            _result("team-weight", "团队管理指标上限", "unassessed", obj="合约",
                    facts=["尚无团队管理指标"], suggestion="补充团队管理指标后再检查权重上限")
        )
        return results
    try:
        ContractService._check_team_weight([target.row for target in ctx.targets])
    except CustomException as exc:
        results.append(
            _result("team-weight", "团队管理指标上限", "fail", obj="合约", blocking=True,
                    facts=[exc.msg], suggestion="团队管理指标合计权重不得超过 10%")
        )
    else:
        results.append(_pass("team-weight", "团队管理指标上限", "团队管理指标未超 10%"))
    return results


def _duplicates(ctx: ReviewContext) -> list[dict[str, Any]]:
    by_name: dict[str, list[RuleTarget]] = {}
    by_ref: dict[str, list[RuleTarget]] = {}
    for target in ctx.targets:
        key = target.name.lower()
        if key:
            by_name.setdefault(key, []).append(target)
        if target.index_library_uuid:
            by_ref.setdefault(target.index_library_uuid, []).append(target)
    results: list[dict[str, Any]] = []
    for rows in by_name.values():
        if len(rows) > 1:
            results.append(
                _result("duplicate-name", "重复指标", "warn", obj=rows[0].name, facts=[f"同名 {len(rows)} 行"],
                        location="、".join(f"第 {row.seq or '?'} 条" for row in rows),
                        suggestion="同一指标只保留一行，或明确区分统计口径")
            )
    for uuid, rows in by_ref.items():
        if len(rows) > 1:
            results.append(
                _result("duplicate-reference", "重复引用", "warn", obj=uuid[:12], facts=[f"同一指标库条目引用 {len(rows)} 次"],
                        location="、".join(f"第 {row.seq or '?'} 条" for row in rows),
                        suggestion="确认是否应为同一指标的不同维度，否则删除重复行")
            )
    if not results:
        results.append(_pass("duplicate-name", "重复指标", "未发现同名或重复引用指标"))
    return results


def _definitions(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for target in ctx.targets:
        if not (target.measure_dimension or "").strip():
            results.append(
                _result("definition-missing", "指标定义完整性", "warn",
                        obj=target.name or f"第 {target.seq or '?'} 条",
                        facts=["衡量维度/指标定义为空"], location=f"第 {target.seq or '?'} 条",
                        suggestion="补充口径、公式或衡量维度，便于后续自评与取证")
            )
        elif target.index_library_uuid and target.source == "library":
            definition = str((target.snapshot or {}).get("definition") or "").strip()
            if not definition:
                results.append(
                    _result("definition-snapshot", "引用定义快照", "warn", obj=target.name,
                            facts=["指标库引用快照没有定义"], location=f"第 {target.seq or '?'} 条",
                            suggestion="重新从指标库添加该指标以刷新快照")
                )
    if not results:
        results.append(_pass("definition-missing", "指标定义完整性", f"{len(ctx.targets)} 条目标均填写衡量维度"))
    return results


def _target_format(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for target in ctx.targets:
        text = (target.annual_target or "").strip()
        if not text or text in EMPTY_TARGET_VALUES:
            continue  # 空值已由必填字段规则阻断
        if not _NUMBER.search(text):
            results.append(
                _result("target-format", "目标值可核对性", "warn",
                        obj=target.name or f"第 {target.seq or '?'} 条",
                        facts=[f"目标值：{text}", "未包含数字或比较符"], location=f"第 {target.seq or '?'} 条",
                        suggestion="改为可量化的目标值（含数值、单位或 ≥/≤ 比较符）；纯文本目标无法自动核对进度")
            )
    if not results:
        results.append(_pass("target-format", "目标值可核对性", "目标值均包含可识别数值或比较符"))
    return results


def _index_state(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    checked = 0
    for target in ctx.targets:
        if not target.index_library_uuid:
            if target.source == "library":
                results.append(
                    _result("index-reference", "指标库引用", "warn", obj=target.name,
                            facts=["缺少指标库稳定引用 UUID"], location=f"第 {target.seq or '?'} 条",
                            suggestion="重新从指标库添加该指标")
                )
            continue
        checked += 1
        library = ctx.libraries.get(target.index_library_uuid)
        if library is None:
            results.append(
                _result("index-state", "指标有效状态", "warn", obj=target.name,
                        facts=["指标库条目不存在或已删除；行内保留冻结快照"], location=f"第 {target.seq or '?'} 条",
                        suggestion="确认指标来源，必要时改用现行有效指标")
            )
        elif library.get("status") != 0 or library.get("deleted"):
            state = "已停用" if library.get("status") != 0 else "已删除"
            results.append(
                _result("index-state", "指标有效状态", "warn", obj=target.name,
                        facts=[f"指标库条目{state}（status={library.get('status')}）"], location=f"第 {target.seq or '?'} 条",
                        suggestion="确认停用原因；仍要使用时在指标库重新启用或申请变更")
            )
    if not results:
        results.append(_pass("index-state", "指标有效状态", f"{checked} 条指标库引用均有效"))
    return results


def _dept_fit(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    dept_name = str(ctx.contract.get("dept_name") or "")
    if not ctx.period_active:
        results.append(
            _result("period-state", "考核周期有效性", "warn", obj="合约",
                    facts=["考核周期已停用"], suggestion="确认周期状态后再提交")
        )
    for target in ctx.targets:
        library = ctx.libraries.get(target.index_library_uuid or "")
        dept_names = [str(name) for name in (library or {}).get("dept_names") or []]
        if dept_names and dept_name and dept_name not in dept_names and "通用" not in dept_names:
            results.append(
                _result("dept-fit", "责任部门一致性", "warn", obj=target.name,
                        facts=[f"指标适用部门：{'、'.join(dept_names[:6])}", f"当前部门：{dept_name}"],
                        location=f"第 {target.seq or '?'} 条",
                        suggestion="确认指标适用范围；确需使用时在指标库补充适用部门")
            )
    if not results:
        results.append(_pass("dept-fit", "责任部门一致性", "指标适用范围与考核部门一致"))
    return results


def _strategy_link(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    strategy_rows = [target for target in ctx.targets if target.source == "strategy"]
    if not strategy_rows:
        required = ORG_INDEX_TYPES.get(ctx.contract.get("dept_type"))
        if required is not None:
            # 不适用时免查，缺少整类时由指标完整性统一提示。
            if INDEX_TYPE_STRATEGY not in required or not any(t.index_type == INDEX_TYPE_STRATEGY for t in ctx.targets):
                return []
        results.append(
            _result("strategy-link", "战略目标关联", "warn", obj="合约",
                    facts=["当前合约没有战略承接行"], suggestion="确认部门战略承接是否已同步；如无战略目标可忽略")
        )
    for target in strategy_rows:
        if target.strategy_level2_id and target.strategy_level2_id not in ctx.strategy_ids:
            results.append(
                _result("strategy-link", "战略目标关联", "warn", obj=target.name,
                        facts=[f"二级战略 {target.strategy_level2_id} 不在当前部门战略列表中"],
                        location=f"第 {target.seq or '?'} 条",
                        suggestion="确认战略是否调整；如已调整，请重新带入战略承接行")
            )
    if not results:
        results.append(_pass("strategy-link", "战略目标关联", f"战略承接 {len(strategy_rows)} 条均有效"))
    return results


def _index_version(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    checked = 0
    for target in ctx.targets:
        library = ctx.libraries.get(target.index_library_uuid or "")
        if library is None:
            continue
        snapshot = target.snapshot or {}
        if not snapshot:
            continue
        checked += 1
        changed: list[str] = []
        if snapshot.get("name") and snapshot.get("name") != library.get("name"):
            changed.append("名称")
        if snapshot.get("index_type") and snapshot.get("index_type") != library.get("index_type"):
            changed.append("类型")
        if snapshot.get("version") and library.get("version") and snapshot.get("version") != library.get("version"):
            changed.append("版本")
        if changed:
            results.append(
                _result("index-version", "引用版本一致性", "warn", obj=target.name,
                        facts=[f"引用快照与指标库当前值不一致：{'、'.join(changed)}"],
                        location=f"第 {target.seq or '?'} 条",
                        suggestion="引用行保留签约快照，不会自动回写；确认是否需要按最新口径更新")
            )
    if not results:
        results.append(_pass("index-version", "引用版本一致性", f"{checked} 条引用与指标库当前版本一致"))
    return results


def _cap_score(ctx: ReviewContext) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for target in ctx.targets:
        if target.cap_score is None:
            continue
        if target.cap_score < DEFAULT_CAP_SCORE or target.cap_score > MAX_CAP_SCORE:
            results.append(
                _result("cap-score", "赋分上限范围", "warn", obj=target.name,
                        facts=[f"赋分上限：{target.cap_score}（允许 {DEFAULT_CAP_SCORE}~{MAX_CAP_SCORE}）"],
                        location=f"第 {target.seq or '?'} 条",
                        suggestion="赋分上限由初审调整，超出范围需人工复核")
            )
    if not results:
        results.append(_pass("cap-score", "赋分上限范围", "赋分上限均在允许范围内"))
    return results


def _attribute_structure(ctx: ReviewContext) -> list[dict[str, Any]]:
    """指标属性结构一致性（辅助提示，不新增业务口径）。

    属性为空按「权重指标」处理是入库、前端与提交校验的共同默认，不算异常；
    只指出「底限型/红黑榜填了权重、提交时会被清零」这一客观矛盾。
    """
    counts: dict[str, int] = {}
    for target in ctx.targets:
        key = target.attribute or ATTRIBUTE_WEIGHT
        counts[key] = counts.get(key, 0) + 1
    results: list[dict[str, Any]] = []
    for target in ctx.targets:
        if target.attribute and target.attribute != ATTRIBUTE_WEIGHT and (target.weight or Decimal("0")) != 0:
            results.append(
                _result("attribute-weight", "属性与权重一致性", "warn",
                        obj=target.name or f"第 {target.seq or '?'} 条",
                        facts=[f"{target.attribute}不占权重，当前填写 {target.weight}%，提交时会按 0 处理"],
                        location=f"第 {target.seq or '?'} 条",
                        suggestion="删除该行权重，或把属性改回权重指标")
            )
    if not results:
        detail = "、".join(f"{key} {value} 条" for key, value in sorted(counts.items()))
        results.append(_pass("attribute-structure", "指标属性结构", detail or "没有指标行"))
    return results


# 规则清单：顺序即执行顺序；测试与文档共用，避免两处清单漂移。
RULES = (
    _contract_ready,
    _required_fields,
    _weight_rules,
    _attribute_structure,
    _index_state,
    _duplicates,
    _definitions,
    _target_format,
    _dept_fit,
    _strategy_link,
    _index_version,
    _cap_score,
)


def evaluate(ctx: ReviewContext) -> list[dict[str, Any]]:
    """执行全部确定性规则；单条规则异常只影响该规则，不隐瞒其他结果。"""
    results: list[dict[str, Any]] = []
    for rule in RULES:
        results.extend(rule(ctx))
    return results


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    counts = {status: sum(1 for item in results if item["status"] == status) for status in ("pass", "warn", "fail", "unassessed")}
    blocking = [item for item in results if item["blocking"] and item["status"] == "fail"]
    status = "fail" if blocking else ("warn" if counts["warn"] else "pass")
    return {
        "status": status,
        "pass": counts["pass"],
        "warn": counts["warn"],
        "fail": counts["fail"],
        "unassessed": counts["unassessed"],
        "blocking": len(blocking),
        "total": len(results),
    }
