"""经营合约审批/签约业务验收：复用现有用户、角色与 26H2 映射。

在独立测试库执行（克隆现有账号与人员映射），不新增测试角色/用户，不使用 super
代替业务人员审批。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import pytest
import pytest_asyncio
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.contract.contract_schema import (
    ContractApprovalTargetEditSchema,
    ContractApproveSchema,
    ContractBatchSubmitSchema,
    ContractQueryParam,
    ContractRejectSchema,
    ContractSignInitiateSchema,
    ContractSignSchema,
    ContractSubmitSchema,
    ContractTargetInSchema,
    ContractTargetSaveSchema,
)
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.model import ContractModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import StrategyL2Model
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要独立 PostgreSQL（克隆现有用户/角色/26H2 映射后执行）",
    ),
]


@dataclass
class PgData:
    period_id: int = 0
    dept_id: int = 0
    head: tuple[int, str] = (0, "")
    emt: tuple[int, str] = (0, "")
    ops: tuple[int, str] = (0, "")
    coo: tuple[int, str] = (0, "")
    ceo: tuple[int, str] = (0, "")


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def pg():
    engine = create_async_engine(settings.ASYNC_DB_URI)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    data = PgData()
    async with maker() as db, db.begin():
        from app.modules.perf.contract.workflow import require_contract_workflow

        try:
            await require_contract_workflow(db)
        except Exception:
            pytest.skip("测试库未发布经营合约审批流程（先执行 scripts.seed_workflows --apply）")

        period = await db.scalar(
            select(PeriodModel).where(
                PeriodModel.period_code == "26H2",
                PeriodModel.is_current.is_(True),
                PeriodModel.is_deleted.is_(False),  # noqa: E712
            )
        )
        assert period is not None, "测试库必须包含启用的 26H2 周期"
        data.period_id = period.id

        roles = {
            role.code: role.id
            for role in (
                await db.execute(
                    select(RoleModel).where(
                        RoleModel.code.in_(("dept_head", "emt", "president_office_ops", "coo", "ceo")),
                        RoleModel.is_deleted.is_(False),  # noqa: E712
                    )
                )
            ).scalars().all()
        }
        assert set(roles) == {"dept_head", "emt", "president_office_ops", "coo", "ceo"}, "缺少既有业务角色"

        dept_rows = (
            await db.execute(
                select(DeptModel.id)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(DeptModel.parent_id.is_(None), DeptModel.status == 0, DeptModel.is_deleted.is_(False))  # noqa: E712
                .order_by(DeptModel.id)
            )
        ).scalars().all()

        for dept_id in dept_rows:
            head_id = await db.scalar(
                select(PeriodRoleGrantModel.user_id).where(
                    PeriodRoleGrantModel.period_id == period.id,
                    PeriodRoleGrantModel.dept_id == dept_id,
                    PeriodRoleGrantModel.role_id == roles["dept_head"],
                )
            )
            emt_id = await db.scalar(
                select(PeriodRoleGrantModel.user_id).where(
                    PeriodRoleGrantModel.period_id == period.id,
                    PeriodRoleGrantModel.dept_id == dept_id,
                    PeriodRoleGrantModel.role_id == roles["emt"],
                )
            )
            if head_id and emt_id and head_id != emt_id:
                head = await db.get(UserModel, head_id)
                emt = await db.get(UserModel, emt_id)
                dept_row = await db.get(DeptModel, dept_id)
                has_contract = await db.scalar(
                    select(ContractModel.id)
                    .where(ContractModel.dept_id == dept_id, ContractModel.period_id == period.id)
                    .limit(1)
                )
                has_strategy = await db.scalar(
                    select(StrategyL2Model.id)
                    .where(
                        StrategyL2Model.is_deleted.is_(False),  # noqa: E712
                        StrategyL2Model.status == "active",
                        or_(
                            StrategyL2Model.dept_id == dept_id,
                            StrategyL2Model.dept_name == (dept_row.name if dept_row else ""),
                        ),
                    )
                    .limit(1)
                )
                if (
                    head
                    and emt
                    and head.status == 0
                    and emt.status == 0
                    and head.dept_id == dept_id
                    and has_strategy is None
                    and has_contract is None
                ):
                    data.dept_id = dept_id
                    data.head = (head.id, head.name or "")
                    data.emt = (emt.id, emt.name or "")
                    break
        assert data.dept_id, "测试库必须存在配置被考核人与分管EMT的既有部门"

        ops_id = await db.scalar(
            select(UserModel.id)
            .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
            .where(
                UserRolesModel.role_id == roles["president_office_ops"],
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(UserModel.id)
        )
        coo_id = await db.scalar(
            select(UserModel.id)
            .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
            .where(UserRolesModel.role_id == roles["coo"], UserModel.status == 0, UserModel.is_deleted.is_(False))  # noqa: E712
            .order_by(UserModel.id)
        )
        ceo_id = await db.scalar(
            select(UserModel.id)
            .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
            .where(UserRolesModel.role_id == roles["ceo"], UserModel.status == 0, UserModel.is_deleted.is_(False))  # noqa: E712
            .order_by(UserModel.id)
        )
        if not (ops_id and coo_id and ceo_id):
            pytest.skip("测试库缺少既有运营/COO/CEO 持有人；改用 test_contract_lifecycle_real_pg.py 验收")
        data.ops = (ops_id, (await db.get(UserModel, ops_id)).name or "")
        data.coo = (coo_id, (await db.get(UserModel, coo_id)).name or "")
        data.ceo = (ceo_id, (await db.get(UserModel, ceo_id)).name or "")

        # 开发库可能已有真实合约：只在该部门本期没有合约时执行验收，不覆盖既有数据。
        existing = await db.scalar(
            select(ContractModel.id).where(
                ContractModel.dept_id == data.dept_id, ContractModel.period_id == data.period_id
            ).limit(1)
        )
        if existing is not None:
            pytest.skip("该部门本期已有合约，跳过以免覆盖开发数据")
    try:
        yield data, maker
    finally:
        await engine.dispose()


def _auth(data: PgData, person: tuple[int, str], *, kind: str, role_code: str, dept_id: int | None = None) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=person[0], name=person[1], dept_id=data.dept_id),
        identity={"kind": kind, "role_code": role_code, "dept_id": dept_id},
    )


async def test_contract_approval_reject_resubmit_and_signature(pg) -> None:
    data, maker = pg
    head = _auth(data, data.head, kind="dept", role_code="dept_head", dept_id=data.dept_id)
    emt = _auth(data, data.emt, kind="role", role_code="emt")
    ops = _auth(data, data.ops, kind="role", role_code="president_office_ops")
    coo = _auth(data, data.coo, kind="role", role_code="coo")
    party_a = _auth(data, data.emt, kind="role", role_code="contract_party_a")

    async with maker() as db, db.begin():
        service = ContractService(head, db)
        detail = await service.save_targets(
            ContractTargetSaveSchema(
                dept_id=data.dept_id,
                period_id=data.period_id,
                targets=[
                    ContractTargetInSchema(
                        source="manual",
                        index_name=f"签约验收指标-{data.dept_id}",
                        index_type="业务指标",
                        measure_dimension="维度",
                        annual_target="100%",
                        weight="100",
                    )
                ],
            )
        )
        # 战略承接行由后端自动带入，提交前必须把权重补齐（权重合计仍为 100）
        payload = [
            ContractTargetInSchema(
                id=target.id,
                uuid=target.uuid,
                source=target.source,
                strategy_name=target.strategy_name,
                index_name=target.index_name,
                index_type=target.index_type,
                attribute=target.attribute,
                measure_dimension=target.measure_dimension,
                annual_target=target.annual_target,
                weight="100" if target.source == "manual" else "0",
                strategy_level2_id=target.strategy_level2_id,
            )
            for target in detail.targets
        ]
        detail = await service.save_targets(
            ContractTargetSaveSchema(
                contract_id=detail.id,
                dept_id=data.dept_id,
                period_id=data.period_id,
                targets=payload,
            )
        )
        detail = await service.submit(ContractSubmitSchema(contract_id=detail.id))
        assert detail.approval_status == "pending_emt"
        contract_id = detail.id

    async with maker() as db, db.begin():
        rejected = await ContractService(emt, db).reject(
            ContractRejectSchema(contract_id=contract_id, comment="口径不清")
        )
    assert rejected.approval_status == "rejected" and rejected.reject_reason == "口径不清"

    async with maker() as db, db.begin():
        resubmitted = await ContractService(head, db).submit(ContractSubmitSchema(contract_id=contract_id))
    assert resubmitted.approval_status == "pending_emt" and resubmitted.submit_count == 1

    manual_target = next(target for target in resubmitted.targets if target.source == "manual")
    async with maker() as db, db.begin():
        reviewed = await ContractService(emt, db).approve(
            ContractApproveSchema(
                contract_id=contract_id,
                target_edits=[
                    ContractApprovalTargetEditSchema(
                        id=manual_target.id,
                        annual_target="110%",
                        measure_dimension="审批期修订后的定义",
                    )
                ],
            )
        )
    assert reviewed.approval_status == "pending_review"
    assert reviewed.targets[0].weight == "100"
    assert reviewed.targets[0].annual_target == "110%"
    emt_record = next(
        record
        for record in reviewed.approval_records
        if record.node == "emt" and record.action == "approve"
    )
    assert {diff["field"] for diff in (emt_record.target_diffs or [])} == {
        "annual_target",
        "measure_dimension",
    }
    async with maker() as db, db.begin():
        # 运营初审 → 进入「运营提交 COO」节点，状态仍投影为 pending_review
        reviewed = await ContractService(ops, db).approve(ContractApproveSchema(contract_id=contract_id))
        assert reviewed.approval_status == "pending_review"
        assert reviewed.current_node == "coo_submit"
        # 缓冲池与「待运营初审」隔离：不再算普通审批待办，也不出现在运营初审筛选里
        assert not reviewed.can_approve
        ops_review_page = await ContractService(ops, db).page(
            1, 50, ContractQueryParam(approval_status="pending_review", current_node="review")
        )
        assert all(item.id != contract_id for item in ops_review_page.items)
        all_review_page = await ContractService(ops, db).page(
            1, 50, ContractQueryParam(approval_status="pending_review")
        )
        buffered_in_all = next(item for item in all_review_page.items if item.id == contract_id)
        assert buffered_in_all.current_node == "coo_submit"
    async with maker() as db, db.begin():
        # 运营初审通过后进入缓冲池，当前待办节点为 coo_submit；批量提交才推进 COO
        buffer_page = await ContractService(ops, db).coo_buffer(1, 10, ContractQueryParam())
        buffered = next(item for item in buffer_page.items if item.id == contract_id)
        assert buffered.current_node == "coo_submit"
        assert not buffered.can_approve
        result = await ContractService(ops, db).batch_submit_coo(
            ContractBatchSubmitSchema(contract_ids=[contract_id])
        )
        assert result.submitted == [contract_id]
        submitted = await ContractService(ops, db).detail(contract_id)
        assert submitted.approval_status == "pending_coo"
        assert submitted.current_node == "coo"
    async with maker() as db, db.begin():
        signed_ready = await ContractService(coo, db).approve(ContractApproveSchema(contract_id=contract_id))
    assert signed_ready.approval_status == "ceo_approved" and signed_ready.sign_status == "unsigned"

    # 审批通过后由总裁办运营显式发起签约
    async with maker() as db, db.begin():
        initiated = await ContractService(ops, db).initiate_sign(ContractSignInitiateSchema(contract_id=contract_id))
    assert initiated.sign_status == "sign_initiated" and initiated.sign_party is None

    async with maker() as db, db.begin():
        signed_b = await ContractService(head, db).sign(ContractSignSchema(contract_id=contract_id, party="b"))
    assert signed_b.sign_status == "party_b_signed" and signed_b.party_b_signed_time

    async with maker() as db, db.begin():
        signed = await ContractService(party_a, db).sign(ContractSignSchema(contract_id=contract_id, party="a"))
    assert signed.sign_status == "both_signed" and signed.signed_time
    assert [(record.party, record.action) for record in signed.sign_records] == [("b", "sign_b"), ("a", "sign_a")]

    async with maker() as db:
        snapshot = await ContractService(party_a, db).signed_snapshot(
            dept_id=data.dept_id, period_id=data.period_id, period_code=None
        )
        assert snapshot.contract_id == contract_id
        assert snapshot.targets[0].weight == "100"
        assert snapshot.targets[0].excess_score == "0"
        audit_types = (
            await db.execute(
                select(AuditLogModel.operation_type).where(
                    AuditLogModel.operation_module == "contract",
                    AuditLogModel.target_id == str(contract_id),
                )
            )
        ).scalars().all()
        assert {"create", "submit", "approve", "reject", "sign"} <= set(audit_types)

    with pytest.raises(CustomException) as exc:
        async with maker() as db, db.begin():
            await ContractService(head, db).approve(ContractApproveSchema(contract_id=contract_id))
    assert exc.value.code == RET.CONFLICT.code
