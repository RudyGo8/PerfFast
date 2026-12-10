"""P7.3–P7.6 真实 PostgreSQL 验收：初审 → EMT/COO 校准 → 述职 → 结果契约。

复用 `tests.contract_real_identities` 的 26H2 真实部门/人员映射，在**单事务内**造一份
签约版本，跑完整条评价链路后统一回滚：不写共享库、不新增账号、不改密码/授权。
字段权限修复由迁移 `20261215_p73_review_field_perms` 提供（运营 initialScore=edit、
EMT/COO finalScore=edit、initialScore=read）。
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.exceptions import CustomException
from app.modules.perf.contract.model import ContractModel, ContractVersionModel
from app.modules.perf.demand.model import DataDemandModel
from app.modules.perf.performance.model import PerfSummarySnapshotModel
from app.modules.perf.performance.service import PerformanceService
from app.modules.perf.review.model import PerfSummaryModel, PresentationScoreModel, ScoreReviewModel
from app.modules.perf.review.schema import (
    InitialReviewApproveSchema,
    PresentationSaveSchema,
    ScoreAdjustPairSchema,
    ScoreReviewUpdateSchema,
    SelfEvalBatchSaveSchema,
)
from app.modules.perf.review.service import ReviewService, SummaryService, _parse_indicator_details
from app.modules.system.dept.model import DeptModel
from tests.contract_real_identities import RealActors, RealIdentityUnavailable, opened_real_db

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要真实 PostgreSQL（26H2 真实部门与人员映射，事务结束后回滚）",
    ),
]

PREFIX = "P73-真实库-"
TARGETS = (
    (9_910_101, f"{PREFIX}业务指标", "业务指标", "完成 3 个项目", "40.00", "110.00"),
    (9_910_102, f"{PREFIX}团队指标", "团队管理指标", "完成 2 次培训", "30.00", "100.00"),
    (9_910_103, f"{PREFIX}财务指标", "财务指标", "费用率≤100%", "30.00", "120.00"),
)


@pytest_asyncio.fixture(loop_scope="session")
async def real_db():
    try:
        async with opened_real_db() as (db, actors):
            dept = await db.get(DeptModel, actors.dept_id)
            contract = ContractModel(
                uuid="p73-real-contract",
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
                    uuid="p73-real-version",
                    contract_id=contract.id,
                    version_no=1,
                    version_type="signed",
                    snapshot_origin="signing",
                    operator_name=actors.users["dept_head"][1],
                    snapshot={
                        "targets": [
                            {
                                "id": target_id,
                                "uuid": f"p73-real-{seq}",
                                "seq": seq,
                                "source": "library",
                                "index_name": name,
                                "index_type": index_type,
                                "annual_target": annual_target,
                                "weight": weight,
                                "cap_score": cap,
                                "index_library_uuid": f"p73-u{seq}",
                            }
                            for seq, (target_id, name, index_type, annual_target, weight, cap) in enumerate(TARGETS, start=1)
                        ]
                    },
                )
            )
            db.add(
                DataDemandModel(
                    uuid="p73-real-evidence",
                    period_id=actors.period_id,
                    demand_content=f"{PREFIX}数据采集佐证",
                    provider_dept_id=actors.dept_id,
                    applied_depts=[{"dept_id": actors.dept_id, "dept_name": dept.name if dept else ""}],
                    supporting_indexes=[{"index_id": 1, "index_uuid": "p73-u1", "index_name": TARGETS[0][1]}],
                    status="completed",
                    update_note="已提供实际值",
                )
            )
            await db.flush()
            yield db, actors
    except RealIdentityUnavailable as exc:
        pytest.skip(str(exc))


def _save_payload(actors: RealActors) -> SelfEvalBatchSaveSchema:
    return SelfEvalBatchSaveSchema(
        period_code="26H2",
        dept_id=actors.dept_id,
        items=[
            {"contract_target_id": target_id, "progress_grade": "completed", "completion_description": f"{name}已完成"}
            for target_id, name, *_rest in TARGETS
        ],
    )


def _adjust(row: ScoreReviewModel, target_id: int | None = None, value: str = "0", reason: str = "") -> list:
    return [
        detail.model_copy(
            update={
                "adjust_score": Decimal(value) if detail.target_id == target_id else detail.adjust_score,
                "adjust_reason": reason if detail.target_id == target_id else detail.adjust_reason,
            }
        )
        for detail in _parse_indicator_details(row.indicator_details)
    ]


async def test_review_p73_p76_real_pg(real_db) -> None:
    db, actors = real_db
    head = ReviewService(actors.auth("dept_head", kind="dept", dept_id=actors.dept_id), db)
    ops = ReviewService(actors.auth("president_office_ops"), db)
    emt = ReviewService(actors.auth("emt"), db)
    coo = ReviewService(actors.auth("coo"), db)

    self_eval = await head.list_self_eval(period_code="26H2", dept_id=actors.dept_id)
    evidence = next(item.evidence for group in self_eval.groups for item in group.items if item.contract_target_id == TARGETS[0][0])
    assert self_eval.evidence_contract_version == "data-collection-evidence/v1"
    assert any(item.demand_content == f"{PREFIX}数据采集佐证" for item in evidence)

    # P7.3 初审：自评提交后逐项打分（含评价意见）并生成得分评审。
    await head.save_self_eval(data=_save_payload(actors))
    await head.submit_self_eval(data=_save_payload(actors))
    groups = await ops.list_initial_review(period_code="26H2")
    group = next(item for item in groups if item.dept_id == actors.dept_id)
    assert [item.contract_target_id for item in group.items] == [target[0] for target in TARGETS]
    await ops.approve_initial_review(
        data=InitialReviewApproveSchema(
            period_code="26H2",
            dept_id=actors.dept_id,
            scores=[
                {"contract_target_id": TARGETS[0][0], "review_score": Decimal("90"), "review_note": "交付质量高"},
                {"contract_target_id": TARGETS[1][0], "review_score": Decimal("80"), "review_note": ""},
                {"contract_target_id": TARGETS[2][0], "review_score": Decimal("100"), "review_note": "费用控制达标"},
            ],
        )
    )
    row = (
        await db.execute(
            select(ScoreReviewModel).where(
                ScoreReviewModel.period_id == actors.period_id,
                ScoreReviewModel.dept_id == actors.dept_id,
                ScoreReviewModel.is_deleted.is_(False),
            )
        )
    ).scalars().one()
    assert row.status == "pending_emt" and row.final_score == Decimal("90.00")

    # P7.4 EMT 校准：初审分不可改写，逐项校正必须带依据；通过后进入 COO。
    with pytest.raises(CustomException):
        await emt.update_score_review(
            row.id,
            ScoreReviewUpdateSchema(
                indicator_details=[
                    detail.model_copy(update={"base_score": Decimal("120")})
                    for detail in _parse_indicator_details(row.indicator_details)
                ]
            ),
        )
    with pytest.raises(CustomException):
        await emt.update_score_review(
            row.id,
            ScoreReviewUpdateSchema(indicator_details=_adjust(row, TARGETS[0][0], "2", "")),
        )
    saved = await emt.update_score_review(
        row.id,
        ScoreReviewUpdateSchema(
            indicator_details=_adjust(row, TARGETS[0][0], "2", "重点交付提前完成"),
            team_adjust=ScoreAdjustPairSchema(value=Decimal("1"), reason="团队协同加分"),
        ),
    )
    assert saved.final_score == Decimal("91.80")  # 90 + 2×40% + 1
    await emt.approve_score_review(row.id)

    # COO 轮同样可逐项校正（方案 §4.7.2），终审后锁定。
    saved = await coo.update_score_review(
        row.id,
        ScoreReviewUpdateSchema(
            indicator_details=_adjust(row, TARGETS[1][0], "-1", "培训证据不足"),
            ceo_adjust=ScoreAdjustPairSchema(value=Decimal("-0.5"), reason="COO 终审下调"),
        ),
    )
    assert saved.final_score == Decimal("91.00")  # 91.80 - 1×30% - 0.5
    finalized = await coo.approve_score_review(row.id)
    assert finalized.status == "finalized"
    with pytest.raises(CustomException):
        await coo.update_score_review(row.id, ScoreReviewUpdateSchema(indicator_details=_adjust(row)))

    history = await ops.score_review_history(row.id)
    assert {"adjust", "approve"} <= {entry.action for entry in history}
    reason_entry = next(entry for entry in history if entry.operator_name == actors.users["emt"][1])
    assert reason_entry.action == "adjust"

    # P7.5 述职：真实评委三元打分，去极值后写入述职记录。
    presentation = await ops.save_presentation_score(
        data=PresentationSaveSchema(
            period_code="26H2",
            dept_id=actors.dept_id,
            judge_scores=[
                {"judge_id": actors.users["ceo"][0], "judge_name": actors.users["ceo"][1], "score1": Decimal("92"), "score2": Decimal("88"), "score3": Decimal("90")},
                {"judge_id": actors.users["coo"][0], "judge_name": actors.users["coo"][1], "score1": Decimal("90"), "score2": Decimal("90"), "score3": Decimal("90")},
                {"judge_id": actors.users["emt"][0], "judge_name": actors.users["emt"][1], "score1": Decimal("88"), "score2": Decimal("86"), "score3": Decimal("84")},
            ],
            overall_comment="整体达成",
        )
    )
    assert presentation.final_score == Decimal("89.33")  # (90 + 88 + 90) / 3，去极值后
    stored = (
        await db.execute(
            select(PresentationScoreModel).where(
                PresentationScoreModel.period_id == actors.period_id,
                PresentationScoreModel.dept_id == actors.dept_id,
                PresentationScoreModel.is_deleted.is_(False),
            )
        )
    ).scalars().one()
    assert stored.presenter_id == actors.users["dept_head"][0]

    # P7.6 结果契约：P8 汇总通过 contract-evaluation/v1 看到校准分与述职结果。
    result = await ops.evaluation_result(period_code="26H2", dept_id=actors.dept_id)
    dept = result.depts[0]
    assert dept.final_score == Decimal("91.00")
    assert dept.score_review is not None and dept.score_review.status == "finalized"
    assert dept.presentation is not None and dept.presentation.final_score == Decimal("89.33")
    assert dept.items[0].review_comment == "重点交付提前完成"
    assert dept.items[0].review_initial_comment == "交付质量高"

    await SummaryService(actors.auth("president_office_ops"), db).recalculate("26H2")
    summary = (
        await db.scalars(
            select(PerfSummaryModel).where(
                PerfSummaryModel.period_id == actors.period_id,
                PerfSummaryModel.dept_id == actors.dept_id,
                PerfSummaryModel.is_deleted.is_(False),
            )
        )
    ).one()
    assert summary.score_review_id == row.id
    assert summary.presentation_score_id == stored.id
    assert summary.evaluation_snapshot["contract_version"] == "contract-evaluation/v1"
    assert [item["contract_target_id"] for item in summary.evaluation_snapshot["items"]] == [target[0] for target in TARGETS]

    performance = PerformanceService(actors.auth("president_office_ops"), db)
    first = await performance.freeze(summary.id)
    second = await performance.freeze(summary.id)
    assert first.version is not None and second.version == first.version + 1
    snapshots = (
        await db.scalars(
            select(PerfSummarySnapshotModel)
            .where(PerfSummarySnapshotModel.summary_id == summary.id)
            .order_by(PerfSummarySnapshotModel.version)
        )
    ).all()
    assert [item.version for item in snapshots] == [first.version, second.version]
    assert all(item.snapshot["summary"]["snapshot_version"] == item.version for item in snapshots)
