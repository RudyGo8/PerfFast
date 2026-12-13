"""P4.2 指标推荐/质量检查：规则、召回打分与证据核验的增量测试。"""

from types import SimpleNamespace

from app.modules.ai.harness.evidence import EvidenceBook
from app.modules.perf.index.schema import IndexDuplicateItem, IndexOutSchema
from app.modules.perf.index_ai.schema import IndexQualityCheckRequest
from app.modules.perf.index_ai.semantic import IndexSemanticCatalog
from app.modules.perf.index_ai.service import IndexAdvisorService, _evidence_payload, _fact
from app.modules.perf.index_ai.terms import terms as _terms


def _service() -> IndexAdvisorService:
    return IndexAdvisorService(SimpleNamespace(identity={"dept_id": 22}), db=None)  # type: ignore[arg-type]


def _candidate(**overrides) -> IndexOutSchema:
    values = {
        "id": 5,
        "name": "AI建设与成果",
        "code": "B002",
        "index_type": "业务指标",
        "category": "通用业务",
        "attribute": "权重指标",
        "depts": "通用",
        "definition": "衡量部门AI应用成果产出量，计算公式：通过验收的成果数量",
        "target_ref": "年度≥3项",
        "status": 0,
        "version": 1,
        "usage_count": 2,
    }
    values.update(overrides)
    return IndexOutSchema(**values)


def test_catalog_text_has_index_markers_for_semantic_lookup():
    rows = [SimpleNamespace(id=5, name="AI建设与成果", code="B002", index_type="业务指标", category="通用业务", attribute="权重指标", definition="口径", target_ref="≥3", depts="通用")]
    text = IndexSemanticCatalog.catalog_text(rows)  # type: ignore[arg-type]
    assert text.count("[INDEX:5]") == 2
    assert "AI建设与成果" in text
    assert "计算公式" not in text


def test_good_quality_draft_passes_all_rule_checks():
    data = IndexQualityCheckRequest(
        name="部门AI应用成果数量",
        index_type="业务指标",
        category="通用业务",
        attribute="权重指标",
        definition="统计周期内部门AI应用通过验收的成果数量，计算公式：验收通过数量合计",
        target_ref="年度≥3项",
        measure_dimension="AI应用验收成果数",
        source_dept_id=22,
        task_description="推动AI应用落地",
        result_indicator="验收通过的AI应用成果数量",
    )
    issues = _service()._quality_issues(data, exact=[], semantic=[])
    statuses = {issue.code: issue.status for issue in issues}
    assert statuses["name"] == "pass"
    assert statuses["definition"] == "pass"
    assert statuses["target"] == "pass"
    assert statuses["attribute"] == "pass"
    assert statuses["source"] == "pass"
    assert statuses["duplicate"] == "pass"
    assert not [issue for issue in issues if issue.status == "fail"]


def test_blank_quality_draft_reports_actionable_failures():
    data = IndexQualityCheckRequest(name="AI", definition="", target_ref="", attribute="")
    issues = _service()._quality_issues(data, exact=[], semantic=[])
    statuses = {issue.code: issue.status for issue in issues}
    assert statuses["name"] == "warn"
    assert statuses["definition"] == "fail"
    assert statuses["target"] == "fail"
    assert statuses["attribute"] == "fail"
    assert statuses["source"] == "fail"
    assert all(issue.suggestion for issue in issues if issue.status != "pass")


def test_exact_and_semantic_duplicates_change_quality_result():
    exact = [
        IndexDuplicateItem(id=1, name="部门AI应用成果数量", code="B001", index_type="业务指标", version=1)
    ]
    semantic = [
        IndexDuplicateItem(
            id=2,
            name="AI应用成果",
            index_type="业务指标",
            version=1,
            similarity=0.91,
            match_type="semantic",
        )
    ]
    data = IndexQualityCheckRequest(
        name="部门AI应用成果数量",
        attribute="权重指标",
        definition="计算公式：通过验收的AI应用数量",
        target_ref="≥3项",
        measure_dimension="AI应用验收数",
        source_dept_id=22,
    )
    issues = _service()._quality_issues(data, exact=[], semantic=[])
    assert next(issue for issue in issues if issue.code == "duplicate").status == "pass"
    issues = _service()._quality_issues(data, exact=exact, semantic=[])
    assert next(issue for issue in issues if issue.code == "duplicate").status == "fail"
    issues = _service()._quality_issues(data, exact=[], semantic=semantic)
    assert next(issue for issue in issues if issue.code == "duplicate").status == "warn"


