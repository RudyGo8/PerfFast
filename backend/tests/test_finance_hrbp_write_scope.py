"""P1 · 财务/人力BP 受限写权限。

覆盖：
1. 指标类型范围：财务只写财务指标、人力BP 只写团队管理指标，被考核人/编制人/运营不限；
2. 部门范围：财务仅经营体，人力BP 只认当前周期人员映射的责任部门；
3. 经营合约目标制定：只能新增/修改本角色类型的目标值与权重，其他类型改动、删除均 403；
4. 指标自评：只能写本角色类型的完成进度与完成情况；
5. 字段权限基线：财务/人力BP 仅目标值/权重（合约）与完成情况/进度（自评）可编辑。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    INDEX_TYPE_BUSINESS,
    INDEX_TYPE_FINANCE,
    INDEX_TYPE_TEAM,
    INDEX_TYPE_TEAM_LEGACY,
)
from app.modules.perf.contract.contract_schema import ContractSubmitSchema, ContractTargetInSchema, ContractTargetSaveSchema
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.contract_tracking_service import ContractTrackingService
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.contract_ai.schema import ContractAiReviewRequest
from app.modules.perf.contract_ai.service import ContractAiService
from app.modules.perf.org.field_perm_service import get_field_permissions
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import IDENTITY_KIND_ROLE, writable_index_types
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.schema import SelfEvalBatchSaveSchema, SelfEvalSaveItemSchema
from app.modules.perf.review.service import ReviewService
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel


@pytest.fixture
async def policy_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add_all(
                [
                    DeptModel(id=1, name="考核一部", code="D01"),
                    DeptModel(id=2, name="考核二部", code="D02"),
                    DeptProfileModel(dept_id=1, dept_type="经营体"),
                    DeptProfileModel(dept_id=2, dept_type="经营体"),
                    PeriodModel(id=1, name="26H2", period_code="26H2", is_current=True),
                    RoleModel(id=1, name="财务角色", code="finance", duty_code="finance"),
                    RoleModel(id=2, name="人力BP", code="hrbp", duty_code="hrbp"),
                    RoleModel(id=3, name="部门负责人", code="dept_head", duty_code="dept_head"),
                    UserModel(id=10, name="财务", username="finance_user", password="unused"),
                    UserModel(id=11, name="BP", username="bp_user", password="unused"),
                    UserModel(id=12, name="负责人", username="head_user", password="unused"),
                    UserRolesModel(user_id=10, role_id=1),
                    UserRolesModel(user_id=11, role_id=2),
                    UserRolesModel(user_id=12, role_id=3),
                    # 当前周期人员映射：人力BP 只负责考核一部
                    PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=1, source={"type": "经营体"}),
                    PeriodOrgMappingModel(period_id=1, row_number=2, dept_id=2, source={"type": "有战略指标-非经营体"}),
                    PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=2, user_id=11),
                    ContractModel(
                        id=1,
                        dept_id=1,
                        period_id=1,
                        dept_name="考核一部",
                        approval_status="draft",
                        sign_status="both_signed",
                        evaluation_launched_at=datetime.now(UTC),
                    ),
                ]
            )
            await db.flush()
            db.add_all(
                [
                    ContractTargetModel(
                        id=1, contract_id=1, seq=1, source="manual", index_name="营业收入",
                        index_type=INDEX_TYPE_FINANCE, annual_target="100", weight=Decimal("50"),
                    ),
                    ContractTargetModel(
                        id=2, contract_id=1, seq=2, source="manual", index_name="客户满意度",
                        index_type=INDEX_TYPE_BUSINESS, annual_target="90", weight=Decimal("50"),
                    ),
                    ContractTargetModel(
                        id=3, contract_id=1, seq=3, source="manual", index_name="团队建设",
                        index_type=INDEX_TYPE_TEAM, annual_target="完成3项", weight=Decimal("0"),
                    ),
                ]
            )
            await db.flush()
            yield db
    finally:
        await engine.dispose()


def auth_for(user_id: int, role_code: str) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=user_id),
        identity={"kind": IDENTITY_KIND_ROLE, "role_code": role_code},
    )


def target_item(**overrides) -> ContractTargetInSchema:
    """只带调用方实际提交的字段；未提交字段视为“不改动”，与前端 payload 一致。"""
    payload = {"source": "manual"}
    payload.update(overrides)
    return ContractTargetInSchema.model_validate(payload)


def test_writable_index_types_follow_role():
    assert writable_index_types({"dept_head"}) is None
    assert writable_index_types({"editor"}) is None
    assert writable_index_types({"president_office_ops"}) is None
    assert writable_index_types({"finance"}) == frozenset({INDEX_TYPE_FINANCE})
    assert writable_index_types({"hrbp"}) == frozenset({INDEX_TYPE_TEAM, INDEX_TYPE_TEAM_LEGACY})
    assert writable_index_types({"finance", "hrbp"}) == frozenset(
        {INDEX_TYPE_FINANCE, INDEX_TYPE_TEAM, INDEX_TYPE_TEAM_LEGACY}
    )
    assert writable_index_types({"emt"}) == frozenset()


async def test_field_permission_baseline_is_limited_to_values(policy_db):
    finance = await get_field_permissions(policy_db, "contract_target", 10, {"finance"})
    assert finance["yearTarget"] == "edit" and finance["weight"] == "edit"
    assert finance["indexName"] == "read" and finance["indexType"] == "read"
    assert finance["scoreCeiling"] == "read"

    hrbp_eval = await get_field_permissions(policy_db, "self_evaluation", 11, {"hrbp"})
    assert hrbp_eval["selfEvalDesc"] == "edit" and hrbp_eval["itemScore"] == "edit"
    assert hrbp_eval["indexName"] == "read"


async def test_list_self_eval_returns_write_policy(policy_db):
    finance_listing = await ReviewService(auth_for(10, "finance"), policy_db).list_self_eval("26H2", 1)
    assert finance_listing.index_write_types == [INDEX_TYPE_FINANCE]
    hrbp_listing = await ReviewService(auth_for(11, "hrbp"), policy_db).list_self_eval("26H2", 1)
    assert set(hrbp_listing.index_write_types or []) == {INDEX_TYPE_TEAM, INDEX_TYPE_TEAM_LEGACY}


async def test_combined_admin_cannot_write_contract_in_disabled_period(policy_db):
    period = await policy_db.get(PeriodModel, 1)
    period.status = 1
    await policy_db.flush()
    auth = AuthSchema(user=CoreUserSchema(id=10, is_superuser=True), role_permissions={})
    with pytest.raises(CustomException, match="无权访问该部门数据"):
        await ContractService(auth, policy_db)._assert_dept_writable(1, 1)


async def test_combined_roles_keep_their_own_department_write_policy(policy_db):
    policy_db.add_all([
        UserRolesModel(user_id=10, role_id=3),
        PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=3, user_id=10),
    ])
    await policy_db.flush()
    auth = auth_for(10, "finance").model_copy(update={
        "identity": None,
        "role_permissions": {"finance": frozenset(), "dept_head": frozenset()},
    })
    service = ContractService(auth, policy_db)
    assert await service._index_write_types(1, 1) is None
    assert await service._index_write_types(2, 1) == frozenset({INDEX_TYPE_FINANCE})
    await service._assert_dept_writable(1, 1, submit=True)
    with pytest.raises(CustomException, match="无权访问该部门数据"):
        await service._assert_dept_writable(2, 1, submit=True)

    tracking = ContractTrackingService(auth, policy_db)
    await tracking._assert_write_role(1, 1)
    with pytest.raises(CustomException, match="仅被考核人"):
        await tracking._assert_write_role(2, 1)


async def test_finance_options_follow_period_mapping(policy_db):
    service = ContractService(auth_for(10, "finance"), policy_db)
    for period in (None, 1):
        assert [dept.dept_id for dept in (await service.options(period)).depts] == [1]
    with pytest.raises(CustomException, match="无权访问"):
        await service.target_sheet(None, 2, 1)


@pytest.mark.parametrize(("user", "role", "own_id", "weight", "other_id"), [
    (10, "finance", 1, "11", 2),
    (11, "hrbp", 3, "5", 1),
])
@pytest.mark.parametrize("aggregate", [False, True])
async def test_section_submission_preserves_hidden_targets(policy_db, user, role, own_id, weight, other_id, aggregate):
    auth = auth_for(user, role)
    if aggregate:
        auth = auth.model_copy(update={
            "identity": None,
            "role_permissions": {role: frozenset({"module_perf:contract:edit"})},
            "allowed_role_codes": frozenset({role}),
        })
    service = ContractService(auth, policy_db)
    sheet = await service.target_sheet(1, None, None)
    assert sheet.can_submit_section and not sheet.can_submit
    assert [row.id for row in sheet.targets] == [own_id]
    assert sheet.contract.targets == sheet.targets
    assert sheet.index_type_counts == {INDEX_TYPE_FINANCE: 1, INDEX_TYPE_BUSINESS: 1, INDEX_TYPE_TEAM: 1}
    with pytest.raises(CustomException, match="无权访问"):
        await service.target_sheet(None, 2, 1)
    with pytest.raises(CustomException, match="当前身份无权"):
        await service._assert_dept_writable(1, 1, submit=True)
    payload = ContractTargetSaveSchema(
        contract_id=1, dept_id=1, period_id=1,
        targets=[target_item(id=own_id, annual_target="120", weight=weight)],
    )
    saved = await service.save_targets(payload)
    assert [row.id for row in saved.targets] == [own_id]
    result = await service.submit_section(payload)
    assert result.section_ready[role] and result.contract.approval_status == "draft"
    assert [row.id for row in result.targets] == [own_id]
    assert result.index_type_counts == sheet.index_type_counts
    assert [(row.id, row.annual_target, row.weight) for row in await service._targets(1)] == [
        (1, "120", Decimal("11")) if role == "finance" else (1, "100", Decimal("50")),
        (2, "90", Decimal("50")),
        (3, "120", Decimal("5")) if role == "hrbp" else (3, "完成3项", Decimal("0")),
    ]
    with pytest.raises(CustomException, match="无权维护"):
        await service.save_targets(payload.model_copy(update={"targets": [target_item(id=other_id, annual_target="999")]}))
    with pytest.raises(CustomException, match="只能新增"):
        await service.save_targets(payload.model_copy(update={"targets": [
            target_item(index_name="越权指标", index_type=INDEX_TYPE_BUSINESS),
        ]}))


async def test_finance_add_and_missing_own_row(policy_db):
    service = ContractService(auth_for(10, "finance"), policy_db)
    contract = await policy_db.get(ContractModel, 1)
    own = target_item(id=1, annual_target="120", weight="8")
    await service._sync_targets(contract=contract, items=[
        own, target_item(index_name="成本控制", index_type=INDEX_TYPE_FINANCE, annual_target="30", weight="3"),
    ])
    assert await policy_db.scalar(select(ContractTargetModel.id).where(ContractTargetModel.index_name == "成本控制"))
    with pytest.raises(CustomException, match="不能删除"):
        await service._sync_targets(contract=contract, items=[own])


async def test_finance_eleven_percent_is_ready_but_not_approvable(policy_db):
    for row_id in (2, 3):
        await policy_db.delete(await policy_db.get(ContractTargetModel, row_id))
    contract = await policy_db.get(ContractModel, 1)
    contract.party_b_id = 12
    contract.emt_id = contract.party_a_id = 10
    policy_db.add(PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=3, user_id=12))
    await policy_db.flush()

    finance = ContractService(auth_for(10, "finance"), policy_db)
    result = await finance.submit_section(ContractTargetSaveSchema(
        contract_id=1, dept_id=1, period_id=1,
        targets=[
            target_item(id=1, annual_target="2300万", weight="8"),
            target_item(index_name="人均利润", index_type=INDEX_TYPE_FINANCE, annual_target="300万", weight="3"),
        ],
    ))
    assert result.section_ready["finance"]
    head = ContractService(AuthSchema(user=CoreUserSchema(id=12), identity={
        "kind": "dept", "role_code": "dept_head", "dept_id": 1,
    }), policy_db)
    sheet = await head.target_sheet(1, None, None)
    assert sheet.can_submit and sheet.section_ready["finance"]
    assert [row.annual_target for row in sheet.targets] == ["2300万", "300万"]
    with pytest.raises(CustomException, match="指标权重合计必须等于 100，当前为 11"):
        await head.submit(ContractSubmitSchema(contract_id=1))


async def test_head_review_and_submit_use_period_org_type(policy_db):
    contract = await policy_db.get(ContractModel, 1)
    await policy_db.delete(await policy_db.get(ContractTargetModel, 1))
    business = await policy_db.get(ContractTargetModel, 2)
    business.weight = Decimal("100")
    contract.dept_type = "无战略指标-非经营体"  # 旧快照，以当期人员映射的经营体为准
    contract.party_b_id = 12
    contract.emt_id = contract.party_a_id = 10
    policy_db.add(PeriodRoleGrantModel(period_id=1, dept_id=1, role_id=3, user_id=12))
    await policy_db.flush()
    auth = AuthSchema(user=CoreUserSchema(id=12), identity={
        "kind": "dept", "role_code": "dept_head", "dept_id": 1,
    })
    request = ContractAiReviewRequest(contract_id=1)
    review = await ContractAiService(auth, policy_db).review(request)
    check = next(rule for rule in review.rules if rule.code == "contract-targets")
    assert check.blocking and "缺少：战略指标、财务指标" in check.facts
    with pytest.raises(CustomException, match="缺少：战略指标、财务指标"):
        await ContractService(auth, policy_db).submit(ContractSubmitSchema(contract_id=1))

    # 仅修改组织类型，审查缓存也必须失效。
    mapping = await policy_db.scalar(select(PeriodOrgMappingModel).where(PeriodOrgMappingModel.dept_id == 1))
    mapping.source = {"type": "无战略指标-非经营体"}
    await policy_db.flush()
    revised = await ContractAiService(auth, policy_db).review(request, persist=False)
    assert not revised.cached and revised.content_hash != review.content_hash
    assert next(rule for rule in revised.rules if rule.code == "contract-targets").status == "pass"


async def test_hrbp_submit_checks_team_limit(policy_db):
    service = ContractService(auth_for(11, "hrbp"), policy_db)
    with pytest.raises(CustomException, match="不能超过 10%"):
        await service.submit_section(ContractTargetSaveSchema(
            contract_id=1, dept_id=1, period_id=1,
            targets=[target_item(id=3, annual_target="120", weight="11")],
        ))


async def test_self_eval_write_scope_by_indicator_type(policy_db):
    finance = ReviewService(auth_for(10, "finance"), policy_db)
    finance_payload = SelfEvalBatchSaveSchema(
        period_code="26H2",
        dept_id=1,
        items=[
            SelfEvalSaveItemSchema(
                contract_target_id=1,
                progress_grade="completed",
                completion_description="已完成",
            )
        ],
    )
    assert await finance._save_self_eval(finance_payload) == 1

    with pytest.raises(CustomException, match="不能修改其他类型指标"):
        await finance._save_self_eval(
            SelfEvalBatchSaveSchema(
                period_code="26H2",
                dept_id=1,
                items=[
                    SelfEvalSaveItemSchema(
                        contract_target_id=2,
                        progress_grade="completed",
                        completion_description="越权修改业务指标",
                    )
                ],
            )
        )

    hrbp = ReviewService(auth_for(11, "hrbp"), policy_db)
    assert await hrbp._save_self_eval(
        SelfEvalBatchSaveSchema(
            period_code="26H2",
            dept_id=1,
            items=[
                SelfEvalSaveItemSchema(
                    contract_target_id=3,
                    progress_grade="final_stage",
                    completion_description="团队指标完成",
                )
            ],
        )
    ) == 1
