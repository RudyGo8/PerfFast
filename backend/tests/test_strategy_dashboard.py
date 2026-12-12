"""战略驾驶舱的季度统计与懒加载口径。"""

from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.modules.perf.strategy.model import (
    StrategyL1Model,
    StrategyL1TrackingModel,
    StrategyL2Model,
    StrategyModel,
)
from app.modules.perf.strategy.strategy_schema import StrategyDashboardQuery
from app.modules.perf.strategy.strategy_service import StrategyService


@pytest.mark.asyncio
async def test_dashboard_distinguishes_unreported_from_zero_and_defaults_to_latest_quarter():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine)() as db, db.begin():
            db.add_all([
                StrategyModel(id=1, name="主题", year=2026, leader_name="张三"),
                StrategyL1Model(id=1, strategy_id=1, name="未开始", owner_name="张三"),
                StrategyL1Model(id=2, strategy_id=1, name="待填报", owner_name="李四"),
                StrategyL2Model(id=1, level1_id=1, name="承接一", dept_name="运营"),
                StrategyL2Model(id=2, level1_id=2, name="承接二", dept_name="营销"),
                StrategyL1TrackingModel(
                    strategy_l1_id=1, period="2026年度", quarter="q1",
                    progress_percent=0, risk_status="severe_delay",
                ),
                StrategyL1TrackingModel(
                    strategy_l1_id=1, period="2026年度", quarter="q2",
                    progress_percent=100, progress_grade="completed",
                ),
                StrategyL1TrackingModel(
                    strategy_l1_id=2, period="2026年度", quarter="year",
                    progress_percent=100, progress_grade="completed",
                ),
            ])
            await db.flush()
            service = StrategyService(AuthSchema(), db)
            query = StrategyDashboardQuery(period="2026年度", quarter="q1")
            summary = await service.dashboard(query)
            assert summary.summary.total == 2
            assert summary.summary.reported == 1 and summary.summary.unreported == 1
            assert summary.summary.contract_total == 2
            assert [(row.id, row.light, row.percent) for row in summary.rows] == [
                (1, "red", 0),
                (2, "unreported", None),
            ]
            assert [(q.quarter, q.percent, q.light) for q in summary.rows[0].quarters] == [
                ("q1", 0, "red"),
                ("q2", 100, "green"),
                ("q3", None, "unreported"),
                ("q4", None, "unreported"),
            ]
            assert (await service.dashboard(StrategyDashboardQuery())).quarter == "q2"
    finally:
        await engine.dispose()


def test_dashboard_route_returns_summary_and_alert_rows(test_client, auth_headers):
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
    period = {"period": "2035年度", "quarter": "q3"}
    overview = data("GET", "/dashboard", params={**period, "include_options": True})
    assert overview["quarter"] == "q3"
    assert overview["summary"]["unreported"] >= 1
    row = next(item for item in overview["rows"] if item["id"] == initiative["id"])
    assert (row["light"], row["percent"]) == ("unreported", None)

    # 自清理：先删下级再删战略，避免污染后续运行
    data("DELETE", f"/l1/{initiative['id']}")
    data("DELETE", f"/{theme['id']}")


@pytest.mark.asyncio
async def test_dashboard_health_lights_thresholds_and_dept_progress():
    """P4.1 原型口径：季度进度 vs 时间基准，按配置阈值判定红/黄/绿灯。"""
    from app.modules.perf.strategy.model import StrategyL2DeptModel
    from app.modules.system.dept.model import DeptModel
    from app.modules.system.params.model import ParamsModel

    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine)() as db, db.begin():
            db.add_all([
                ParamsModel(config_name="阈值", config_key="perf_strategy_alert_yellow", config_value="10"),
                ParamsModel(config_name="阈值", config_key="perf_strategy_alert_red", config_value="20"),
                DeptModel(id=1, name="销售中心", code="D1"),
                DeptModel(id=2, name="研发中心", code="D2"),
                StrategyModel(id=1, name="主题", year=2026),
                StrategyL1Model(id=1, strategy_id=1, name="绿灯", code="L1-26-01"),
                StrategyL1Model(id=2, strategy_id=1, name="黄灯", code="L1-26-02"),
                StrategyL1Model(id=3, strategy_id=1, name="红灯", code="L1-26-03"),
                StrategyL1Model(id=4, strategy_id=1, name="未填报", code="L1-26-04"),
                StrategyL2Model(id=1, level1_id=1, name="承接一"),
                StrategyL2Model(id=2, level1_id=1, name="承接二"),
                StrategyL2Model(id=3, level1_id=2, name="承接三"),
                StrategyL2DeptModel(strategy_l2_id=1, dept_id=1, relation="host"),
                StrategyL2DeptModel(strategy_l2_id=2, dept_id=1, relation="contract"),
                StrategyL2DeptModel(strategy_l2_id=3, dept_id=2, relation="contract"),
                StrategyL1TrackingModel(strategy_l1_id=1, period="2026年度", quarter="q3", progress_percent=70),
                StrategyL1TrackingModel(strategy_l1_id=2, period="2026年度", quarter="q3", progress_percent=60),
                StrategyL1TrackingModel(strategy_l1_id=3, period="2026年度", quarter="q3", progress_percent=50),
            ])
            await db.flush()
            service = StrategyService(AuthSchema(), db)
            data = await service.dashboard(StrategyDashboardQuery(period="2026年度", quarter="q3"))
            assert data.benchmark == 75
            assert data.thresholds.yellow == 10 and data.thresholds.red == 20
            assert [(row.code, row.light, row.lag) for row in data.rows] == [
                ("L1-26-01", "green", -5),
                ("L1-26-02", "yellow", -15),
                ("L1-26-03", "red", -25),
                ("L1-26-04", "unreported", None),
            ]
            assert data.summary.total == 4
            assert data.summary.reported == 3 and data.summary.unreported == 1
            assert data.summary.avg_progress == 60
            assert (data.summary.green, data.summary.yellow, data.summary.red) == (1, 1, 1)
            assert data.summary.contract_total == 3 and data.summary.contract_linked == 2
            assert [(row.dept, row.total, row.avg_progress) for row in data.depts] == [
                ("销售中心", 1, 70), ("研发中心", 1, 60), ("未分配部门", 2, 50),
            ]
            filtered = await service.dashboard(
                StrategyDashboardQuery(period="2026年度", quarter="q3", dept_name="销售中心")
            )
            assert filtered.summary.total == 1
            assert filtered.options is None
            with_options = await service.dashboard(
                StrategyDashboardQuery(period="2026年度", quarter="q3", include_options=True)
            )
            assert "销售中心" in (with_options.options.depts if with_options.options else [])
    finally:
        await engine.dispose()
