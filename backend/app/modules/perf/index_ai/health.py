"""指标健康度与治理建议（确定性规则，无模型调用）。

设计约束：

- 评分只由本文件的固定规则算出：维度权重、扣分权重、规则版本都来自配置，
  输出每个维度的规则明细与计算依据，可复算、可追溯；
- 数据不足的维度标记为 ``unassessed``，不按 0 分计入总分（总分只对已评估维度加权）；
- 只读：不修改指标主数据、不发起审批；治理建议只是建议，采纳仍需走既有流程；
- 关联安全检查：经营合约按名称快照引用时只算「潜在影响」；存在合约引用、在途审批
  或历史版本时，不下无条件废弃结论，降级为人工复核；
- 批量诊断使用分段批量 SQL，不做逐条查询、不调模型。
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from time import perf_counter

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.modules.perf.index.constants import INDEX_ATTRIBUTES
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryModel, IndexLibraryVersionModel

from .schema import (
    IndexGovernanceSuggestionOut,
    IndexHealthBatchOut,
    IndexHealthDimensionOut,
    IndexHealthOut,
    IndexHealthRuleOut,
)
from .semantic import IndexSemanticCatalog
from .semantic import enabled as semantic_enabled
from .terms import overlap

DOMAIN = "perf"
DIMENSIONS: tuple[tuple[str, str, float], ...] = (
    ("completeness", "完整性", 0.20),
    ("standardization", "规范性", 0.15),
    ("consistency", "一致性", 0.15),
    ("duplication", "重复性", 0.15),
    ("activity", "活跃度", 0.15),
    ("lifecycle", "生命周期", 0.10),
    ("relation", "关联性", 0.10),
)
DIMENSION_LABELS = {code: label for code, label, _ in DIMENSIONS}


def dimension_weights() -> dict[str, float]:
    """维度权重：``INDEX_HEALTH_WEIGHTS`` 覆盖代码内默认值，非法项忽略并保留默认。"""
    parsed: dict[str, float] = {}
    for chunk in settings.INDEX_HEALTH_WEIGHTS.split(","):
        key, _, raw = chunk.partition("=")
        try:
            value = float(raw)
        except ValueError:
            continue
        if key.strip() in DIMENSION_LABELS and value > 0:
            parsed[key.strip()] = value
    return {code: parsed.get(code, default) for code, _label, default in DIMENSIONS}
_IN_FLIGHT_STATUSES = ("pending", "pending_ops", "pending_emt", "pending_coo")
BATCH_CHUNK = 100  # 批量诊断的分段大小；runner 与同步路径共用


def rule_version() -> str:
    return settings.INDEX_HEALTH_RULE_VERSION


def _rule(
    code: str,
    label: str,
    status: str,
    detail: str,
    *,
    basis: str = "",
    suggestion: str = "",
) -> IndexHealthRuleOut:
    return IndexHealthRuleOut(code=code, label=label, status=status, detail=detail, basis=basis, suggestion=suggestion)


def _status_of(rules: list[IndexHealthRuleOut]) -> str:
    statuses = {rule.status for rule in rules}
    if "fail" in statuses:
        return "fail"
    if "warn" in statuses:
        return "warn"
    if statuses == {"unassessed"}:
        return "unassessed"
    return "pass"


def _score_of(rules: list[IndexHealthRuleOut]) -> int | None:
    """维度分：未评估规则不参与扣分；整维都未评估时返回 None。"""
    assessed = [rule for rule in rules if rule.status != "unassessed"]
    if not assessed:
        return None
    failed = sum(1 for rule in assessed if rule.status == "fail")
    warned = sum(1 for rule in assessed if rule.status == "warn")
    score = 100 - failed * settings.INDEX_HEALTH_FAIL_PENALTY - warned * settings.INDEX_HEALTH_WARN_PENALTY
    return max(0, min(100, score))


def _grade(score: int | None) -> str:
    if score is None:
        return "unassessed"
    if score >= 85:
        return "good"
    if score >= 70:
        return "fair"
    if score >= 50:
        return "poor"
    return "risk"


def _facts_of(row: IndexLibraryModel) -> dict:
    """单个指标的关联事实（批量 SQL 一次取回，调用方不再逐条查询）。"""
    return {
        "usage_count": 0,
        "contract_refs": 0,
        "strategy_refs": 0,
        "demand_refs": 0,
        "version_count": 0,
        "in_flight": 0,
        "duplicate_names": 0,
    }


class IndexHealthService:
    """指标健康度诊断与治理建议；只读，不写业务表。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    # ------------------------------------------------------------------ #
    # 批量事实
    # ------------------------------------------------------------------ #
    async def _facts(self, rows: list[IndexLibraryModel]) -> dict[int, dict]:
        """批量取回全部治理事实：使用频次、合约/战略/需求引用、版本与在途审批。"""
        from app.modules.perf.contract.model import ContractModel, ContractTargetModel
        from app.modules.perf.demand.model import DataDemandIndexModel, DataDemandModel
        from app.modules.perf.strategy.model import StrategyL2Model

        facts = {row.id: _facts_of(row) for row in rows}
        if not rows:
            return facts
        ids = list(facts)
        by_name: dict[str, list[int]] = {}
        for row in rows:
            by_name.setdefault(row.name, []).append(row.id)

        # 使用频次：已签约合约按稳定 ID/UUID 去重计数（与列表页 usage_count 同口径）。
        refs: dict[str, int] = {}
        for row in rows:
            refs[str(row.id)] = row.id
            if row.uuid:
                refs[row.uuid] = row.id
        signed = (
            await self.db.execute(
                select(ContractTargetModel.contract_id, ContractTargetModel.index_library_id)
                .join(ContractModel, ContractModel.id == ContractTargetModel.contract_id)
                .where(
                    ContractTargetModel.index_library_id.in_(list(refs)),
                    ContractTargetModel.is_deleted.is_(False),
                    ContractModel.is_deleted.is_(False),
                    ContractModel.sign_status == "both_signed",
                )
                .distinct()
            )
        ).all()
        contracts_by_index: dict[int, set[int]] = {}
        for contract_id, ref in signed:
            index_id = refs.get(str(ref))
            if index_id is not None:
                contracts_by_index.setdefault(index_id, set()).add(contract_id)
        for index_id, contract_ids in contracts_by_index.items():
            facts[index_id]["usage_count"] = len(contract_ids)

        # 合约目标按指标名称快照引用：只作潜在影响，不能当作稳定关联。
        name_rows = (
            await self.db.execute(
                select(ContractTargetModel.index_name, func.count(ContractTargetModel.id))
                .where(
                    ContractTargetModel.index_name.in_(list(by_name)),
                    ContractTargetModel.is_deleted.is_(False),
                )
                .group_by(ContractTargetModel.index_name)
            )
        ).all()
        for name, count in name_rows:
            for index_id in by_name.get(name or "", []):
                facts[index_id]["contract_refs"] = int(count)

        strategy_rows = (
            await self.db.execute(
                select(StrategyL2Model.index_id, func.count(StrategyL2Model.id))
                .where(
                    StrategyL2Model.index_id.in_(ids),
                    StrategyL2Model.is_deleted.is_(False),
                )
                .group_by(StrategyL2Model.index_id)
            )
        ).all()
        for index_id, count in strategy_rows:
            if index_id is not None:
                facts[index_id]["strategy_refs"] = int(count)

        demand_rows = (
            await self.db.execute(
                select(DataDemandIndexModel.index_id, func.count(DataDemandIndexModel.demand_id))
                .join(DataDemandModel, DataDemandModel.id == DataDemandIndexModel.demand_id)
                .where(
                    DataDemandIndexModel.index_id.in_(ids),
                    DataDemandModel.is_deleted.is_(False),
                )
                .group_by(DataDemandIndexModel.index_id)
            )
        ).all()
        for index_id, count in demand_rows:
            if index_id is not None:
                facts[index_id]["demand_refs"] = int(count)

        version_rows = (
            await self.db.execute(
                select(IndexLibraryVersionModel.index_id, func.count(IndexLibraryVersionModel.id))
                .where(IndexLibraryVersionModel.index_id.in_(ids))
                .group_by(IndexLibraryVersionModel.index_id)
            )
        ).all()
        for index_id, count in version_rows:
            if index_id is not None:
                facts[index_id]["version_count"] = int(count)

        change_rows = (
            await self.db.execute(
                select(IndexChangeModel.index_id, func.count(IndexChangeModel.id))
                .where(
                    IndexChangeModel.index_id.in_(ids),
                    IndexChangeModel.status.in_(_IN_FLIGHT_STATUSES),
                    IndexChangeModel.is_deleted.is_(False),
                )
                .group_by(IndexChangeModel.index_id)
            )
        ).all()
        for index_id, count in change_rows:
            if index_id is not None:
                facts[index_id]["in_flight"] = int(count)

        # 精确重名：同一归一化名称下还有多少条其他指标。
        names = list(by_name)
        duplicate_rows = (
            await self.db.execute(
                select(IndexLibraryModel.name, func.count(IndexLibraryModel.id))
                .where(
                    IndexLibraryModel.name.in_(names),
                    IndexLibraryModel.is_deleted.is_(False),
                )
                .group_by(IndexLibraryModel.name)
            )
        ).all()
        for name, count in duplicate_rows:
            for index_id in by_name.get(name or "", []):
                facts[index_id]["duplicate_names"] = max(0, int(count) - 1)
        return facts

    # ------------------------------------------------------------------ #
    # 规则
    # ------------------------------------------------------------------ #
    def _dimensions(self, row: IndexLibraryModel, facts: dict, *, semantic_high: int | None) -> list[IndexHealthDimensionOut]:
        """7 个治理维度的确定性规则；``semantic_high`` 为 None 表示重复性未评估。"""
        definition = (row.definition or "").strip()
        target = (row.target_ref or "").strip()
        name = (row.name or "").strip()
        now = datetime.now(UTC)

        completeness = [
            _rule(
                "definition",
                "指标定义与公式",
                "fail" if not definition else "pass",
                "缺少指标定义与计算公式。" if not definition else "已填写定义与计算公式。",
                basis="biz_index_library.definition",
                suggestion="补充统计口径、公式和数据来源。" if not definition else "",
            ),
            _rule(
                "target_ref",
                "目标参考",
                "warn" if not target else "pass",
                "未填写目标参考或基准值。" if not target else "已填写目标参考。",
                basis="biz_index_library.target_ref",
                suggestion="补充目标值、基准值或达成方向。" if not target else "",
            ),
            _rule(
                "source_dept",
                "取数源部门",
                "warn" if not row.source_dept_id else "pass",
                "未绑定取数源部门。" if not row.source_dept_id else "已绑定取数源部门。",
                basis="biz_index_library.source_dept_id",
                suggestion="绑定取数源部门，明确数据责任。" if not row.source_dept_id else "",
            ),
            _rule(
                "basic_fields",
                "类型与分类",
                "fail" if not (row.index_type or "").strip() or not (row.category or "").strip() else "pass",
                "指标类型或分类缺失。"
                if not (row.index_type or "").strip() or not (row.category or "").strip()
                else "指标类型与分类已填写。",
                basis="biz_index_library.index_type / category",
            ),
        ]

        standardization = [
            _rule(
                "name",
                "名称可识别",
                "warn" if len(name) < 4 else "pass",
                f"名称长度 {len(name)}，可能无法说明衡量对象。" if len(name) < 4 else "名称长度满足可识别要求。",
                basis="biz_index_library.name",
                suggestion="补充对象或口径。" if len(name) < 4 else "",
            ),
            _rule(
                "definition_formula",
                "定义含计算口径",
                "pass" if definition and re.search(r"(=|计算|公式|口径)", definition) else ("warn" if definition else "unassessed"),
                "定义未体现计算方式或统计口径。"
                if definition and not re.search(r"(=|计算|公式|口径)", definition)
                else ("定义包含计算说明或统计口径。" if definition else "定义缺失，无法评估规范性。"),
                basis="biz_index_library.definition 中的计算/口径关键词",
                suggestion="补充计算公式或明确统计口径。"
                if definition and not re.search(r"(=|计算|公式|口径)", definition)
                else "",
            ),
            _rule(
                "attribute",
                "指标属性",
                "pass" if row.attribute in INDEX_ATTRIBUTES else "warn",
                f"属性为「{row.attribute}」。" if row.attribute in INDEX_ATTRIBUTES else "未标记标准属性（底限型指标/权重指标/红黑榜）。",
                basis="biz_index_library.attribute",
                suggestion="" if row.attribute in INDEX_ATTRIBUTES else "标记标准属性，便于权重与考核口径统一。",
            ),
            _rule(
                "unit",
                "计量单位",
                "unassessed",
                "指标主数据未单独存储计量单位，无法按单位规范评估。",
                basis="biz_index_library 无 unit 字段",
            ),
        ]

        consistency: list[IndexHealthRuleOut] = []
        if definition and target:
            shared = overlap(definition, target)
            consistency.append(
                _rule(
                    "definition_target",
                    "定义与目标口径一致",
                    "warn" if shared == 0 else "pass",
                    "定义与目标参考未发现共同词项。" if shared == 0 else f"定义与目标参考词项重合度 {shared:.0%}。",
                    basis=f"definition × target_ref 词项重合度 {shared:.4f}",
                    suggestion="核对目标参考是否描述同一统计口径。" if shared == 0 else "",
                )
            )
        else:
            consistency.append(
                _rule("definition_target", "定义与目标口径一致", "unassessed", "定义或目标参考缺失，无法比对。")
            )
        if definition and name:
            shared = overlap(name, definition)
            consistency.append(
                _rule(
                    "name_definition",
                    "名称与定义一致",
                    "warn" if shared == 0 else "pass",
                    "名称与定义未发现共同词项。" if shared == 0 else f"名称与定义词项重合度 {shared:.0%}。",
                    basis=f"name × definition 词项重合度 {shared:.4f}",
                    suggestion="核对名称与定义是否描述同一业务结果。" if shared == 0 else "",
                )
            )
        else:
            consistency.append(
                _rule("name_definition", "名称与定义一致", "unassessed", "名称或定义缺失，无法比对。")
            )
        if "=" in definition:
            formula = definition.split("=", 1)[1]
            has_number = bool(re.search(r"\d", formula + target))
            consistency.append(
                _rule(
                    "formula_result",
                    "公式可量化",
                    "pass" if has_number else "warn",
                    "公式右侧包含可量化结果或目标数值。" if has_number else "公式缺少可量化结果（数字/目标值）。",
                    basis="definition 中「=」右侧与 target_ref 的数值",
                    suggestion="" if has_number else "补充可量化的口径或目标值。",
                )
            )
        else:
            consistency.append(
                _rule("formula_result", "公式可量化", "unassessed", "定义未使用「=」表达公式，无法核对公式结构。")
            )

        duplication = [
            _rule(
                "exact_duplicate",
                "精确重名",
                "fail" if facts["duplicate_names"] else "pass",
                f"指标库另有 {facts['duplicate_names']} 条同名指标。" if facts["duplicate_names"] else "指标库无同名指标。",
                basis=f"同名称指标数 {facts['duplicate_names']}",
                suggestion="核对是否应复用或合并。" if facts["duplicate_names"] else "",
            )
        ]
        if semantic_high is None:
            duplication.append(
                _rule(
                    "semantic_duplicate",
                    "语义重复",
                    "unassessed",
                    "本次未计算语义相似度（向量检索关闭或批量诊断），重复性未完整评估。",
                    basis="IndexSemanticCatalog 未参与本次诊断",
                )
            )
        else:
            duplication.append(
                _rule(
                    "semantic_duplicate",
                    "语义重复",
                    "fail" if semantic_high >= settings.INDEX_SEMANTIC_HIGH_THRESHOLD else "warn"
                    if semantic_high >= settings.INDEX_SEMANTIC_RELATED_THRESHOLD
                    else "pass",
                    f"最高语义相似度 {semantic_high:.2f}。",
                    basis=f"相似度阈值：高度 {settings.INDEX_SEMANTIC_HIGH_THRESHOLD} / 相关 {settings.INDEX_SEMANTIC_RELATED_THRESHOLD}",
                    suggestion="核对是否可复用或合并。"
                    if semantic_high >= settings.INDEX_SEMANTIC_RELATED_THRESHOLD
                    else "",
                )
            )

        activity = [
            _rule(
                "contract_usage",
                "合约使用频次",
                "pass" if facts["usage_count"] else "warn",
                f"已被 {facts['usage_count']} 份已签约合约引用。" if facts["usage_count"] else "未被已签约合约引用。",
                basis=f"稳定ID引用合约数 {facts['usage_count']}",
                suggestion="" if facts["usage_count"] else "核对指标是否仍在使用；长期未用需治理。",
            ),
            _rule(
                "last_used",
                "最近使用时间",
                "unassessed",
                "指标主数据未记录最近使用时间，无法按时间窗判断活跃度。",
                basis="biz_index_library 无 last_used_at 字段",
            ),
        ]

        lifecycle = [
            _rule(
                "status",
                "启用状态",
                "pass" if row.status == 0 else "warn",
                "指标已启用。" if row.status == 0 else "指标已停用/废弃。",
                basis=f"biz_index_library.status={row.status}",
            ),
            _rule(
                "effective_window",
                "生效区间",
                "fail"
                if row.expired_at and _as_aware(row.expired_at) <= now
                else "warn"
                if row.effective_at and _as_aware(row.effective_at) > now
                else "pass",
                "指标已过失效时间。"
                if row.expired_at and _as_aware(row.expired_at) <= now
                else "指标尚未到生效时间。"
                if row.effective_at and _as_aware(row.effective_at) > now
                else "指标在有效期内或未限制有效期。",
                basis="effective_at / expired_at",
            ),
            _rule(
                "in_flight",
                "在途审批",
                "warn" if facts["in_flight"] else "pass",
                f"存在 {facts['in_flight']} 张在途变更申请。" if facts["in_flight"] else "无在途变更申请。",
                basis=f"index_change 未终态单据 {facts['in_flight']}",
            ),
            _rule(
                "version",
                "版本",
                "pass",
                f"当前版本 v{row.version}，历史版本 {facts['version_count']} 个。",
                basis=f"version={row.version}, versions={facts['version_count']}",
            ),
        ]

        relation = [
            _rule(
                "strategy",
                "战略承接",
                "pass" if facts["strategy_refs"] else "warn",
                f"被 {facts['strategy_refs']} 条二级策略引用。" if facts["strategy_refs"] else "未被二级策略引用。",
                basis=f"strategy_l2.index_id 引用数 {facts['strategy_refs']}",
            ),
            _rule(
                "contract",
                "经营合约关联",
                "pass" if facts["usage_count"] or facts["contract_refs"] else "warn",
                f"稳定引用 {facts['usage_count']} 份，名称快照匹配 {facts['contract_refs']} 行（潜在）。"
                if facts["usage_count"] or facts["contract_refs"]
                else "未发现经营合约引用。",
                basis="contract_target.index_library_id / index_name",
            ),
            _rule(
                "demand",
                "数据需求关联",
                "pass" if facts["demand_refs"] else "warn",
                f"被 {facts['demand_refs']} 条数据需求引用。" if facts["demand_refs"] else "未被数据需求引用。",
                basis=f"data_demand_index.index_id 引用数 {facts['demand_refs']}",
            ),
        ]

        groups = {
            "completeness": completeness,
            "standardization": standardization,
            "consistency": consistency,
            "duplication": duplication,
            "activity": activity,
            "lifecycle": lifecycle,
            "relation": relation,
        }
        weights = dimension_weights()
        return [
            IndexHealthDimensionOut(
                code=code,
                label=label,
                weight=weights[code],
                status=_status_of(groups[code]),
                score=_score_of(groups[code]),
                rules=groups[code],
            )
            for code, label, _default in DIMENSIONS
        ]

    # ------------------------------------------------------------------ #
    # 治理建议
    # ------------------------------------------------------------------ #
    def _suggestions(
        self,
        row: IndexLibraryModel,
        facts: dict,
        dimensions: list[IndexHealthDimensionOut],
        score: int | None,
    ) -> list[IndexGovernanceSuggestionOut]:
        """按健康度与引用关系给出可解释建议；引用未核实前不给无条件废弃。"""
        by_code = {dimension.code: dimension for dimension in dimensions}
        result: list[IndexGovernanceSuggestionOut] = []

        def add(action: str, label: str, reason: str, *, safe: bool = True, blocked: list[str] | None = None) -> None:
            result.append(
                IndexGovernanceSuggestionOut(
                    action=action,  # type: ignore[arg-type]
                    label=label,
                    reason=reason,
                    safe=safe,
                    blocked_by=blocked or [],
                )
            )

        completeness = by_code["completeness"]
        if any(rule.code == "definition" and rule.status == "fail" for rule in completeness.rules):
            add("complete_definition", "补充定义", "指标缺少定义与计算公式，无法判断统计口径。")
        if by_code["consistency"].status in {"warn", "fail"}:
            add("optimize_formula", "优化计算公式", "定义、名称与目标参考之间存在口径不一致，建议核对公式。")

        duplication = by_code["duplication"]
        semantic = next((rule for rule in duplication.rules if rule.code == "semantic_duplicate"), None)
        if duplication.status == "fail" and any(rule.code == "exact_duplicate" and rule.status == "fail" for rule in duplication.rules):
            add("check_duplicate", "检查重复指标", "指标库存在同名指标，需确认是否重复建设。")
        if semantic is not None and semantic.status in {"fail", "warn"}:
            add("merge", "建议合并", f"{semantic.detail}建议核对是否与已有指标合并口径。")

        if row.status == 0 and facts["usage_count"] == 0 and facts["strategy_refs"] == 0 and facts["demand_refs"] == 0:
            blockers = []
            if facts["usage_count"] or facts["contract_refs"]:
                blockers.append(f"经营合约引用（名称快照匹配 {facts['contract_refs']} 行为潜在影响）")
            if facts["in_flight"]:
                blockers.append(f"在途审批 {facts['in_flight']} 张")
            # V1 是首次生效快照，人人都有；只有发生过变更（>1 个版本）才算「存在历史版本」。
            if facts["version_count"] > 1:
                blockers.append(f"历史版本 {facts['version_count']} 个")
            if blockers:
                add(
                    "review",
                    "人工复核",
                    "指标当前无使用与承接记录，但存在以下关联，不能直接废弃，需人工确认："
                    + "；".join(blockers),
                    safe=False,
                    blocked=blockers,
                )
            else:
                add("deprecate", "建议废弃", "指标无合约使用、无战略承接、无数据需求引用，可走废弃审批。")

        if row.status == 1:
            add("keep", "保持停用", "指标已停用，保留历史版本供追溯。")
        elif not result:
            add("keep", "保留使用", "指标健康度正常且有真实业务引用，建议保留使用。")
        elif score is not None and score < 70 and not any(item.action in {"review", "deprecate"} for item in result):
            add("review", "人工复核", f"健康度 {score} 分，存在多项待治理问题，建议责任部门复核。")
        return result[:5]

    # ------------------------------------------------------------------ #
    # 诊断入口
    # ------------------------------------------------------------------ #
    async def diagnose(self, index_ids: list[int], *, include_semantic: bool | None = None) -> list[IndexHealthOut]:
        """批量诊断：一次取回指标与关联事实，逐条套用固定规则。

        ``include_semantic`` 缺省时只有单指标才计算语义相似度；批量路径显式传 False，
        避免逐条向量检索放大外部调用与耗时。
        """
        started = perf_counter()
        ids = list(dict.fromkeys(index_ids))[: settings.INDEX_HEALTH_BATCH_MAX]
        if not ids:
            return []
        rows = list(
            (
                await self.db.execute(
                    select(IndexLibraryModel).where(
                        IndexLibraryModel.id.in_(ids),
                        IndexLibraryModel.is_deleted.is_(False),
                    )
                )
            ).scalars().all()
        )
        semantic = len(rows) == 1 if include_semantic is None else include_semantic
        return await self._diagnose_rows(rows, started=started, include_semantic=semantic)

    async def diagnose_many(self, index_ids: list[int]) -> tuple[list[IndexHealthOut], dict]:
        """分批诊断并给出汇总；批量路径不计算语义相似度。"""
        started = perf_counter()
        items: list[IndexHealthOut] = []
        for start in range(0, len(index_ids), BATCH_CHUNK):
            items.extend(
                await self.diagnose(index_ids[start : start + BATCH_CHUNK], include_semantic=False)
            )
        assessed = [item.score for item in items if item.score is not None]
        summary = {
            "total": len(items),
            "assessed": len(assessed),
            "unassessed": len(items) - len(assessed),
            "average_score": round(sum(assessed) / len(assessed), 1) if assessed else None,
            "high_risk": sum(1 for score in assessed if score < 50),
            "rule_version": rule_version(),
            "elapsed_ms": int((perf_counter() - started) * 1000),
        }
        return items, summary

    async def _diagnose_rows(
        self,
        rows: list[IndexLibraryModel],
        *,
        started: float,
        include_semantic: bool,
    ) -> list[IndexHealthOut]:
        facts = await self._facts(rows)
        semantic_scores: dict[int, float] = {}
        semantic_evaluated = False
        semantic_note = ""
        if include_semantic and rows:
            # 单指标诊断才计算语义相似度：批量逐条向量检索会放大外部调用与耗时。
            row = rows[0]
            if semantic_enabled():
                try:
                    hits = await IndexSemanticCatalog.search_dense(
                        self.db, f"{row.name}\n{row.definition or ''}", top_k=8
                    )
                    semantic_scores = {
                        index_id: score for index_id, score in hits if index_id != row.id and score >= settings.INDEX_SEMANTIC_RECALL_THRESHOLD
                    }
                    semantic_evaluated = True
                except Exception:
                    semantic_note = "语义相似度计算失败，重复性按未评估处理"
            else:
                semantic_note = "向量检索未启用，重复性未做语义评估"
        results: list[IndexHealthOut] = []
        for row in rows:
            # 已评估但没有相似命中 = 0 分（通过），只有未评估才是 None。
            high = max(semantic_scores.values()) if semantic_scores else 0.0 if semantic_evaluated else None
            dimensions = self._dimensions(row, facts[row.id], semantic_high=high)
            weighted = [(dimension.weight, dimension.score) for dimension in dimensions if dimension.score is not None]
            score = (
                round(sum(weight * value for weight, value in weighted) / sum(weight for weight, _ in weighted))
                if weighted and sum(weight for weight, _ in weighted) > 0
                else None
            )
            unassessed = [dimension.label for dimension in dimensions if dimension.score is None]
            suggestions = self._suggestions(row, facts[row.id], dimensions, score)
            warnings = [semantic_note] if semantic_note else []
            results.append(
                IndexHealthOut(
                    index_id=row.id,
                    code=row.code,
                    name=row.name,
                    index_type=row.index_type,
                    category=row.category,
                    status=row.status,
                    version=row.version,
                    score=score,
                    grade=_grade(score),
                    rule_version=rule_version(),
                    dimensions=dimensions,
                    unassessed=unassessed,
                    relations=dict(facts[row.id]),
                    suggestions=suggestions,
                    facts=_health_facts(row, facts[row.id], score, dimensions),
                    warnings=warnings,
                    elapsed_ms=int((perf_counter() - started) * 1000),
                    generated_at=datetime.now(UTC).isoformat(),
                )
            )
        return results


