"""经营合约 P5.1 真实库验收：能力判定、权重、战略锁定、签约冻结与版本快照。

直接使用真实 dev/test PostgreSQL（`AI_INTEGRATION_PG=1`）：26H2 周期、真实部门与
人员映射。被考核人/分管EMT/运营/HRBP 使用真实角色持有人；COO/CEO/财务在本次事务内
临时绑定到需求指定的真实人员以跑通链路，**结束统一回滚**，不写入任何业务数据。
该临时绑定只用于功能回归，**不作为正式权限验收**；正式验收需先补齐对应角色持有人。
"""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, update

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.common.enums import RET
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import ApprovalInstanceModel, WorkflowTaskModel
from app.modules.perf.approval.workflow_notification import _publisher
from app.modules.perf.contract.contract_schema import (
    ContractApproveSchema,
    ContractEvaluationBatchLaunchSchema,
    ContractEvaluationLaunchSchema,
    ContractLegacyResetSchema,
    ContractPendingSignQueryParam,
    ContractQueryParam,
    ContractRemindBatchSchema,
    ContractRemindSchema,
    ContractSignInitiateBatchSchema,
    ContractSignInitiateSchema,
    ContractSignRejectSchema,
    ContractSignSchema,
    ContractSubmitSchema,
    ContractTargetAdjustmentSchema,
    ContractTargetInSchema,
    ContractTargetOpinionSchema,
    ContractTargetSaveSchema,
)
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.model import ContractModel, ContractTargetModel, ContractVersionModel
from app.modules.perf.contract.workflow_adapter import _sink_manual_targets
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.index.model import IndexChangeModel
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel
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
        async with opened_real_db() as (db, actors):
            yield db, actors
    except RealIdentityUnavailable as exc:
        pytest.skip(str(exc))


def _payload(detail: Any, *, annual_targets: dict[int, str] | None = None, weights: dict[int, str] | None = None) -> list[dict[str, Any]]:
    return [
        {
            "id": target.id,
            "uuid": target.uuid,
            "source": target.source,
            "strategy_name": target.strategy_name,
            "index_name": target.index_name,
            "index_type": target.index_type,
            "measure_dimension": target.measure_dimension,
            "annual_target": (annual_targets or {}).get(target.id, target.annual_target),
            "weight": (weights or {}).get(target.id, target.weight or ""),
            "strategy_level2_id": target.strategy_level2_id,
            "index_library_id": target.index_library_id,
        }
        for target in detail.targets
    ]


def _save(actors: RealActors, rows: list[dict[str, Any]], contract_id: int | None = None):
    return ContractTargetSaveSchema(
        contract_id=contract_id,
        dept_id=actors.dept_id,
        period_id=actors.period_id,
        targets=[ContractTargetInSchema(**row) for row in rows],
    )


