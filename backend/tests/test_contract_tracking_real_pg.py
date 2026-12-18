"""P7.6 真实 PostgreSQL 冒烟：季度监控、归属人变更、一键归档。

复用 26H2 真实部门/人员映射，在单事务内造签约快照与得分评审，跑完回滚。
"""

from __future__ import annotations

import os
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.contract.contract_schema import (
    ContractArchiveSchema,
    ContractTrackingSaveSchema,
    ContractTransferSchema,
)
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.contract_tracking_service import ContractTrackingService
from app.modules.perf.contract.model import (
    ContractModel,
    ContractTargetModel,
    ContractVersionModel,
)
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel
from app.modules.system.dept.model import DeptModel
from tests.contract_real_identities import (
    RealActors,
    RealIdentityUnavailable,
    opened_real_db,
)

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要真实 PostgreSQL（26H2 真实部门与人员映射，事务结束后回滚）",
    ),
]

TARGETS = (
    (9_920_101, "P76-业务指标", "业务指标"),
    (9_920_102, "P76-团队指标", "团队管理指标"),
)


@pytest_asyncio.fixture(loop_scope="session")
async def real_db():
    try:
        async with opened_real_db() as (db, actors):
            dept = await db.get(DeptModel, actors.dept_id)
            contract = ContractModel(
                uuid="p76-real-contract",
                period_id=actors.period_id,
                dept_id=actors.dept_id,
                dept_name=dept.name if dept else "",
                dept_type="有战略指标-非经营体",
                owner_name=actors.users["dept_head"][1],
                approval_status="ceo_approved",
                sign_status="both_signed",
                version_no=1,
                party_b_id=actors.users["dept_head"][0],
                party_b_name=actors.users["dept_head"][1],
                party_a_id=actors.users["contract_party_a"][0],
                party_a_name=actors.users["contract_party_a"][1],
            )
            db.add(contract)
            await db.flush()
            for seq, (target_id, name, index_type) in enumerate(TARGETS, start=1):
                db.add(
                    ContractTargetModel(
                        id=target_id,
                        contract_id=contract.id,
                        seq=seq,
                        source="library",
                        index_name=name,
                        index_type=index_type,
                        annual_target="完成目标",
                        weight=Decimal("50.00"),
                    )
                )
            db.add(
                ContractVersionModel(
                    uuid="p76-real-version",
                    contract_id=contract.id,
                    version_no=1,
                    version_type="signed",
                    snapshot_origin="signing",
                    operator_name=actors.users["dept_head"][1],
                    snapshot={
                        "targets": [
                            {
                                "id": target_id,
                                "index_name": name,
                                "index_type": index_type,
                                "annual_target": "完成目标",
                                "weight": "50.00",
                            }
                            for target_id, name, index_type in TARGETS
                        ]
                    },
                )
            )
            await db.flush()
            yield db, actors, contract
    except RealIdentityUnavailable as exc:
        pytest.skip(str(exc))


def _admin(actors: RealActors) -> AuthSchema:
    user_id, name = actors.users["president_office_ops"]
    return AuthSchema(user=CoreUserSchema(id=user_id, name=name, is_superuser=True))


async def test_contract_tracking_and_archive_real_pg(real_db) -> None:
    db, actors, contract = real_db
    ops = ContractTrackingService(actors.auth("president_office_ops"), db)

    listing = await ops.list(period_code="26H2", dept_id=actors.dept_id)
    assert listing.quarter in listing.quarter_options
    assert [item.status for item in listing.items] == ["empty", "empty"]

    saved = await ops.save(
        data=ContractTrackingSaveSchema(
            period_code="26H2",
            dept_id=actors.dept_id,
            quarter=listing.quarter,
            submit=True,
            items=[
                {
                    "contract_target_id": TARGETS[0][0],
                    "plan_content": "Q 计划",
                    "actual_progress": "推进中",
                    "completion_rate": Decimal("50"),
                }
            ],
        )
    )
    item = next(row for row in saved.items if row.contract_target_id == TARGETS[0][0])
    assert item.status == "submitted" and item.revision_count == 1

    admin = ContractService(_admin(actors), db)
    new_owner = actors.users.get("hrbp") or actors.users["ceo"]
    detail = await admin.transfer(
        data=ContractTransferSchema(
            contract_id=contract.id, new_party_b_id=new_owner[0], reason="真实库冒烟"
        )
    )
    assert detail.party_b_id == new_owner[0]

    before = await admin.archive(data=ContractArchiveSchema(period_code="26H2"))
    assert before.archived_count == 0 and before.skipped_count >= 1

    db.add(
        ScoreReviewModel(
            period_id=actors.period_id,
            dept_id=actors.dept_id,
            dept_name=contract.dept_name,
            status="finalized",
            review_stage="finalized",
            final_score=Decimal("90"),
        )
    )
    await db.flush()
    # 仅评价定稿、P8 未核定：不能提前归档，避免阻断绩效核定。
    not_confirmed = await admin.archive(
        data=ContractArchiveSchema(period_code="26H2", reason="真实库冒烟")
    )
    assert not_confirmed.archived_count == 0

    db.add(
        PerfSummaryModel(
            period_id=actors.period_id,
            dept_id=actors.dept_id,
            dept_name=contract.dept_name,
            status="ceo_reviewed",
        )
    )
    await db.flush()
    result = await admin.archive(
        data=ContractArchiveSchema(period_code="26H2", reason="真实库冒烟")
    )
    assert result.archived_count >= 1
    refreshed = (
        (await db.execute(select(ContractModel).where(ContractModel.id == contract.id)))
        .scalars()
        .one()
    )
    assert refreshed.archived_at is not None
    with pytest.raises(CustomException):
        await admin.transfer(
            data=ContractTransferSchema(
                contract_id=contract.id, new_party_b_id=new_owner[0], reason="归档后"
            )
        )
