"""P9 智析/智数服务：真实 ORM + SQLite 临时库，数值可手工复算。"""

from __future__ import annotations

from decimal import Decimal

import pytest
import pytest_asyncio

import app.api.v1.routers  # noqa: F401
from app.modules.perf.analytics_ai.context import load_context
from app.modules.perf.analytics_ai.schema import (
    AnalyticsAiQuery,
    AnalyticsReportRequest,
    DataQueryRequest,
)
from app.modules.perf.analytics_ai.service import AnalyticsAiService, DataAiService, scope_out
from tests.analytics_ai_support import auth, create_schema, new_engine, new_session, seed

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def db():
    engine = new_engine()
    await create_schema(engine)
    async with new_session(engine) as session:
        await seed(session)
        yield session
    await engine.dispose()


def _query(**kwargs) -> AnalyticsAiQuery:
    return AnalyticsAiQuery(**kwargs)


async def test_overview_only_uses_effective_rows(db):
    result = await AnalyticsAiService(auth(), db).overview(_query(period_code="26H1"))
    assert result.counts.total == 4
    assert result.counts.effective == 2
    assert result.counts.pending == 1
    assert result.counts.missing == 1
    # (88.50 + 82.00) / 2 = 85.25；待评价/未发起不按 0 参与
    assert result.scores.comprehensive.average == "85.25"
    assert result.scores.comprehensive.count == 2
    assert {row.name: row.count for row in result.grade_distribution} == {"A": 1, "B+": 1}
    # 研发部 90/100 未达标、110/100 达成；市场部 70/100 未达标 → 1/3
    assert result.achievement.achieved == 1
    assert result.achievement.below == 2
    assert result.achievement.achievement_rate == "33.33"
    gap_codes = {gap.code: gap.count for gap in result.gaps}
    assert gap_codes["missing_evaluation"] == 1
    assert gap_codes["pending_evaluation"] == 1
    assert gap_codes["evidence_missing"] == 1
    assert result.progress[0].count == 3  # 三个部门有自评行
    assert result.progress[2].count == 2


async def test_overview_department_scope(db):
    result = await AnalyticsAiService(auth(), db).overview(_query(period_code="26H1", dept_id=11))
    assert result.counts.total == 1
    assert result.scores.comprehensive.average == "88.50"
    assert result.achievement.total == 2
    # 研发部两项指标均有已确认证据，且实际值齐全 → 没有数据缺口
    assert result.gaps == []


async def test_trend_yoy_qoq_and_missing_periods(db):
    result = await AnalyticsAiService(auth(), db).trend(_query(period_code="26H1", dept_id=11))
    points = result.series[0].points
    assert [point.period_code for point in points] == ["25H1", "25H2", "26H1"]
    assert points[-1].comprehensive_score == "88.50"
    assert result.qoq is not None and result.qoq.change == "3.50"
    assert result.yoy is not None and result.yoy.change == "8.50"
    assert result.yoy.growth_rate == "10.63"
    assert result.subject_type == "dept"


async def test_trend_does_not_fill_missing_history_as_zero(db):
    result = await AnalyticsAiService(auth(), db).trend(_query(period_code="26H1", dept_id=12))
    points = {point.period_code: point for point in result.series[0].points}
    # 市场部 25H1 没有汇总结果：不补 0，也不参与增长率
    assert points["25H1"].evaluated is False
    assert points["25H1"].comprehensive_score is None
    assert points["25H2"].change is None  # 25H1 缺失，25H2 没有可比基期
    assert points["26H1"].change == "-2.00"  # 25H2 84 → 26H1 82
    assert "不补 0" in points["25H1"].reason


async def test_contribution_self_vs_final_is_exact_decomposition(db):
    result = await AnalyticsAiService(auth(), db).contribution(_query(period_code="26H1", dept_id=11))
    assert result.mode == "self_vs_final"
    assert result.total_delta == "-5.00"
    assert [(row.index_name, row.weighted_delta) for row in result.rows] == [
        ("研发交付率", "-3.00"),
        ("客户满意度", "-2.00"),
    ]
    assert result.rows[0].share == "60.00"
    assert result.hypotheses == []


async def test_weight_change_effect_uses_previous_period_weights(db):
    service = AnalyticsAiService(auth(), db)
    ctx = await service._prepare(_query(period_code="26H1", dept_id=11))
    ctx.cache["scope"] = scope_out(ctx)
    result = await service._contribution(ctx, "weight_change")
    assert result.mode == "weight_change"
    rows = {row.index_name: row for row in result.rows}
    # 研发交付率权重 50→60，最终单项 85：85 × 10% = +8.5；客户满意度 50→40，95 × -10% = -9.5
    assert rows["研发交付率"].weight_effect == "+8.50"
    assert rows["客户满意度"].weight_effect == "-9.50"
    assert result.total_delta == "-1.00"


async def test_risk_rulepack_reports_facts_without_blocking(db):
    result = await AnalyticsAiService(auth(), db).risks(_query(period_code="26H1"))
    codes = {item.code: item for item in result.results}
    assert codes["perf-target-miss"].status == "warn"
    assert codes["perf-evidence-gap"].status == "warn"
    assert codes["perf-special-attribute"].status == "unassessed"
    assert codes["perf-rule-config"].status == "warn"
    assert codes["perf-self-review-diff"].object == "研发部"
    assert all(item.blocking is False for item in result.results)
    assert result.summary["unassessed"] >= 2


