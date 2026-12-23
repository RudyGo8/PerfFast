"""经营合约 · 四列审批意见（真实库事务回滚验收）。

覆盖需求「二次修改 4」「三次修改 2」：审批人逐条填的意见，被考核人能在目标制定页看到。
直接使用真实 PostgreSQL 的 26H2 部门与人员映射；COO/CEO 在事务内临时绑定需求指定的
真实人员，用例结束回滚，不造账号、不落业务数据。

1. 四个审批节点各写一条意见 → 四列分别落库、互不覆盖；
2. 非当前节点的列被拒绝（防越权改写他人意见）、重复 target_id 被拒绝、超长意见入参层拒绝；
3. 驳回后重新提交，历史意见仍保留可查。
"""

from __future__ import annotations

import os
from typing import Any

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.common.enums import RET
from app.core.exceptions import CustomException
from app.modules.perf.contract.contract_schema import (
    ContractApproveSchema,
    ContractBatchSubmitSchema,
    ContractQueryParam,
    ContractRejectSchema,
    ContractSubmitSchema,
    ContractTargetInSchema,
    ContractTargetOpinionSchema,
    ContractTargetSaveSchema,
)
from app.modules.perf.contract.contract_service import ContractService
from tests.contract_real_identities import RealActors, RealIdentityUnavailable, opened_real_db

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要真实 PostgreSQL（26H2 真实部门与人员映射，事务结束后回滚）",
    ),
]


@pytest_asyncio.fixture(loop_scope="session")
async def real_db():
    try:
        async with opened_real_db(dept_name="总裁办", require_strategy=False) as (db, actors):
            yield db, actors
    except RealIdentityUnavailable as exc:
        pytest.skip(str(exc))


def _payload(detail: Any, *, weights: dict[int, str] | None = None, annual: dict[int, str] | None = None) -> list[dict[str, Any]]:
    return [
        {
            "id": target.id,
            "uuid": target.uuid,
            "source": target.source,
            "strategy_name": target.strategy_name,
            "index_name": target.index_name,
            "index_type": target.index_type,
            "measure_dimension": target.measure_dimension,
            "annual_target": (annual or {}).get(target.id, target.annual_target),
            "weight": (weights or {}).get(target.id, target.weight or ""),
            "strategy_level2_id": target.strategy_level2_id,
            "index_library_id": target.index_library_id,
        }
        for target in detail.targets
    ]


def _save_schema(actors: RealActors, rows: list[dict[str, Any]], contract_id: int | None = None) -> ContractTargetSaveSchema:
    return ContractTargetSaveSchema(
        contract_id=contract_id,
        dept_id=actors.dept_id,
        period_id=actors.period_id,
        targets=[ContractTargetInSchema(**row) for row in rows],
    )


async def _prepare(db: AsyncSession, actors: RealActors) -> Any:
    """两条业务指标，运营补齐团队管理指标，合计 100 后提交 EMT。"""
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    detail = await ContractService(head, db).save_targets(
        _save_schema(
            actors,
            [
                {"source": "manual", "index_name": "意见指标A", "index_type": "业务指标", "measure_dimension": "维度A", "annual_target": "100%", "weight": "60"},
                {"source": "manual", "index_name": "意见指标B", "index_type": "业务指标", "measure_dimension": "维度B", "annual_target": "90%", "weight": "40"},
            ],
        )
    )
    weights = {target.id: "0" for target in detail.targets if target.source == "strategy"}
    detail = await ContractService(head, db).save_targets(
        _save_schema(actors, _payload(detail, weights=weights), contract_id=detail.id)
    )
    rows = _payload(detail)
    rows.append({"source": "manual", "index_name": "团队指标", "index_type": "团队管理指标", "measure_dimension": "维度", "annual_target": "100%", "weight": "0"})
    await ContractService(actors.auth("president_office_ops"), db).save_targets(_save_schema(actors, rows, detail.id))
    submitted = await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))
    assert submitted.approval_status == "pending_emt" and submitted.weight_total == "100"
    return submitted


def _opinions(detail: Any, target_id: int) -> dict[str, Any]:
    row = next(target for target in detail.targets if target.id == target_id)
    return {field: getattr(row, field) for field in ("review_opinion", "emt_opinion", "coo_opinion", "ceo_opinion")}


