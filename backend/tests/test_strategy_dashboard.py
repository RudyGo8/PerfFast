"""战略仪表盘（P4.1 1215 V2）：全年度快照、5→6 态展示映射、组织筛选与合约承接。"""

from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.common.enums import RET
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import (
    StrategyL1Model,
    StrategyL1TrackingModel,
    StrategyL2DeptModel,
    StrategyL2Model,
    StrategyModel,
)
from app.modules.perf.strategy.strategy_schema import StrategyDashboardQuery
from app.modules.perf.strategy.strategy_service import StrategyService
from app.modules.system.dept.model import DeptModel


@pytest.mark.asyncio
async def test_dashboard_annual_snapshot_display_risk_and_org_filter():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine)() as db, db.begin():
            db.add_all([
                DeptModel(id=1, name="销售中心", code="D1"),
                DeptModel(id=2, name="研发中心", code="D2"),
                PeriodModel(id=1, period_code="26H2", name="2026下半年", start_date=date(2026, 7, 1)),
                ContractModel(id=1, period_id=1, dept_id=1),
                StrategyModel(id=1, name="主题", code="S-26-01", year=2026, leader_name="张三"),
                StrategyL1Model(
                    id=1, strategy_id=1, name="策略一", code="L1-26-01", owner_name="张三",
                    annual_target="年度一", q1_target="Q1目标一", q2_target="Q2目标一",
                ),
                StrategyL1Model(
                    id=2, strategy_id=1, name="策略二", code="L1-26-02", owner_name="李四",
                    annual_target="年度二", q1_target="Q1目标二",
                ),
                StrategyL2Model(id=1, level1_id=1, name="承接一", dept_name="脏文本", annual_target="目标一"),
                StrategyL2Model(id=2, level1_id=2, name="承接二", dept_name="研发中心", annual_target="目标二"),
                StrategyL2DeptModel(strategy_l2_id=1, dept_id=1, relation="host"),
                ContractTargetModel(
                    contract_id=1, seq=1, source="strategy", strategy_level2_id="1",
                    index_name="承接一", index_type="战略指标",
                ),
                StrategyL1TrackingModel(
                    strategy_l1_id=1, period="2026年度", quarter="q1", progress_percent=0,
                    progress_grade="not_started", risk_status="severe_delay", quarterly_actual="Q1达成",
                ),
                StrategyL1TrackingModel(
                    strategy_l1_id=1, period="2026年度", quarter="q2", progress_percent=100,
                    progress_grade="completed", risk_status="normal", quarterly_actual="Q2达成",
                ),
                StrategyL1TrackingModel(
                    strategy_l1_id=2, period="2026年度", quarter="q1", progress_percent=40,
                    progress_grade="mid_execution", risk_status="risk", quarterly_actual="策略二Q1",
                ),
            ])
            await db.flush()
            service = StrategyService(AuthSchema(), db)

            # 默认 全年度：取 Q4→Q1 最新已填报季度，5 态风险映射成 6 态展示口径
            data = await service.dashboard(StrategyDashboardQuery(period="2026年度"))
            assert data.period == "2026年度" and data.quarter == "year"
            assert [row.id for row in data.strategies] == [1]
            first = next(row for row in data.level1 if row.id == 1)
            assert (first.snapshot.recorded, first.snapshot.quarter, first.snapshot.percent) == (True, "q2", 100)
            assert (first.snapshot.grade, first.snapshot.risk, first.snapshot.actual) == ("completed", "normal", "Q2达成")
            second = next(row for row in data.level1 if row.id == 2)
            assert (second.snapshot.quarter, second.snapshot.percent, second.snapshot.risk) == ("q1", 40, "risk")
            assert [(q.quarter, q.recorded, q.percent, q.risk) for q in first.quarters] == [
                ("q1", True, 0, "severe"),
                ("q2", True, 100, "normal"),
                ("q3", False, None, "unreported"),
                ("q4", False, None, "unreported"),
            ]
            assert [(row.id, row.org, row.contracted, row.period) for row in data.level2] == [
                (1, "销售中心", True, "26H2"),
                (2, "研发中心", False, None),
            ]
            assert data.summary.total == 2 and data.summary.reported == 2
            assert data.summary.contract_total == 2 and data.summary.contract_linked == 1

            # 单季度：严格取该季度快照，未填报为 unreported
            q1 = await service.dashboard(StrategyDashboardQuery(period="2026年度", quarter="q1"))
            assert q1.quarter == "q1"
            q1_first = next(row for row in q1.level1 if row.id == 1)
            assert (q1_first.snapshot.percent, q1_first.snapshot.risk) == (0, "severe")
            q4 = await service.dashboard(StrategyDashboardQuery(period="2026年度", quarter="q4"))
            assert all(row.snapshot.recorded is False and row.snapshot.risk == "unreported" for row in q4.level1)

            # 组织筛选：按二级策略承接组织向上反推一级策略与公司战略
            filtered = await service.dashboard(
                StrategyDashboardQuery(period="2026年度", dept_name="销售中心")
            )
            assert [row.id for row in filtered.strategies] == [1]
            assert [row.id for row in filtered.level1] == [1]
            assert [row.id for row in filtered.level2] == [1]
            assert filtered.summary.total == 1 and filtered.summary.contract_total == 1
            with_options = await service.dashboard(
                StrategyDashboardQuery(period="2026年度", include_options=True)
            )
            assert with_options.options is not None
            assert with_options.options.depts == ["研发中心", "销售中心"]

            # 非管理员不可导出战略执行简报
            with pytest.raises(CustomException) as denied:
                await service.dashboard_export(StrategyDashboardQuery(period="2026年度"))
            assert denied.value.code == RET.FORBIDDEN.code
    finally:
        await engine.dispose()


