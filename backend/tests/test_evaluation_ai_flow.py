"""P8 评价 AI 端到端读路径（SQLite 临时库）：证据、自评、审查、差异、简报与缓存。

复用 P7.2/P7.3 的 SQLite 事务夹具（签约快照 + 三指标 + 真实初审），不触碰开发库。
"""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.modules.perf.evaluation_ai.draft import build_suggestion
from app.modules.perf.evaluation_ai.evidence import match_evidence
from app.modules.perf.evaluation_ai.schema import (
    EvaluationAiQuery,
    EvaluationBriefRequest,
    EvaluationInitialOpinionRequest,
    EvaluationReviewRequest,
    EvaluationSelfDraftRequest,
)
from app.modules.perf.evaluation_ai.service import EvaluationAiService
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.review.model import ScoreReviewModel, SelfEvalModel
from app.modules.perf.review.schema import SelfEvalBatchSaveSchema
from app.modules.perf.review.service import ReviewService
from tests.test_review_self_eval_p72 import _auth, _item, _seed

SCORES = [
    {"contract_target_id": 101, "review_score": Decimal("90"), "review_note": "完成质量高"},
    {"contract_target_id": 102, "review_score": Decimal("80"), "review_note": ""},
    {"contract_target_id": 103, "review_score": Decimal("100"), "review_note": "费用控制达标"},
]
ITEMS = [
    _item(101, actual_value="3 个项目", progress_grade="completed"),
    _item(102, actual_value="2 次培训", progress_grade="steady_progress"),
    _item(103, actual_value="98%", progress_grade="completed"),
]


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
def auths():
    return {
        "ops": _auth(1, "运营", "president_office_ops"),
        "head": _auth(2, "被考核人", "dept_head", kind="dept", dept_id=11),
        "finance": _auth(3, "财务", "finance"),
        "hrbp": _auth(4, "人力BP", "hrbp"),
        "editor": _auth(5, "编辑者", "editor", kind="dept", dept_id=11),
    }


async def _approved(db, auths) -> dict[str, int]:
    ids = await _seed(db)
    head = ReviewService(auths["head"], db)
    payload = SelfEvalBatchSaveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], items=ITEMS)
    await head.save_self_eval(data=payload)
    # 本用例只验证 P8 读路径；提交/初审工作流不在测试进度内，直接在事务内造评价事实。
    rows = (
        await db.execute(select(SelfEvalModel).order_by(SelfEvalModel.sort_order))
    ).scalars().all()
    for row in rows:
        row.status = "approved"
    db.add(
        ScoreReviewModel(
            self_eval_id=rows[0].id,
            period_id=ids["period_id"],
            dept_id=ids["dept_id"],
            dept_name="室内BU",
            status="pending_emt",
            review_stage="emt",
            total_score=Decimal("90.00"),
            no_team_score=Decimal("90.00"),
            final_score=Decimal("90.00"),
            indicator_details=[
                {
                    "target_id": item.contract_target_id,
                    "name": item.index_name,
                    "type": item.index_category,
                    "weight": str(item.weight),
                    "cap_score": str(item.cap_score) if item.cap_score is not None else None,
                    "base_score": str(score["review_score"]),
                    "adjust_score": "0",
                    "adjust_reason": "",
                    "initial_comment": score["review_note"],
                }
                for item, score in zip(rows, SCORES, strict=True)
            ],
        )
    )
    await db.flush()
    return ids


async def test_context_evidence_review_diff_and_brief_use_real_rows(db, auths) -> None:
    ids = await _approved(db, auths)
    service = EvaluationAiService(auths["ops"], db)
    query = EvaluationAiQuery(period_code="TEST-H2", dept_id=ids["dept_id"])

    context = await service.context(query)
    assert context.summary["item_count"] == 3
    assert context.summary["weight_total"] == "100.00"
    assert context.scope.self_eval_status == "approved"
    assert context.scope.score_review_status == "pending_emt"

    evidence = await service.evidence(query)
    assert evidence.summary["confirmed"] >= 1
    first = next(row for row in evidence.rows if row.contract_target_id == 101)
    assert first.match_status == "confirmed"
    assert first.evidence[0].demand_id > 0
    assert any(rule.code == "data-scope-unassessed" for rule in evidence.quality)

    review = await service.review(
        EvaluationReviewRequest(period_code="TEST-H2", dept_id=ids["dept_id"]), persist=False
    )
    assert review.rule_version == "contract-evaluation-review/v1"
    assert review.summary["total"] >= 15
    assert not review.blocking
    assert "eval-completion" in {rule.code for rule in review.rules}
    assert next(rule for rule in review.rules if rule.code == "eval-score-reconcile").status == "pass"

    diff = await service.diff(query)
    assert diff.totals["initial_weighted_score"] == "90.00"
    assert len(diff.items) == 3
    assert diff.items[0].formula

    brief = await service.brief(
        EvaluationBriefRequest(period_code="TEST-H2", dept_id=ids["dept_id"]), persist=False
    )
    assert brief.structure["count"] == 3
    assert brief.scores["initial_weighted_score"] == "90.00"
    assert brief.review["rule_version"] == review.rule_version
    assert brief.key_checks


