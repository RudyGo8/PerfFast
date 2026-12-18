"""战略同步经营合约：仅配置承接部门（host）时回退到承接部门，合约部门优先。"""

from datetime import date

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import (
    StrategyL1Model,
    StrategyL2DeptModel,
    StrategyL2Model,
    StrategyModel,
)
from app.modules.perf.strategy.strategy_service import (
    StrategyService,
    contract_strategy_rows,
)
from app.modules.system.dept.model import DeptModel


@pytest.mark.asyncio
async def test_sync_falls_back_to_host_dept_without_contract_mapping():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine)() as db, db.begin():
            db.add_all(
                [
                    DeptModel(id=1, name="销售中心", code="D1"),
                    DeptModel(id=2, name="研发中心", code="D2"),
                    DeptProfileModel(dept_id=1, dept_type="经营体"),
                    DeptProfileModel(dept_id=2, dept_type="经营体"),
                    PeriodModel(
                        id=1,
                        period_code="26H2",
                        name="2026下半年",
                        start_date=date(2026, 7, 1),
                        end_date=date(2026, 12, 31),
                        is_current=True,
                    ),
                    StrategyModel(id=1, name="主题", code="S-26-01", year=2026, status="active"),
                    StrategyL1Model(
                        id=1,
                        strategy_id=1,
                        name="策略一",
                        code="L1-26-01",
                        status="active",
                    ),
                    StrategyL2Model(
                        id=1,
                        level1_id=1,
                        name="仅配置承接部门",
                        code="L2-26-01",
                        annual_target="年度一",
                        status="active",
                    ),
                    StrategyL2Model(
                        id=2,
                        level1_id=1,
                        name="指定签约部门",
                        code="L2-26-02",
                        annual_target="年度二",
                        status="active",
                    ),
                    StrategyL2DeptModel(strategy_l2_id=1, dept_id=1, relation="host"),
                    StrategyL2DeptModel(strategy_l2_id=2, dept_id=1, relation="host"),
                    StrategyL2DeptModel(strategy_l2_id=2, dept_id=2, relation="contract"),
                ]
            )
            await db.flush()

            host_only = (await db.execute(contract_strategy_rows(1, "销售中心", 2026))).all()
            assert [row.id for row, _ in host_only] == [1]
            contract_dept = (await db.execute(contract_strategy_rows(2, "研发中心", 2026))).all()
            assert [row.id for row, _ in contract_dept] == [2]

            service = StrategyService(AuthSchema(is_admin=True), db)
            preview = await service.sync_preview(2026, "26H2")
            assert preview.blocked == 0
            assert {(item.strategy_l2_id, item.dept_id) for item in preview.items} == {
                (1, 1),
                (2, 2),
            }
            options = await service.contract_options(1, 2026)
            assert [item.dept_names for item in options] == [["销售中心"]]
    finally:
        await engine.dispose()