def test_dashboard_route_returns_scope_and_admin_export(test_client, auth_headers):
    prefix = "/api/v1/perf/strategy"

    def data(method, suffix, **kwargs):
        response = test_client.request(method, f"{prefix}{suffix}", headers=auth_headers, **kwargs)
        assert response.status_code in {200, 201}, response.text
        assert response.json()["code"] == 0, response.text
        return response.json()["data"]

    # 名称带随机后缀：同一年度不允许同名战略，固定名称会让重复运行因残留数据 409
    marker = f"P4DASH-{uuid4().hex[:8]}"
    # 年度必须与下面查询的周期一致：dashboard 严格按战略年度过滤
    theme = data("POST", "", json={"name": f"{marker}-主题", "overview": "概述", "year": 2035})
    initiative = data("POST", "/l1", json={"name": f"{marker}-策略", "strategy_id": theme["id"]})
    overview = data(
        "GET",
        "/dashboard",
        params={"period": "2035年度", "quarter": "q3", "include_options": True},
    )
    assert overview["quarter"] == "q3"
    assert any(row["id"] == theme["id"] for row in overview["strategies"])
    item = next(row for row in overview["level1"] if row["id"] == initiative["id"])
    assert item["snapshot"]["recorded"] is False
    assert item["snapshot"]["risk"] == "unreported"

    exported = test_client.get(
        f"{prefix}/dashboard/export",
        headers=auth_headers,
        params={"period": "2035年度", "quarter": "year"},
    )
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    # 自清理：先删下级再删战略，避免污染后续运行
    data("DELETE", f"/l1/{initiative['id']}")
    data("DELETE", f"/{theme['id']}")


def test_tracking_progress_grade_ranges_and_risk_note_required():
    from pydantic import ValidationError

    from app.modules.perf.strategy.strategy_schema import StrategyTrackingSaveSchema
    from app.modules.perf.strategy.strategy_service import progress_grade_from_percent

    cases = [
        (0, "not_started"),
        (25, "planning"),
        (26, "mid_execution"),
        (50, "mid_execution"),
        (51, "steady_progress"),
        (75, "steady_progress"),
        (76, "final_stage"),
        (99, "final_stage"),
        (100, "completed"),
        (101, "exceeded"),
        (200, "exceeded"),
    ]
    assert [(value, progress_grade_from_percent(value)) for value, _ in cases] == cases

    from app.modules.perf.strategy.strategy_service import normalize_risk_status, normalize_tracking_risk

    assert normalize_risk_status("severe_delay") == "severe"
    assert normalize_risk_status("paused") == "severe"
    assert normalize_risk_status("ahead") == "normal"
    assert normalize_tracking_risk("warning") == "risk"
    assert normalize_tracking_risk("closed") == "normal"
    assert normalize_tracking_risk("severe") == "severe_delay"

    base = {"strategy_l1_id": 1, "period": "2026", "quarter": "q1"}
    with pytest.raises(ValidationError):
        StrategyTrackingSaveSchema(items=[{**base, "risk_status": "risk"}])
    for risky in ("risk", "severe_delay", "paused"):
        with pytest.raises(ValidationError):
            StrategyTrackingSaveSchema(items=[{**base, "risk_status": risky, "risk_description": "  "}])
    ok = StrategyTrackingSaveSchema(
        items=[{**base, "risk_status": "severe_delay", "risk_description": "已协调加急"}]
    )
    assert ok.items[0].risk_status == "severe_delay"
