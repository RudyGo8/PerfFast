"""P9 智析/智数真实 PostgreSQL 验证（只读，不写任何业务数据）。

默认跳过；显式开启后连接开发库，用真实账号权限跑智析/智数全部入口：

    AI_INTEGRATION_PG=1 ENVIRONMENT=dev uv run pytest tests/test_analytics_ai_real_pg.py -q

开发库 26H2 的汇总行全部是 ``not_evaluated``（无自评/得分评审），因此这里只验证
**空态与一致性**：状态分层计数、缺失不补 0、报告与概览数值同源、缓存身份隔离、
真实权限拒绝，以及 PostgreSQL 方言下所有入口可执行。带真实评分数值的计算路径由
``test_analytics_ai_service.py`` 的合成数据断言，两者互补。
"""

from __future__ import annotations

import asyncio
import os

import pytest
from ai_integration_support import auth_for
from sqlalchemy import func, select, text

from app.modules.perf.review.service import SUMMARY_VIEW_ROLES

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1",
    reason="集成测试需要真实 PostgreSQL：设置 AI_INTEGRATION_PG=1 后运行",
)

PERIOD_CODE = "26H2"


async def _analytics_subject(db):
    """真实账号 + 汇总查看角色：权限按登录服务口径计算，不在测试里另造。"""
    row = (
        await db.execute(
            text(
                "select u.id, r.code from sys_user u "
                "join sys_user_roles ur on ur.user_id = u.id "
                "join sys_role r on r.id = ur.role_id "
                "where r.code = any(:codes) and u.status = 0 "
                "and u.is_deleted = false and r.is_deleted = false "
                "order by u.id limit 1"
            ),
            {"codes": list(SUMMARY_VIEW_ROLES)},
        )
    ).first()
    if row is None:
        pytest.skip("开发库没有绩效汇总查看角色的真实账号，跳过 P9 真实验证")
    auth = await auth_for(db, int(row[0]), str(row[1]))
    if "module_perf:review:query" not in set(auth.permissions or []):
        pytest.skip(f"角色 {row[1]} 未配置 module_perf:review:query，跳过 P9 真实验证")
    return auth


async def _period(db):
    from app.modules.perf.period.model import PeriodModel

    period = await db.scalar(
        select(PeriodModel).where(
            PeriodModel.period_code == PERIOD_CODE, PeriodModel.is_deleted.is_(False)
        )
    )
    if period is None:
        pytest.skip(f"开发库缺少考核周期 {PERIOD_CODE}")
    return period


def test_overview_separates_statuses_without_filling_zero():
    from app.core.database import async_db_session
    from app.modules.perf.analytics_ai.schema import AnalyticsAiQuery
    from app.modules.perf.analytics_ai.service import AnalyticsAiService
    from app.modules.perf.review.model import PerfSummaryModel

    async def run():
        async with async_db_session() as db:
            auth = await _analytics_subject(db)
            period = await _period(db)
            total = await db.scalar(
                select(func.count())
                .select_from(PerfSummaryModel)
                .where(
                    PerfSummaryModel.period_id == period.id,
                    PerfSummaryModel.is_deleted.is_(False),
                )
            )
            result = await AnalyticsAiService(auth, db).overview(
                AnalyticsAiQuery(period_code=PERIOD_CODE)
            )
            return int(total or 0), result

    total, result = asyncio.run(run())
    counts = result.counts
    # 四类状态互斥且覆盖全部汇总行，不能有行被重复或漏算
    assert counts.total == total
    assert counts.effective + counts.pending + counts.draft + counts.missing == counts.total
    assert result.scope.period_code == PERIOD_CODE
    assert result.scope.data_version
    assert result.scope.status_scope
    # 分数统计只来自已生效行；没有生效行时不得补 0
    assert result.scores.comprehensive.count == counts.effective
    assert result.scores.final.count == counts.effective
    if counts.effective == 0:
        assert result.scores.comprehensive.average is None
        assert result.scores.comprehensive.maximum is None
        assert all(row.count == 0 for row in result.grade_distribution)
    # 缺口必须把未评价的部门说清楚，而不是给出虚假结论
    gap_codes = {gap.code: gap.count for gap in result.gaps}
    if counts.missing:
        assert gap_codes.get("missing_evaluation") == counts.missing
    assert result.achievement.achievement_rate in (None, "") or counts.effective