async def test_report_is_deterministic_and_cached_by_identity_and_version(db):
    service = AnalyticsAiService(auth(), db)
    request = AnalyticsReportRequest(period_code="26H1", report_type="org")
    first = await service.report(request)
    second = await service.report(request)
    assert first.cache == "miss"
    assert second.cache == "hit"
    assert [section.code for section in first.sections] == [
        "conclusion",
        "overview",
        "strategy",
        "trend",
        "difference",
        "risk",
        "checks",
        "actions",
        "source",
    ]
    assert first.scope.data_version == second.scope.data_version
    assert {chart.code for chart in first.charts} == {"score_distribution", "grade_distribution", "score_trend"}
    assert first.tables[0].rows


async def test_data_quality_reuses_p8_rules_and_data_center_rules(db):
    result = await DataAiService(auth(), db).quality(_query(period_code="26H1"))
    assert {item.code for item in result.dimensions} == {
        "completeness",
        "uniqueness",
        "consistency",
        "timeliness",
        "validity",
        "traceability",
    }
    codes = {item.code for item in result.findings}
    assert "data-evidence-missing" in codes  # 财务部预算执行率没有证据
    assert "data-source-untraceable" in codes  # 客户满意度需求无来源/附件
    assert "demand-overdue" in codes
    assert result.summary["findings"] == len(result.findings)


async def test_coverage_matches_stable_uuid_and_marks_candidates(db):
    result = await DataAiService(auth(), db).coverage(_query(period_code="26H1"))
    assert result.summary["indicators"] == 4
    assert result.summary["confirmed"] == 2
    assert result.summary["pending"] == 1
    assert result.summary["none"] == 1
    assert result.summary["demand_overdue"] == 1
    rows = {(row.dept_name, row.index_name): row for row in result.rows}
    assert rows[("研发部", "研发交付率")].match_method == "stable_id"
    assert rows[("市场部", "市场占有率")].demand_status == "pending"
    assert rows[("财务部", "预算执行率")].demand_status == "none"
    gaps = {item.dept_name: item for item in result.dept_gaps}
    assert gaps["财务部"].coverage_rate == "0.00"


async def test_demand_suggestions_do_not_invent_provider(db):
    result = await DataAiService(auth(), db).demand_suggestions(_query(period_code="26H1"))
    drafts = {draft.index_name: draft for draft in result.drafts}
    assert "预算执行率" in drafts
    assert drafts["预算执行率"].requires_manual_selection is True
    assert drafts["预算执行率"].provider_dept_id is None
    assert {item.kind for item in result.reminders} >= {"overdue", "pending_takeover"}
    check_codes = {item.code for item in result.checks}
    assert "demand-index-unlinked" in check_codes
    assert "demand-source-missing" in check_codes


async def test_natural_language_query_topics(db):
    service = DataAiService(auth(), db)
    below = await service.query(DataQueryRequest(question="哪些指标尚未达到目标？", period_code="26H1"))
    assert below.status == "ok"
    assert below.plan.topic == "below_target"
    assert len(below.rows) == 2

    pending = await service.query(DataQueryRequest(question="哪些经营合约还没有完成评价？", period_code="26H1"))
    assert pending.plan.topic == "pending_evaluations"
    assert {row["部门"] for row in pending.rows} == {"财务部", "人力部"}

    overdue = await service.query(DataQueryRequest(question="当前有哪些数据需求已经逾期？", period_code="26H1"))
    assert overdue.plan.topic == "overdue_demands"
    assert len(overdue.rows) == 1

    evidence = await service.query(DataQueryRequest(question="哪些指标缺少数据证据？", period_code="26H1"))
    assert evidence.plan.topic == "missing_evidence"
    assert [row["指标"] for row in evidence.rows] == ["预算执行率"]

    performance = await service.query(DataQueryRequest(question="本季度各部门绩效表现如何？", period_code="26H1"))
    assert performance.plan.topic == "dept_performance"
    assert [row["部门"] for row in performance.rows] == ["研发部", "市场部"]

    trend = await service.query(DataQueryRequest(question="研发部近几个考核周期的绩效变化如何？", period_code="26H1"))
    assert trend.plan.topic == "dept_trend"
    assert trend.plan.dept_id == 11
    assert len(trend.rows) == 3

    contribution = await service.query(DataQueryRequest(question="研发部哪些指标对绩效差异贡献较大？", period_code="26H1"))
    assert contribution.plan.topic == "contribution"
    assert contribution.plan.dept_id == 11
    assert contribution.rows[0]["指标"] == "研发交付率"

    unsupported = await service.query(DataQueryRequest(question="今天天气怎么样？", period_code="26H1"))
    assert unsupported.status == "unsupported"
    assert unsupported.suggestions


async def test_metric_definition_uses_index_library_and_rules(db):
    result = await DataAiService(auth(), db).definition("研发交付率这个指标是怎么计算的？", "26H1")
    assert result.selected is not None
    assert result.selected.name == "研发交付率"
    assert "实际交付数" in result.definition
    assert result.selected.version == 2
    assert result.source_dept_name == "市场部"
    assert "policy_note" in result.model_dump()


async def test_data_ai_requires_context_permissions(db):
    from app.core.base_schema import AuthSchema, CoreUserSchema

    restricted = AuthSchema(
        user=CoreUserSchema(id=9, name="普通用户"),
        is_admin=False,
        identity={"kind": "role", "role_code": "dept_head"},
        permissions=["module_perf:dashboard:query"],
    )
    result = await DataAiService(restricted, db).query(
        DataQueryRequest(question="哪些指标缺少数据证据？", period_code="26H1")
    )
    assert result.status == "forbidden"


async def test_context_data_version_is_stable(db):
    first = await load_context(auth(), db, period_code="26H1")
    second = await load_context(auth(), db, period_code="26H1")
    assert first.data_version() == second.data_version()
    assert isinstance(Decimal(first.rows[0].comprehensive_score), Decimal)