def test_scoring_prefers_history_strategy_and_semantic_match():
    service = _service()
    candidate = _candidate()
    scored = service._score_candidate(
        candidate,
        terms=_terms("AI应用成果"),
        keyword="AI应用成果",
        dept_id=22,
        dept_name="AI创新中心",
        strategy_names=["AI能力建设"],
        history_names=["AI建设与成果"],
        semantic_score=0.86,
    )
    assert scored is not None
    assert scored.historical_usage >= 2
    assert "历史合约引用" in scored.reason
    assert scored.semantic_score == 0.86
    assert scored.score > 5

    rejected = service._score_candidate(
        _candidate(
            id=99,
            name="安全生产事故数",
            depts="工程管理部",
            definition="统计周期内安全生产事故数量",
        ),
        terms=_terms("AI应用成果"),
        keyword="AI应用成果",
        dept_id=22,
        dept_name="AI创新中心",
        strategy_names=[],
        history_names=[],
        semantic_score=0.2,
    )
    assert rejected is None


async def test_draft_falls_back_to_library_when_model_unavailable(monkeypatch):
    from app.modules.perf.index_ai import service as service_module
    from app.modules.perf.index_ai.schema import (
        IndexDraftRequest,
        IndexRecommendation,
        IndexRecommendOut,
    )

    advisor = _service()

    async def fake_recommend(_data, **_kwargs):
        return IndexRecommendOut(
            scope={"dept_id": 22, "dept_name": "AI创新中心", "period_code": "26H2"},
            recommendations=[
                IndexRecommendation(
                    id=5,
                    name="AI建设与成果",
                    index_type="业务指标",
                    category="通用业务",
                    attribute="权重指标",
                    definition="衡量部门AI应用成果产出量，计算公式：成果数量",
                    target_ref="",
                    source_dept_id=22,
                    score=8.5,
                    reason="历史合约引用 2 次",
                )
            ],
            warnings=[],
        )

    async def no_model(*_args, **_kwargs):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(advisor, "recommend", fake_recommend)
    monkeypatch.setattr(service_module, "load_chat_model", no_model)
    result = await advisor.generate_draft(IndexDraftRequest(description="衡量部门AI应用成果"))
    assert result.basis_id == 5
    assert result.draft.name == "AI建设与成果"
    assert result.draft.source_dept_id == 22
    assert result.warnings


async def test_draft_uses_fast_model_once_and_light_context(monkeypatch):
    from app.modules.perf.index_ai import service as service_module
    from app.modules.perf.index_ai.schema import (
        IndexDraftRequest,
        IndexDraftReview,
        IndexRecommendation,
        IndexRecommendOut,
    )

    advisor = _service()
    captured: dict[str, object] = {"calls": 0}

    async def fake_recommend(data, **_kwargs):
        captured["request"] = data
        return IndexRecommendOut(
            scope={"dept_id": 22, "dept_name": "AI创新中心", "period_code": "26H2"},
            recommendations=[
                IndexRecommendation(
                    id=5,
                    name="AI建设与成果",
                    index_type="业务指标",
                    category="通用业务",
                    attribute="权重指标",
                    definition="衡量部门AI应用成果产出量",
                    score=8.5,
                )
            ],
            warnings=[],
        )

    async def fake_model(_db, purpose="main", **_kwargs):
        captured["purpose"] = purpose
        return SimpleNamespace(), "fast-model"

    async def fake_call(*_args, **_kwargs):
        captured["calls"] = int(captured["calls"]) + 1
        return IndexDraftReview(
            name="AI应用成果",
            index_type="业务指标",
            category="通用业务",
            attribute="权重指标",
            definition="衡量AI应用成果产出量",
            source_dept_name="交付计划履约中心",
        )

    async def noop_release(_db):
        return None

    monkeypatch.setattr(advisor, "recommend", fake_recommend)
    monkeypatch.setattr(service_module, "load_chat_model", fake_model)
    monkeypatch.setattr(service_module, "budgeted_call", fake_call)
    monkeypatch.setattr(service_module, "release_db_session", noop_release)
    result = await advisor.generate_draft(
        IndexDraftRequest(description="衡量AI应用成果", source_depts=["交付计划履约中心"])
    )

    request = captured["request"]
    assert request.semantic is True
    assert request.include_memory is False
    assert request.include_knowledge is False
    assert captured["purpose"] == "fast"
    assert captured["calls"] == 1
    assert result.model == "fast-model"
    assert result.timings.total_ms >= 0


