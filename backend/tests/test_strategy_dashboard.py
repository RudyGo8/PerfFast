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
async def test_dashboard_distinguishes_unreported_from_zero_and_drills_into_same_scope():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine)() as db, db.begin():
            db.add_all([
                StrategyModel(id=1, name="主题", leader_name="张三"),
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
            assert summary.stats.level2_count == 2
            assert summary.stats.owner_count == 2
            assert summary.states == {"severe": 1, "not_reported": 1}
            assert summary.themes[0].completed == 0
            assert [(point.reported, point.completed) for point in summary.trend] == [
                (1, 0), (1, 1), (0, 0), (0, 0)
            ]
            assert summary.roots[0].child_count == 2
            assert summary.roots[0].progress_percent is None

            children = await service.dashboard_children(query, "theme", 1)
            assert [(row.state, row.progress_percent) for row in children] == [
                ("severe", 0), ("not_reported", None)
            ]
            filtered = StrategyDashboardQuery(period="2026年度", quarter="q1", state="not_reported")
            assert (await service.dashboard(filtered)).roots[0].child_count == 1
            assert not await service.dashboard_children(filtered, "l1", 1)
            assert (await service.dashboard_children(filtered, "l1", 2))[0].id == 2

            dept_query = StrategyDashboardQuery(period="2026年度", quarter="q1", dept_name="运营")
            assert (await service.dashboard(dept_query)).stats.level1_count == 1
            assert (await service.dashboard_detail(query, "l1", 1)).progress_percent == 0
            assert (await service.dashboard_detail(query, "l1", 2)).progress_percent is None
            assert (await service.dashboard(StrategyDashboardQuery())).quarter == "q2"
    finally:
        await engine.dispose()


def test_dashboard_routes_return_summary_children_and_detail(test_client, auth_headers):
    prefix = "/api/v1/perf/strategy"

    def data(method, suffix, **kwargs):
        response = test_client.request(method, f"{prefix}{suffix}", headers=auth_headers, **kwargs)
        assert response.status_code in {200, 201}, response.text
        assert response.json()["code"] == 0, response.text
        return response.json()["data"]

    # 名称带随机后缀：同一年度不允许同名战略，固定名称会让重复运行因残留数据 409
    marker = f"P4DASH-{uuid4().hex[:8]}"
    # 年度必须与下面查询的周期一致：dashboard 按战略年度过滤（含 year IS NULL）
    theme = data("POST", "", json={"name": f"{marker}-主题", "overview": "概述", "year": 2035})
    initiative = data("POST", "/l1", json={"name": f"{marker}-策略", "strategy_id": theme["id"]})
    period = {"period": "2035年度", "quarter": "q3"}
    overview = data("GET", "/dashboard", params={**period, "include_options": True})
    assert overview["quarter"] == "q3"
    assert overview["states"]["not_reported"] >= 1
    assert "children" not in next(item for item in overview["roots"] if item["id"] == theme["id"])

    children = data("GET", f"/dashboard/children/theme/{theme['id']}", params=period)
    assert [(row["id"], row["state"], row["progress_percent"]) for row in children] == [
        (initiative["id"], "not_reported", None)
    ]
    detail = data("GET", f"/dashboard/detail/theme/{theme['id']}", params=period)
    assert detail["summary"] == "概述"

    # 自清理：先删下级再删战略，避免污染后续运行
    data("DELETE", f"/l1/{initiative['id']}")
    data("DELETE", f"/{theme['id']}")
