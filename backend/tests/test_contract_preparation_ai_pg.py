"""经营合约「编制 → 审批 → 签约 → 发起考核」完整链路，以 AI创新中心 为例。

真实库验收（`AI_INTEGRATION_PG=1`）：26H2 周期、AI创新中心（dept 22）的真实
被考核人 / 分管EMT / 签约甲方 / 人力BP / 财务 / 战略管理持有人，不使用 super 代批，
不新建账号。写入都发生在单个事务内，用例结束统一回滚；完整链路用例先在事务内清空
该部门本期合约，模拟从零编制，回滚后真实数据原样保留。

运行：
  cd backend
  AI_INTEGRATION_PG=1 ENVIRONMENT=dev CAPTCHA_ENABLE=false \\
    .venv/bin/python -m pytest tests/test_contract_preparation_ai_pg.py -q
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.common.enums import RET
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import ApprovalInstanceModel
from app.modules.perf.approval.workflow_notification import _publisher
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.contract.contract_schema import (
    ContractApproveSchema,
    ContractEvaluationBatchLaunchSchema,
    ContractEvaluationLaunchSchema,
    ContractRejectSchema,
    ContractSignInitiateSchema,
    ContractSignSchema,
    ContractSubmitSchema,
    ContractTargetInSchema,
    ContractTargetSaveSchema,
)
from app.modules.perf.contract.contract_service import IN_APPROVAL_STATUSES, ContractService
from app.modules.perf.contract.model import ContractApprovalModel, ContractModel, ContractTargetModel
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.strategy_service import contract_strategy_rows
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

# 用户指定用 AI创新部（库里登记名为 AI创新中心）做编制链路样例
AI_DEPT = "AI创新中心"
SECTION_KEYS = {"strategy", "finance", "hrbp"}


@pytest_asyncio.fixture(loop_scope="session")
async def ai_db():
    try:
        async with opened_real_db(dept_name=AI_DEPT) as (db, actors):
            yield db, actors
    except RealIdentityUnavailable as exc:
        pytest.skip(str(exc))


def _payload(
    detail: Any,
    *,
    annual_targets: dict[int, str] | None = None,
    weights: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    """把详情里的目标行还原成保存入参（整表回传，未改动的行原样带回）。"""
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


def _save(actors: RealActors, rows: list[dict[str, Any]], contract_id: int | None = None) -> ContractTargetSaveSchema:
    return ContractTargetSaveSchema(
        contract_id=contract_id,
        dept_id=actors.dept_id,
        period_id=actors.period_id,
        targets=[ContractTargetInSchema(**row) for row in rows],
    )


def _manual(index_name: str, index_type: str, target: str, weight: str) -> dict[str, Any]:
    return {
        "source": "manual",
        "index_name": index_name,
        "index_type": index_type,
        "measure_dimension": f"{index_name}的衡量口径",
        "annual_target": target,
        "weight": weight,
    }


async def _find_contract(db, actors: RealActors) -> ContractModel | None:
    return await db.scalar(
        select(ContractModel).where(
            ContractModel.dept_id == actors.dept_id,
            ContractModel.period_id == actors.period_id,
            ContractModel.is_deleted.is_(False),  # noqa: E712
        )
    )


async def test_ai_dept_real_contract_snapshot(ai_db) -> None:
    """真实数据校验：AI创新中心 26H2 合约的责任人、战略承接、权重与审批流水。"""
    db, actors = ai_db
    contract = await _find_contract(db, actors)
    if contract is None:
        pytest.skip(f"{AI_DEPT} 26H2 尚无合约，跳过真实数据校验")

    # 1) 责任人快照与 26H2 人员映射一致
    assert contract.dept_name == AI_DEPT
    assert contract.party_b_id == actors.users["dept_head"][0]
    assert contract.emt_id == actors.users["emt"][0]
    assert contract.party_a_id == actors.users["contract_party_a"][0]
    assert contract.owner_name == actors.users["dept_head"][1]

    # 2) 战略目标行都能追溯回部门当前有效的二级战略，且没有重复承接
    targets = (
        (
            await db.execute(
                select(ContractTargetModel)
                .where(
                    ContractTargetModel.contract_id == contract.id,
                    ContractTargetModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(ContractTargetModel.seq, ContractTargetModel.id)
            )
        )
        .scalars()
        .all()
    )
    assert targets, "真实合约必须至少有一条目标"
    strategy_ids = [target.strategy_level2_id for target in targets if target.source == "strategy"]
    assert strategy_ids and len(strategy_ids) == len(set(strategy_ids))
    period = await db.get(PeriodModel, actors.period_id)
    expected_strategy = {
        str(row[0].id)
        for row in (
            await db.execute(
                contract_strategy_rows(
                    actors.dept_id,
                    contract.dept_name,
                    period.start_date.year if period and period.start_date else None,
                )
            )
        ).all()
    }
    assert set(strategy_ids) <= expected_strategy

    # 3) 已进入审批/签约的合约必须权重齐备且合计 100（G6 不变式）
    if contract.approval_status not in {"draft", "rejected"}:
        assert all(target.weight is not None for target in targets)
        assert sum(Decimal(str(target.weight)) for target in targets) == Decimal("100")

    # 4) 审批流水与提交轮次对得上
    records = (
        (
            await db.execute(
                select(ContractApprovalModel)
                .where(
                    ContractApprovalModel.contract_id == contract.id,
                    ContractApprovalModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(ContractApprovalModel.operated_time, ContractApprovalModel.id)
            )
        )
        .scalars()
        .all()
    )
    if contract.approval_status != "draft":
        assert any(record.node == "submit" for record in records)
        assert sum(1 for record in records if record.action in {"submit", "resubmit"}) == contract.submit_count + 1

    # 5) 乙方 / 分管EMT / 运营三种真实身份都能读详情，按钮能力由状态与服务端判定
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    emt = actors.auth("emt")
    ops = actors.auth("president_office_ops")
    head_detail = await ContractService(head, db).detail(contract.id)
    assert head_detail.id == contract.id and len(head_detail.targets) == len(targets)
    emt_detail = await ContractService(emt, db).detail(contract.id)
    pending_instance = await db.scalar(
        select(ApprovalInstanceModel.id).where(
            ApprovalInstanceModel.biz_type == "contract",
            ApprovalInstanceModel.biz_id == contract.id,
            ApprovalInstanceModel.status == "pending",
            ApprovalInstanceModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    # 没有 P2 实例的在途合约只能由运营退回重走流程，不能直接审批
    assert emt_detail.legacy_in_flight is (
        contract.approval_status in IN_APPROVAL_STATUSES and pending_instance is None
    )
    assert (await ContractService(ops, db).detail(contract.id)).id == contract.id

    # 6) 目标制定页投影三段完成标记；乙方本人没有「提交本人部分」按钮
    sheet = await ContractService(head, db).target_sheet(contract.id, None, None)
    editable = contract.approval_status in {"draft", "rejected"}
    assert sheet.can_edit is editable
    if not editable:
        assert not sheet.can_submit
    assert set(sheet.section_ready) == SECTION_KEYS
    assert sheet.section_ready == {
        "strategy": bool(contract.strategy_ready),
        "finance": bool(contract.finance_ready),
        "hrbp": bool(contract.hrbp_ready),
    }
    assert not sheet.can_submit_section


async def test_ai_dept_full_preparation_chain(ai_db) -> None:
    """从零编制到双签：乙方录入 → 财务/人力BP/战略管理各自提交 → 驳回重提 → 四级审批 → 双签 → 发起考核。"""
    db, actors = ai_db
    for key in ("finance", "hrbp", "strategy_admin", "coo"):
        if not actors.users.get(key, (0, ""))[0]:
            pytest.skip(f"真实库缺少 {key} 持有人，无法覆盖完整编制链")

    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)
    emt = actors.auth("emt")
    party_a = actors.auth("contract_party_a")
    ops = actors.auth("president_office_ops")
    coo = actors.auth("coo")
    finance = actors.auth("finance")
    hrbp = actors.auth("hrbp")
    strategy = actors.auth("strategy_admin")

    # 0) 事务内清空 AI创新中心 本期合约，模拟从零编制（用例结束回滚，不落库）
    existing = await _find_contract(db, actors)
    if existing is not None:
        await db.execute(
            delete(ApprovalInstanceModel).where(
                ApprovalInstanceModel.biz_type == "contract",
                ApprovalInstanceModel.biz_id == existing.id,
            )
        )
        await db.delete(existing)
        await db.flush()

    # 1) 空白编制页：乙方可编辑、可提交，三段都未完成
    sheet = await ContractService(head, db).target_sheet(None, actors.dept_id, actors.period_id)
    assert sheet.contract is None and sheet.can_edit and sheet.can_submit
    assert sheet.section_ready == {"strategy": False, "finance": False, "hrbp": False}
    assert sheet.dept is not None and sheet.dept.party_b_id == actors.users["dept_head"][0]

    # 2) 乙方录入业务指标；部门战略承接自动带入，重复保存不重复导入
    detail = await ContractService(head, db).save_targets(
        _save(actors, [_manual("AI创新中心验收-业务指标", "业务指标", "100%", "60")])
    )
    assert detail.dept_name == AI_DEPT and detail.approval_status == "draft"
    assert len([target for target in detail.targets if target.source == "strategy"]) == actors.strategy_count

    # 未签约的合约不能发起考核
    with pytest.raises(CustomException) as early_launch:
        await ContractService(ops, db).launch_evaluation(ContractEvaluationLaunchSchema(contract_id=detail.id))
    assert early_launch.value.code == RET.CONFLICT.code and "签署" in early_launch.value.msg

    # 3) 财务：只能维护财务指标，可「提交本人部分」，拿不到「提交审批」
    finance_sheet = await ContractService(finance, db).target_sheet(detail.id, None, None)
    assert finance_sheet.can_edit and not finance_sheet.can_submit and finance_sheet.can_submit_section
    assert finance_sheet.index_write_types == ["财务指标"]
    with pytest.raises(CustomException) as forbidden_type:
        async with db.begin_nested():
            await ContractService(finance, db).save_targets(
                _save(actors, [*_payload(detail), _manual("越权业务指标", "业务指标", "1", "0")], contract_id=detail.id)
            )
    assert forbidden_type.value.code == RET.FORBIDDEN.code
    db.expire_all()

    detail = await ContractService(finance, db).detail(detail.id)
    detail = await ContractService(finance, db).save_targets(
        _save(actors, [*_payload(detail), _manual("AI创新中心验收-财务指标", "财务指标", "1.2 亿元", "30")], contract_id=detail.id)
    )
    financed = await ContractService(finance, db).submit_section(_save(actors, _payload(detail), contract_id=detail.id))
    assert financed.section_ready == {"strategy": False, "finance": True, "hrbp": False}

    # 4) 人力BP：只能维护团队管理指标
    hrbp_sheet = await ContractService(hrbp, db).target_sheet(detail.id, None, None)
    # 团队管理指标含存量别名「团队管理与个人成长指标」，两个类型都在人力BP 的写范围内
    assert hrbp_sheet.can_edit
    assert {"团队管理指标", "团队管理与个人成长指标"} == set(hrbp_sheet.index_write_types or [])
    detail = await ContractService(hrbp, db).save_targets(
        _save(actors, [*_payload(detail), _manual("AI创新中心验收-团队指标", "团队管理指标", "≥4 人", "10")], contract_id=detail.id)
    )
    teamed = await ContractService(hrbp, db).submit_section(_save(actors, _payload(detail), contract_id=detail.id))
    assert teamed.section_ready == {"strategy": False, "finance": True, "hrbp": True}

    # 5) 战略管理：核验战略承接后提交本人部分
    strategy_sheet = await ContractService(strategy, db).target_sheet(detail.id, None, None)
    assert strategy_sheet.can_edit and strategy_sheet.index_write_types == ["战略指标"]
    assert strategy_sheet.can_submit_section and not strategy_sheet.can_submit
    strategic = await ContractService(strategy, db).submit_section(_save(actors, _payload(detail), contract_id=detail.id))
    assert strategic.section_ready == {"strategy": True, "finance": True, "hrbp": True}

    # 6) 乙方在通知中心看到三段「已提交给乙方」，再汇总提交审批
    await _publisher.publish_pending(db)
    section_notices = [
        item
        for item in (await InboxService(head, db).approval_notifications()).items
        if item.biz_type == "contract_section" and item.biz_id == detail.id
    ]
    assert {item.node_name for item in section_notices} == {"战略指标", "财务指标", "团队管理指标"}
    assert all((item.dept_id, item.period_id) == (actors.dept_id, actors.period_id) for item in section_notices)

    # 乙方汇总：三段都完成；乙方本人没有段位提交权限
    head_sheet = await ContractService(head, db).target_sheet(detail.id, None, None)
    assert head_sheet.can_submit and not head_sheet.can_submit_section
    assert head_sheet.section_ready == {"strategy": True, "finance": True, "hrbp": True}
    with pytest.raises(CustomException) as no_section:
        await ContractService(head, db).submit_section(_save(actors, _payload(detail), contract_id=detail.id))
    assert no_section.value.code == RET.FORBIDDEN.code

    # 7) 再次保存草稿 = 撤回自己的完成标记；重新提交后恢复
    detail = await ContractService(finance, db).save_targets(_save(actors, _payload(detail), contract_id=detail.id))
    reverted = await ContractService(head, db).target_sheet(detail.id, None, None)
    assert reverted.section_ready["finance"] is False and reverted.section_ready["hrbp"] is True
    restored = await ContractService(finance, db).submit_section(_save(actors, _payload(detail), contract_id=detail.id))
    assert restored.section_ready["finance"] is True

    # 8) 权重与团队管理指标上限（G6 / ≤10%）
    detail = await ContractService(head, db).detail(detail.id)
    weights: dict[int, str] = {}
    for target in detail.targets:
        if target.source == "strategy":
            weights[target.id] = "0"
        elif target.index_type == "财务指标":
            weights[target.id] = "50"
        elif target.index_type == "团队管理指标":
            weights[target.id] = "10"
        else:
            weights[target.id] = "40"
    detail = await ContractService(head, db).save_targets(_save(actors, _payload(detail, weights=weights), contract_id=detail.id))
    assert detail.weight_total == "100"

    team_id = next(target.id for target in detail.targets if target.index_type == "团队管理指标")
    finance_id = next(target.id for target in detail.targets if target.index_type == "财务指标")
    over_limit = {**weights, team_id: "20", finance_id: "40"}  # 合计仍为 100，只超团队管理上限
    detail = await ContractService(head, db).save_targets(_save(actors, _payload(detail, weights=over_limit), contract_id=detail.id))
    with pytest.raises(CustomException) as team_limit:
        await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))
    assert team_limit.value.code == RET.PARAMERR.code and "团队管理指标" in team_limit.value.msg
    detail = await ContractService(head, db).save_targets(_save(actors, _payload(detail, weights=weights), contract_id=detail.id))

    # 9) 提交 → 分管EMT 驳回 → 乙方修改后重提
    detail = await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))
    assert detail.approval_status == "pending_emt"
    rejected = await ContractService(emt, db).reject(
        ContractRejectSchema(contract_id=detail.id, comment="AI 业务目标口径需补充")
    )
    assert rejected.approval_status == "rejected" and rejected.reject_reason == "AI 业务目标口径需补充"

    manual_id = next(target.id for target in rejected.targets if target.source == "manual" and target.index_type == "业务指标")
    detail = await ContractService(head, db).save_targets(
        _save(actors, _payload(rejected, annual_targets={manual_id: "≥98%"}), contract_id=rejected.id)
    )
    detail = await ContractService(head, db).submit(ContractSubmitSchema(contract_id=detail.id))
    assert detail.approval_status == "pending_emt" and detail.submit_count == 1

    # 10) 四级审批：分管EMT → 总裁办运营 → 运营提交COO → COO
    detail = await ContractService(emt, db).approve(ContractApproveSchema(contract_id=detail.id))
    assert detail.approval_status == "pending_review"
    detail = await ContractService(ops, db).approve(ContractApproveSchema(contract_id=detail.id))
    assert detail.approval_status == "pending_review"
    detail = await ContractService(ops, db).approve(ContractApproveSchema(contract_id=detail.id))
    assert detail.approval_status == "pending_coo"
    detail = await ContractService(coo, db).approve(ContractApproveSchema(contract_id=detail.id))
    assert detail.approval_status == "ceo_approved" and detail.sign_status == "unsigned"

    # 11) 运营发起签约 → 乙方签署 → 甲方签署，冻结 V1 快照
    detail = await ContractService(ops, db).initiate_sign(ContractSignInitiateSchema(contract_id=detail.id))
    assert detail.sign_status == "sign_initiated"
    detail = await ContractService(head, db).sign(ContractSignSchema(contract_id=detail.id, party="b"))
    assert detail.sign_status == "party_b_signed"
    detail = await ContractService(party_a, db).sign(ContractSignSchema(contract_id=detail.id, party="a"))
    assert detail.sign_status == "both_signed" and detail.version_no == 1

    # 12) 发起考核：只允许运营/管理员、只针对已双签、不可重复；乙方收到站内提醒
    launched = await ContractService(ops, db).launch_evaluation(ContractEvaluationLaunchSchema(contract_id=detail.id))
    assert launched.evaluation_launched_at is not None
    with pytest.raises(CustomException) as duplicated:
        await ContractService(ops, db).launch_evaluation(ContractEvaluationLaunchSchema(contract_id=detail.id))
    assert duplicated.value.code == RET.CONFLICT.code
    with pytest.raises(CustomException) as forbidden_launch:
        await ContractService(head, db).launch_evaluation(ContractEvaluationLaunchSchema(contract_id=detail.id))
    assert forbidden_launch.value.code == RET.FORBIDDEN.code

    await _publisher.publish_pending(db)
    notices = (await InboxService(head, db).approval_notifications()).items
    assert any(
        item.biz_type == "contract_evaluation" and item.biz_id == detail.id and item.dept_id == actors.dept_id
        for item in notices
    )

    # 13) 审计留痕：编制、提交、驳回、重提、审批、签约、发起考核
    audit_types = set(
        (
            await db.execute(
                select(AuditLogModel.operation_type).where(
                    AuditLogModel.operation_module == "contract",
                    AuditLogModel.target_id == str(detail.id),
                )
            )
        )
        .scalars()
        .all()
    )
    assert {"create", "update", "submit", "reject", "approve", "sign"} <= audit_types
    assert (
        await db.scalar(
            select(AuditLogModel.id).where(
                AuditLogModel.operation_module == "contract",
                AuditLogModel.target_id == str(detail.id),
                AuditLogModel.change_summary.like(f"发起考核：{AI_DEPT}%"),
            )
        )
        is not None
    )


async def test_launch_evaluation_batch_and_guards(ai_db) -> None:
    """发起考核的批量扫描口径：已双签 + 未归档 + 未发起，预览不写库，重复扫描为 0。"""
    db, actors = ai_db
    ops = actors.auth("president_office_ops")
    head = actors.auth("dept_head", kind="dept", dept_id=actors.dept_id)

    # 1) 在途未签约的 AI创新中心 合约不能发起考核
    ai_contract = await _find_contract(db, actors)
    if ai_contract is not None and ai_contract.sign_status != "both_signed":
        with pytest.raises(CustomException) as unsigned:
            await ContractService(ops, db).launch_evaluation(ContractEvaluationLaunchSchema(contract_id=ai_contract.id))
        assert unsigned.value.code == RET.CONFLICT.code and "签署" in unsigned.value.msg

    # 2) 批量预览只扫「已双方签署 + 未归档 + 未发起」的合约，预览不写库
    signed = (
        (
            await db.execute(
                select(ContractModel)
                .where(
                    ContractModel.period_id == actors.period_id,
                    ContractModel.sign_status == "both_signed",
                    ContractModel.archived_at.is_(None),
                    ContractModel.evaluation_launched_at.is_(None),
                    ContractModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(ContractModel.id)
            )
        )
        .scalars()
        .all()
    )
    if not signed:
        pytest.skip("真实库没有可发起考核的已签约合约")
    target_id, target_dept, target_name = signed[0].id, signed[0].dept_id, signed[0].dept_name
    preview = await ContractService(ops, db).launch_evaluation_batch(
        ContractEvaluationBatchLaunchSchema(period_id=actors.period_id, dept_id=target_dept, dry_run=True)
    )
    assert preview.dry_run and preview.count == 1 and preview.dept_names == [target_name]
    db.expire_all()
    assert (await db.get(ContractModel, target_id)).evaluation_launched_at is None

    # 3) 已归档合约不进入批量
    await db.execute(update(ContractModel).where(ContractModel.id == target_id).values(archived_at=datetime.now(UTC)))
    await db.flush()
    archived_preview = await ContractService(ops, db).launch_evaluation_batch(
        ContractEvaluationBatchLaunchSchema(period_id=actors.period_id, dept_id=target_dept, dry_run=True)
    )
    assert archived_preview.count == 0
    await db.execute(update(ContractModel).where(ContractModel.id == target_id).values(archived_at=None))
    await db.flush()
    db.expire_all()

    # 4) 批量发起：写入发起时间与审计，再预览为 0
    applied = await ContractService(ops, db).launch_evaluation_batch(
        ContractEvaluationBatchLaunchSchema(period_id=actors.period_id, dept_id=target_dept)
    )
    assert not applied.dry_run and applied.count == 1 and applied.dept_names == [target_name]
    db.expire_all()
    assert (await db.get(ContractModel, target_id)).evaluation_launched_at is not None
    assert (
        await db.scalar(
            select(AuditLogModel.id).where(
                AuditLogModel.operation_module == "contract",
                AuditLogModel.target_id == str(target_id),
                AuditLogModel.change_summary.like(f"发起考核：{target_name}%"),
            )
        )
        is not None
    )
    again = await ContractService(ops, db).launch_evaluation_batch(
        ContractEvaluationBatchLaunchSchema(period_id=actors.period_id, dept_id=target_dept, dry_run=True)
    )
    assert again.count == 0

    # 5) 乙方不能发起考核
    with pytest.raises(CustomException) as forbidden:
        await ContractService(head, db).launch_evaluation(ContractEvaluationLaunchSchema(contract_id=target_id))
    assert forbidden.value.code == RET.FORBIDDEN.code


async def test_launch_evaluation_notifies_party_b(ai_db) -> None:
    """发起考核后自评人（乙方）在通知中心收到「完成情况录入」提醒。"""
    db, actors = ai_db
    ops = actors.auth("president_office_ops")
    signed = (
        (
            await db.execute(
                select(ContractModel)
                .where(
                    ContractModel.period_id == actors.period_id,
                    ContractModel.sign_status == "both_signed",
                    ContractModel.archived_at.is_(None),
                    ContractModel.evaluation_launched_at.is_(None),
                    ContractModel.party_b_id.is_not(None),
                    ContractModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(ContractModel.id)
            )
        )
        .scalars()
        .all()
    )
    if not signed:
        pytest.skip("真实库没有可发起考核的已签约合约")
    target = signed[0]
    launched = await ContractService(ops, db).launch_evaluation(ContractEvaluationLaunchSchema(contract_id=target.id))
    assert launched.evaluation_launched_at is not None

    await _publisher.publish_pending(db)
    party_b = AuthSchema(user=CoreUserSchema(id=target.party_b_id))
    notices = await InboxService(party_b, db).approval_notifications()
    item = next(
        (notice for notice in notices.items if notice.biz_type == "contract_evaluation" and notice.biz_id == target.id),
        None,
    )
    assert item is not None, "乙方必须收到发起考核提醒"
    assert (item.dept_id, item.period_id, item.node_name) == (target.dept_id, target.period_id, "完成情况录入")

    # 已读后不再出现在未读列表
    await InboxService(party_b, db).mark_approval_notification_read(item.id)
    assert not any(
        notice.biz_type == "contract_evaluation" and notice.biz_id == target.id
        for notice in (await InboxService(party_b, db).approval_notifications()).items
    )