async def test_capabilities_and_snapshot_freeze(real_db) -> None:
    db, actors = real_db
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    emt = actors.auth("emt")
    party_a = actors.auth("contract_party_a")
    ops = actors.auth("president_office_ops")
    coo = actors.auth("coo")

    # 1) 能力判定
    sheet = await ContractService(head, db).target_sheet(None, actors.dept_id, actors.period_id)
    assert sheet.contract is None and sheet.can_edit and sheet.can_submit
    emt_sheet = await ContractService(emt, db).target_sheet(None, actors.dept_id, actors.period_id)
    assert not emt_sheet.can_edit and not emt_sheet.can_submit
    # 运营有保存权限；只有同时是该部门乙方本人时才显示提交按钮（提交只认被考核人本人）
    ops_sheet = await ContractService(ops, db).target_sheet(None, actors.dept_id, actors.period_id)
    ops_is_party_b = ops_sheet.dept is not None and ops_sheet.dept.party_b_id == actors.users["president_office_ops"][0]
    assert ops_sheet.can_edit and ops_sheet.can_submit is ops_is_party_b

    finance_user = actors.users.get("finance")
    if finance_user and finance_user[0]:
        finance = actors.auth("finance")
        finance_sheet = await ContractService(finance, db).target_sheet(None, actors.dept_id, actors.period_id)
        assert finance_sheet.can_edit and not finance_sheet.can_submit
        assert finance_sheet.index_write_types == ["财务指标"]

    hrbp_user = actors.users.get("hrbp")
    if hrbp_user and hrbp_user[0]:
        hrbp = actors.auth("hrbp")
        hrbp_sheet = await ContractService(hrbp, db).target_sheet(None, actors.dept_id, actors.period_id)
        assert hrbp_sheet.can_edit and not hrbp_sheet.can_submit

    # 2) 首次保存：战略承接自动带入，手工 2 条
    detail = await ContractService(head, db).save_targets(
        _save(
            actors,
            [
                {"source": "manual", "index_name": "P51验收指标A", "index_type": "业务指标", "measure_dimension": "维度A", "annual_target": "100%", "weight": "70"},
                {"source": "manual", "index_name": "P51验收指标B", "index_type": "业务指标", "measure_dimension": "维度B", "annual_target": "90%", "weight": "30"},
            ],
        )
    )
    strategies = [target for target in detail.targets if target.source == "strategy"]
    assert len(strategies) == actors.strategy_count
    uuids = {target.id: target.uuid for target in detail.targets}

    # 3) 战略权重可填，重复保存不重复导入
    weights = {target.id: "0" for target in strategies}
    saved = await ContractService(head, db).save_targets(_save(actors, _payload(detail, weights=weights), contract_id=detail.id))
    assert saved.weight_total == "100"
    assert len([target for target in saved.targets if target.source == "strategy"]) == actors.strategy_count
    assert {target.id: target.uuid for target in saved.targets} == uuids

    # 4) 同一入参重复战略行 → 400
    duplicate = _payload(saved)
    duplicate.append({"source": "strategy", "strategy_level2_id": strategies[0].strategy_level2_id, "weight": "0"})
    with pytest.raises(CustomException) as duplicated:
        async with db.begin_nested():
            await ContractService(head, db).save_targets(_save(actors, duplicate, contract_id=detail.id))
    assert duplicated.value.code == RET.PARAMERR.code
    db.expire_all()

    # 5) 年度目标值为「—」不可提交
    detail = await ContractService(head, db).detail(detail.id)
    target_a = next(target.id for target in detail.targets if target.index_name == "P51验收指标A")
    target_b = next(target.id for target in detail.targets if target.index_name == "P51验收指标B")
    detail = await ContractService(head, db).save_targets(_save(actors, _payload(detail, annual_targets={target_a: "—"}), contract_id=detail.id))
    with pytest.raises(CustomException) as blocked:
        await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))
    assert blocked.value.code == RET.PARAMERR.code and "年度目标值" in blocked.value.msg
    db.expire_all()

    detail = await ContractService(head, db).detail(detail.id)
    detail = await ContractService(head, db).save_targets(_save(actors, _payload(detail, annual_targets={target_a: "100%"}), contract_id=detail.id))
    assert (await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))).approval_status == "pending_emt"

    # 待办筛选与按钮闸门：P2 任务先归属分管 EMT，未被考核人不应出现在“我的待办”中
    pending_todo = await ContractService(emt, db).pending_approval(1, 10, ContractQueryParam(todo=True))
    assert any(item.id == detail.id for item in pending_todo.items)
    head_todo = await ContractService(head, db).pending_approval(1, 10, ContractQueryParam(todo=True))
    assert all(item.id != detail.id for item in head_todo.items)
    emt_detail = await ContractService(emt, db).detail(detail.id)
    assert emt_detail.can_approve and not emt_detail.legacy_in_flight
    ops_detail = await ContractService(ops, db).detail(detail.id)
    assert not ops_detail.can_approve
    head_detail = await ContractService(head, db).detail(detail.id)
    assert not head_detail.can_approve
    legacy_page = await ContractService(ops, db).pending_approval(1, 10, ContractQueryParam(legacy_only=True))
    assert all(item.id != detail.id for item in legacy_page.items)

    # 分管 EMT 通过 → 进入总裁办运营初审节点
    emt_approved = await ContractService(emt, db).approve(ContractApproveSchema(contract_id=detail.id))
    assert emt_approved.approval_status == "pending_review"
    db.expire_all()
    ops_detail = await ContractService(ops, db).detail(detail.id)
    assert ops_detail.can_approve

    # 6) 初审：战略指标不可调整；手工权重 +5/-5 后仍为 100
    strategy_id = strategies[0].id
    with pytest.raises(CustomException) as locked:
        async with db.begin_nested():
            await ContractService(ops, db).approve(
                ContractApproveSchema(
                    contract_id=detail.id,
                    adjustments=[ContractTargetAdjustmentSchema(target_id=strategy_id, weight_delta="1")],
                )
            )
    assert locked.value.code == RET.PARAMERR.code and "战略指标" in locked.value.msg
    db.expire_all()

    reviewed = await ContractService(ops, db).approve(
        ContractApproveSchema(
            contract_id=detail.id,
            adjustments=[
                ContractTargetAdjustmentSchema(target_id=target_a, weight_delta="5"),
                ContractTargetAdjustmentSchema(target_id=target_b, weight_delta="-5"),
            ],
            opinions=[ContractTargetOpinionSchema(target_id=target_a, review_opinion="初审：口径已确认")],
        )
    )
    assert reviewed.approval_status == "pending_review" and reviewed.weight_total == "100"
    review_record = next(record for record in reviewed.approval_records if record.node == "review" and record.action == "approve")
    assert review_record.opinions and review_record.opinions[0]["value"] == "初审：口径已确认"

    # 7) 运营提交 COO → COO 终审 → 运营发起签约 → 双签 → 冻结
    for approver, expected in ((ops, "pending_coo"), (coo, "ceo_approved")):
        reviewed = await ContractService(approver, db).approve(ContractApproveSchema(contract_id=detail.id))
        assert reviewed.approval_status == expected
    assert reviewed.sign_status == "unsigned" and reviewed.version_no == 0
    reviewed = await ContractService(ops, db).initiate_sign(ContractSignInitiateSchema(contract_id=detail.id))
    assert reviewed.sign_status == "sign_initiated" and reviewed.version_no == 0

    # 审批通过后手工指标沉淀为待确认指标库候选；战略指标不沉淀，按目标 uuid 幂等
    candidates = (
        (
            await db.execute(
                select(IndexChangeModel).where(
                    IndexChangeModel.request_id.like(f"contract:{detail.id}:target:%"),
                    IndexChangeModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        )
        .scalars()
        .all()
    )
    assert {row.index_name for row in candidates} == {"P51验收指标A", "P51验收指标B"}
    assert all(row.is_pending_inclusion and row.status == "pending" for row in candidates)
    assert {row.after_data["sourceType"] for row in candidates} == {"contract"}
    assert {row.after_data["sourceContractId"] for row in candidates} == {detail.id}

    # 幂等：流程重放/重复终态回调再次沉淀，不会重复生成候选（同一事务内不额外提交）
    await _sink_manual_targets(db, await db.get(ContractModel, detail.id))
    assert (
        await db.scalar(
            select(func.count())
            .select_from(IndexChangeModel)
            .where(IndexChangeModel.request_id.like(f"contract:{detail.id}:target:%"))
        )
    ) == 2

    # 待签列表按签约人过滤，签署方由服务端判定（角色 + 签约人）
    head_sign_todo = await ContractService(head, db).pending_sign(1, 10, ContractPendingSignQueryParam(mine=True))
    head_sign_row = next(item for item in head_sign_todo.items if item.id == detail.id)
    assert head_sign_row.can_sign and head_sign_row.sign_party == "b"
    party_a_sign_todo = await ContractService(party_a, db).pending_sign(1, 10, ContractPendingSignQueryParam(mine=True))
    assert all(item.id != detail.id for item in party_a_sign_todo.items)

    assert (await ContractService(head, db).sign(ContractSignSchema(contract_id=detail.id, party="b"))).sign_status == "party_b_signed"
    party_a_row = (await ContractService(party_a, db).pending_sign(1, 10, ContractPendingSignQueryParam(mine=True))).items
    assert next(item for item in party_a_row if item.id == detail.id).sign_party == "a"
    signed = await ContractService(party_a, db).sign(ContractSignSchema(contract_id=detail.id, party="a"))
    assert signed.sign_status == "both_signed" and signed.version_no == 1
    assert [(record.party, record.operator_name) for record in signed.sign_records] == [
        ("b", actors.users["dept_head"][1]),
        ("a", actors.users["contract_party_a"][1]),
    ]
    assert signed.sign_records[1].version_no == 1

    # 审批由 P2 流程实例驱动：实例走到 approved，四个审批节点各有一条通过任务
    instance = (
        (
            await db.execute(
                select(ApprovalInstanceModel).where(
                    ApprovalInstanceModel.biz_type == "contract",
                    ApprovalInstanceModel.biz_id == detail.id,
                )
            )
        )
        .scalars()
        .first()
    )
    assert instance is not None and instance.status == "approved" and instance.round == 1
    tasks = (await db.execute(select(WorkflowTaskModel).where(WorkflowTaskModel.instance_id == instance.id))).scalars().all()
    approved_nodes = {task.node_id for task in tasks if task.status == "approved"}
    assert len(approved_nodes) == 4

    versions = await ContractService(head, db).versions(detail.id)
    snapshot = await ContractService(head, db).signed_snapshot(dept_id=actors.dept_id, period_id=actors.period_id, period_code=None)
    assert [version.version_no for version in versions] == [1]
    assert versions[0].version_type == "signed" and versions[0].operator_name
    assert versions[0].snapshot_origin == "signing"
    assert snapshot.version_no == 1 and snapshot.snapshot_origin == "signing"
    assert {target.uuid for target in snapshot.targets} == {target.uuid for target in signed.targets}
    assert {target.id for target in snapshot.targets} == {target.id for target in signed.targets}
    assert next(target.review_opinion for target in snapshot.targets if target.id == target_a) == "初审：口径已确认"

    # 8) 冻结后篡改实时行，自评取数仍读快照
    frozen_name = next(target.index_name for target in snapshot.targets if target.id == target_a)
    await db.execute(update(ContractTargetModel).where(ContractTargetModel.id == target_a).values(index_name="被篡改"))
    await db.flush()
    frozen = await ContractService(head, db).signed_snapshot(dept_id=actors.dept_id, period_id=actors.period_id, period_code=None)
    assert next(target.index_name for target in frozen.targets if target.id == target_a) == frozen_name

    # 自评模块同样读冻结快照：实时行被篡改不影响取数
    from app.modules.perf.review.service import ReviewService

    self_eval = await ReviewService(head, db).list_self_eval(period_code="26H2", dept_id=actors.dept_id)
    self_eval_items = {item.contract_target_id: item for group in self_eval.groups for item in group.items}
    assert self_eval_items[target_a].index_name == frozen_name

    # 8.1) 追加 V2 后，版本差异由服务端从相邻快照生成（V1 无前序版本差异为空）
    assert versions[0].diff is None
    contract_row = await db.get(ContractModel, detail.id)
    target_row = await db.get(ContractTargetModel, target_b)
    target_row.index_name = "P51验收指标B-调整版"
    await db.flush()
    await ContractService(party_a, db)._freeze_contract_version(
        contract_row, version_type="amended", reason="P5.3 验收追加 V2"
    )
    versions_with_diff = await ContractService(head, db).versions(detail.id)
    assert [version.version_no for version in versions_with_diff] == [2, 1]
    assert versions_with_diff[0].diff is not None and versions_with_diff[1].diff is None
    changed_targets = versions_with_diff[0].diff["targetsUpdated"]
    assert changed_targets and changed_targets[0]["changes"][0]["name"] == "index_name"

    # 9) 历史签约合约版本补齐（删除版本行模拟上线前存量签约）
    await db.execute(delete(ContractVersionModel).where(ContractVersionModel.contract_id == detail.id))
    await db.execute(update(ContractModel).where(ContractModel.id == detail.id).values(version_no=0))
    await db.flush()
    db.expire_all()
    fallback = await ContractService(head, db).signed_snapshot(dept_id=actors.dept_id, period_id=actors.period_id, period_code=None)
    assert fallback.version_no == 0 and fallback.snapshot_origin == "live"
    assert await ContractService(head, db).backfill_signed_versions(dry_run=True) == 1
    await ContractService(head, db).backfill_signed_versions(dry_run=False)
    rebuilt = await ContractService(head, db).versions(detail.id)
    assert [version.version_no for version in rebuilt] == [1]
    assert rebuilt[0].snapshot_origin == "backfill"
    rebuilt_snapshot = await ContractService(head, db).signed_snapshot(dept_id=actors.dept_id, period_id=actors.period_id, period_code=None)
    assert rebuilt_snapshot.version_no == 1 and rebuilt_snapshot.snapshot_origin == "backfill"
    assert {target.uuid for target in rebuilt_snapshot.targets} == {target.uuid for target in signed.targets}

    # 10) 财务/人力BP 不能提交
    for key in ("finance", "hrbp"):
        user = actors.users.get(key)
        if not user or not user[0]:
            continue
        with pytest.raises(CustomException) as forbidden:
            await ContractService(actors.auth(key), db).submit(ContractSubmitSchema(contract_id=detail.id))
        assert forbidden.value.code == RET.FORBIDDEN.code


async def test_sign_rejection_returns_to_approval(real_db) -> None:
    """运营发起签约 → 甲方拒签 → 运营修改 → 重走审批 → 重新发起 → 双签（事务回滚，不留痕）。"""
    db, actors = real_db
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    emt = actors.auth("emt")
    party_a = actors.auth("contract_party_a")
    ops = actors.auth("president_office_ops")
    coo = actors.auth("coo")
    # 已确认的审批链：分管EMT → 总裁办运营 → 运营提交COO → COO
    chain = (emt, ops, ops, coo)

    detail = await ContractService(head, db).save_targets(
        _save(
            actors,
            [
                {
                    "source": "manual",
                    "index_name": "拒签回归指标",
                    "index_type": "业务指标",
                    "measure_dimension": "维度",
                    "annual_target": "100%",
                    "weight": "100",
                }
            ],
        )
    )
    weights = {target.id: ("100" if target.source == "manual" else "0") for target in detail.targets}
    detail = await ContractService(head, db).save_targets(_save(actors, _payload(detail, weights=weights), contract_id=detail.id))
    detail = await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))
    for approver in chain:
        detail = await ContractService(approver, db).approve(ContractApproveSchema(contract_id=detail.id))
    assert detail.approval_status == "ceo_approved" and detail.sign_status == "unsigned"

    # 审批通过后不会自动进入待签，由运营显式发起
    detail = await ContractService(ops, db).initiate_sign(ContractSignInitiateSchema(contract_id=detail.id))
    assert detail.sign_status == "sign_initiated"
    detail = await ContractService(head, db).sign(ContractSignSchema(contract_id=detail.id, party="b"))
    assert detail.sign_status == "party_b_signed"

    rejected = await ContractService(party_a, db).reject_sign(
        ContractSignRejectSchema(contract_id=detail.id, party="a", reason="目标口径需调整")
    )
    assert rejected.approval_status == "rejected" and rejected.sign_status == "sign_rejected"
    assert rejected.party_b_signed_time is None and rejected.reject_reason == "甲方拒签：目标口径需调整"
    assert rejected.sign_records == []

    # 运营修改目标后由乙方重新提交，开启新一轮审批
    manual_id = next(target.id for target in rejected.targets if target.source == "manual")
    await ContractService(ops, db).save_targets(
        _save(actors, _payload(rejected, weights=weights, annual_targets={manual_id: "120%"}), contract_id=detail.id)
    )
    detail = await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))
    assert detail.approval_status == "pending_emt" and detail.sign_status == "unsigned"
    for approver in chain:
        detail = await ContractService(approver, db).approve(ContractApproveSchema(contract_id=detail.id))
    assert detail.approval_status == "ceo_approved" and detail.sign_status == "unsigned"

    await ContractService(ops, db).initiate_sign(ContractSignInitiateSchema(contract_id=detail.id))
    await ContractService(head, db).sign(ContractSignSchema(contract_id=detail.id, party="b"))
    signed = await ContractService(party_a, db).sign(ContractSignSchema(contract_id=detail.id, party="a"))
    assert signed.sign_status == "both_signed" and signed.version_no == 1
    assert [(record.party, record.action) for record in signed.sign_records] == [("b", "sign_b"), ("a", "sign_a")]


