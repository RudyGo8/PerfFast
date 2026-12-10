"""指标智能治理工具（智标）：语义检索、查重、推荐、质量诊断与变更影响分析。

约束：

- 全部只读：不新增、不修改、不废弃指标，不发起或推进任何审批；
- 复用现有能力：检索用指标库 Service + 指标语义目录（pgvector 增量同步），
  查重/推荐/质量诊断复用 ``IndexAdvisorService``，不重建向量库、不复制业务规则；
- 确定性优先：相似度、匹配度、质量分都由真实数据与固定规则算出，LLM 只负责解释；
- 工具内不调用模型：``recommend`` / ``check`` 显式关闭内部 LLM 复核，
  由 Harness 在统一的预算与证据链里组织回答。
"""

from __future__ import annotations

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.ai.harness.artifact import Artifact, register_artifact_extractor
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolSpec
from app.modules.perf.contract.model import ContractTargetModel
from app.modules.perf.demand.model import DataDemandIndexModel, DataDemandModel
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryVersionModel
from app.modules.perf.index.schema import IndexQueryParam
from app.modules.perf.index_ai.health import IndexHealthService
from app.modules.perf.index_ai.schema import (
    IndexDuplicateCheckRequest,
    IndexQualityCheckRequest,
    IndexRecommendRequest,
)
from app.modules.perf.index_ai.semantic import IndexSemanticCatalog
from app.modules.perf.index_ai.service import IndexAdvisorService
from app.modules.perf.index_ai.terms import expand, overlap
from app.modules.perf.strategy.model import StrategyL2Model

from .context import error_payload, fact, ok_payload, resolve_scope, tool_auth

PERF_DOMAIN = frozenset({"perf"})
_SEARCH_TOOL = "perf_metric_search"
_DUPLICATE_TOOL = "perf_metric_duplicates"
_RECOMMEND_TOOL = "perf_metric_recommend"
_QUALITY_TOOL = "perf_metric_quality"
_IMPACT_TOOL = "perf_metric_impact"
_HEALTH_TOOL = "perf_metric_health"

_IN_FLIGHT_STATUSES = ("pending", "pending_ops", "pending_emt", "pending_coo")


class MetricSearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="自然语言检索词，例如「衡量采购效率的指标」")
    limit: int = Field(default=8, ge=1, le=10, description="返回条数上限")
    index_type: str | None = Field(default=None, max_length=50, description="指标类型过滤")
    category: str | None = Field(default=None, max_length=100, description="指标分类过滤")
    dept_id: int | None = Field(default=None, ge=1, description="适用部门过滤；缺省用当前身份部门")
    include_disabled: bool = Field(default=False, description="是否包含已停用指标")


class MetricDuplicateInput(BaseModel):
    name: str = Field(min_length=1, max_length=500, description="拟新增/修改的指标名称")
    definition: str = Field(default="", max_length=5000, description="指标定义或计算公式")
    target_ref: str = Field(default="", max_length=5000, description="目标参考")
    category: str = Field(default="", max_length=100, description="指标分类")
    dept_id: int | None = Field(default=None, ge=1, description="责任部门ID")


class MetricRecommendInput(BaseModel):
    keyword: str = Field(default="", max_length=200, description="业务主题或诉求，例如「采购效率」「交付质量」")
    dept_id: int | None = Field(default=None, ge=1, description="目标部门ID；缺省用当前身份部门")
    limit: int = Field(default=6, ge=1, le=10, description="推荐条数上限")


class MetricQualityInput(BaseModel):
    index_id: int | None = Field(default=None, ge=1, description="已有指标ID；填写时按库内内容诊断")
    name: str = Field(default="", max_length=500, description="草稿名称（index_id 为空时必填）")
    definition: str = Field(default="", max_length=5000, description="草稿定义与公式")
    target_ref: str = Field(default="", max_length=5000, description="草稿目标参考")
    index_type: str = Field(default="", max_length=50, description="草稿指标类型")
    category: str = Field(default="", max_length=100, description="草稿指标分类")
    dept_id: int | None = Field(default=None, ge=1, description="责任部门ID")


class MetricImpactInput(BaseModel):
    index_id: int = Field(ge=1, description="待变更或废弃的指标ID")


class MetricHealthInput(BaseModel):
    index_id: int = Field(ge=1, description="已有指标ID；按指标库内容做七维健康度诊断")


