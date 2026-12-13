"""P8 初审意见与自评润色：确定性草稿、模型回退与快模型选择。"""

from types import SimpleNamespace

from app.modules.perf.evaluation_ai.opinion import (
    INITIAL_OPINION_FOOTER,
    build_initial_opinion,
)
from app.modules.perf.evaluation_ai.rules import evaluate
from app.modules.perf.evaluation_ai.schema import (
    EvaluationInitialOpinionRequest,
    EvaluationSelfDraftRequest,
)
from app.modules.perf.evaluation_ai.service import (
    EvaluationAiService,
    _DraftNarrative,
)
from tests.test_evaluation_ai_service import _loaded, _service


def test_initial_opinion_uses_only_known_facts():
    service = _service()
    loaded = _loaded()
    rules = evaluate(service._rule_context(loaded))
    draft, basis, facts = build_initial_opinion(loaded, rules)

    assert "AI创新中心" in draft and "26H2" in draft
    assert "合约指标 1 条，权重合计 100%" in draft
    assert "自评加权 85 分，初审加权 80 分" in draft
    assert "已确认 1 项" in draft
    assert draft.rstrip().endswith(INITIAL_OPINION_FOOTER)
    assert "通过" not in draft.replace("未发现阻断或提示项", "")
    assert facts["item_count"] == 1 and facts["evidence"]["confirmed"] == 1
    assert any("权重合计" in item for item in basis)


async def test_initial_opinion_falls_back_when_model_unavailable(monkeypatch):
    loaded = _loaded()
    service = _service()

    async def _load(*args, **kwargs):
        return loaded

    async def _fail(*args, **kwargs):
        raise RuntimeError("model offline")

    monkeypatch.setattr(EvaluationAiService, "_load", _load)
    monkeypatch.setattr(
        "app.modules.perf.evaluation_ai.service.load_chat_model", _fail
    )
    result = await service.initial_opinion(
        EvaluationInitialOpinionRequest(period_code="26H2", dept_id=10)
    )

    assert result.opinion.rstrip().endswith(INITIAL_OPINION_FOOTER)
    assert result.draft and result.draft.rstrip().endswith(INITIAL_OPINION_FOOTER)
    assert result.model == ""
    assert result.warnings
    assert result.dept_name == "AI创新中心"


async def test_initial_opinion_uses_unsaved_page_scores(monkeypatch):
    loaded = _loaded()
    service = _service()

    async def _load(*args, **kwargs):
        return loaded

    async def _fail(*args, **kwargs):
        raise RuntimeError("model offline")

    monkeypatch.setattr(EvaluationAiService, "_load", _load)
    monkeypatch.setattr(
        "app.modules.perf.evaluation_ai.service.load_chat_model", _fail
    )
    result = await service.initial_opinion(
        EvaluationInitialOpinionRequest(
            period_code="26H2",
            dept_id=10,
            scores=[
                {
                    "contract_target_id": 101,
                    "index_name": "研发交付率",
                    "review_score": "92",
                    "review_note": "按佐证核定",
                }
            ],
        )
    )

    assert "初审加权 92" in result.opinion
    assert "已填初审分 1/1 项" in result.opinion


async def test_self_draft_polish_uses_fast_model(monkeypatch):
    loaded = _loaded()
    loaded["index_definitions"] = {}
    captured: dict[str, str] = {}

    async def _load(*args, **kwargs):
        return loaded

    async def _fake_model(db, purpose="main", **kwargs):
        captured["purpose"] = purpose
        return SimpleNamespace(), "fast-model"

    async def _fake_call(model, messages, *, schema, **kwargs):
        return schema(
            items=[_DraftNarrative(contract_target_id=101, narrative="实际完成 90%。")]
        )

    monkeypatch.setattr(EvaluationAiService, "_load", _load)
    monkeypatch.setattr(
        "app.modules.perf.evaluation_ai.service.load_chat_model", _fake_model
    )
    monkeypatch.setattr(
        "app.modules.perf.evaluation_ai.service.budgeted_call", _fake_call
    )
    monkeypatch.setattr(
        "app.modules.perf.evaluation_ai.service.release_db_session",
        _noop_release,
    )
    service = EvaluationAiService(_service().auth, SimpleNamespace(info={}))
    result = await service.self_draft(
        EvaluationSelfDraftRequest(period_code="26H2", dept_id=10, semantic=True)
    )

    assert captured["purpose"] == "fast"
    assert result.items[0].narrative == "实际完成 90%。"
    assert result.items[0].source == "llm_polished"


async def _noop_release(db):
    return None