async def test_sign_initiate_batch_by_filter() -> None:
    """一键发起签约：按筛选范围批量推进待发起合约，单份失败不影响其他合约。"""
    async with opened_real_db(dept_name="AI创新中心") as (db, actors):
        head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
        ops = actors.auth("president_office_ops")
        used = select(ContractModel.dept_id).where(ContractModel.period_id == actors.period_id)
        free_depts = (
            await db.scalars(
                select(PeriodOrgMappingModel.dept_id)
                .where(
                    PeriodOrgMappingModel.period_id == actors.period_id,
                    PeriodOrgMappingModel.dept_id.not_in(used),
                )
                .order_by(PeriodOrgMappingModel.dept_id)
                .limit(2)
            )
        ).all()
        assert len(free_depts) == 2
        ok_dept_id, bad_dept_id = free_depts

        ok = ContractModel(
            period_id=actors.period_id,
            dept_id=ok_dept_id,
            dept_name="一键发起签约部门",
            approval_status="ceo_approved",
            sign_status="unsigned",
            submit_count=1,
            party_a_id=actors.users["contract_party_a"][0],
            party_a_name=actors.users["contract_party_a"][1],
            party_b_id=actors.users["dept_head"][0],
            party_b_name=actors.users["dept_head"][1],
        )
        db.add(ok)
        await db.flush()
        db.add(
            ContractTargetModel(
                contract_id=ok.id,
                seq=1,
                source="manual",
                index_name="一键发起签约指标",
                index_type="业务指标",
                measure_dimension="维度",
                annual_target="100%",
                weight=Decimal("100"),
            )
        )
        # 缺签约方的待发起合约：验证单份失败不影响其他合约
        bad = ContractModel(
            period_id=actors.period_id,
            dept_id=bad_dept_id,
            dept_name="一键发起异常合约",
            approval_status="ceo_approved",
            sign_status="unsigned",
            submit_count=1,
        )
        db.add(bad)
        await db.flush()

        # 仅总裁办运营/管理员可一键发起
        with pytest.raises(CustomException) as forbidden:
            await ContractService(head, db).initiate_sign_batch(
                ContractSignInitiateBatchSchema(period_id=actors.period_id)
            )
        assert forbidden.value.code == RET.FORBIDDEN.code

        # 筛选不匹配：不发起
        empty = await ContractService(ops, db).initiate_sign_batch(
            ContractSignInitiateBatchSchema(period_id=actors.period_id, dept_id=99999999)
        )
        assert empty.initiated == [] and empty.failed == []
        assert (await ContractService(ops, db).detail(ok.id)).sign_status == "unsigned"

        result = await ContractService(ops, db).initiate_sign_batch(
            ContractSignInitiateBatchSchema(period_id=actors.period_id)
        )
        assert ok.id in result.initiated
        assert any(item["contract_id"] == bad.id for item in result.failed)
        assert (await ContractService(ops, db).detail(ok.id)).sign_status == "sign_initiated"

        # 已发起的合约不会被重复处理
        again = await ContractService(ops, db).initiate_sign_batch(
            ContractSignInitiateBatchSchema(period_id=actors.period_id)
        )
        assert ok.id not in again.initiated


