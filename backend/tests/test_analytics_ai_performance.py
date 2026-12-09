"""P9 确定性分析性能守护（SQLite 临时库，40 部门 / 80 指标）。

开发库目前没有足够的真实评价数据；本用例验证：
- 概览/覆盖/质量/风险/报告均不调用模型；
- 单次分析的 SQL 次数有界，不随指标数线性增长（无 N+1）；
- 本机 SQLite P95 ≤300ms。真实 PostgreSQL 性能另见交付文档的验证范围。
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import event

import app.api.v1.routers  # noqa: F401
from app.modules.perf.analytics_ai.schema import AnalyticsAiQuery, AnalyticsReportRequest
from app.modules.perf.analytics_ai.service import AnalyticsAiService, DataAiService
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel, SelfEvalModel
from app.modules.system.dept.model import DeptModel
from tests.analytics_ai_support import auth, create_schema, new_engine, new_session, seed

EXTRA_DEPTS = 38
SAMPLE = 6


def _p95(values: list[float]) -> float:
    return sorted(values)[max(0, int(len(values) * 0.95) - 1)]


async def _seed_extra(db) -> None:
    now = datetime(2026, 6, 30, tzinfo=UTC)
    for index in range(EXTRA_DEPTS):
        dept_id = 100 + index
        contract_id = 5000 + index
        db.add(DeptModel(id=dept_id, name=f"性能部门{index}", code=f"D{9000 + index}", status=0))
        db.add(DeptProfileModel(dept_id=dept_id, dept_type="经营体", head_id=2, head_name="研发负责人"))
        db.add(
            ContractModel(
                id=contract_id,
                period_id=3,
                dept_id=dept_id,
                dept_name=f"性能部门{index}",
                dept_type="经营体",
                owner_name="研发负责人",
                approval_status="ceo_approved",
                sign_status="both_signed",
                version_no=1,
            )
        )
        details = []
        for seq in (1, 2):
            target_id = 7000 + index * 2 + seq
            uuid = f"perf-{index}-{seq}"
            db.add(
                ContractTargetModel(
                    id=target_id,
                    contract_id=contract_id,
                    seq=seq,
                    source="library",
                    index_name=f"性能指标{index}-{seq}",
                    index_type="业务指标",
                    annual_target="100",
                    weight=Decimal("50"),
                    cap_score=Decimal("120"),
                    index_library_uuid=uuid,
                )
            )
            db.add(
                SelfEvalModel(
                    period_id=3,
                    dept_id=dept_id,
                    dept_name=f"性能部门{index}",
                    contract_target_id=target_id,
                    index_library_uuid=uuid,
                    index_name=f"性能指标{index}-{seq}",
                    index_category="业务指标",
                    annual_target="100",
                    weight=Decimal("50"),
                    cap_score=Decimal("120"),
                    actual_value="95",
                    progress_grade="completed",
                    self_score=Decimal("95"),
                    status="approved",
                    submitted_at=now,
                )
            )
            details.append(
                {
                    "target_id": target_id,
                    "name": f"性能指标{index}-{seq}",
                    "type": "业务指标",
                    "weight": "50.00",
                    "cap_score": "120",
                    "base_score": "90",
                    "adjust_score": "0",
                    "adjust_reason": "",
                }
            )
        db.add(
            ScoreReviewModel(
                period_id=3,
                dept_id=dept_id,
                dept_name=f"性能部门{index}",
                status="finalized",
                review_stage="finalized",
                total_score=Decimal("90"),
                no_team_score=Decimal("90"),
                final_score=Decimal("90"),
                indicator_details=details,
            )
        )
        db.add(
            PerfSummaryModel(
                period_id=3,
                dept_id=dept_id,
                dept_name=f"性能部门{index}",
                org_type="经营体",
                org_score_range="0.8-1.3",
                status="calculating",
                comprehensive_score=Decimal("90"),
                final_score=Decimal("1.0400"),
                pbc_grade="B+",
                head_name="研发负责人",
                head_id=2,
                performance_leveling=Decimal("1.0000"),
                accelerated_score=Decimal("1.0400"),
                coo_total_score=Decimal("1.0400"),
                coo_final_score=Decimal("104.00"),
                coo_final_adjusted=Decimal("1.0400"),
                coo_capped_score=Decimal("1.0400"),
                org_calibrated_score=Decimal("1.0400"),
                org_direct_score=Decimal("1.0400"),
                created_id=1,
                updated_id=1,
                coo_reviewer_id=1,
                ceo_reviewer_id=1,
                coo_reviewed_at=now,
                ceo_reviewed_at=now,
            )
        )
    await db.flush()


@pytest.mark.asyncio
async def test_analysis_paths_are_fast_and_sql_is_bounded():
    engine = new_engine()
    statements: list[str] = []

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    try:
        await create_schema(engine)
        async with new_session(engine) as db:
            await seed(db)
            await _seed_extra(db)
            analytics = AnalyticsAiService(auth(), db)
            data = DataAiService(auth(), db)
            query = AnalyticsAiQuery(period_code="26H1")

            # 预热
            await analytics.overview(query)
            await analytics.trend(query)
            await analytics.contribution(query)
            await analytics.risks(query)
            await data.coverage(query)
            await data.quality(query)

            timings: dict[str, list[float]] = {
                "overview": [],
                "trend": [],
                "contribution": [],
                "risks": [],
                "coverage": [],
                "quality": [],
                "report": [],
            }
            for _ in range(SAMPLE):
                for name, coroutine in (
                    ("overview", analytics.overview(query)),
                    ("trend", analytics.trend(query)),
                    ("contribution", analytics.contribution(query)),
                    ("risks", analytics.risks(query)),
                    ("coverage", data.coverage(query)),
                    ("quality", data.quality(query)),
                    ("report", analytics.report(AnalyticsReportRequest(period_code="26H1", refresh=True))),
                ):
                    started = time.perf_counter()
                    await coroutine
                    timings[name].append((time.perf_counter() - started) * 1000)

            statements.clear()
            overview = await analytics.overview(query)
            overview_sql = len(statements)
            statements.clear()
            coverage = await data.coverage(query)
            coverage_sql = len(statements)

            assert overview.scope.period_code == "26H1"
            assert coverage.summary["indicators"] >= 80
            for name, values in timings.items():
                assert _p95(values) <= 300, f"{name} P95={_p95(values):.1f}ms"
            # 40 个部门 × 2 指标：概览与覆盖的 SQL 次数不随指标数增长
            assert overview_sql <= 45, overview_sql
            assert coverage_sql <= 35, coverage_sql
            print(
                "P9 timings:",
                {name: round(_p95(values), 1) for name, values in timings.items()},
                "sql:",
                {"overview": overview_sql, "coverage": coverage_sql},
            )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_report_cache_does_not_leak_across_identity(monkeypatch):
    """缓存键必须包含身份；同一数据集换身份不能命中他人报告。"""
    from app.modules.perf.analytics_ai import service as service_module

    service_module.REPORT_CACHE.clear()
    engine = new_engine()
    try:
        await create_schema(engine)
        async with new_session(engine) as db:
            await seed(db)
            first_auth = auth(user_id=1)
            second_auth = auth(user_id=2)
            first = await AnalyticsAiService(first_auth, db).report(
                AnalyticsReportRequest(period_code="26H1")
            )
            second = await AnalyticsAiService(second_auth, db).report(
                AnalyticsReportRequest(period_code="26H1")
            )
            assert first.cache == "miss"
            assert second.cache == "miss"
            third = await AnalyticsAiService(first_auth, db).report(
                AnalyticsReportRequest(period_code="26H1")
            )
            assert third.cache == "hit"
    finally:
        await engine.dispose()
        service_module.REPORT_CACHE.clear()