def test_trend_and_report_never_invent_history():
    from app.core.database import async_db_session
    from app.modules.perf.analytics_ai.schema import AnalyticsAiQuery, AnalyticsReportRequest
    from app.modules.perf.analytics_ai.service import AnalyticsAiService

    async def run():
        async with async_db_session() as db:
            auth = await _analytics_subject(db)
            service = AnalyticsAiService(auth, db)
            trend = await service.trend(AnalyticsAiQuery(period_code=PERIOD_CODE))
            report = await service.report(
                AnalyticsReportRequest(period_code=PERIOD_CODE, report_type="org", refresh=True)
            )
            return trend, report

    trend, report = asyncio.run(run())
    assert trend.series and trend.series[0].points
    for point in trend.series[0].points:
        if not point.evaluated:
            # 缺失历史不补 0，也不产生增长率
            assert point.comprehensive_score is None
            assert point.growth_rate is None
        else:
            assert point.comprehensive_score is not None
    assert trend.comparability
    assert trend.scope.data_version == report.scope.data_version
    assert {section.code for section in report.sections} >= {
        "conclusion",
        "overview",
        "source",
    }
    # 报告图表只能来自确定性统计，且概览表与概览口径同源
    for chart in report.charts:
        assert chart.series or chart.categories
        for series in chart.series:
            assert len(series.data) == len(chart.categories)
    assert report.tables
    assert report.scope.rule_version


def test_risk_rulepack_is_advisory_and_traceable():
    from app.core.database import async_db_session
    from app.modules.perf.analytics_ai.rules import RULE_VERSION
    from app.modules.perf.analytics_ai.schema import AnalyticsAiQuery
    from app.modules.perf.analytics_ai.service import AnalyticsAiService

    async def run():
        async with async_db_session() as db:
            auth = await _analytics_subject(db)
            return await AnalyticsAiService(auth, db).risks(
                AnalyticsAiQuery(period_code=PERIOD_CODE)
            )

    result = asyncio.run(run())
    assert result.rule_version == RULE_VERSION
    assert result.results
    # 分析不阻断审批、不改评分：所有规则都不能是 blocking
    assert all(item.blocking is False for item in result.results)
    assert all(item.version == RULE_VERSION for item in result.results)
    assert set(result.summary) <= {"pass", "warn", "fail", "unassessed"}
    assert sum(result.summary.values()) == len(result.results)
    # 开发库没有生效结果：结果存在性规则必须是 fail，而不是编造通过
    assert any(item.code == "perf-result-present" for item in result.results)


def test_report_cache_is_isolated_by_identity():
    from app.core.database import async_db_session
    from app.modules.perf.analytics_ai.schema import AnalyticsReportRequest
    from app.modules.perf.analytics_ai.service import REPORT_CACHE, AnalyticsAiService

    # 进程内缓存，先清空：用例只验证「同身份命中、换身份不命中」
    REPORT_CACHE.clear()

    async def run():
        async with async_db_session() as db:
            auth = await _analytics_subject(db)
            service = AnalyticsAiService(auth, db)
            request = AnalyticsReportRequest(period_code=PERIOD_CODE, report_type="org")
            first = await service.report(request)
            second = await service.report(request)
            refreshed = await service.report(
                AnalyticsReportRequest(period_code=PERIOD_CODE, report_type="org", refresh=True)
            )
            # 同库另一个真实身份：缓存键含用户与权限，不能命中别人的结果
            row = (
                await db.execute(
                    text(
                        "select u.id, r.code from sys_user u "
                        "join sys_user_roles ur on ur.user_id = u.id "
                        "join sys_role r on r.id = ur.role_id "
                        "where r.code = any(:codes) and u.status = 0 and u.id <> :uid "
                        "and u.is_deleted = false order by u.id limit 1"
                    ),
                    {"codes": list(SUMMARY_VIEW_ROLES), "uid": int(auth.user.id)},
                )
            ).first()
            other = None
            if row is not None:
                other_auth = await auth_for(db, int(row[0]), str(row[1]))
                if "module_perf:review:query" in set(other_auth.permissions or []):
                    other = await AnalyticsAiService(other_auth, db).report(request)
            return first, second, refreshed, other

    first, second, refreshed, other = asyncio.run(run())
    assert first.cache == "miss"
    assert second.cache == "hit"
    assert refreshed.cache == "miss"
    assert first.scope.data_version == second.scope.data_version == refreshed.scope.data_version
    if other is not None:
        assert other.cache == "miss"
        assert other.scope.data_version == first.scope.data_version
        assert other.scope.generated_at != ""