async def test_publish_rejects_unconfirmed_contract_chain(real_db) -> None:
    """未经确认的审批链只能存草稿：发布前业务校验器必须阻断（P2 通用引擎 + 业务钩子）。"""
    db, actors = real_db
    from uuid import uuid4

    from app.modules.perf.approval.workflow_schema import (
        WorkflowDefinitionCreateSchema,
        WorkflowHandlerRuleSchema,
    )
    from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
    from app.modules.perf.contract.workflow import contract_workflow_document

    document = contract_workflow_document()
    tampered = document.model_copy(
        update={"nodes": [node.model_copy(update={"handler": WorkflowHandlerRuleSchema(mode="ROLE", role_codes=["coo"])}) if node.key == "emt_review" else node for node in document.nodes]}
    )
    service = WorkflowDefinitionService(actors.auth("dept_head", kind="dept", dept_id=actors.dept_id), db)
    detail = await service.create(
        WorkflowDefinitionCreateSchema(
            code=f"contract_bad_{uuid4().hex[:8]}",
            name="未确认审批链",
            biz_type="contract",
            definition_json=tampered,
        )
    )
    draft = next(version for version in detail.versions if version.status == "draft")
    with pytest.raises(CustomException) as blocked:
        await service.publish(draft.id)
    assert blocked.value.code == RET.PARAMERR.code
    assert "禁止发布" in blocked.value.msg