def _as_aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _health_facts(
    row: IndexLibraryModel, facts: dict, score: int | None, dimensions: list[IndexHealthDimensionOut]
) -> list[dict]:
    """证据事实：总分与各维度分都由规则算出，前端可逐项复算。"""
    rows = []
    if score is not None:
        rows.append(_fact("指标健康度", row.name, score, "分"))
    for dimension in dimensions:
        if dimension.score is not None:
            rows.append(_fact(f"{dimension.label}得分", row.name, dimension.score, "分"))
    rows.append(_fact("合约使用频次", row.name, facts["usage_count"], "次"))
    rows.append(_fact("关联战略数量", row.name, facts["strategy_refs"], "条"))
    rows.append(_fact("历史版本数量", row.name, facts["version_count"], "个"))
    return rows


def _fact(metric: str, subject: str, value: float | int, unit: str) -> dict:
    return {
        "metric": metric,
        "subject": subject,
        "value": str(value),
        "unit": unit,
        "period": "",
        "required_domains": [DOMAIN],
        "path": "",
    }


def batch_result(
    items: list[IndexHealthOut],
    summary: dict,
    *,
    failed: list[dict] | None = None,
    truncated: bool = False,
) -> IndexHealthBatchOut:
    """批量诊断的统一响应；失败与截断如实返回，不伪装成完整成功。"""
    return IndexHealthBatchOut(
        status="completed",
        total=len(items),
        items=items,
        failed=failed or [],
        summary=summary,
        truncated=truncated,
        rule_version=rule_version(),
        elapsed_ms=int(summary.get("elapsed_ms") or 0),
    )


async def resolve_scope_ids(
    auth: AuthSchema,
    db: AsyncSession,
    *,
    index_ids: list[int] | None,
    dept_id: int | None,
    category: str | None,
    index_type: str | None,
    status: int | None,
    keyword: str | None,
    limit: int,
) -> tuple[list[int], bool]:
    """解析批量诊断的指标范围：显式选择优先，否则按权限内的筛选条件分页取 ID。"""
    from app.modules.perf.index.schema import IndexQueryParam

    if index_ids:
        return list(dict.fromkeys(index_ids))[: settings.INDEX_HEALTH_BATCH_MAX], len(index_ids) > settings.INDEX_HEALTH_BATCH_MAX
    page = await IndexLibraryService(auth, db).page(
        1,
        min(limit, settings.INDEX_HEALTH_BATCH_MAX),
        IndexQueryParam(
            keyword=keyword or None,
            index_type=index_type or None,
            category=category or None,
            status=status,
            dept_id=dept_id,
        ),
    )
    ids = [item.id for item in page.items]
    return ids, page.total > len(ids)