async def test_approval_nodes_write_their_own_opinion(real_db) -> None:
    db, actors = real_db
    ops = actors.auth("president_office_ops")
    emt = actors.auth("emt")
    coo = actors.auth("coo")
    detail = await _prepare(db, actors)
    first, second = [target.id for target in detail.targets if target.index_name in {"意见指标A", "意见指标B"}]

    detail = await ContractService(emt, db).approve(
        ContractApproveSchema(contract_id=detail.id, opinions=[ContractTargetOpinionSchema(target_id=first, emt_opinion="EMT：同意，关注毛利率")])
    )
    assert detail.approval_status == "pending_review"
    assert _opinions(detail, first) == {"review_opinion": None, "emt_opinion": "EMT：同意，关注毛利率", "coo_opinion": None, "ceo_opinion": None}

    detail = await ContractService(ops, db).approve(
        ContractApproveSchema(contract_id=detail.id, opinions=[ContractTargetOpinionSchema(target_id=first, review_opinion="初审：营收口径再核对")])
    )
    assert detail.approval_status == "pending_review"
    detail = await ContractService(ops, db).approve(ContractApproveSchema(contract_id=detail.id))
    assert detail.approval_status == "pending_coo"
    detail = await ContractService(coo, db).approve(
        ContractApproveSchema(contract_id=detail.id, opinions=[ContractTargetOpinionSchema(target_id=first, coo_opinion="COO：目标值偏低")])
    )
    assert detail.approval_status == "ceo_approved"
    assert _opinions(detail, first) == {
        "review_opinion": "初审：营收口径再核对",
        "emt_opinion": "EMT：同意，关注毛利率",
        "coo_opinion": "COO：目标值偏低",
        "ceo_opinion": None,
    }
    assert _opinions(detail, second) == {"review_opinion": None, "emt_opinion": None, "coo_opinion": None, "ceo_opinion": None}


async def test_other_node_opinion_and_bad_payload_are_rejected(real_db) -> None:
    db, actors = real_db
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    emt = actors.auth("emt")
    detail = await _prepare(db, actors)
    first = next(target.id for target in detail.targets if target.source == "manual")

    with pytest.raises(CustomException) as forbidden:
        async with db.begin_nested():
            await ContractService(emt, db).approve(
                ContractApproveSchema(contract_id=detail.id, opinions=[ContractTargetOpinionSchema(target_id=first, review_opinion="EMT节点写运营列")])
            )
    assert forbidden.value.code == RET.FORBIDDEN.code
    db.expire_all()

    with pytest.raises(CustomException) as duplicated:
        async with db.begin_nested():
            await ContractService(emt, db).approve(
                ContractApproveSchema(
                    contract_id=detail.id,
                    opinions=[
                        ContractTargetOpinionSchema(target_id=first, emt_opinion="第一次"),
                        ContractTargetOpinionSchema(target_id=first, emt_opinion="第二次"),
                    ],
                )
            )
    assert duplicated.value.code == RET.PARAMERR.code
    db.expire_all()

    with pytest.raises(ValidationError):
        ContractTargetOpinionSchema(target_id=first, review_opinion="x" * 1001)

    unchanged = await ContractService(head, db).detail(detail.id)
    assert unchanged.approval_status == "pending_emt"
    assert _opinions(unchanged, first) == {"review_opinion": None, "emt_opinion": None, "coo_opinion": None, "ceo_opinion": None}

    detail = await ContractService(emt, db).approve(
        ContractApproveSchema(contract_id=detail.id, opinions=[ContractTargetOpinionSchema(target_id=first, emt_opinion="EMT：正常写入")])
    )
    assert detail.approval_status == "pending_review"
    assert next(target for target in detail.targets if target.id == first).emt_opinion == "EMT：正常写入"


async def test_opinions_survive_reject_and_resubmit(real_db) -> None:
    db, actors = real_db
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    ops = actors.auth("president_office_ops")
    emt = actors.auth("emt")
    detail = await _prepare(db, actors)
    first = next(target.id for target in detail.targets if target.source == "manual")

    detail = await ContractService(emt, db).approve(
        ContractApproveSchema(contract_id=detail.id, opinions=[ContractTargetOpinionSchema(target_id=first, emt_opinion="EMT第一轮：口径不清")])
    )
    rejected = await ContractService(ops, db).reject(ContractRejectSchema(contract_id=detail.id, comment="目标值不合理"))
    assert rejected.approval_status == "rejected" and rejected.reject_reason == "目标值不合理"
    assert next(target for target in rejected.targets if target.id == first).emt_opinion == "EMT第一轮：口径不清"

    # 驳回后可继续保存（原 409 缺陷）
    saved = await ContractService(head, db).save_targets(
        _save_schema(actors, _payload(rejected, annual={first: "110%"}), contract_id=detail.id)
    )
    assert saved.approval_status == "rejected"

    resubmitted = await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))
    assert resubmitted.approval_status == "pending_emt" and resubmitted.submit_count == 1
    assert next(target for target in resubmitted.targets if target.id == first).emt_opinion == "EMT第一轮：口径不清"

    second_round = await ContractService(emt, db).approve(
        ContractApproveSchema(contract_id=detail.id, opinions=[ContractTargetOpinionSchema(target_id=first, emt_opinion="EMT第二轮：口径已修正")])
    )
    assert second_round.approval_status == "pending_review"
    assert _opinions(second_round, first) == {
        "review_opinion": None,
        "emt_opinion": "EMT第二轮：口径已修正",
        "coo_opinion": None,
        "ceo_opinion": None,
    }