async def test_legacy_in_flight_reset_is_audited_not_tampered(real_db) -> None:
    """接入 P2 前的在途合约只能由运营/管理员退回草稿，不得补造审批记录或绕过引擎改状态。"""
    db, actors = real_db
    contract = ContractModel(
        period_id=actors.period_id,
        dept_id=actors.dept_id,
        dept_name="历史在途部门",
        approval_status="pending_emt",
        submit_count=0,
        emt_id=actors.users["emt"][0],
        emt_name=actors.users["emt"][1],
        party_a_id=actors.users["contract_party_a"][0],
        party_a_name=actors.users["contract_party_a"][1],
        party_b_id=actors.users["dept_head"][0],
        party_b_name=actors.users["dept_head"][1],
    )
    db.add(contract)
    await db.flush()
    reset = ContractLegacyResetSchema(contract_id=contract.id, reason="上线前存量数据，退回重新走公共流程")

    # 历史在途标记与重置能力由服务端判定：运营可重置，业务被考核人只读
    ops_legacy = await ContractService(actors.auth("president_office_ops"), db).detail(contract.id)
    assert ops_legacy.legacy_in_flight and ops_legacy.can_reset_legacy
    head_legacy = await ContractService(actors.auth("dept_head", kind="dept", dept_id=actors.dept_id), db).detail(contract.id)
    assert head_legacy.legacy_in_flight and not head_legacy.can_reset_legacy
    legacy_page = await ContractService(actors.auth("president_office_ops"), db).pending_approval(
        1, 10, ContractQueryParam(legacy_only=True)
    )
    assert any(item.id == contract.id for item in legacy_page.items)

    # 业务身份不得重置
    with pytest.raises(CustomException) as forbidden:
        await ContractService(actors.auth("dept_head", kind="dept", dept_id=actors.dept_id), db).reset_legacy_in_flight(reset)
    assert forbidden.value.code == RET.FORBIDDEN.code

    # 已有进行中的 P2 实例时禁止重置，必须走正常审批/撤回
    instance = ApprovalInstanceModel(
        biz_type="contract",
        biz_id=contract.id,
        status="pending",
        active_key=f"contract:{contract.id}",
        round=1,
    )
    db.add(instance)
    await db.flush()
    with pytest.raises(CustomException) as conflict:
        await ContractService(actors.auth("president_office_ops"), db).reset_legacy_in_flight(reset)
    assert conflict.value.code == RET.CONFLICT.code

    # 无实例的存量数据：运营退回草稿，轮次 +1，只写兼容时间轴
    await db.execute(
        delete(ApprovalInstanceModel).where(
            ApprovalInstanceModel.biz_type == "contract",
            ApprovalInstanceModel.biz_id == contract.id,
        )
    )
    await db.flush()
    detail = await ContractService(actors.auth("president_office_ops"), db).reset_legacy_in_flight(reset)
    assert detail.approval_status == "draft"
    assert detail.submit_count == 1
    assert contract.reject_reason is None
    records = [record for record in detail.approval_records if record.action == "legacy_reset"]
    assert len(records) == 1 and records[0].node == "system"
    assert not [record for record in detail.approval_records if record.action in {"approve", "reject"}]