async def _search(**kwargs) -> dict:
    """混合检索：结构化过滤 → 关键词与语义打分 → 去重排序。"""
    data = MetricSearchInput(**kwargs)
    scope = resolve_scope(dept_id=data.dept_id)
    warnings: list[str] = []
    try:
        async with async_db_session() as db:
            auth = tool_auth()
            scores: dict[int, float] = {}
            try:
                if await IndexSemanticCatalog.ensure_synced(db):
                    scores = dict(
                        await IndexSemanticCatalog.search_dense(db, data.query, top_k=max(data.limit * 3, 12))
                    )
            except Exception as exc:
                logger.warning(f"指标语义检索不可用 错误类型={type(exc).__name__}")
                warnings.append("向量检索暂不可用，已按关键词与结构化条件检索")
            result = await IndexLibraryService(auth, db).page(
                1,
                settings.INDEX_SEARCH_CANDIDATE_LIMIT,
                IndexQueryParam(
                    keyword=None,
                    index_type=data.index_type,
                    category=data.category,
                    dept_id=scope["dept_id"],
                    status=None if data.include_disabled else 0,
                    usable=True,
                ),
            )
        if result.total > settings.INDEX_SEARCH_CANDIDATE_LIMIT:
            warnings.append(f"候选指标超过 {settings.INDEX_SEARCH_CANDIDATE_LIMIT} 条，已按当前候选集排序")
        ranked = []
        for item in result.items:
            text = " ".join([item.name, item.definition or "", item.category or "", item.index_type or ""])
            semantic = max(0.0, scores.get(item.id, 0.0))
            keyword = overlap(expand(data.query), text)
            exact = 1.0 if data.query.strip() == item.name.strip() else 0.0
            score = exact * 100 + keyword * 60 + semantic * 40
            if score <= 0:
                continue
            reasons = []
            if exact:
                reasons.append("名称完全一致")
            elif keyword > 0:
                reasons.append(f"文本匹配度 {keyword:.0%}")
            if semantic > 0:
                reasons.append(f"语义相似度 {semantic:.2f}")
            ranked.append(
                {
                    "id": item.id,
                    "code": item.code or "",
                    "name": item.name,
                    "index_type": item.index_type,
                    "category": item.category,
                    "definition": (item.definition or "")[:300],
                    "status": item.status,
                    "score": round(score, 2),
                    "semantic_score": round(semantic, 4) if semantic else None,
                    "matched_on": reasons,
                }
            )
        ranked.sort(key=lambda row: (-row["score"], row["id"]))
        items = ranked[: data.limit]
        answer = (
            f"命中 {len(items)} 个指标：" + "、".join(item["name"] for item in items) + "。"
            if items
            else f"没有找到与「{data.query}」匹配的指标，可以换个说法或按分类浏览指标库。"
        )
        return ok_payload(
            scope,
            {"items": items, "total": len(items), "query": data.query},
            source_table="biz_index_library",
            facts=[fact("指标检索命中数", "本次检索", len(items), "个")],
            warnings=warnings,
            answer=answer,
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_SEARCH_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _duplicates(**kwargs) -> dict:
    """智能查重：精确同名 + 定义/公式语义相似，返回风险层级与差异说明。"""
    data = MetricDuplicateInput(**kwargs)
    scope = resolve_scope(dept_id=data.dept_id)
    try:
        async with async_db_session() as db:
            auth = tool_auth()
            result = await IndexAdvisorService(auth, db).duplicates(
                IndexDuplicateCheckRequest(
                    name=data.name,
                    definition=data.definition,
                    target_ref=data.target_ref,
                    category=data.category,
                    dept_id=data.dept_id,
                ),
                use_llm=False,
            )
        items = [
            {
                "id": item.id,
                "code": item.code or "",
                "name": item.name,
                "level": item.level,
                "match_type": item.match_type,
                "similarity": item.similarity,
                "difference": item.difference,
                "suggestion": item.suggestion,
            }
            for item in result.similar
        ]
        high = sum(1 for item in items if item["level"] == "high")
        exact = sum(1 for item in items if item["match_type"] == "exact")
        answer = (
            f"「{data.name}」存在 {len(items)} 条相似指标（完全重复 {exact} 条、高度相似 {high} 条），"
            "请先复用或发起变更申请，避免重复新增。"
            if items
            else f"「{data.name}」暂未发现重复或高度相似指标，仍建议确认口径后再提交。"
        )
        return ok_payload(
            scope,
            {"items": items, "total": len(items), "query": data.name},
            source_table="biz_index_library",
            facts=[
                fact("同名指标数量", data.name, exact, "条"),
                fact("高度相似指标数量", data.name, high, "条"),
            ],
            warnings=list(result.warnings or []),
            answer=answer,
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_DUPLICATE_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _recommend(**kwargs) -> dict:
    """指标推荐：结构化筛选 + 语义召回 + 规则排序，理由来自真实匹配项。"""
    data = MetricRecommendInput(**kwargs)
    scope = resolve_scope(dept_id=data.dept_id)
    try:
        async with async_db_session() as db:
            auth = tool_auth()
            result = await IndexAdvisorService(auth, db).recommend(
                IndexRecommendRequest(keyword=data.keyword, dept_id=data.dept_id, limit=data.limit),
                use_llm=False,
            )
        items = [
            {
                "id": item.id,
                "code": item.code or "",
                "name": item.name,
                "index_type": item.index_type,
                "category": item.category,
                "definition": (item.definition or "")[:300],
                "score": item.score,
                "reason": item.reason,
                "matched_on": item.matched_on,
                "historical_usage": item.historical_usage,
                "strategy_refs": item.strategy_refs,
                # 推荐依据与风险随工具结果返回，回答里才能说清「为什么是它」。
                "basis": item.basis,
                "risks": item.risks,
            }
            for item in result.recommendations
        ]
        answer = (
            f"推荐 {len(items)} 个指标：" + "、".join(item["name"] for item in items) + "。"
            if items
            else "当前条件下没有可推荐的启用指标，可放宽部门或关键词后重试。"
        )
        return ok_payload(
            scope,
            {"items": items, "total": len(items), "keyword": data.keyword},
            source_table="biz_index_library",
            facts=[fact("指标推荐数量", data.keyword or "当前部门", len(items), "个")],
            warnings=list(result.warnings or []),
            answer=answer,
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_RECOMMEND_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _quality(**kwargs) -> dict:
    """质量诊断：确定性规则给出问题清单与固定权重评分，不调用模型。"""
    data = MetricQualityInput(**kwargs)
    scope = resolve_scope(dept_id=data.dept_id)
    try:
        async with async_db_session() as db:
            auth = tool_auth()
            if data.index_id is not None:
                row = await IndexLibraryService(auth, db).detail(data.index_id)
                request = IndexQualityCheckRequest(
                    name=row.name,
                    index_type=row.index_type,
                    category=row.category,
                    attribute=row.attribute,
                    definition=row.definition or "",
                    target_ref=row.target_ref or "",
                    # 指标主数据没有独立的「衡量维度」列：该项不参与已有指标诊断。
                    measure_dimension="",
                    source_dept_id=row.source_dept_id,
                    dept_id=data.dept_id,
                )
            else:
                if not data.name.strip():
                    raise ValueError("需要 index_id 或草稿名称")
                request = IndexQualityCheckRequest(
                    name=data.name,
                    index_type=data.index_type,
                    category=data.category,
                    definition=data.definition,
                    target_ref=data.target_ref,
                    dept_id=data.dept_id,
                )
            result = await IndexAdvisorService(auth, db).check(request, use_llm=False)
        issues = [
            {
                "code": issue.code,
                "label": issue.label,
                "status": issue.status,
                "detail": issue.detail,
                "suggestion": issue.suggestion,
            }
            for issue in result.issues
            if not (data.index_id is not None and issue.code == "dimension")
        ]
        failed = sum(1 for item in issues if item["status"] == "fail")
        warned = sum(1 for item in issues if item["status"] == "warn")
        # 固定权重：未通过 -15 分/项、提示 -5 分/项，下限 0；规则与数据来源都在问题清单里可回溯。
        score = max(0, min(100, 100 - failed * 15 - warned * 5))
        warnings = (
            ["已有指标诊断不含「衡量维度」项：指标主数据未单列该字段"]
            if data.index_id is not None
            else []
        )
        answer = (
            f"「{result.name}」健康度 {score} 分：未通过 {failed} 项、提示 {warned} 项。"
            + ("主要问题：" + "；".join(item["label"] for item in issues if item["status"] == "fail") + "。" if failed else "")
        )
        return ok_payload(
            scope,
            {"name": result.name, "score": score, "issues": issues, "total": len(issues)},
            source_table="biz_index_library",
            facts=[
                fact("指标健康度", result.name, score, "分"),
                fact("未通过项数量", result.name, failed, "项"),
                fact("提示项数量", result.name, warned, "项"),
            ],
            warnings=warnings,
            answer=answer,
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_QUALITY_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _impact(**kwargs) -> dict:
    """变更影响：按真实业务关联查询战略、合约、数据需求、版本与在途审批。"""
    data = MetricImpactInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            auth = tool_auth()
            row = await IndexLibraryService(auth, db).detail(data.index_id)
            strategy_rows = (
                await db.execute(
                    select(StrategyL2Model.id, StrategyL2Model.name)
                    .where(StrategyL2Model.index_id == data.index_id, StrategyL2Model.is_deleted.is_(False))
                    .limit(20)
                )
            ).all()
            contract_rows = (
                await db.execute(
                    select(ContractTargetModel.contract_id, ContractTargetModel.index_name)
                    .where(
                        ContractTargetModel.index_name == row.name,
                        ContractTargetModel.is_deleted.is_(False),
                    )
                    .distinct()
                    .limit(20)
                )
            ).all()
            demand_rows = (
                await db.execute(
                    select(DataDemandModel.id, DataDemandModel.demand_content, DataDemandModel.status)
                    .join(DataDemandIndexModel, DataDemandIndexModel.demand_id == DataDemandModel.id)
                    .where(DataDemandIndexModel.index_id == data.index_id, DataDemandModel.is_deleted.is_(False))
                    .limit(20)
                )
            ).all()
            version_count = (
                await db.scalar(
                    select(func.count()).select_from(IndexLibraryVersionModel).where(
                        IndexLibraryVersionModel.index_id == data.index_id
                    )
                )
                or 0
            )
            change_rows = (
                await db.execute(
                    select(IndexChangeModel.id, IndexChangeModel.status, IndexChangeModel.change_type)
                    .where(
                        IndexChangeModel.index_id == data.index_id,
                        IndexChangeModel.status.in_(_IN_FLIGHT_STATUSES),
                        IndexChangeModel.is_deleted.is_(False),
                    )
                    .limit(20)
                )
            ).all()

        confirmed = []
        if strategy_rows:
            confirmed.append(
                {
                    "type": "战略",
                    "count": len(strategy_rows),
                    "items": [str(item.name) for item in strategy_rows[:10]],
                    "relation": "strategy_l2.index_id 直接引用",
                }
            )
        if demand_rows:
            confirmed.append(
                {
                    "type": "数据需求",
                    "count": len(demand_rows),
                    "items": [f"{item.demand_content}（{item.status}）" for item in demand_rows[:10]],
                    "relation": "demand_index.index_id 直接引用",
                }
            )
        if contract_rows:
            confirmed.append(
                {
                    "type": "经营合约",
                    "count": len(contract_rows),
                    "items": [f"合约#{item.contract_id}｜{item.index_name}" for item in contract_rows[:10]],
                    "relation": "按指标名称匹配 contract_target.index_name（非稳定ID）",
                }
            )
        in_flight = [
            {"id": item.id, "status": item.status, "change_type": item.change_type} for item in change_rows
        ]
        if in_flight:
            confirmed.append(
                {
                    "type": "在途审批",
                    "count": len(in_flight),
                    "items": [f"变更#{item['id']}（{item['change_type']}/{item['status']}）" for item in in_flight[:10]],
                    "relation": "index_change.index_id 未终态单据",
                }
            )
        answer = (
            f"指标「{row.name}」（{row.code or '无编号'}，v{row.version}）确认关联："
            + ("；".join(f"{item['type']} {item['count']} 条" for item in confirmed) if confirmed else "暂无直接关联业务")
            + f"；历史版本 {version_count} 个。"
        )
        if contract_rows:
            answer += "注：合约关联按指标名称匹配，属需业务复核的潜在影响。"
        return ok_payload(
            scope,
            {
                "index": {"id": row.id, "code": row.code or "", "name": row.name, "status": row.status, "version": row.version},
                "confirmed": confirmed,
                "in_flight": in_flight,
                "version_count": version_count,
                "total": sum(item["count"] for item in confirmed),
            },
            source_table="biz_index_library",
            facts=[
                fact("受影响战略数量", row.name, len(strategy_rows), "条"),
                fact("关联经营合约数量", row.name, len(contract_rows), "份"),
                fact("关联数据需求数量", row.name, len(demand_rows), "条"),
                fact("历史版本数量", row.name, version_count, "个"),
            ],
            warnings=["经营合约按指标名称匹配，改名或调整口径需人工复核合约影响"],
            answer=answer,
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_IMPACT_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


async def _health(**kwargs) -> dict:
    """七维健康度与治理建议：固定规则计算，不调用模型、不写主数据。"""
    data = MetricHealthInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            auth = tool_auth()
            items = await IndexHealthService(auth, db).diagnose([data.index_id])
        if not items:
            raise ValueError("指标不存在或已删除")
        health = items[0]
        dimensions = [
            {
                "code": dimension.code,
                "label": dimension.label,
                "weight": dimension.weight,
                "status": dimension.status,
                "score": dimension.score,
                "issues": [
                    {
                        "code": rule.code,
                        "label": rule.label,
                        "status": rule.status,
                        "detail": rule.detail,
                        "basis": rule.basis,
                        "suggestion": rule.suggestion,
                    }
                    for rule in dimension.rules
                    if rule.status != "pass"
                ],
            }
            for dimension in health.dimensions
        ]
        suggestions = [item.model_dump() for item in health.suggestions]
        answer = (
            f"「{health.name}」健康度 {health.score} 分（规则 {health.rule_version}）"
            if health.score is not None
            else f"「{health.name}」暂无法给出总分：全部维度数据不足"
        )
        if health.unassessed:
            answer += f"；未评估维度：{'、'.join(health.unassessed)}"
        if suggestions:
            answer += "。治理建议：" + "；".join(
                f"{item.label}（{item.reason}）" for item in health.suggestions[:3]
            )
        return ok_payload(
            scope,
            {
                "index": {
                    "id": health.index_id,
                    "code": health.code or "",
                    "name": health.name,
                    "status": health.status,
                    "version": health.version,
                },
                "score": health.score,
                "grade": health.grade,
                "rule_version": health.rule_version,
                "dimensions": dimensions,
                "unassessed": health.unassessed,
                "relations": health.relations,
                "suggestions": suggestions,
                "total": len(dimensions),
            },
            source_table="biz_index_library",
            facts=health.facts,
            warnings=health.warnings,
            answer=answer,
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={_HEALTH_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


# ─────────────────────────── 产物 ───────────────────────────


def _table(items: list[dict], columns: list[tuple[str, str]], title: str, total: int) -> Artifact:
    return Artifact.build(
        artifact_type="table",
        title=title,
        status="verified",
        data={
            "columns": [{"key": key, "label": label, "align": "left"} for key, label in columns],
            "rows": [{key: str(item.get(key, "")) for key, _ in columns} for item in items[:50]],
            "total_count": max(total, len(items[:50])),
        },
    )


@register_artifact_extractor(_SEARCH_TOOL)
def _search_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    items = (payload.get("data") or {}).get("items") or []
    if not items:
        return []
    return [
        _table(
            items,
            [("code", "编号"), ("name", "名称"), ("index_type", "类型"), ("category", "分类"), ("score", "匹配度")],
            "指标检索结果",
            len(items),
        )
    ]


@register_artifact_extractor(_RECOMMEND_TOOL)
def _recommend_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    items = (payload.get("data") or {}).get("items") or []
    if not items:
        return []
    return [
        _table(
            items,
            [("code", "编号"), ("name", "名称"), ("category", "分类"), ("score", "匹配度"), ("reason", "推荐理由")],
            "指标推荐",
            len(items),
        )
    ]


@register_artifact_extractor(_QUALITY_TOOL)
def _quality_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    issues = (payload.get("data") or {}).get("issues") or []
    if not issues:
        return []
    severity = {"fail": "block", "warn": "warn", "pass": "info"}
    return [
        Artifact.build(
            artifact_type="checklist",
            title="健康度问题清单",
            status="verified",
            data={
                "items": [
                    {
                        "code": item["code"],
                        "severity": severity.get(item["status"], "info"),
                        "message": f"{item['label']}：{item['detail']}"[:500],
                    }
                    for item in issues[:50]
                ]
            },
        )
    ]


@register_artifact_extractor(_IMPACT_TOOL)
def _impact_artifact(payload: dict) -> list[Artifact]:
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    confirmed = data.get("confirmed") or []
    if not confirmed:
        return []
    return [
        _table(
            [{"type": item["type"], "count": item["count"], "relation": item["relation"]} for item in confirmed],
            [("type", "受影响对象"), ("count", "数量"), ("relation", "关联方式")],
            "变更影响范围",
            len(confirmed),
        )
    ]


@register_artifact_extractor(_HEALTH_TOOL)
def _health_artifact(payload: dict) -> list[Artifact]:
    """七维健康度：问题清单（checklist）+ 治理建议（table），全部来自规则结果。"""
    if payload.get("status") != "ok":
        return []
    data = payload.get("data") or {}
    severity = {"fail": "block", "warn": "warn", "unassessed": "info"}
    artifacts: list[Artifact] = []
    items = [
        {
            "code": f"{dimension['code']}:{issue['code']}",
            "severity": severity.get(issue["status"], "info"),
            "message": f"{dimension['label']}·{issue['label']}：{issue['detail']}"[:500],
        }
        for dimension in data.get("dimensions") or []
        for issue in dimension.get("issues") or []
    ]
    if items:
        artifacts.append(
            Artifact.build(
                artifact_type="checklist",
                title="指标健康度问题清单",
                status="verified",
                data={"items": items[:50]},
            )
        )
    suggestions = data.get("suggestions") or []
    if suggestions:
        artifacts.append(
            _table(
                [
                    {
                        "label": item.get("label", ""),
                        "reason": item.get("reason", ""),
                        "blocked_by": "；".join(item.get("blocked_by") or []),
                    }
                    for item in suggestions
                ],
                [("label", "治理建议"), ("reason", "依据"), ("blocked_by", "阻断项")],
                "指标治理建议",
                len(suggestions),
            )
        )
    return artifacts


# ─────────────────────────── 注册 ───────────────────────────

_DEFS = (
    (
        _SEARCH_TOOL,
        MetricSearchInput,
        _search,
        "按自然语言检索指标库：关键词 + 向量语义 + 结构化过滤；只返回当前身份可见的启用指标。",
        ["指标", "检索", "语义", "只读"],
        frozenset({"module_perf:index:query"}),
    ),
    (
        _DUPLICATE_TOOL,
        MetricDuplicateInput,
        _duplicates,
        "指标智能查重：精确同名 + 定义/公式语义相似，给出完全重复/高度相似/可能相关三级风险。",
        ["指标", "查重", "重复", "只读"],
        frozenset({"module_perf:index:query"}),
    ),
    (
        _RECOMMEND_TOOL,
        MetricRecommendInput,
        _recommend,
        "按部门、战略与历史使用推荐指标，每条附真实匹配依据；不生成指标、不写库。",
        ["指标", "推荐", "只读"],
        frozenset({"module_perf:index:query"}),
    ),
    (
        _QUALITY_TOOL,
        MetricQualityInput,
        _quality,
        "指标健康度诊断：完整性/规范性/一致性/可衡量性规则检查，固定权重评分与问题清单。",
        ["指标", "质量", "诊断", "只读"],
        frozenset({"module_perf:index:query"}),
    ),
    (
        _IMPACT_TOOL,
        MetricImpactInput,
        _impact,
        "指标变更影响分析：查询战略、经营合约、数据需求、版本与在途审批的真实关联。",
        ["指标", "影响分析", "变更", "只读"],
        frozenset({"module_perf:index:query"}),
    ),
    (
        _HEALTH_TOOL,
        MetricHealthInput,
        _health,
        "指标健康度诊断：完整性/规范性/一致性/重复性/活跃度/生命周期/关联性七维评分、"
        "未评估维度与治理建议；固定规则，不调用模型。",
        ["指标", "健康度", "治理", "只读"],
        frozenset({"module_perf:index:query"}),
    ),
)


def register_metric_tools() -> None:
    """注册指标治理工具；重复调用保持幂等。"""
    for name, schema, coroutine, description, tags, permissions in _DEFS:
        if TOOL_REGISTRY.get(name) is not None:
            continue
        tool = StructuredTool.from_function(coroutine=coroutine, name=name, description=description, args_schema=schema)
        TOOL_REGISTRY.register(
            ToolSpec(
                name=name,
                tool=tool,
                description=description,
                tags=list(tags),
                required_permissions=permissions,
                side_effect="read",
                timeout_seconds=settings.AI_HARNESS_TOOL_TIMEOUT_SECONDS,
                evidence_domains=PERF_DOMAIN,
            )
        )
