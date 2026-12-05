"""绩效汇总重算：区分未评价 / 待评价 / 真实零分。

只认已完成（finalized）评审为真实得分；无评审=未评价、有未完成评审=待评价，
两者都不参与排名与拉平、不写假分；已完成评审的真实 0 分正常计分并参与排名。

拉平/加速/封顶/PBC/综合权重口径未获业务确认，必须来自 `biz_perf_summary_rule`；
规则未配置时只落原始得分并标记 `rule_missing`，不得落任何编造的派生系数。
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
from app.modules.perf.review.model import PerfSummaryModel, PerfSummaryRuleModel, ScoreReviewModel, SelfEvalModel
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


def _seed_period_and_depts(db) -> None:
    db.add(PeriodModel(id=1, period_code="26H1", name="26H1", is_current=True))
    # D001 已完成评审(80) / D002 无评审 / D003 评审进行中 / D004 已完成评审真实 0 分
    for dept_id, code in [(11, "D001"), (12, "D002"), (13, "D003"), (14, "D004")]:
        db.add(DeptModel(id=dept_id, name=f"部门{code}", code=code, status=0))
        db.add(DeptProfileModel(dept_id=dept_id, dept_type="一级部门"))


def _seed_reviews(db) -> None:
    db.add_all(
        [
            ScoreReviewModel(period_id=1, dept_id=11, status="finalized", final_score=Decimal("80")),
            ScoreReviewModel(period_id=1, dept_id=13, status="pending_coo", final_score=Decimal("50")),
            ScoreReviewModel(period_id=1, dept_id=14, status="finalized", final_score=Decimal("0")),
            # P7 `contract-evaluation/v1` 以自评行为部门入口；无自评行的部门不进入评价契约
            SelfEvalModel(
                id=1,
                period_id=1,
                dept_id=11,
                dept_name="部门D001",
                index_name="指标A",
                index_category="业务指标",
                weight=Decimal("100"),
                status="submitted",
                self_score=Decimal("80"),
            ),
            SelfEvalModel(
                id=2,
                period_id=1,
                dept_id=13,
                dept_name="部门D003",
                index_name="指标B",
                index_category="业务指标",
                weight=Decimal("100"),
                status="submitted",
                self_score=Decimal("50"),
            ),
            SelfEvalModel(
                id=3,
                period_id=1,
                dept_id=14,
                dept_name="部门D004",
                index_name="指标C",
                index_category="业务指标",
                weight=Decimal("100"),
                status="submitted",
                self_score=Decimal("0"),
            ),
        ]
    )


async def test_recalculate_without_rule_keeps_raw_scores_and_marks_rule_missing(db, super_auth):
    """规则未配置：只落原始得分，派生系数与排名/PBC 一律留空，不得编造。"""
    _seed_period_and_depts(db)
    _seed_reviews(db)
    await db.flush()

    result = await SummaryService(super_auth, db).recalculate("26H1")

    assert result["rule_configured"] is False
    rows = {row.dept_id: row for row in (await db.execute(select(PerfSummaryModel))).scalars().all()}
    assert rows[11].status == "rule_missing"
    assert rows[11].contract_final_score == Decimal("80.00")
    assert rows[11].comprehensive_score == Decimal("0.00")  # 无权重配置不计算
    assert rows[11].performance_leveling is None
    assert rows[11].accelerated_score is None
    assert rows[11].final_score is None
    assert rows[11].rank is None and rows[11].pbc_grade is None
    assert rows[12].status == "not_evaluated"
    assert rows[13].status == "pending_evaluation"


async def test_recalculate_distinguishes_unevaluated_pending_and_real_zero(db, super_auth):
    _seed_period_and_depts(db)
    _seed_reviews(db)
    # 规则是唯一口径来源：本测试只验证「已评价/未评价区分」，规则值仅作测试输入
    db.add(
        PerfSummaryRuleModel(
            period_id=1,
            contract_weight=Decimal("100"),
            goal_weight=Decimal("0"),
            team_weight=Decimal("0"),
            ai_weight=Decimal("0"),
            leveling_mode="group_average_ratio",
            acceleration_json={"一级部门": "1"},
            cap_json={"一级部门": "3"},
            pbc_json=[{"grade": "A", "ratio": "1"}],
            coo_final_mode="delta_from_contract",
        )
    )
    await db.flush()

    await SummaryService(super_auth, db).recalculate("26H1")

    rows = {row.dept_id: row for row in (await db.execute(select(PerfSummaryModel))).scalars().all()}
    # 已评价：真实计分并参与排名
    assert rows[11].status == "calculating"
    assert rows[11].rank is not None
    assert rows[11].comprehensive_score == Decimal("80.00")  # 权重 100% × 合约 80
    assert rows[11].pbc_grade == "A"
    # 真实零分：同样已评价、参与排名，与「未评价」区分开
    assert rows[14].status == "calculating"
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