async def test_section_submit_marks_ready_for_party_b(real_db) -> None:
    """财务/人力BP 提交本人负责的部分：打完成标记给乙方看，再次保存即撤回。

    段位提交只推进「编制完成」、不进审批流；乙方本人才有「提交审批」按钮。
    """
    db, actors = real_db
    finance_user = actors.users.get("finance")
    hrbp_user = actors.users.get("hrbp")
    if not (finance_user and finance_user[0] and hrbp_user and hrbp_user[0]):
        pytest.skip("真实库缺少财务 / 人力BP 角色持有人")

    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    finance = actors.auth("finance")
    hrbp = actors.auth("hrbp")
    detail = await ContractService(head, db).save_targets(
        _save(
            actors,
            [
                {"source": "manual", "index_name": "段位验收-业务", "index_type": "业务指标", "annual_target": "100%", "weight": "60"},
                {"source": "manual", "index_name": "段位验收-财务", "index_type": "财务指标", "annual_target": "1.8 亿元", "weight": "40"},
                {"source": "manual", "index_name": "段位验收-团队", "index_type": "团队管理指标", "annual_target": "2 次", "weight": "0"},
            ],
        )
    )

    # 1) 财务能「提交本人部分」，但拿不到「提交审批」
    sheet = await ContractService(finance, db).target_sheet(detail.id, None, None)
    assert sheet.can_edit and not sheet.can_submit and sheet.can_submit_section
    assert sheet.section_ready == {"strategy": False, "finance": False, "hrbp": False}
    submitted = await ContractService(finance, db).submit_section(_save(actors, _payload(detail), contract_id=detail.id))
    assert submitted.section_ready["finance"] is True and submitted.section_ready["hrbp"] is False
    assert submitted.can_submit_section

    # 1b) 乙方收到站内通知：Outbox 投递后出现在通知中心，可直接回目标制定页
    await _publisher.publish_pending(db)
    notices = [
        item for item in (await InboxService(head, db).approval_notifications()).items
        if item.biz_type == "contract_section"
    ]
    assert notices and notices[0].node_name == "财务指标"
    assert (notices[0].dept_id, notices[0].period_id) == (actors.dept_id, actors.period_id)
    assert (await InboxService(head, db).approval_notifications()).unread >= 1

    # 2) 乙方看到「财务已完成」，自己仍是唯一的提交审批人
    head_sheet = await ContractService(head, db).target_sheet(detail.id, None, None)
    assert head_sheet.can_submit and not head_sheet.can_submit_section
    assert head_sheet.section_ready["finance"] is True

    # 3) 财务再次保存草稿 = 撤回完成标记，回到编制中
    db.expire_all()
    await ContractService(finance, db).save_targets(_save(actors, _payload(detail), contract_id=detail.id))
    reverted = await ContractService(head, db).target_sheet(detail.id, None, None)
    assert reverted.section_ready["finance"] is False

    # 4) 人力BP 只动自己的段；乙方没有段，走段位提交被拒
    hrbp_submitted = await ContractService(hrbp, db).submit_section(_save(actors, _payload(detail), contract_id=detail.id))
    assert hrbp_submitted.section_ready["hrbp"] is True and hrbp_submitted.section_ready["finance"] is False
    with pytest.raises(CustomException) as rejected:
        await ContractService(head, db).submit_section(_save(actors, _payload(detail), contract_id=detail.id))
    assert rejected.value.code == RET.FORBIDDEN.code