async def test_self_draft_only_reads_and_preserves_user_content(db, auths) -> None:
    ids = await _approved(db, auths)
    before = [
        (row.actual_value, row.completion_description, row.next_quarter_plan)
        for row in (
            await db.execute(select(SelfEvalModel).order_by(SelfEvalModel.contract_target_id))
        ).scalars().all()
    ]
    result = await EvaluationAiService(auths["ops"], db).self_draft(
        EvaluationSelfDraftRequest(period_code="TEST-H2", dept_id=ids["dept_id"])
    )
    after = [
        (row.actual_value, row.completion_description, row.next_quarter_plan)
        for row in (
            await db.execute(select(SelfEvalModel).order_by(SelfEvalModel.contract_target_id))
        ).scalars().all()
    ]
    assert before == after
    assert len(result.items) == 3
    assert result.items[0].current_description == "完成"
    assert result.items[0].proposed_description
    assert "未包含未经证实的原因分析" in result.items[0].proposed_description


async def test_self_draft_uses_unsaved_actual_for_single_target_without_writing(db, auths) -> None:
    ids = await _approved(db, auths)
    result = await EvaluationAiService(auths["ops"], db).self_draft(
        EvaluationSelfDraftRequest(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            target_ids=[101],
            actual_value="6 个项目",
        )
    )
    assert len(result.items) == 1
    assert result.items[0].actual_value == "6 个项目"
    assert "6 个项目" in result.items[0].proposed_description
    row = (
        await db.execute(select(SelfEvalModel).where(SelfEvalModel.contract_target_id == 101))
    ).scalars().one()
    assert row.actual_value == "3 个项目"


async def test_self_draft_actual_override_requires_single_target(db, auths) -> None:
    ids = await _approved(db, auths)
    result = await EvaluationAiService(auths["ops"], db).self_draft(
        EvaluationSelfDraftRequest(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            target_ids=[101, 102],
            actual_value="6 个项目",
        )
    )
    assert any("单指标" in warning for warning in result.warnings)
    assert {item.actual_value for item in result.items} == {"3 个项目", "2 次培训"}


async def test_self_draft_note_requires_semantic_polish(db, auths) -> None:
    ids = await _approved(db, auths)
    result = await EvaluationAiService(auths["ops"], db).self_draft(
        EvaluationSelfDraftRequest(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            target_ids=[101],
            note="已完成验收",
        )
    )
    assert any("补充说明仅在启用模型润色时生效" in warning for warning in result.warnings)


async def test_self_draft_payload_carries_note_definition_and_evidence(db, auths) -> None:
    ids = await _approved(db, auths)
    db.add(
        IndexLibraryModel(
            uuid="u-1",
            name="项目综合评价",
            index_type="业务指标",
            category="业务",
            definition="按项目验收评分计算",
            status=0,
            version=1,
            sort_order=1,
        )
    )
    await db.flush()
    service = EvaluationAiService(auths["ops"], db)
    loaded = await service._load("TEST-H2", ids["dept_id"])
    item = next(row for row in loaded["self_items"] if row.contract_target_id == 101)
    status, _basis, evidence = match_evidence(item, "TEST-H2")
    payload = service._draft_payload(
        loaded, [build_suggestion(item, status, evidence)], " 已完成验收 "
    )
    assert payload["note"] == "已完成验收"
    assert payload["items"][0]["index_definition"] == "按项目验收评分计算"
    assert payload["items"][0]["evidence_items"] == ["项目综合评价原始数据"]


