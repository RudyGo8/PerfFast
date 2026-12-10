"""P7.1/P7.2 真实 PostgreSQL 验收：签约快照、自评字段、P6 证据、角色写范围与结果契约。

复用 `tests.contract_real_identities` 的 26H2 真实部门/人员映射，在**单事务内**造一份
签约版本与数据合集证据，跑完统一回滚：不写共享库、不新增账号、不改密码/授权。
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
from app.modules.perf.review.model import SelfEvalModel
from app.modules.perf.review.schema import SelfEvalBatchSaveSchema
from app.modules.perf.review.service import ReviewService
from app.modules.system.dept.model import DeptModel
from tests.contract_real_identities import RealActors, RealIdentityUnavailable, opened_real_db

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要真实 PostgreSQL（26H2 真实部门与人员映射，事务结束后回滚）",
    ),
]

PREFIX = "P71-真实库-"


@pytest_asyncio.fixture(loop_scope="session")
async def real_db():
    try:
        async with opened_real_db() as (db, actors):
            dept = await db.get(DeptModel, actors.dept_id)
            contract = ContractModel(
                uuid="p71-real-contract",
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
            snapshot = {
                "targets": [
                    {
                        "id": 9_900_101, "uuid": "p71-real-t1", "seq": 1, "source": "library",
                        "index_name": f"{PREFIX}业务指标", "index_type": "业务指标", "annual_target": "完成 3 个项目",
                        "weight": "40.00", "cap_score": "110.00", "index_library_uuid": "p71-real-u1",
                    },
                    {
                        "id": 9_900_102, "uuid": "p71-real-t2", "seq": 2, "source": "library",
                        "index_name": f"{PREFIX}团队管理指标", "index_type": "团队管理指标", "annual_target": "完成 2 次培训",
                        "weight": "30.00", "cap_score": "100.00", "index_library_uuid": "p71-real-u2",
                    },
                    {
                        "id": 9_900_103, "uuid": "p71-real-t3", "seq": 3, "source": "library",
                        "index_name": f"{PREFIX}财务指标", "index_type": "财务指标", "annual_target": "费用率≤100%",
                        "weight": "30.00", "cap_score": "120.00", "index_library_uuid": "p71-real-u3",
                    },
                ]
            }
            db.add(
                ContractVersionModel(
                    uuid="p71-real-version", contract_id=contract.id, version_no=1, version_type="signed",
                    snapshot_origin="signing", operator_name=actors.users["dept_head"][1], snapshot=snapshot,
                )
            )
            db.add(
                DataDemandModel(
                    uuid="p71-real-demand", period_id=actors.period_id, demand_content=f"{PREFIX}业务指标数据合集",
                    provider_dept_id=actors.dept_id, provider_dept_name=dept.name if dept else "",
                    applied_depts=[{"dept_id": actors.dept_id, "dept_name": dept.name if dept else ""}],
                    supporting_indexes=[{"index_id": 1, "index_uuid": "p71-real-u1", "index_name": f"{PREFIX}业务指标"}],
                    status="completed", update_note="已按口径提供",
                    attachments=[{"name": "P71-业务数据.xlsx", "url": "/files/p71-real.xlsx", "size": 1024, "type": "xlsx"}],
                )
            )
            await db.flush()
            yield db, actors
    except RealIdentityUnavailable as exc:
        pytest.skip(str(exc))


def _head(actors: RealActors):
    return actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)


def _save_payload(actors: RealActors) -> SelfEvalBatchSaveSchema:
    return SelfEvalBatchSaveSchema(
        period_code="26H2",
        dept_id=actors.dept_id,
        items=[
            {
                "contract_target_id": 9_900_101,
                "actual_value": "已完成 3 个项目",
                "progress_grade": "completed",
                "completion_description": "全部验收",
                "attachments": [{"name": "P71-验收单.pdf", "url": "/files/p71-real.pdf", "size": 2048, "type": "pdf"}],
            },
            {"contract_target_id": 9_900_102, "actual_value": "完成 2 次培训", "progress_grade": "steady_progress", "completion_description": "按计划推进"},
            {"contract_target_id": 9_900_103, "actual_value": "费用率 98%", "progress_grade": "completed", "completion_description": "达标"},
        ],
    )


async def test_review_p72_real_pg(real_db) -> None:
    db, actors = real_db
    head = ReviewService(_head(actors), db)

    listing = await head.list_self_eval(period_code="26H2", dept_id=actors.dept_id)
    items = [item for group in listing.groups for item in group.items]
    assert [item.contract_target_id for item in items] == [9_900_101, 9_900_102, 9_900_103]
    assert listing.can_submit is True
    assert items[0].evidence and items[0].evidence[0].demand_content == f"{PREFIX}业务指标数据合集"
    assert listing.evidence_contract_version == "data-collection-evidence/v1"

    await head.save_self_eval(data=_save_payload(actors))
    rows = (await db.execute(select(SelfEvalModel).order_by(SelfEvalModel.contract_target_id))).scalars().all()
    assert len(rows) == 3
    assert rows[0].actual_value == "已完成 3 个项目"
    assert rows[0].attachments[0]["name"] == "P71-验收单.pdf"
    assert rows[0].index_library_uuid == "p71-real-u1"

    finance = ReviewService(actors.auth("finance"), db)
    await finance.save_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="26H2", dept_id=actors.dept_id,
            items=[{"contract_target_id": 9_900_103, "actual_value": "费用率 97%"}],
        )
    )
    with pytest.raises(CustomException):
        await finance.save_self_eval(
            data=SelfEvalBatchSaveSchema(
                period_code="26H2", dept_id=actors.dept_id,
                items=[{"contract_target_id": 9_900_101, "actual_value": "越权"}],
            )
        )

    if "hrbp" in actors.users:
        hrbp = ReviewService(actors.auth("hrbp"), db)
        await hrbp.save_self_eval(
            data=SelfEvalBatchSaveSchema(
                period_code="26H2", dept_id=actors.dept_id,
                items=[{"contract_target_id": 9_900_102, "actual_value": "完成 3 次培训"}],
            )
        )
        with pytest.raises(CustomException):
            await hrbp.save_self_eval(
                data=SelfEvalBatchSaveSchema(
                    period_code="26H2", dept_id=actors.dept_id,
                    items=[{"contract_target_id": 9_900_103, "actual_value": "越权"}],
                )
            )

    await head.submit_self_eval(data=_save_payload(actors))
    # 已知缺陷（留至 P7.3）：dev 库 score_review.initialScore 对 president_office_ops 仍是 read，
    # 真实运营执行初审通过会被字段权限拒绝。本轮不扩大授权，真实库只验证到初审列表；
    # 初审打分/结果契约的全链路由 SQLite 基线用例覆盖。
    ops = ReviewService(actors.auth("president_office_ops"), db)
    group = (await ops.list_initial_review(period_code="26H2"))[0]
    assert group.total_weight == Decimal("100.00")
    assert group.items[0].completion_description == "全部验收"

    history = await head.self_eval_history(period_code="26H2", dept_id=actors.dept_id)
    assert {"save", "submit"} <= {entry.action for entry in history}

    result = await ops.evaluation_result(period_code="26H2", dept_id=actors.dept_id)
    assert result.contract_version == "contract-evaluation/v1"
    dept = result.depts[0]
    assert dept.contract is not None and dept.contract.version_no == 1
    assert dept.total_weight == Decimal("100.00")
    assert dept.self_eval_status == "submitted"
    assert len(dept.items) == 3
    assert dept.items[0].actual_value == "已完成 3 个项目"
    assert dept.items[0].attachments[0].name == "P71-验收单.pdf"
    assert dept.score_review is None