async def test_launch_evaluation_unlocks_and_notifies(real_db) -> None:
    """发起考核：运营/管理员标记发起时间并通知乙方；重复发起 409；批量按周期扫描。"""
    db, actors = real_db
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    ops = actors.auth("president_office_ops")
    detail = await ContractService(head, db).save_targets(
        _save(
            actors,
            [{"source": "manual", "index_name": "发起考核-业务", "index_type": "业务指标", "annual_target": "100%", "weight": "100"}],
        )
    )
    contract = await db.get(ContractModel, detail.id)
    contract.sign_status = "both_signed"
    await db.flush()
    assert (await ContractService(head, db).detail(detail.id)).evaluation_launched_at is None

    # 1) 只有运营 / 管理员能发起
    with pytest.raises(CustomException) as denied:
        async with db.begin_nested():
            await ContractService(head, db).launch_evaluation(
                ContractEvaluationLaunchSchema(contract_id=detail.id)
            )
    assert denied.value.code == RET.FORBIDDEN.code

    # 2) 发起成功 → 记录发起时间；重复发起 409
    launched = await ContractService(ops, db).launch_evaluation(
        ContractEvaluationLaunchSchema(contract_id=detail.id)
    )
    assert launched.evaluation_launched_at is not None
    with pytest.raises(CustomException) as duplicated:
        async with db.begin_nested():
            await ContractService(ops, db).launch_evaluation(
                ContractEvaluationLaunchSchema(contract_id=detail.id)
            )
    assert duplicated.value.code == RET.CONFLICT.code

    # 3) 自评人（乙方）收到「考核已发起」站内通知
    await _publisher.publish_pending(db)
    notices = [
        item for item in (await InboxService(head, db).approval_notifications()).items
        if item.biz_type == "contract_evaluation"
    ]
    assert notices and notices[0].biz_id == detail.id

    # 4) 批量：预览与执行都跳过已发起的部门，不会重复发起
    preview = await ContractService(ops, db).launch_evaluation_batch(
        ContractEvaluationBatchLaunchSchema(period_id=actors.period_id, dept_id=actors.dept_id, dry_run=True)
    )
    assert preview.dry_run and preview.count == 0
    empty = await ContractService(ops, db).launch_evaluation_batch(
        ContractEvaluationBatchLaunchSchema(period_id=actors.period_id, dept_id=actors.dept_id)
    )
    assert empty.count == 0 and empty.dept_names == []


