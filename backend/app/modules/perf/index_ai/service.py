"""指标推荐与质量检查（只读）。

推荐链路：部门/战略/历史合约上下文 → 指标库关键词 + pgvector 语义召回 → 规则打分
→ LLM 只补充理由与建议维度 → EvidenceBook 核验事实。
质量链路：8 项确定性规则 + 精确/语义查重 → LLM 复核语义一致性与修改建议。
两条链路都不写业务表，采纳动作由前端填入现有新增申请草稿，人工确认后才提交。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from time import perf_counter

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.database import release_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.ai.agent.model_runtime import load_chat_model
from app.modules.ai.harness.evidence import EvidenceBook, register_evidence_extractor
from app.modules.ai.harness.middleware import budgeted_call, user_facing_messages
from app.modules.ai.knowledge.access import KnowledgeAccess
from app.modules.ai.knowledge.chunker import knowledge_terms
from app.modules.ai.knowledge.model import KnowledgeDocumentModel
from app.modules.ai.knowledge.parser import parse_document_async
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.index.change_service import current_period_id
from app.modules.perf.index.constants import INDEX_ATTRIBUTES
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.schema import IndexDuplicateItem, IndexOutSchema, IndexQueryParam
from app.modules.perf.org.dept_schema import DeptQueryParam
from app.modules.perf.org.dept_service import DeptService
from app.modules.perf.profile.extract import extract_from_document
from app.modules.perf.strategy.strategy_schema import StrategyTreeQueryParam
from app.modules.perf.strategy.strategy_service import StrategyService

from .context import RecommendationContext, enrich, gap_categories
from .schema import (
    DuplicateReview,
    IndexDraftCandidate,
    IndexDraftFields,
    IndexDraftFromDocumentOut,
    IndexDraftFromDocumentRequest,
    IndexDraftOut,
    IndexDraftRequest,
    IndexDraftReview,
    IndexDraftTimings,
    IndexDuplicateCheckOut,
    IndexDuplicateCheckRequest,
    IndexQualityCheckRequest,
    IndexQualityIssue,
    IndexQualityOut,
    IndexRecommendation,
    IndexRecommendOut,
    IndexRecommendRequest,
    IndexSimilarItem,
    IndexSimilarRequest,
    QualityReview,
    RecommendationReview,
)
from .semantic import IndexSemanticCatalog
from .terms import expand, matched_terms, terms

SYSTEM_PROMPT = (
    "你是企业指标治理助手。只能使用给定的指标库、历史合约、战略和查重结果，"
    "不要编造指标、数字或来源。规则结论已经确定，你只补充推荐理由、维度建议和语义一致性问题。"
)


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    return any(word in (text or "") for word in words)


def _has_number(text: str) -> bool:
    return bool(re.search(r"\d", text or ""))


def _fallback_name(description: str) -> str:
    text = re.sub(r"[\s，。；;,.!?！？]+", " ", description or "").strip()
    return text[:40] or "待命名指标"


def _evidence_payload(scope: dict, facts: list[dict], *, tool_name: str) -> tuple[dict, list[dict], list[dict]]:
    """构造事实/来源并交证据册核验，返回 (payload, 核验报告, 证据明细)。"""
    provenance = [
        {
            "domain": "perf",
            "batch_id": str(scope.get("period_code") or "live"),
            "source_system": "perf_fast",
            "snapshot_at": datetime.now(UTC).isoformat(),
        }
    ]
    payload = {
        "status": "ok",
        "scope": scope,
        "data": scope,
        "facts": facts,
        "provenance": provenance,
    }
    book = EvidenceBook(f"index-ai-{tool_name}")
    book.add(tool_name, payload)
    return payload, book.report(), book.dump()


# 草稿依据的最低语义相关度：低于该值的候选只留在推荐列表，不作为草稿依据展示。
DRAFT_BASIS_MIN_SEMANTIC = 0.55

DEFAULT_WEIGHTS = {
    "base": 0.2,
    "keyword": 1.0,
    "dept": 2.0,
    "history": 1.5,
    "strategy": 2.0,
    "semantic": 5.0,
    "profile": 2.5,
    "memory": 1.5,
    "knowledge": 1.0,
    "gap": 1.0,
}


def recommend_weights() -> dict[str, float]:
    """解析可配置权重；非法条目忽略并沿用默认值，保证排序始终可复现。"""
    weights = dict(DEFAULT_WEIGHTS)
    for part in (settings.INDEX_RECOMMEND_WEIGHTS or "").split(","):
        key, _, value = part.partition("=")
        key = key.strip()
        if key not in weights:
            continue
        try:
            weights[key] = float(value)
        except ValueError:
            continue
    return weights


def _context_terms(items: list[dict], *fields: str) -> set[str]:
    """把上下文条目里指定字段的词项并成一个集合，供逐候选匹配与解释使用。"""
    wanted: set[str] = set()
    for item in items:
        wanted |= set(knowledge_terms(" ".join(str(item.get(field) or "") for field in fields)))
    return wanted


def _context_basis(
    source: str, hits: list[str], items: list[dict], id_key: str, *fields: str
) -> list[dict]:
    """命中的上下文条目 → 可回溯依据；最多两条，避免推荐解释过长。"""
    hit_terms = set(hits)
    basis = []
    for item in items:
        text = " ".join(str(item.get(field) or "") for field in fields)
        if not hit_terms & set(knowledge_terms(text)):
            continue
        basis.append(
            {
                "source": source,
                "detail": str(item.get("title") or item.get(id_key) or ""),
                "ref": str(item.get(id_key) or ""),
            }
        )
        if len(basis) >= 2:
            break
    return basis


def _fact(metric: str, subject: str, value: float, unit: str = "", *, path: str = "") -> dict:
    return {
        "metric": metric,
        "subject": subject,
        "value": str(Decimal(str(round(float(value), 4)))),
        "unit": unit,
        "period": "",
        "dimensions": {},
        "required_domains": ["perf"],
        "path": path,
    }


class IndexAdvisorService:
    """指标推荐与质量检查；依赖现有 Service，不直接写业务表。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    # ------------------------------------------------------------------ #
    # 推荐
    # ------------------------------------------------------------------ #
    async def context(self, data: IndexRecommendRequest) -> RecommendationContext:
        """组装本轮推荐上下文；所有来源都按当前身份重新查询并过滤。"""
        identity = self.auth.identity or {}
        dept_id = data.dept_id or identity.get("dept_id")
        period_id = data.period_id or await current_period_id(self.db)
        dept_name = await self._dept_name(dept_id)
        strategy_names = await self._strategy_names(dept_name)
        historical = await self._historical_targets(dept_id, period_id)
        history_names = [item["index_name"] for item in historical if item.get("index_name")]
        history_strategy = [item["strategy_name"] for item in historical if item.get("strategy_name")]
        enabled = settings.INDEX_RECOMMEND_CONTEXT_ENABLE
        profiles, memories, knowledge, trace = await enrich(
            self.auth,
            self.db,
            # 智约用页面上下文（部门/战略/草稿名称）检索档案，而不是要求用户再输关键词。
            keyword=data.context_query or data.keyword,
            dept_id=dept_id,
            include_profiles=enabled,
            include_dept_profile=enabled and data.include_dept_profile,
            include_memory=enabled and data.include_memory,
            # 制度检索在开启向量时会调用嵌入服务；由调用方决定是否需要，草稿填充默认关闭。
            include_knowledge=enabled and data.include_knowledge,
        )
        return RecommendationContext(
            keyword=data.keyword,
            dept_id=dept_id,
            dept_name=dept_name,
            period_id=period_id,
            period_code=await self._period_code(period_id),
            page=dict(data.page or {}),
            strategies=[*strategy_names, *history_strategy],
            history_names=history_names,
            profiles=profiles,
            memories=memories,
            knowledge=knowledge,
            gaps=gap_categories([str(item) for item in (data.categories or [])], []),
            trace=trace,
        )

    async def recommend(
        self, data: IndexRecommendRequest, *, use_llm: bool = True,
        candidate_filter: Callable[[IndexRecommendation], bool] | None = None,
    ) -> IndexRecommendOut:
        weights = recommend_weights()
        context = await self.context(data)
        dept_id, dept_name, period_id = context.dept_id, context.dept_name, context.period_id
        strategy_names, history_names = context.strategies, context.history_names
        query_text = " ".join(
            part
            for part in [
                data.keyword,
                dept_name,
                *(strategy_names[:8]),
                *(history_names[:6]),
                *(str(value) for value in (context.page or {}).values()),
            ]
            if isinstance(part, str) and part
        )
        semantic_scores = dict(
            await IndexSemanticCatalog.search_dense(self.db, query_text, top_k=max(data.limit * 3, 8))
        ) if data.semantic and query_text else {}

        library = await IndexLibraryService(self.auth, self.db).page(
            1,
            settings.INDEX_SEARCH_CANDIDATE_LIMIT,
            IndexQueryParam(status=0, usable=True, dept_id=dept_id),
        )
        # 候选分类只有拿到指标库后才能计算；缺口用于奖励补齐草稿未覆盖的分类。
        context.gaps = gap_categories(
            [str(item) for item in (data.categories or [])],
            [item.category for item in library.items],
        )
        warnings = (
            [f"候选指标超过 {settings.INDEX_SEARCH_CANDIDATE_LIMIT} 条，已按当前候选集排序，可收窄部门或关键词"]
            if library.total > settings.INDEX_SEARCH_CANDIDATE_LIMIT
            else []
        )
        wanted = terms(expand(" ".join([data.keyword, dept_name, *strategy_names, *history_names])))
        # 上下文信号只算一次词项集合，逐候选比对时不再重复分词。
        profile_terms = _context_terms(context.profiles, ("title",), ("text",))
        memory_terms = _context_terms(context.memories, ("title",), ("content",))
        clause_terms = _context_terms(context.knowledge, ("title", "clause_no"), ("text",))
        gap_set = set(context.gaps.get("missing_categories") or [])
        scored: list[IndexRecommendation] = []
        for item in library.items:
            candidate = self._score_candidate(
                item,
                terms=wanted,
                keyword=data.keyword,
                dept_id=dept_id,
                dept_name=dept_name,
                strategy_names=strategy_names,
                history_names=history_names,
                semantic_score=semantic_scores.get(item.id),
                profile_terms=profile_terms,
                memory_terms=memory_terms,
                clause_terms=clause_terms,
                gaps=gap_set,
                weights=weights,
                context=context,
                keyword_required=data.keyword_required,
            )
            if candidate is not None and (candidate_filter is None or candidate_filter(candidate)):
                scored.append(candidate)

        recommendations = sorted(scored, key=lambda item: (-item.score, -item.historical_usage, item.id))[
            : data.limit
        ]
        if data.keyword and data.check_duplicates:
            exact, semantic = await self._duplicate_checks(data.keyword, semantic=data.semantic)
        else:
            exact, semantic = [], []

        model_name = ""
        if use_llm:
            reasons = await self._recommendation_reasons(
                data=data,
                dept_name=dept_name,
                strategies=strategy_names,
                history_names=history_names,
                recommendations=recommendations,
            )
            if reasons is not None:
                model_name = reasons[0]
                for candidate in recommendations:
                    review = reasons[1].get(candidate.id)
                    if review and review.reason.strip():
                        candidate.reason = review.reason.strip()
                    if review and review.suggested_dimension.strip():
                        candidate.reason = f"{candidate.reason} 建议维度：{review.suggested_dimension.strip()}".strip()

        facts = []
        for position, candidate in enumerate(recommendations):
            facts.append(_fact("指标推荐匹配度", candidate.name, candidate.score, "分", path=f"recommendations[{position}].score"))
            if candidate.historical_usage:
                facts.append(
                    _fact(
                        "历史合约使用次数",
                        candidate.name,
                        candidate.historical_usage,
                        "次",
                        path=f"recommendations[{position}].historical_usage",
                    )
                )
        scope = {
            "dept_id": dept_id,
            "dept_name": dept_name,
            "period_id": period_id,
            "period_code": context.period_code,
            "keyword": data.keyword,
        }
        _, report, evidence = _evidence_payload(scope, facts, tool_name="index_recommend")
        by_subject: dict[str, list[str]] = {}
        for row in report:
            by_subject.setdefault(str(row.get("subject")), []).extend(row.get("evidence_ids") or [])
        for candidate in recommendations:
            candidate.evidence_ids = by_subject.get(candidate.name, [])

        return IndexRecommendOut(
            scope=scope,
            keyword=data.keyword,
            recommendations=recommendations,
            duplicate_exact=exact,
            duplicate_semantic=semantic,
            facts=facts,
            evidence=report,
            provenance=[{"domain": "perf", "source_system": "perf_fast"}],
            warnings=warnings + ([] if (model_name or not use_llm) else ["模型不可用，已使用规则与检索结果生成推荐理由"]),
            model=model_name,
            generated_at=datetime.now(UTC).isoformat(),
            context={
                "profiles": context.profiles,
                "memories": context.memories,
                "knowledge": context.knowledge,
                "strategies": context.strategies[:8],
                "gaps": context.gaps,
                "trace": context.trace,
            },
            weights=weights,
        )

    def _score_candidate(
        self,
        item: IndexOutSchema,
        *,
        terms: set[str],
        keyword: str,
        dept_id: int | None,
        dept_name: str,
        strategy_names: list[str],
        history_names: list[str],
        semantic_score: float | None,
        profile_terms: set[str] | None = None,
        memory_terms: set[str] | None = None,
        clause_terms: set[str] | None = None,
        gaps: set[str] | None = None,
        weights: dict[str, float] | None = None,
        context: RecommendationContext | None = None,
        keyword_required: bool = True,
    ) -> IndexRecommendation | None:
        weights = weights or recommend_weights()
        haystack = " ".join(
            part for part in [item.name, item.definition or "", item.category, item.depts or ""] if part
        )
        matched = matched_terms(haystack, terms)
        name_matches = matched_terms(item.name, terms)
        dept_match = (
            not item.depts
            or item.depts in {"通用", "全部"}
            or (dept_name and dept_name in item.depts)
            or (dept_id is not None and dept_id in item.dept_ids)
        )
        history_count = sum(
            1
            for name in history_names
            if name and (name == item.name or item.name in name or name in item.name)
        )
        usage = max(item.usage_count or 0, history_count)
        strategy_refs = sorted(
            {
                name
                for name in strategy_names
                if name and (name in haystack or any(term in name for term in matched))
            }
        )[:4]
        semantic = max(0.0, float(semantic_score or 0))
        keyword_score = len(name_matches) * 3 + len(matched) * 1.2
        # 智约把关键词当补充条件：有关键词只加分，不把未命中的候选直接丢掉。
        if keyword_required and keyword and not matched and semantic < 0.62:
            return None
        if keyword_required and keyword and not matched and not dept_match and semantic < 0.7:
            return None
        profile_hits = matched_terms(haystack, set(profile_terms or ()))
        memory_hits = matched_terms(haystack, set(memory_terms or ()))
        clause_hits = matched_terms(haystack, set(clause_terms or ()))
        gap_match = bool(gaps and item.category in gaps)
        score = (
            weights["base"]
            + min(keyword_score, 12) * weights["keyword"]
            + (weights["dept"] if dept_match else 0)
            + min(usage, 4) * weights["history"]
            + min(len(strategy_refs), 2) * weights["strategy"]
            + semantic * weights["semantic"]
            + min(len(profile_hits), 2) * weights["profile"]
            + min(len(memory_hits), 2) * weights["memory"]
            + min(len(clause_hits), 2) * weights["knowledge"]
            + (weights["gap"] if gap_match else 0)
        )
        reason_parts = []
        basis: list[dict] = []
        # 只有用户真的输入了关键词才写「命中关键词」；否则命中的词项来自部门/战略/历史上下文，
        # 由下面的部门、战略、历史依据分别解释，避免把上下文命中误报成关键词命中。
        if keyword and matched:
            reason_parts.append(f"命中关键词：{'、'.join(matched[:4])}")
            basis.append({"source": "keyword", "detail": "、".join(matched[:4]), "ref": ""})
        if dept_match and dept_name:
            reason_parts.append(f"适用于{dept_name}")
            basis.append({"source": "dept", "detail": dept_name, "ref": str(dept_id or "")})
        if usage:
            reason_parts.append(f"历史合约引用 {usage} 次")
            basis.append({"source": "history", "detail": f"{usage} 次", "ref": ""})
        if strategy_refs:
            reason_parts.append(f"承接战略：{'、'.join(strategy_refs[:2])}")
            basis.append({"source": "strategy", "detail": "、".join(strategy_refs[:2]), "ref": ""})
        if semantic >= 0.6:
            reason_parts.append(f"语义相似度 {semantic:.2f}")
            basis.append({"source": "semantic", "detail": f"{semantic:.2f}", "ref": ""})
        if profile_hits:
            reason_parts.append(f"与档案相关：{'、'.join(profile_hits[:3])}")
            basis.extend(_context_basis("profile", profile_hits, context.profiles if context else [], "profile_id", "title", "text"))
        if memory_hits:
            reason_parts.append(f"与已确认记忆相关：{'、'.join(memory_hits[:3])}")
            basis.extend(_context_basis("memory", memory_hits, context.memories if context else [], "memory_id", "title", "content"))
        if clause_hits:
            reason_parts.append(f"制度条款提及：{'、'.join(clause_hits[:3])}")
            basis.extend(_context_basis("knowledge", clause_hits, context.knowledge if context else [], "document_id", "title", "clause_no", "text"))
        if gap_match:
            reason_parts.append(f"补齐结构缺口：{item.category}")
            basis.append({"source": "gap", "detail": item.category, "ref": ""})
        quality = self._quality_issues(
            IndexQualityCheckRequest(
                name=item.name,
                index_type=item.index_type,
                category=item.category,
                attribute=item.attribute,
                definition=item.definition or "",
                target_ref=item.target_ref or "",
                source_dept_id=item.source_dept_id,
                dept_id=dept_id,
            ),
            exact=[],
            semantic=[],
        )
        return IndexRecommendation(
            id=item.id,
            name=item.name,
            code=item.code,
            index_type=item.index_type,
            category=item.category,
            attribute=item.attribute,
            definition=item.definition,
            target_ref=item.target_ref,
            depts=item.depts,
            source_dept_id=item.source_dept_id,
            source_dept_name=item.source_dept_name or "",
            score=round(score, 2),
            reason="；".join(reason_parts) or "指标库候选",
            matched_on=matched,
            historical_usage=usage,
            strategy_refs=strategy_refs,
            semantic_score=round(semantic, 4) if semantic else None,
            quality=[issue for issue in quality if issue.status != "pass"][:3],
            basis=basis,
            risks=[f"{issue.label}：{issue.detail or issue.suggestion}" for issue in quality if issue.status != "pass"][:3],
        )

    async def _recommendation_reasons(
        self,
        *,
        data: IndexRecommendRequest,
        dept_name: str,
        strategies: list[str],
        history_names: list[str],
        recommendations: list[IndexRecommendation],
    ) -> tuple[str, dict[int, object]] | None:
        if not recommendations:
            return None
        try:
            model, model_name = await load_chat_model(self.db)
        except Exception as exc:
            logger.warning(f"指标推荐模型不可用 错误类型={type(exc).__name__}")
            return None
        await release_db_session(self.db)
        context = {
            "keyword": data.keyword,
            "dept_name": dept_name,
            "strategies": strategies[:8],
            "historical_indexes": history_names[:8],
            "candidates": [
                {
                    "index_id": item.id,
                    "name": item.name,
                    "definition": item.definition,
                    "matched_on": item.matched_on,
                    "historical_usage": item.historical_usage,
                    "strategy_refs": item.strategy_refs,
                    "semantic_score": item.semantic_score,
                }
                for item in recommendations
            ],
        }
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    "为每个候选指标写一句可核验的推荐理由（引用给定关键词/战略/历史使用，不得新增事实），"
                    "并给出建议衡量维度。只返回 JSON。\n"
                    + json.dumps(context, ensure_ascii=False)
                )
            ),
        ]
        try:
            parsed = await budgeted_call(model, user_facing_messages(messages), schema=RecommendationReview, output_tokens=3000)
        except Exception as exc:
            logger.warning(f"指标推荐 LLM 复核失败 错误类型={type(exc).__name__} 错误={str(exc)[:200]}")
            return None
        return model_name, {item.index_id: item for item in parsed.items}

    # ------------------------------------------------------------------ #
    # 质量检查
    # ------------------------------------------------------------------ #
    async def check(self, data: IndexQualityCheckRequest, *, use_llm: bool = True) -> IndexQualityOut:
        """指标体检；``use_llm=False`` 时只跑确定性规则，供 Agent 工具在自身预算内复用。"""
        exact, semantic = await self._duplicate_checks(data.name)
        issues = self._quality_issues(data, exact=exact, semantic=semantic)
        model_name = ""
        summary = ""
        if use_llm:
            try:
                model, model_name = await load_chat_model(self.db)
                await release_db_session(self.db)
                messages = [
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(
                        content=(
                            "复核指标草稿的名称、定义、衡量维度、目标值、属性、数据源与任务/结果一致性；"
                            "规则已经给出的通过项不要重复报问题。只补充语义一致性问题与修改建议，返回 JSON。\n"
                            + json.dumps(
                                {
                                    "draft": data.model_dump(),
                                    "rule_issues": [issue.model_dump() for issue in issues],
                                    "exact_duplicates": [item.name for item in exact],
                                    "semantic_duplicates": [
                                        {"name": item.name, "similarity": item.similarity} for item in semantic
                                    ],
                                },
                                ensure_ascii=False,
                            )
                        ),
                    ),
                ]
                parsed: QualityReview = await budgeted_call(
                    model, user_facing_messages(messages), schema=QualityReview, output_tokens=3000
                )
                summary = parsed.summary.strip()
                known = {issue.code for issue in issues}
                for item in parsed.issues[:5]:
                    code = item.code.strip() or "llm_consistency"
                    if code in known:
                        continue
                    known.add(code)
                    issues.append(
                        IndexQualityIssue(
                            code=code,
                            label=item.label.strip() or "语义一致性",
                            status=item.status,
                            detail=item.detail.strip(),
                            suggestion=item.suggestion.strip(),
                            source="llm",
                        )
                    )
            except Exception as exc:
                logger.warning(f"指标质量检查 LLM 复核失败 错误类型={type(exc).__name__} 错误={str(exc)[:200]}")
                model_name = ""

        failed = sum(1 for issue in issues if issue.status == "fail")
        warned = sum(1 for issue in issues if issue.status == "warn")
        score = max(0, min(100, 100 - failed * 15 - warned * 5))
        if not summary:
            summary = f"通过 {len(issues) - failed - warned} 项，提示 {warned} 项，未通过 {failed} 项。"
        scope = {"dept_id": data.dept_id, "period_id": data.period_id, "period_code": await self._period_code(data.period_id)}
        facts = [
            _fact("同名指标数量", data.name, len(exact), "条", path="duplicate_exact"),
            _fact("语义相似指标数量", data.name, len(semantic), "条", path="duplicate_semantic"),
        ]
        _, report, _ = _evidence_payload(scope, facts, tool_name="index_quality")
        return IndexQualityOut(
            name=data.name,
            score=score,
            summary=summary,
            issues=issues,
            duplicate_exact=exact,
            duplicate_semantic=semantic,
            facts=facts,
            evidence=report,
            provenance=[{"domain": "perf", "source_system": "perf_fast"}],
            warnings=[] if (model_name or not use_llm) else ["模型不可用，已使用规则与查重结果完成体检"],
            model=model_name,
            generated_at=datetime.now(UTC).isoformat(),
        )

    def _quality_issues(
        self,
        data: IndexQualityCheckRequest,
        *,
        exact: list[IndexDuplicateItem],
        semantic: list[IndexDuplicateItem],
    ) -> list[IndexQualityIssue]:
        issues: list[IndexQualityIssue] = []

        def add(code: str, label: str, status: str, detail: str, suggestion: str = "") -> None:
            issues.append(
                IndexQualityIssue(
                    code=code,
                    label=label,
                    status=status,  # type: ignore[arg-type]
                    detail=detail,
                    suggestion=suggestion,
                )
            )

        name = data.name.strip()
        if not name:
            add("name", "名称完整性", "fail", "指标名称为空。", "填写可识别的指标名称。")
        elif len(name) < 4:
            add("name", "名称完整性", "warn", "名称过短，可能无法说明衡量对象。", "补充对象或口径，例如“部门AI应用成果数量”。")
        else:
            add("name", "名称完整性", "pass", "名称非空。")

        definition = data.definition.strip()
        if not definition:
            add("definition", "定义与公式", "fail", "缺少指标定义与计算公式。", "补充统计口径、公式和数据来源。")
        elif not _contains_any(definition, ("=", "计算", "公式", "口径")):
            add("definition", "定义与公式", "warn", "定义未体现计算方式或口径。", "补充计算公式或明确统计口径。")
        else:
            add("definition", "定义与公式", "pass", "定义包含口径或计算说明。")

        dimension = data.measure_dimension.strip()
        if not dimension:
            add("dimension", "衡量维度与目标一致", "warn", "未填写衡量维度。", "补充衡量维度，并确认其与指标目标一致。")
        else:
            overlap = terms(dimension) & terms(f"{name} {definition}")
            if overlap:
                add("dimension", "衡量维度与目标一致", "pass", f"维度与名称/定义有交集：{'、'.join(sorted(overlap)[:3])}。")
            else:
                add("dimension", "衡量维度与目标一致", "warn", "衡量维度与名称/定义未发现共同关键词。", "核对维度是否描述了同一业务结果。")

        target = data.target_ref.strip()
        if not target:
            add("target", "基准值/目标值明确", "fail", "未填写目标参考。", "填写目标值、基准值或明确的目标描述。")
        elif not _has_number(target) and not _contains_any(target, ("目标", "基准", "≥", "≤", "以上", "以下")):
            add("target", "基准值/目标值明确", "warn", "目标参考缺少数值或明确方向。", "补充数值、单位或达成方向。")
        else:
            add("target", "基准值/目标值明确", "pass", "目标参考包含数值或明确方向。")

        attribute = (data.attribute or "").strip()
        if not attribute:
            add("attribute", "承诺型/挑战型标记", "fail", "未标记指标属性。", "标记承诺型或挑战型，便于后续权重与考核。")
        elif attribute not in INDEX_ATTRIBUTES:
            add("attribute", "承诺型/挑战型标记", "warn", f"属性“{attribute}”不在标准枚举中。", "使用底限型指标/权重指标/红黑榜等标准属性。")
        else:
            add("attribute", "承诺型/挑战型标记", "pass", f"已标记为{attribute}。")

        source_text = definition + data.result_indicator
        if data.source_dept_id:
            add("source", "数据源明确性", "pass", "已指定取数源部门。")
        elif _contains_any(source_text, ("数据源", "取数", "统计", "系统", "口径")):
            add("source", "数据源明确性", "warn", "定义中提到数据来源，但未绑定取数源部门。", "绑定取数源部门或补充系统名称。")
        else:
            add("source", "数据源明确性", "fail", "未说明数据来源或取数源。", "补充数据源、取数周期与责任部门。")

        task = data.task_description.strip()
        result = data.result_indicator.strip()
        if task and result:
            if task == result or (len(result) > 8 and result in task):
                add("task_result", "任务描述与结果指标识别", "warn", "结果指标与任务描述几乎相同，可能仍是任务而非结果。", "用可量化的结果替代任务动作描述。")
            else:
                add("task_result", "任务描述与结果指标识别", "pass", "任务与结果指标已区分。")
        elif task or result:
            add("task_result", "任务描述与结果指标识别", "warn", "任务描述或结果指标只填写了一项。", "同时填写任务动作与可量化的结果指标。")
        else:
            add("task_result", "任务描述与结果指标识别", "warn", "未提供任务描述与结果指标，无法判断类型。", "补充任务描述与结果指标。")

        if exact:
            add("duplicate", "指标查重", "fail", f"指标库已存在同名指标：{exact[0].name}（{exact[0].code or '无编号'}）。", "优先复用或变更已有指标，不要重复新增。")
        elif semantic:
            best = semantic[0]
            add("duplicate", "指标查重", "warn", f"发现语义相似指标：{best.name}（相似度 {best.similarity:.2f}）。", "核对该指标是否可复用；若确有差异，在定义中说明。")
        else:
            add("duplicate", "指标查重", "pass", "未发现同名或高相似指标。")
        return issues

    async def duplicates(self, data: IndexDuplicateCheckRequest, *, use_llm: bool = True) -> IndexDuplicateCheckOut:
        """名称 + 定义 + 公式混合查重：精确同名优先，向量相似度真实可核验。

        ``use_llm=False`` 时跳过模型口径复核，只保留规则生成的差异说明，
        供 Agent 工具在统一预算与证据链里复用（不让工具内部再调模型）。
        """
        started = perf_counter()
        library = IndexLibraryService(self.auth, self.db)
        exact_result = await library.exact_duplicates(data.name)
        exact = list(exact_result.matches)
        exact_ids = {item.id for item in exact}
        query = "\n".join(part for part in [data.name, data.definition, data.target_ref] if part.strip())
        warnings: list[str] = []
        similar: list[IndexSimilarItem] = [
            IndexSimilarItem(
                id=item.id,
                uuid=item.uuid,
                name=item.name,
                code=item.code,
                index_type=item.index_type,
                definition=item.definition,
                status=item.status,
                version=item.version,
                similarity=1.0,
                match_type="exact",
                level="high",
                difference="名称完全一致；请优先复用已有指标，或发起变更申请。",
                suggestion="复用或变更已有指标，避免重复新增。",
            )
            for item in exact
        ]
        semantic_items: list[IndexSimilarItem] = []
        source: str = "exact"
        if query.strip():
            try:
                semantic = await IndexSemanticCatalog.semantic_duplicates(
                    self.db,
                    query,
                    top_k=max(6, len(exact) + 3),
                    threshold=settings.INDEX_SEMANTIC_RECALL_THRESHOLD,
                )
            except Exception as exc:
                logger.warning(f"指标语义查重失败 错误类型={type(exc).__name__}")
                semantic = []
                warnings.append("向量检索不可用，已降级为关键词与精确查重")
            for item in semantic:
                if item.id in exact_ids:
                    continue
                score = float(item.similarity or 0)
                level = (
                    "high"
                    if score >= settings.INDEX_SEMANTIC_HIGH_THRESHOLD
                    else "medium"
                    if score >= settings.INDEX_SEMANTIC_RELATED_THRESHOLD
                    else "low"
                )
                semantic_items.append(
                    IndexSimilarItem(
                        id=item.id,
                        uuid=item.uuid,
                        name=item.name,
                        code=item.code,
                        index_type=item.index_type,
                        definition=item.definition,
                        status=item.status,
                        version=item.version,
                        similarity=round(score, 4),
                        match_type="semantic",
                        level=level,
                        difference="名称/口径与草稿接近，请核对统计对象、周期与取数源。",
                        suggestion="相似度高时优先复用，确需新增请在定义中说明差异。",
                    )
                )
            if semantic_items:
                source = "vector"
        if not semantic_items:
            keyword_items = await self._keyword_similar(data, exact_ids)
            if keyword_items:
                semantic_items = keyword_items
                if source != "vector":
                    source = "keyword"
        similar.extend(semantic_items)
        model_name = ""
        if use_llm:
            model_name = await self._duplicate_differences(data, similar)
            if not model_name and any(item.level in {"high", "medium"} for item in similar):
                warnings.append("模型不可用，口径差异已按规则生成")
        has_risk = bool(exact) or any(item.level == "high" for item in similar)
        facts = [
            _fact("同名指标数量", data.name, len(exact), "条", path="exact"),
            *[
                _fact("指标语义相似度", item.name, item.similarity, "比例", path=f"similar[{position}]")
                for position, item in enumerate(similar)
                if item.similarity is not None and item.match_type != "exact"
            ],
        ]
        _, report, _ = _evidence_payload(
            {"dept_id": data.dept_id, "period_code": await self._period_code(None)},
            facts,
            tool_name="index_duplicates",
        )
        return IndexDuplicateCheckOut(
            name=data.name,
            exact=exact,
            similar=similar,
            has_risk=has_risk,
            source=source,  # type: ignore[arg-type]
            warnings=warnings,
            model=model_name,
            facts=facts,
            evidence=report,
            elapsed_ms=int((perf_counter() - started) * 1000),
            generated_at=datetime.now(UTC).isoformat(),
        )

    async def similar(self, data: IndexSimilarRequest) -> IndexDuplicateCheckOut:
        """指标详情「相似指标」：按需计算并排除自身，不调用模型、不写库。"""
        row = await IndexLibraryService(self.auth, self.db).detail(data.index_id)
        result = await self.duplicates(
            IndexDuplicateCheckRequest(
                name=row.name,
                definition=row.definition or "",
                target_ref=row.target_ref or "",
            ),
            use_llm=False,
        )
        result.exact = [item for item in result.exact if item.id != row.id]
        result.similar = [item for item in result.similar if item.id != row.id][: data.limit]
        result.has_risk = bool(result.exact) or any(item.level == "high" for item in result.similar)
        return result

    async def _keyword_similar(
        self, data: IndexDuplicateCheckRequest, exact_ids: set[int]
    ) -> list[IndexSimilarItem]:
        """向量不可用时的关键词降级：只返回名称命中的真实指标，不伪造相似度。"""
        page = await IndexLibraryService(self.auth, self.db).page(
            1,
            8,
            IndexQueryParam(keyword=data.name, status=0, usable=True, dept_id=data.dept_id),
        )
        return [
            IndexSimilarItem(
                id=item.id,
                uuid=getattr(item, "uuid", None),
                name=item.name,
                code=item.code,
                index_type=item.index_type,
                category=item.category,
                definition=item.definition,
                status=item.status,
                version=item.version,
                similarity=None,
                match_type="keyword",
                level="keyword",
                difference="关键词命中；未能计算语义相似度，请人工核对口径。",
                suggestion="核对定义、周期与取数源后再决定复用或新增。",
            )
            for item in page.items
            if item.id not in exact_ids
        ]

    async def _duplicate_differences(
        self, data: IndexDuplicateCheckRequest, items: list[IndexSimilarItem]
    ) -> str:
        review_items = [item for item in items if item.level in {"high", "medium"}][:6]
        if not review_items:
            return ""
        try:
            model, model_name = await load_chat_model(self.db)
        except Exception:
            return ""
        await release_db_session(self.db)
        context = {
            "draft": {"name": data.name, "definition": data.definition, "target_ref": data.target_ref},
            "similar": [
                {
                    "index_id": item.id,
                    "name": item.name,
                    "definition": item.definition,
                    "similarity": item.similarity,
                }
                for item in review_items
            ],
        }
        messages = [
            SystemMessage(
                content=(
                    "你是企业指标治理助手。只比较给定草稿与真实指标库候选的名称和定义，"
                    "指出口径、周期、对象或取数源的差异；不得编造相似度或新指标。"
                )
            ),
            HumanMessage(
                content=(
                    "为每个相似指标写一句口径差异和一句处理建议；相似度已由系统计算，不要改写。"
                    "只返回 JSON。\n" + json.dumps(context, ensure_ascii=False)
                )
            ),
        ]
        try:
            parsed: DuplicateReview = await budgeted_call(
                model, user_facing_messages(messages), schema=DuplicateReview, output_tokens=3000
            )
        except Exception as exc:
            logger.warning(f"指标口径差异 LLM 失败 错误类型={type(exc).__name__} 错误={str(exc)[:200]}")
            return ""
        by_id = {item.index_id: item for item in parsed.items}
        for item in items:
            review = by_id.get(item.id)
            if review and review.difference.strip():
                item.difference = review.difference.strip()
            if review and review.suggestion.strip():
                item.suggestion = review.suggestion.strip()
        return model_name

    async def generate_draft(self, data: IndexDraftRequest) -> IndexDraftOut:
        """把自然语言描述变成新增表单草稿；只在内存返回，不落库、不提交。"""
        started = perf_counter()
        retrieval_started = perf_counter()
        recommendation = await self.recommend(
            IndexRecommendRequest(
                keyword=data.description,
                dept_id=data.dept_id,
                period_id=data.period_id,
                limit=5,
                semantic=data.semantic,
                include_memory=data.include_memory,
                include_knowledge=False,
                check_duplicates=False,
                categories=data.categories,
                include_dept_profile=True,
            ),
            use_llm=False,
        )
        db_ms = int((perf_counter() - retrieval_started) * 1000)
        queue_started = perf_counter()
        excluded = {(name or "").strip().lower() for name in data.exclude_names if (name or "").strip()}
        candidates = [
            item
            for item in recommendation.recommendations
            if (item.name or "").strip().lower() not in excluded
        ]
        # 语义召回低于阈值时宁可不展示依据，也不把不相关候选写成草稿依据。
        semantic_candidates = [item for item in candidates if item.semantic_score is not None]
        if semantic_candidates:
            basis = next(
                (
                    item
                    for item in semantic_candidates
                    if (item.semantic_score or 0) >= DRAFT_BASIS_MIN_SEMANTIC
                ),
                None,
            )
        else:
            basis = candidates[0] if candidates else None
        source_dept_name = basis.source_dept_name if basis else ""
        draft = IndexDraftFields(
            name=basis.name if basis and basis.name else _fallback_name(data.description),
            index_type=(basis.index_type if basis else "") or "业务指标",
            category=(basis.category if basis else "") or "通用业务",
            attribute=(basis.attribute if basis else None) or "权重指标",
            # 候选定义可能是另一个口径；草稿定义先从业务描述起步，由模型按描述重写。
            definition=data.description.strip(),
            target_ref="",
            measure_dimension="",
            source_dept_id=basis.source_dept_id if basis else None,
            source_dept_name=source_dept_name,
        )
        queue_ms = 0
        model_name = ""
        model_ms = 0
        model_started = 0.0
        validate_ms = 0
        warnings = [item for item in recommendation.warnings if "超过" not in item]
        try:
            model, model_name = await load_chat_model(self.db, "fast")
            await release_db_session(self.db)
            context = {
                "description": data.description,
                "dept_name": recommendation.scope.get("dept_name", ""),
                "dept_profile": [
                    {"title": item.get("title", ""), "text": item.get("text", "")}
                    for item in (recommendation.context.get("profiles") or [])[:2]
                ],
                "strategies": (recommendation.context.get("strategies") or [])[:5],
                "existing_indexes": [str(name)[:200] for name in data.exclude_names[:10]],
                "allowed_types": data.allowed_types,
                "source_depts": data.source_depts,
                "candidates": [
                    {
                        "name": item.name,
                        "index_type": item.index_type,
                        "category": item.category,
                        "attribute": item.attribute,
                        "source_dept_name": item.source_dept_name,
                    }
                    for item in candidates
                ],
            }
            messages = [
                SystemMessage(
                    content=(
                        "你是企业指标治理助手。只基于业务描述、部门职责档案、战略目标、已有指标和候选指标生成草稿，"
                        "不编造目标值或数据来源，不生成申请责任部门。候选指标只作命名、类型与分类参考；"
                        "definition 必须围绕业务描述重新撰写，不得照抄与描述不匹配的候选定义。"
                        "source_dept_name 只能从 source_depts 中选择；"
                        "index_type 只能从 allowed_types 中选择；没有依据的字段留空。"
                    )
                ),
                HumanMessage(
                    content=(
                        "根据业务描述生成新增指标草稿，必须填写 name、index_type、category、attribute、definition 五个字段；"
                        "target_ref 在无法给出可验证目标时留空；measure_dimension 写清衡量维度；"
                        "不要重复 existing_indexes 中已有的指标。只返回结构化结果。\n"
                        + json.dumps(context, ensure_ascii=False)
                    )
                ),
            ]
            queue_ms = int((perf_counter() - queue_started) * 1000)
            model_started = perf_counter()
            parsed: IndexDraftReview = await budgeted_call(
                model, user_facing_messages(messages), schema=IndexDraftReview, output_tokens=1200
            )
            model_ms = int((perf_counter() - model_started) * 1000)
            validate_started = perf_counter()
            for field in (
                "name",
                "index_type",
                "category",
                "attribute",
                "definition",
                "target_ref",
                "measure_dimension",
                "source_dept_name",
            ):
                value = str(getattr(parsed, field, "") or "").strip()
                if value:
                    setattr(draft, field, value)
            if data.allowed_types and draft.index_type not in data.allowed_types:
                draft.index_type = data.allowed_types[0]
            if data.source_depts and draft.source_dept_name not in data.source_depts:
                draft.source_dept_name = ""
            validate_ms = int((perf_counter() - validate_started) * 1000)
        except Exception as exc:
            if not queue_ms:
                queue_ms = int((perf_counter() - queue_started) * 1000)
            if model_started and not model_ms:
                model_ms = int((perf_counter() - model_started) * 1000)
            logger.warning(f"AI 辅助填写模型失败 错误类型={type(exc).__name__} 错误={str(exc)[:200]}")
            warnings.append("模型不可用，已使用指标库候选和业务描述生成草稿")
        if basis is None:
            warnings.append("指标库未找到直接匹配，建议人工核对类型、分类与目标值")

        facts = (
            [_fact("指标推荐匹配度", basis.name, basis.score, "分", path="draft.basis")]
            if basis is not None
            else []
        )
        _, report, _ = _evidence_payload(
            {
                "dept_id": recommendation.scope.get("dept_id"),
                "period_code": recommendation.scope.get("period_code"),
            },
            facts,
            tool_name="index_draft",
        )
        timings = IndexDraftTimings(
            db_ms=db_ms,
            queue_ms=queue_ms,
            model_ms=model_ms,
            validate_ms=validate_ms,
            total_ms=int((perf_counter() - started) * 1000),
        )
        logger.info(
            f"指标智能填充耗时 db={timings.db_ms}ms queue={timings.queue_ms}ms model={timings.model_ms}ms validate={timings.validate_ms}ms total={timings.total_ms}ms"
        )
        return IndexDraftOut(
            draft=draft,
            basis_id=basis.id if basis else None,
            basis_name=basis.name if basis else "",
            reason=basis.reason if basis else "根据业务描述生成",
            warnings=warnings,
            model=model_name,
            facts=facts,
            evidence=report,
            provenance=recommendation.provenance,
            timings=timings,
            generated_at=datetime.now(UTC).isoformat(),
        )

    async def draft_from_document(self, data: IndexDraftFromDocumentRequest) -> IndexDraftFromDocumentOut:
        """业务资料 → 指标候选 → 查重建议；只读，不写指标库也不自动提交。"""
        started = perf_counter()
        access = KnowledgeAccess.from_auth(self.auth)
        row = await self.db.scalar(
            select(KnowledgeDocumentModel).where(
                KnowledgeDocumentModel.document_id == data.document_id,
                KnowledgeDocumentModel.is_deleted.is_(False),
            )
        )
        if row is None or not (access.is_admin or access.visible(row) or row.created_by == access.user_id):
            raise CustomException(msg="资料不存在或无权访问")
        if not row.storage_path:
            raise CustomException(msg="资料缺少原始文件，无法解析")
        parsed = await parse_document_async(
            row.storage_path,
            max_pages=settings.KNOWLEDGE_DOC_MAX_PAGES,
            parser=settings.KNOWLEDGE_DOC_PARSER,
            timeout=settings.KNOWLEDGE_DOC_TIMEOUT_SECONDS,
        )
        extracted = extract_from_document(parsed)
        library = IndexLibraryService(self.auth, self.db)
        candidates: list[IndexDraftCandidate] = []
        for item in extracted["candidates"][: data.limit]:
            exact = (await library.exact_duplicates(item["name"])).matches
            semantic = await library.semantic_duplicates(item["name"]) if data.semantic else []
            matches = [
                {"id": match.id, "name": match.name, "match": "exact", "similarity": match.similarity}
                for match in exact
            ] + [
                {"id": match.id, "name": match.name, "match": "semantic", "similarity": match.similarity}
                for match in semantic[:3]
            ]
            if exact:
                action = "exists"
            elif any(float(match.get("similarity") or 0) >= settings.INDEX_SEMANTIC_HIGH_THRESHOLD for match in matches):
                action = "change"
            else:
                action = "create"
            candidates.append(
                IndexDraftCandidate(
                    **{key: item[key] for key in ("name", "definition", "formula", "target", "weight", "index_type", "measure_dimension", "dept_name", "period_code", "location", "source_text", "confidence", "kind")},
                    action=action,
                    matches=matches,
                    needs_review=item["confidence"] < 0.7 or item["kind"] in {"unrecognized", "inferred"},
                )
            )
        return IndexDraftFromDocumentOut(
            document_id=row.document_id,
            document_title=row.title or row.filename,
            method=extracted["method"],
            candidates=candidates,
            duties=extracted["duties"],
            pending=extracted["pending"][: data.limit],
            warnings=extracted["warnings"],
            elapsed_ms=int((perf_counter() - started) * 1000),
        )

    async def _duplicate_checks(
        self, name: str, *, semantic: bool = True
    ) -> tuple[list[IndexDuplicateItem], list[IndexDuplicateItem]]:
        service = IndexLibraryService(self.auth, self.db)
        if not semantic:
            # 关闭语义召回时只做精确查重，避免为一次推荐额外调用外部嵌入服务。
            return (await service.exact_duplicates(name)).matches, []
        exact = await service.check_duplicate(name)
        return exact.matches, exact.semantic_matches

    # ------------------------------------------------------------------ #
    # 上下文
    # ------------------------------------------------------------------ #
    async def _dept_name(self, dept_id: int | None) -> str:
        if not dept_id:
            return ""
        try:
            nodes = await DeptService(self.auth, self.db).tree(DeptQueryParam())
        except Exception:
            return ""
        stack = list(nodes)
        while stack:
            node = stack.pop()
            if int(node.get("id") or 0) == int(dept_id):
                return str(node.get("name") or "")
            stack.extend(node.get("children") or [])
        return ""

    async def _strategy_names(self, dept_name: str) -> list[str]:
        try:
            nodes = await StrategyService(self.auth, self.db).tree(
                StrategyTreeQueryParam(level="strategy_level1", dept_name=dept_name or None)
            )
        except Exception:
            return []
        names: list[str] = []
        for strategy in nodes:
            for value in (strategy.name, strategy.theme):
                if value:
                    names.append(value)
            for level1 in strategy.children:
                names.append(level1.name)
                for level2 in level1.children:
                    names.append(level2.name)
        return list(dict.fromkeys(names))[:20]

    async def _historical_targets(self, dept_id: int | None, period_id: int | None) -> list[dict]:
        if not dept_id:
            return []
        try:
            sheet = await ContractService(self.auth, self.db).target_sheet(None, dept_id, period_id)
        except CustomException:
            return []
        except Exception as exc:
            logger.warning(f"指标推荐历史合约读取失败 错误类型={type(exc).__name__}")
            return []
        return [
            {
                "index_name": str(target.index_name or "").strip(),
                "strategy_name": str(target.strategy_name or "").strip(),
                "measure_dimension": str(target.measure_dimension or "").strip(),
            }
            for target in sheet.targets
            if target.index_name
        ]

    async def _period_code(self, period_id: int | None) -> str:
        if not period_id:
            return ""
        from app.modules.perf.period.model import PeriodModel

        row = await self.db.get(PeriodModel, period_id)
        return str(row.period_code) if row is not None else ""


def _extract_recommend(payload: dict):
    return payload.get("facts", [])


def _extract_quality(payload: dict):
    return payload.get("facts", [])


for _name, _extractor in (
    ("index_recommend", _extract_recommend),
    ("index_quality", _extract_quality),
    ("index_draft", _extract_quality),
    ("index_duplicates", _extract_quality),
):
    try:
        register_evidence_extractor(_name)(_extractor)
    except ValueError:
        pass