async def test_coo_rejection_returns_to_ops_without_party_b_resubmit(real_db) -> None:
    db, actors = real_db
    head = ContractService(actors.auth("dept_head", kind="dept", dept_id=actors.dept_id), db)
    ops = ContractService(actors.auth("president_office_ops"), db)
    coo = ContractService(actors.auth("coo"), db)
    detail = await _prepare(db, actors)
    approve = ContractApproveSchema(contract_id=detail.id)
    await ContractService(actors.auth("emt"), db).approve(approve)
    await ops.approve(approve)
    await ops.approve(approve)
    for attempt in (1, 2):
        returned = await coo.reject(ContractRejectSchema(contract_id=detail.id, comment="请运营复核"))
        assert returned.approval_status == "pending_review"
        assert returned.current_node == "coo_submit"
        assert returned.reject_reason == "请运营复核"
        sheet = await head.target_sheet(None, actors.dept_id, actors.period_id)
        assert not sheet.can_edit and not sheet.can_submit
        with pytest.raises(CustomException):
            await head.submit(ContractSubmitSchema(contract_id=detail.id))
        buffer = await ops.coo_buffer(1, 100, ContractQueryParam(dept_id=actors.dept_id))
        row = next(item for item in buffer.items if item.id == detail.id)
        assert row.current_node == "coo_submit" and row.reject_reason == "请运营复核"
        batch = await ops.batch_submit_coo(ContractBatchSubmitSchema(contract_ids=[detail.id]))
        assert batch.submitted == [detail.id]
        sent = await ops.detail(detail.id)
        assert [(record.node, record.round) for record in sent.approval_records[-2:]] == [
            ("coo", attempt), ("coo_submit", attempt + 1)
        ]
        assert sent.approval_status == "pending_coo"
        assert sent.reject_reason is None
        assert sent.submit_count == attempt
    assert (await coo.approve(approve)).approval_status == "ceo_approved"


async def test_repair_previous_coo_return_once(real_db, monkeypatch) -> None:
    from app.modules.perf.contract.workflow_adapter import ContractWorkflowAdapter
    from scripts.repair_contract_coo_return import restore

    db, actors = real_db
    ops = ContractService(actors.auth("president_office_ops"), db)
    coo = ContractService(actors.auth("coo"), db)
    detail = await _prepare(db, actors)
    approve = ContractApproveSchema(contract_id=detail.id)
    await ContractService(actors.auth("emt"), db).approve(approve)
    await ops.approve(approve)
    await ops.approve(approve)
    with monkeypatch.context() as patch:
        patch.setattr(ContractWorkflowAdapter, "direct_return_edges", frozenset())
        old = await coo.reject(ContractRejectSchema(contract_id=detail.id, comment="请运营复核"))
    assert old.approval_status == "rejected"
    assert await restore(ops, detail.id)
    assert (await ops.detail(detail.id)).approval_status == "rejected"
    assert await restore(ops, detail.id, apply=True)
    assert not await restore(ops, detail.id, apply=True)
    assert (await ops.detail(detail.id)).current_node == "coo_submit"
    assert (await ops.approve(approve)).approval_status == "pending_coo"


async def test_emt_rejection_still_returns_to_party_b(real_db) -> None:
    db, actors = real_db
    head = ContractService(actors.auth("dept_head", kind="dept", dept_id=actors.dept_id), db)
    detail = await _prepare(db, actors)
    returned = await ContractService(actors.auth("emt"), db).reject(
        ContractRejectSchema(contract_id=detail.id, comment="请乙方调整")
    )
    assert returned.approval_status == "rejected"
    assert (await head.submit(ContractSubmitSchema(contract_id=detail.id))).approval_status == "pending_emt"
