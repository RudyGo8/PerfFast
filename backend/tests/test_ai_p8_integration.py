"""P8 智评真实 PostgreSQL 验证：上下文、证据、草稿、RulePack、差异与简报。

默认跳过；显式开启后连接真实库，在**单事务内**造一份签约快照、自评与得分评审，
跑完统一回滚：不写共享库、不新增账号、不改密码/授权。

    AI_INTEGRATION_PG=1 ENVIRONMENT=dev uv run pytest tests/test_ai_p8_integration.py -q
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from decimal import Decimal

import pytest
import pytest_asyncio

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.modules.perf.contract.model import ContractModel, ContractVersionModel
from app.modules.perf.demand.model import DataDemandModel
from app.modules.perf.evaluation_ai.schema import (
    EvaluationAiQuery,
    EvaluationBriefRequest,
    EvaluationReviewRequest,
    EvaluationSelfDraftRequest,
)
from app.modules.perf.evaluation_ai.service import EvaluationAiService
from app.modules.perf.review.model import ScoreReviewModel
from app.modules.perf.review.schema import SelfEvalBatchSaveSchema
from app.modules.perf.review.service import ReviewService
from app.modules.system.dept.model import DeptModel
from tests.contract_real_identities import RealIdentityUnavailable, opened_real_db

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要真实 PostgreSQL（26H2 真实部门与人员映射，事务结束后回滚）",
    ),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG_WRITE") != "1",
        reason="测试在真实库事务内写入合成评价数据；需显式授权 AI_INTEGRATION_PG_WRITE=1",
    ),
]

PREFIX = "P8-真实库-"


def _snapshot() -> dict:
    return {
        "targets": [
            {
                "id": 9_800_101, "uuid": "p8-real-t1", "seq": 1, "source": "library",
                "index_name": f"{PREFIX}研发交付率", "index_type": "业务指标",
                "annual_target": "95%", "weight": "40.00", "cap_score": "110.00",
                "index_library_uuid": "p8-real-u1",
            },
            {
                "id": 9_800_102, "uuid": "p8-real-t2", "seq": 2, "source": "library",
                "index_name": f"{PREFIX}客户满意度", "index_type": "业务指标",
                "annual_target": "90%", "weight": "30.00", "cap_score": "100.00",
                "index_library_uuid": "p8-real-u2",
            },
            {
                "id": 9_800_103, "uuid": "p8-real-t3", "seq": 3, "source": "library",
                "index_name": f"{PREFIX}团队培训", "index_type": "团队管理指标",
                "annual_target": "完成 3 次培训", "weight": "30.00", "cap_score": "120.00",
                "index_library_uuid": "p8-real-u3",
            },
        ]
    }


def _payload(dept_id: int) -> SelfEvalBatchSaveSchema:
    return SelfEvalBatchSaveSchema(
        period_code="26H2",
        dept_id=dept_id,
        items=[
            {
                "contract_target_id": 9_800_101,
                "actual_value": "96%",
                "progress_grade": "completed",
                "completion_description": "实际完成 96%，达到目标",
            },
            {
                "contract_target_id": 9_800_102,
                "actual_value": "88%",
                "progress_grade": "final_stage",
                "completion_description": "实际完成 88%，接近目标",
            },
            {
                "contract_target_id": 9_800_103,
                "actual_value": "完成 3 次培训",
                "progress_grade": "completed",
                "completion_description": "按计划完成 3 次培训",
            },
        ],
    )


@pytest_asyncio.fixture(loop_scope="session")
async def real_db():
    try:
        async with opened_real_db() as (db, actors):
            dept = await db.get(DeptModel, actors.dept_id)
            contract = ContractModel(
                uuid="p8-real-contract",
                period_id=actors.period_id,
                dept_id=actors.dept_id,
                dept_name=dept.name if dept else "",
                dept_type="有战略指标-非经营体",
                owner_name=actors.users["dept_head"][1],
                approval_status="ceo_approved",
                sign_status="both_signed",
                evaluation_launched_at=datetime.now(UTC),
                version_no=1,
                party_b_id=actors.users["dept_head"][0],
                party_b_name=actors.users["dept_head"][1],
                party_a_id=actors.users["contract_party_a"][0],
                party_a_name=actors.users["contract_party_a"][1],
                emt_id=actors.users["emt"][0],
                emt_name=actors.users["emt"][1],
            )
            db.add(contract)
            await db.flush()
            db.add(
                ContractVersionModel(
                    uuid="p8-real-version", contract_id=contract.id, version_no=1, version_type="signed",
                    snapshot_origin="signing", operator_name=actors.users["dept_head"][1], snapshot=_snapshot(),
                )
            )
            db.add(
                DataDemandModel(
                    uuid="p8-real-demand", period_id=actors.period_id,
                    demand_content=f"{PREFIX}研发交付率数据合集",
                    provider_dept_id=actors.dept_id, provider_dept_name=dept.name if dept else "",
                    applied_depts=[{"dept_id": actors.dept_id, "dept_name": dept.name if dept else ""}],
                    supporting_indexes=[{"index_id": 1, "index_uuid": "p8-real-u1", "index_name": f"{PREFIX}研发交付率"}],
                    status="completed", data_source="项目管理系统", update_note="已按口径提供",
                )
            )
            await db.flush()

            head = ReviewService(actors.auth("dept_head", kind="dept", dept_id=actors.dept_id), db)
            await head.save_self_eval(data=_payload(actors.dept_id))
            # 真实初审通过需要运营字段权限；本用例只验证读路径，直接在事务内造得分评审事实，
            # 事务结束回滚，不改变任何正式状态。
            from sqlalchemy import select

            from app.modules.perf.review.model import SelfEvalModel

            rows = (
                await db.execute(
                    select(SelfEvalModel).where(
                        SelfEvalModel.period_id == actors.period_id,
                        SelfEvalModel.dept_id == actors.dept_id,
                    ).order_by(SelfEvalModel.sort_order)
                )
            ).scalars().all()
            for row in rows:
                row.status = "approved"
            db.add(
                ScoreReviewModel(
                    uuid="p8-real-score-review", self_eval_id=rows[0].id, period_id=actors.period_id,
                    dept_id=actors.dept_id, dept_name=dept.name if dept else "",
                    status="finalized", review_stage="finalized",
                    total_score=Decimal("89.00"), no_team_score=Decimal("89.00"), final_score=Decimal("89.00"),
                    indicator_details=[
                        {"target_id": 9_800_101, "name": f"{PREFIX}研发交付率", "type": "业务指标",
                         "weight": "40.00", "cap_score": "110.00", "base_score": "80.00", "adjust_score": "0",
                         "adjust_reason": "", "initial_comment": "达到目标"},
                        {"target_id": 9_800_102, "name": f"{PREFIX}客户满意度", "type": "业务指标",
                         "weight": "30.00", "cap_score": "100.00", "base_score": "90.00", "adjust_score": "0",
                         "adjust_reason": "", "initial_comment": "接近目标"},
                        {"target_id": 9_800_103, "name": f"{PREFIX}团队培训", "type": "团队管理指标",
                         "weight": "30.00", "cap_score": "120.00", "base_score": "100.00", "adjust_score": "0",
                         "adjust_reason": "", "initial_comment": "完成培训"},
                    ],
                )
            )
            await db.flush()
            yield db, actors
    except RealIdentityUnavailable as exc:
        pytest.skip(str(exc))


async def test_context_and_evidence_from_real_evaluation(real_db) -> None:
    db, actors = real_db
    auth = actors.auth("president_office_ops")
    service = EvaluationAiService(auth, db)
    query = EvaluationAiQuery(period_code="26H2", dept_id=actors.dept_id)

    context = await service.context(query)
    evidence = await service.evidence(query)
    assert context.scope.dept_id == actors.dept_id
    assert context.summary["item_count"] == 3
    assert context.scope.self_eval_status == "approved"
    assert len(evidence.rows) == 3
    confirmed = [row for row in evidence.rows if row.match_status == "confirmed"]
    assert confirmed and confirmed[0].evidence[0].demand_id > 0
    assert evidence.rule_version == "contract-evaluation-review/v1"
    assert any(rule.status == "unassessed" for rule in evidence.quality)


async def test_self_draft_review_diff_and_brief_are_read_only(real_db) -> None:
    db, actors = real_db
    auth = actors.auth("president_office_ops")
    service = EvaluationAiService(auth, db)
    query = EvaluationAiQuery(period_code="26H2", dept_id=actors.dept_id)

    draft = await service.self_draft(
        EvaluationSelfDraftRequest(period_code="26H2", dept_id=actors.dept_id), persist=False
    )
    review = await service.review(
        EvaluationReviewRequest(period_code="26H2", dept_id=actors.dept_id), persist=False
    )
    diff = await service.diff(query)
    brief = await service.brief(
        EvaluationBriefRequest(period_code="26H2", dept_id=actors.dept_id), persist=False
    )
    assert draft.summary["total"] == 3
    first = draft.items[0]
    assert first.achievement_rate == "101.05"
    assert first.source == "deterministic"
    assert "实际完成值" in first.proposed_description
    assert review.rule_version == "contract-evaluation-review/v1"
    assert review.summary["total"] >= 15
    assert "eval-completion" in {rule.code for rule in review.rules}
    assert not review.blocking
    assert diff.totals["initial_weighted_score"] == "89.00"
    assert diff.totals["self_weighted_score"] != ""
    assert len(diff.items) == 3
    assert diff.items[0].formula
    assert brief.structure["count"] == 3
    assert brief.review["rule_version"] == review.rule_version
    assert brief.key_checks