async def test_review_cache_is_versioned_and_invalidated_by_data_change(db, auths) -> None:
    ids = await _approved(db, auths)
    service = EvaluationAiService(auths["ops"], db)
    request = EvaluationReviewRequest(period_code="TEST-H2", dept_id=ids["dept_id"])
    first = await service.review(request)
    assert first.cached is False
    second = await service.review(EvaluationReviewRequest(period_code="TEST-H2", dept_id=ids["dept_id"]))
    assert second.cached is True and second.content_hash == first.content_hash

    row = (
        await db.execute(select(SelfEvalModel).where(SelfEvalModel.contract_target_id == 101))
    ).scalars().one()
    row.completion_description = "内容已变化"
    await db.flush()
    third = await service.review(EvaluationReviewRequest(period_code="TEST-H2", dept_id=ids["dept_id"]))
    assert third.cached is False
    assert third.content_hash != first.content_hash


async def test_review_cache_is_bound_to_effective_identity(db, auths) -> None:
    ids = await _approved(db, auths)
    service = EvaluationAiService(auths["ops"], db)
    first = await service.review(
        EvaluationReviewRequest(period_code="TEST-H2", dept_id=ids["dept_id"])
    )
    assert first.cached is False
    # 被考核人身份能看到本部门，但与运营的有效身份不同，不能复用运营的缓存。
    second = await EvaluationAiService(auths["head"], db).review(
        EvaluationReviewRequest(period_code="TEST-H2", dept_id=ids["dept_id"])
    )
    assert second.cached is False
    assert second.content_hash != first.content_hash


async def test_review_detects_missing_description_and_score_over_cap(db, auths) -> None:
    ids = await _approved(db, auths)
    row = (
        await db.execute(select(SelfEvalModel).where(SelfEvalModel.contract_target_id == 101))
    ).scalars().one()
    row.completion_description = ""
    score = (await db.execute(select(ScoreReviewModel))).scalars().one()
    details = score.indicator_details
    details[0]["base_score"] = "120"
    score.indicator_details = details
    score.total_score = Decimal("102")
    score.final_score = Decimal("102")
    await db.flush()

    review = await EvaluationAiService(auths["ops"], db).review(
        EvaluationReviewRequest(period_code="TEST-H2", dept_id=ids["dept_id"]), persist=False
    )
    completion = next(rule for rule in review.rules if rule.code == "eval-completion")
    cap = next(rule for rule in review.rules if rule.code == "eval-cap")
    assert completion.status == "fail" and completion.blocking is True
    assert cap.status == "fail" and cap.blocking is True
    assert {"eval-completion", "eval-cap"}.issubset(set(review.blocking))


async def test_deterministic_paths_never_call_llm(db, auths, monkeypatch) -> None:
    ids = await _approved(db, auths)

    async def _forbidden(*args, **kwargs):
        raise AssertionError("确定性路径不应调用模型")

    monkeypatch.setattr("app.modules.perf.evaluation_ai.service.load_chat_model", _forbidden)
    service = EvaluationAiService(auths["ops"], db)
    query = EvaluationAiQuery(period_code="TEST-H2", dept_id=ids["dept_id"])
    await service.context(query)
    await service.evidence(query)
    await service.self_draft(
        EvaluationSelfDraftRequest(period_code="TEST-H2", dept_id=ids["dept_id"])
    )
    await service.review(EvaluationReviewRequest(period_code="TEST-H2", dept_id=ids["dept_id"]))
    await service.diff(query)
    await service.brief(EvaluationBriefRequest(period_code="TEST-H2", dept_id=ids["dept_id"]))


async def test_initial_opinion_falls_back_to_deterministic_draft(db, auths, monkeypatch) -> None:
    ids = await _approved(db, auths)

    async def _offline(*args, **kwargs):
        raise RuntimeError("model offline")

    monkeypatch.setattr("app.modules.perf.evaluation_ai.service.load_chat_model", _offline)
    result = await EvaluationAiService(auths["ops"], db).initial_opinion(
        EvaluationInitialOpinionRequest(period_code="TEST-H2", dept_id=ids["dept_id"])
    )
    assert result.dept_name
    assert "初审核查" in result.opinion
    assert result.opinion.rstrip().endswith("以上为 AI 辅助意见，请复核后修改。")
    assert result.model == ""
    assert result.warnings