def test_evidence_book_verifies_recommendation_fact():
    scope = {"dept_id": 22, "period_code": "26H2"}
    payload, report, evidence = _evidence_payload(
        scope, [_fact("指标推荐匹配度", "AI建设与成果", 8.5, "分", path="recommendations[0].score")], tool_name="index_recommend"
    )
    assert payload["status"] == "ok"
    assert report[0]["verification_status"] == "verified"
    assert evidence[0]["metric"] == "指标推荐匹配度"
    # 同一事实重复写入同一证据册时只核验一次来源，不伪造新来源。
    book = EvidenceBook("t")
    book.add("index_recommend", payload)
    assert book.report()[0]["verification_status"] == "verified"


async def test_duplicates_uses_real_vector_score_and_evidence(monkeypatch):
    from app.modules.perf.index.schema import IndexDuplicateItem, IndexDuplicateOutSchema
    from app.modules.perf.index_ai import service as service_module
    from app.modules.perf.index_ai.schema import IndexDuplicateCheckRequest

    advisor = _service()

    async def exact(_self, name):
        return IndexDuplicateOutSchema(name=name, normalized_name=name, matches=[])

    async def semantic(_db, _query, **_kwargs):
        return [
            IndexDuplicateItem(
                id=7,
                name="准时交付率（OTD）",
                code="B018",
                index_type="业务指标",
                definition="统计订单准时交付占比",
                status=0,
                version=1,
                similarity=0.91,
                match_type="semantic",
            )
        ]

    async def no_model(*_args, **_kwargs):
        raise RuntimeError("model unavailable")

    import app.modules.perf.index.library_service as library_module

    monkeypatch.setattr(library_module.IndexLibraryService, "exact_duplicates", exact)
    monkeypatch.setattr(service_module.IndexSemanticCatalog, "semantic_duplicates", semantic)
    monkeypatch.setattr(service_module, "load_chat_model", no_model)

    result = await advisor.duplicates(
        IndexDuplicateCheckRequest(name="研发项目按时交付率", definition="研发项目按时交付占比")
    )
    assert result.source == "vector"
    assert result.has_risk is True
    assert result.similar[0].similarity == 0.91
    assert result.similar[0].level == "high"
    assert result.similar[0].difference
    assert result.evidence[0]["verification_status"] == "verified"
    assert result.elapsed_ms >= 0


async def test_duplicates_falls_back_to_keyword_without_fake_similarity(monkeypatch):
    from app.modules.perf.index.schema import IndexDuplicateOutSchema
    from app.modules.perf.index_ai import service as service_module
    from app.modules.perf.index_ai.schema import IndexDuplicateCheckRequest

    advisor = _service()
    item = _candidate(id=8, name="研发交付数量", definition="统计研发项目交付数量")

    async def exact(_self, name):
        return IndexDuplicateOutSchema(name=name, normalized_name=name, matches=[])

    async def semantic(_db, _query, **_kwargs):
        return []

    async def keyword(_self, page_no, page_size, search):
        from app.core.base_schema import PageResultSchema

        return PageResultSchema(page_no=1, page_size=8, total=1, has_next=False, items=[item])

    async def no_model(*_args, **_kwargs):
        raise RuntimeError("model unavailable")

    import app.modules.perf.index.library_service as library_module

    monkeypatch.setattr(library_module.IndexLibraryService, "exact_duplicates", exact)
    monkeypatch.setattr(library_module.IndexLibraryService, "page", keyword)
    monkeypatch.setattr(service_module.IndexSemanticCatalog, "semantic_duplicates", semantic)
    monkeypatch.setattr(service_module, "load_chat_model", no_model)

    result = await advisor.duplicates(
        IndexDuplicateCheckRequest(name="研发交付数量", definition="统计研发项目交付数量")
    )
    assert result.source == "keyword"
    assert result.similar[0].similarity is None
    assert result.similar[0].match_type == "keyword"
    assert result.has_risk is False