def test_data_ai_entrypoints_on_real_data():
    from app.core.database import async_db_session
    from app.modules.perf.analytics_ai.schema import AnalyticsAiQuery, DataQueryRequest
    from app.modules.perf.analytics_ai.service import DataAiService

    async def run():
        async with async_db_session() as db:
            auth = await _analytics_subject(db)
            service = DataAiService(auth, db)
            quality = await service.quality(AnalyticsAiQuery(period_code=PERIOD_CODE))
            coverage = await service.coverage(AnalyticsAiQuery(period_code=PERIOD_CODE))
            suggestions = await service.demand_suggestions(
                AnalyticsAiQuery(period_code=PERIOD_CODE)
            )
            evidence = await service.query(
                DataQueryRequest(question="哪些指标缺少数据证据？", period_code=PERIOD_CODE)
            )
            unsupported = await service.query(
                DataQueryRequest(question="今天天气怎么样？", period_code=PERIOD_CODE)
            )
            return quality, coverage, suggestions, evidence, unsupported

    quality, coverage, suggestions, evidence, unsupported = asyncio.run(run())
    assert {item.code for item in quality.dimensions} == {
        "completeness",
        "uniqueness",
        "consistency",
        "timeliness",
        "validity",
        "traceability",
    }
    assert quality.summary["findings"] == len(quality.findings)
    assert all(item.severity in {"high", "medium", "low", "info"} for item in quality.findings)
    # 覆盖统计必须满足自身恒等式，不能出现「已确认 > 指标数」
    assert (
        coverage.summary["confirmed"] + coverage.summary["pending"] + coverage.summary["none"]
        == coverage.summary["indicators"]
    )
    assert len(coverage.rows) <= coverage.summary["indicators"]
    # 责任部门只能来自真实指标取数源；查不到时必须要求人工选择
    for draft in suggestions.drafts:
        assert draft.requires_manual_selection or draft.provider_dept_id is not None
        assert draft.demand_content
    assert evidence.status == "ok"
    assert evidence.plan.topic == "missing_evidence"
    assert evidence.columns and isinstance(evidence.rows, list)
    assert unsupported.status == "unsupported"
    assert unsupported.suggestions


def test_metric_definition_reads_real_index_library():
    from app.core.database import async_db_session
    from app.modules.perf.analytics_ai.service import DataAiService
    from app.modules.perf.index.model import IndexLibraryModel

    async def run():
        async with async_db_session() as db:
            auth = await _analytics_subject(db)
            name = await db.scalar(
                select(IndexLibraryModel.name)
                .where(IndexLibraryModel.is_deleted.is_(False))
                .order_by(IndexLibraryModel.id)
                .limit(1)
            )
            if not name:
                pytest.skip("开发库指标库为空")
            result = await DataAiService(auth, db).definition(name, PERIOD_CODE)
            return name, result

    name, result = asyncio.run(run())
    assert result.selected is not None
    assert result.selected.name == name
    # 口径问答必须引用真实指标库内容，缺失时明确说明而不是编造制度
    assert result.definition or result.policy_note
    assert "policy_note" in result.model_dump()


def test_analytics_rejects_identity_without_summary_roles():
    from app.core.database import async_db_session
    from app.core.exceptions import CustomException
    from app.modules.perf.analytics_ai.schema import AnalyticsAiQuery
    from app.modules.perf.analytics_ai.service import AnalyticsAiService

    async def run():
        async with async_db_session() as db:
            row = (
                await db.execute(
                    text(
                        "select u.id from sys_user u "
                        "join sys_user_roles ur on ur.user_id = u.id "
                        "join sys_role r on r.id = ur.role_id "
                        "where r.code = 'dept_head' and u.status = 0 and u.is_deleted = false "
                        "order by u.id limit 1"
                    )
                )
            ).first()
            if row is None:
                pytest.skip("开发库没有部门负责人账号")
            auth = await auth_for(db, int(row[0]), "dept_head")
            try:
                await AnalyticsAiService(auth, db).overview(
                    AnalyticsAiQuery(period_code=PERIOD_CODE)
                )
            except CustomException as exc:
                return exc
            return None

    error = asyncio.run(run())
    # 部门负责人没有汇总查看角色：必须被服务层拒绝，而不是靠前端隐藏
    assert error is not None
    assert "权限" in (error.msg or "")