async def test_remind_targets_current_holder(real_db) -> None:
    """飞书催办（模拟）：解析当前卡点责任人并落审计；已签约归档无需催办。"""
    db, actors = real_db
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    ops = actors.auth("president_office_ops")
    detail = await ContractService(head, db).save_targets(
        _save(
            actors,
            [{"source": "manual", "index_name": "催办验收-业务", "index_type": "业务指标", "annual_target": "100%", "weight": "100"}],
        )
    )

    # 草稿卡在乙方：责任人标签带角色
    result = await ContractService(ops, db).remind(ContractRemindSchema(contract_id=detail.id))
    assert result.count == 1 and result.targets and "(乙方)" in result.targets[0]

    # 卡在分管 EMT：按合约快照姓名解析
    contract = await db.get(ContractModel, detail.id)
    contract.approval_status = "pending_emt"
    await db.flush()
    emt = await ContractService(ops, db).remind(ContractRemindSchema(contract_id=detail.id))
    assert emt.targets and "(分管EMT)" in emt.targets[0]

    # 批量催办只扫未完成签约的合约
    batch = await ContractService(ops, db).remind_batch(
        ContractRemindBatchSchema(period_id=actors.period_id, dept_id=actors.dept_id)
    )
    assert batch.count >= 1 and batch.targets

    # 已签约归档无需催办
    contract.sign_status = "both_signed"
    await db.flush()
    with pytest.raises(CustomException) as done:
        async with db.begin_nested():
            await ContractService(ops, db).remind(ContractRemindSchema(contract_id=detail.id))
    assert done.value.code == RET.CONFLICT.code
