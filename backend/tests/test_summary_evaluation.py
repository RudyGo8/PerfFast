"""绩效汇总重算：区分未评价 / 待评价 / 真实零分。

只认已完成（finalized）评审为真实得分；无评审=未评价、有未完成评审=待评价，
两者都不参与排名与拉平、不写假分；已完成评审的真实 0 分正常计分并参与排名。
"""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel
from app.modules.perf.review.schema import SummaryQueryParam
from app.modules.perf.review.service import SummaryService
from app.modules.system.dept.model import DeptModel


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
def super_auth():
    return AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))


async def test_recalculate_distinguishes_unevaluated_pending_and_real_zero(db, super_auth):
    db.add(PeriodModel(id=1, period_code="26H1", name="26H1", is_current=True))
    # D001 已完成评审(80) / D002 无评审 / D003 评审进行中 / D004 已完成评审真实 0 分
    for dept_id, code in [(11, "D001"), (12, "D002"), (13, "D003"), (14, "D004")]:
        db.add(DeptModel(id=dept_id, name=f"部门{code}", code=code, status=0))
        db.add(DeptProfileModel(dept_id=dept_id, dept_type="一级部门"))
    db.add_all(
        [
            ScoreReviewModel(period_id=1, dept_id=11, status="finalized", final_score=Decimal("80")),
            ScoreReviewModel(period_id=1, dept_id=13, status="pending_coo", final_score=Decimal("50")),
            ScoreReviewModel(period_id=1, dept_id=14, status="finalized", final_score=Decimal("0")),
        ]
    )
    await db.flush()

    await SummaryService(super_auth, db).recalculate("26H1")

    rows = {row.dept_id: row for row in (await db.execute(select(PerfSummaryModel))).scalars().all()}
    # 已评价：真实计分并参与排名
    assert rows[11].status == "calibrated"
    assert rows[11].rank is not None
    assert rows[11].comprehensive_score == Decimal("48.00")  # 80 × 0.6
    # 真实零分：同样已评价、参与排名，与「未评价」区分开
    assert rows[14].status == "calibrated"
    assert rows[14].rank is not None
    assert rows[14].comprehensive_score == Decimal("0.00")
    # 未评价 / 待评价：不计分、不排名、不写假分
    assert rows[12].status == "not_evaluated"
    assert rows[12].rank is None and rows[12].pbc_grade is None
    assert rows[13].status == "pending_evaluation"
    assert rows[13].rank is None and rows[13].pbc_grade is None

    # 统计分布只纳入已评价部门（D001/D004），未/待评价不计入
    stats = await SummaryService(super_auth, db).stats(SummaryQueryParam(period_code="26H1"))
    assert stats.total_count == 2
