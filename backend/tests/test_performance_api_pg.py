"""P8 组织绩效汇总真实 PostgreSQL 接口冒烟（AI_INTEGRATION_PG=1 时执行）。

覆盖真实库上的：重算 → 列表稳定关联 → 部门详情 → 校验 → 归档快照 → 历史版本。
COO/CEO 的正向核定路径由 `test_performance_summary.py` 用真实角色规则验证；
本文件用超级管理员验证接口接线，并确认超级管理员不能替代 COO 业务核定（403）。
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.setting import settings
from app.modules.perf.contract.model import ContractModel, ContractTargetModel, ContractVersionModel
from app.modules.perf.performance.model import PerfSummarySnapshotModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import (
    PerfSummaryModel,
    PerfSummaryRuleModel,
    PresentationScoreModel,
    ScoreReviewModel,
    SelfEvalModel,
)

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1",
    reason="需要真实 PostgreSQL（AI_INTEGRATION_PG=1）",
)

PERIOD_CODE = "P8API"
DEPT_IDS = (2, 3)


async def _engine():
    return create_async_engine(settings.ASYNC_DB_URI, poolclass=None)


async def _seed() -> int:
    engine = await _engine()
    async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
        period = PeriodModel(
            period_code=PERIOD_CODE,
            name="P8 接口验证",
            start_date=date(2026, 7, 1),
            end_date=date(2026, 12, 31),
            status=0,
            is_current=False,
        )
        session.add(period)
        await session.flush()
        for index, dept_id in enumerate(DEPT_IDS, 1):
            contract = ContractModel(
                period_id=period.id,
                dept_id=dept_id,
                dept_name=f"P8接口部门{index}",
                owner_name=f"接口负责人{index}",
                approval_status="ceo_approved",
                sign_status="both_signed",
                version_no=1,
            )
            session.add(contract)
            await session.flush()
            target = ContractTargetModel(
                contract_id=contract.id,
                seq=1,
                index_name=f"P8接口指标{index}",
                index_type="业务指标",
                weight=Decimal("100"),
                source="manual",
            )
            session.add(target)
            await session.flush()
            session.add(
                ContractVersionModel(
                    contract_id=contract.id,
                    version_no=1,
                    version_type="signed",
                    snapshot_origin="signing",
                    snapshot={"targets": []},
                    operator_name=f"接口负责人{index}",
                )
            )
            session.add(
                SelfEvalModel(
                    period_id=period.id,
                    dept_id=dept_id,
                    dept_name=f"P8接口部门{index}",
                    contract_target_id=target.id,
                    index_name=target.index_name,
                    index_category=target.index_type,
                    weight=Decimal("100"),
                    sort_order=1,
                    self_score=Decimal("88"),
                    status="submitted",
                )
            )
            session.add_all(
                [
                    ScoreReviewModel(
                        period_id=period.id,
                        dept_id=dept_id,
                        dept_name=f"P8接口部门{index}",
                        status="finalized",
                        review_stage="finalized",
                        total_score=Decimal("88"),
                        no_team_score=Decimal("90"),
                        final_score=Decimal("88"),
                        indicator_details=[
                            {
                                "target_id": target.id,
                                "name": target.index_name,
                                "type": target.index_type,
                                "weight": "100",
                                "base_score": "88",
                                "adjust_score": "0",
                            }
                        ],
                    ),
                    PresentationScoreModel(
                        period_id=period.id,
                        dept_id=dept_id,
                        dept_name=f"P8接口部门{index}",
                        status="submitted",
                        goal_trimmed_score=Decimal("80"),
                        team_trimmed_score=Decimal("82"),
                        ai_trimmed_score=Decimal("84"),
                        final_score=Decimal("82"),
                    ),
                ]
            )
        session.add(
            PerfSummaryRuleModel(
                period_id=period.id,
                contract_weight=Decimal("60"),
                goal_weight=Decimal("20"),
                team_weight=Decimal("10"),
                ai_weight=Decimal("10"),
                leveling_mode="group_average_ratio",
                acceleration_json={"*": "1.02"},
                cap_json={"*": "1.3"},
                pbc_json=[{"grade": "A", "ratio": "1"}],
                coo_final_mode="delta_from_contract",
            )
        )
        period_id = period.id
    await engine.dispose()
    return period_id


async def _mark_confirmed(period_id: int) -> None:
    """模拟真实 COO/CEO 已核定（接口只验证归档接线，角色正向路径由单测覆盖）。

    重算会为所有可用部门生成行；未/待评价部门按业务规则不能归档，
    因此测试库先移除这些占位行，只保留本用例的两个已评价部门。
    """
    engine = await _engine()
    now = datetime.now(UTC)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
        await session.execute(
            delete(PerfSummaryModel).where(
                PerfSummaryModel.period_id == period_id,
                PerfSummaryModel.status.in_(("not_evaluated", "pending_evaluation")),
            )
        )
        await session.execute(
            update(PerfSummaryModel)
            .where(PerfSummaryModel.period_id == period_id)
            .values(status="ceo_reviewed", coo_reviewed_at=now, ceo_reviewed_at=now)
        )
    await engine.dispose()


async def _cleanup(period_id: int) -> None:
    engine = await _engine()
    async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
        contract_ids = (
            await session.execute(select(ContractModel.id).where(ContractModel.period_id == period_id))
        ).scalars().all()
        await session.execute(delete(PerfSummarySnapshotModel).where(PerfSummarySnapshotModel.period_id == period_id))
        await session.execute(delete(PerfSummaryModel).where(PerfSummaryModel.period_id == period_id))
        await session.execute(delete(PerfSummaryRuleModel).where(PerfSummaryRuleModel.period_id == period_id))
        await session.execute(delete(PresentationScoreModel).where(PresentationScoreModel.period_id == period_id))
        await session.execute(delete(ScoreReviewModel).where(ScoreReviewModel.period_id == period_id))
        if contract_ids:
            await session.execute(
                delete(ContractTargetModel).where(ContractTargetModel.contract_id.in_(contract_ids))
            )
            await session.execute(delete(ContractModel).where(ContractModel.id.in_(contract_ids)))
        await session.execute(delete(PeriodModel).where(PeriodModel.id == period_id))
    await engine.dispose()


@pytest.fixture(scope="module")
def period_id() -> int:
    period_id = asyncio.run(_seed())
    try:
        yield period_id
    finally:
        asyncio.run(_cleanup(period_id))


def test_performance_api_flow_on_postgres(test_client: TestClient, auth_headers: dict[str, str], period_id: int) -> None:
    assert settings.DATABASE_TYPE == "postgres"

    recalc = test_client.post("/perf/summary/recalculate", headers=auth_headers, json={"period_code": PERIOD_CODE})
    assert recalc.status_code == 200, recalc.text
    assert recalc.json()["data"]["dept_count"] == 2, recalc.text

    listing = test_client.get(
        "/perf/summary/list",
        headers=auth_headers,
        params={"period_code": PERIOD_CODE, "page_no": 1, "page_size": 100, "sort_by": "final_score"},
    )
    assert listing.status_code == 200, listing.text
    items = listing.json()["data"]["items"]
    evaluated = [item for item in items if item["evaluated"]]
    assert len(evaluated) == 2
    assert all(item["contract_id"] and item["score_review_id"] for item in evaluated), "稳定关联未落库"

    detail = test_client.get(f"/perf/performance/{evaluated[0]['id']}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    assert data["contract"] and data["contract"]["target_count"] == 1, detail.text
    assert data["evaluation"] and len(data["evaluation"]["items"]) == 1, detail.text

    report = test_client.get(
        "/perf/performance/validate", headers=auth_headers, params={"period_code": PERIOD_CODE}
    )
    assert report.status_code == 200 and report.json()["data"]["checked_count"] >= 2, report.text

    # 超级管理员不能替代 COO 业务核定
    forbidden = test_client.post(
        "/perf/performance/coo-review", headers=auth_headers, json={"period_code": PERIOD_CODE}
    )
    assert forbidden.status_code == 403, forbidden.text

    asyncio.run(_mark_confirmed(period_id))
    archive = test_client.post("/perf/performance/archive", headers=auth_headers, json={"period_code": PERIOD_CODE})
    assert archive.status_code == 200 and archive.json()["data"]["version"] == 1, archive.text

    history = test_client.get(
        "/perf/performance/history", headers=auth_headers, params={"period_code": PERIOD_CODE}
    )
    assert history.status_code == 200, history.text
    versions = history.json()["data"]["versions"]
    assert [item["version"] for item in versions] == [1], history.text
    assert versions[0]["kind"] == "archived", history.text

    frozen = test_client.get(f"/perf/performance/history/{versions[0]['id']}", headers=auth_headers)
    assert frozen.status_code == 200 and frozen.json()["data"]["status"] == "archived", frozen.text
