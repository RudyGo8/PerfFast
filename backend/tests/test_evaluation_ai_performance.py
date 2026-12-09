"""P8 确定性工具性能与查询次数守护（SQLite 临时库，50 项指标）。

开发库当前没有评价数据，无法采集真实 PG 数据规模；本用例用隔离临时库验证：
- 上下文/证据/审查/差异/简报均不调用模型；
- 单次简报的 SQL 次数固定，不随指标数增长（无 N+1）；
- 确定性路径 P95 目标 ≤300ms（本机 SQLite，实际生产 PostgreSQL 需另测）。
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.perf.contract.model import ContractModel, ContractVersionModel
from app.modules.perf.evaluation_ai.schema import (
    EvaluationAiQuery,
    EvaluationBriefRequest,
    EvaluationReviewRequest,
)
from app.modules.perf.evaluation_ai.service import EvaluationAiService
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import ScoreReviewModel, SelfEvalModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.test_review_self_eval_p72 import _auth

ITEM_COUNT = 50
SAMPLE = 8


def _targets() -> list[dict]:
    return [
        {
            "id": 1000 + index,
            "uuid": f"perf-t{index}",
            "seq": index,
            "source": "library",
            "index_name": f"性能指标{index}",
            "index_type": "业务指标",
            "annual_target": "95%",
            "weight": "2.00",
            "cap_score": "120.00",
            "index_library_uuid": f"perf-u{index}",
        }
        for index in range(1, ITEM_COUNT + 1)
    ]


async def _seed(db) -> int:
    db.add(PeriodModel(id=1, period_code="PERF-H2", name="性能测试周期", is_current=True))
    db.add(UserModel(id=1, username="perf_ops", name="性能运营", password="unused", status=0))
    db.add(
        RoleModel(
            id=1,
            name="总裁办运营",
            code="president_office_ops",
            duty_code="president_office_ops",
        )
    )
    db.add(UserRolesModel(user_id=1, role_id=1))
    db.add(DeptModel(id=11, name="性能部门", code="D900", status=0))
    db.add(DeptProfileModel(dept_id=11, dept_type="经营体", head_id=1))
    db.add(
        ContractModel(
            id=1,
            period_id=1,
            dept_id=11,
            dept_name="性能部门",
            dept_type="经营体",
            owner_name="性能运营",
            approval_status="ceo_approved",
            sign_status="both_signed",
            version_no=1,
            party_b_id=1,
            party_b_name="性能运营",
        )
    )
    db.add(
        ContractVersionModel(
            contract_id=1,
            version_no=1,
            version_type="signed",
            snapshot_origin="signing",
            operator_name="性能运营",
            snapshot={"targets": _targets()},
        )
    )
    now = datetime.now(UTC)
    rows = []
    for item in _targets():
        row = SelfEvalModel(
            period_id=1,
            dept_id=11,
            dept_name="性能部门",
            contract_target_id=item["id"],
            index_library_uuid=item["index_library_uuid"],
            index_name=item["index_name"],
            index_category=item["index_type"],
            annual_target=item["annual_target"],
            weight=Decimal("2.00"),
            cap_score=Decimal("120.00"),
            sort_order=item["seq"],
            actual_value="96%",
            progress_grade="completed",
            self_score=Decimal("100"),
            completion_description="实际完成 96%，达到目标",
            status="approved",
            submitted_at=now,
        )
        db.add(row)
        rows.append(row)
    await db.flush()
    db.add(
        ScoreReviewModel(
            self_eval_id=rows[0].id,
            period_id=1,
            dept_id=11,
            dept_name="性能部门",
            status="finalized",
            review_stage="finalized",
            total_score=Decimal("90.00"),
            no_team_score=Decimal("90.00"),
            final_score=Decimal("90.00"),
            indicator_details=[
                {
                    "target_id": item["id"],
                    "name": item["index_name"],
                    "type": item["index_type"],
                    "weight": "2.00",
                    "cap_score": "120.00",
                    "base_score": "90.00",
                    "adjust_score": "0",
                    "adjust_reason": "",
                    "initial_comment": "完成",
                }
                for item in _targets()
            ],
        )
    )
    await db.flush()
    return 11


def _p95(values: list[float]) -> float:
    return sorted(values)[max(0, int(len(values) * 0.95) - 1)]


@pytest.mark.asyncio
async def test_deterministic_paths_are_fast_and_query_count_is_constant():
    engine = create_async_engine("sqlite+aiosqlite://")
    statements: list[str] = []

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            dept_id = await _seed(db)
            service = EvaluationAiService(_auth(1, "性能运营", "president_office_ops"), db)
            query = EvaluationAiQuery(period_code="PERF-H2", dept_id=dept_id)

            # 预热
            await service.context(query)
            await service.evidence(query)

            timings: dict[str, list[float]] = {
                "context": [],
                "evidence": [],
                "review": [],
                "diff": [],
                "brief": [],
            }
            for _ in range(SAMPLE):
                for name, coroutine in (
                    ("context", service.context(query)),
                    ("evidence", service.evidence(query)),
                    (
                        "review",
                        service.review(
                            EvaluationReviewRequest(period_code="PERF-H2", dept_id=dept_id),
                            persist=False,
                        ),
                    ),
                    ("diff", service.diff(query)),
                    (
                        "brief",
                        service.brief(
                            EvaluationBriefRequest(period_code="PERF-H2", dept_id=dept_id),
                            persist=False,
                        ),
                    ),
                ):
                    started = time.perf_counter()
                    await coroutine
                    timings[name].append((time.perf_counter() - started) * 1000)

            statements.clear()
            brief = await service.brief(
                EvaluationBriefRequest(period_code="PERF-H2", dept_id=dept_id), persist=False
            )
            sql_count = len(statements)

        for name, values in timings.items():
            print(f"{name}: p50={sorted(values)[len(values) // 2]:.1f}ms p95={_p95(values):.1f}ms")
        print(f"brief sql statements: {sql_count}")
        assert brief.structure["count"] == ITEM_COUNT
        assert all(_p95(values) <= 300 for values in timings.values())
        # 50 项指标下仍保持固定查询数：没有逐指标回查（N+1）。
        assert sql_count <= 40
    finally:
        await engine.dispose()
