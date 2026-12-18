from io import BytesIO

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.model import DeptProfileModel, UserRoleDeptModel
from app.modules.perf.org.scope import ScopeDeniedError, assert_dept_readable, resolve_scope_dept_ids
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.org_mapping.schema import MappingRow
from app.modules.perf.org_mapping.service import SHEET_NAME, OrgMappingService, read_mapping_workbook
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel


def test_mapping_workbook_keeps_all_eight_fields():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = SHEET_NAME
    sheet.append(["类型", "体系", "部门", "所属BP", "部门负责人", "部门负责人.工号", "分管EMT(负责人)", "签约甲方"])
    sheet.append(["业务", "运营", "组甲", "人力乙", "负责人甲", 42, "EMT乙", "甲方丙"])
    sheet.cell(2, 6).number_format = "00000"
    output = BytesIO()
    workbook.save(output)
    assert read_mapping_workbook(output.getvalue()) == [
        MappingRow(
            type="业务",
            system="运营",
            department="组甲",
            bp="人力乙",
            dept_head="负责人甲",
            dept_head_employee_no="00042",
            emt="EMT乙",
            contract_party_a="甲方丙",
        )
    ]


@pytest.fixture
async def mapping_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add_all(
                [
                    DeptModel(id=1, name="组甲", code="team_a"),
                    DeptModel(id=2, name="组乙", code="team_b"),
                    PeriodModel(id=1, name="上半年", period_code="26H1"),
                    PeriodModel(id=2, name="下半年", period_code="TEST-H2"),
                    RoleModel(id=1, name="负责人", code="dept_head"),
                    RoleModel(id=2, name="EMT", code="emt"),
                    RoleModel(id=3, name="甲方", code="contract_party_a"),
                    RoleModel(id=4, name="BP", code="hrbp"),
                    UserModel(id=1, name="负责人", username="head_local", employee_no="00042", password="unused"),
                    UserModel(id=2, name="业务主管", username="manager_local", feishu_open_id="ou_verified", password="unused"),
                    UserModel(id=3, name="甲方", username="ou_unverified", password="unused"),
                    UserRolesModel(user_id=1, role_id=1),
                    UserRolesModel(user_id=2, role_id=2),
                    UserRolesModel(user_id=2, role_id=3),
                    UserRoleDeptModel(user_id=1, role_id=1, dept_id=1),
                    DeptProfileModel(dept_id=1, head_id=1),
                    DeptProfileModel(dept_id=2),
                ]
            )
            await db.flush()
            yield db
    finally:
        await engine.dispose()


def mapping_row(department="组甲", **fields):
    return MappingRow.model_validate(
        {
            "type": "经营体",
            "system": "运营",
            "department": department,
            "bp": "",
            "dept_head": "负责人",
            "dept_head_employee_no": "00042",
            "emt": "业务主管",
            "contract_party_a": "",
            "identities": {"emt": "ou_verified"},
        }
        | fields
    )


async def test_cycle_grants_are_isolated_and_sync_is_idempotent(mapping_db):
    auth = AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))
    service = OrgMappingService(auth, mapping_db)
    rows = [mapping_row(), mapping_row(department="组乙")]
    preview = await service.preview(2, rows)
    assert preview.can_confirm
    assert preview.issues == []
    assert {(grant.role_code, grant.user_id) for grant in preview.added} == {("dept_head", 1), ("emt", 2)}
    await service.confirm(2, rows, preview.preview_token)
    assert (await service.detail(1)).rows == []
    assert set((await mapping_db.execute(select(UserRolesModel.user_id, UserRolesModel.role_id))).all()) == {(1, 1), (2, 2), (2, 3)}
    assert (await mapping_db.scalar(select(UserRoleDeptModel.dept_id))) == 1
    assert (await mapping_db.scalar(select(func.count()).select_from(RoleMenusModel))) == 0

    with pytest.raises(CustomException, match="重新预览"):
        await service.confirm(2, rows, preview.preview_token)
    repeated = await service.preview(2, rows)
    assert repeated.added == repeated.removed == []
    await service.confirm(2, rows, repeated.preview_token)
    assert (await mapping_db.scalar(select(func.count()).select_from(PeriodRoleGrantModel))) == 4

    allowed = OrgMappingService(
        AuthSchema(
            user=CoreUserSchema(id=1), permissions=["module_perf:dept:query"],
            identity={"kind": "dept", "role_code": "dept_head", "dept_id": 1},
        ), mapping_db,
    )
    result = await allowed.detail(2)
    assert [row.department for row in result.rows] == ["组甲"]
    assert {grant.dept_id for grant in result.grants} == {1}
    with pytest.raises(CustomException, match="无权"):
        await allowed.preview(2, rows)


async def test_confirmed_mapping_drives_dept_scope_per_period(mapping_db):
    """映射确认后必须真正决定数据范围，且旧授予不得漏进已确认的周期。"""
    service = OrgMappingService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), mapping_db)
    head, manager = AuthSchema(user=CoreUserSchema(id=1)), AuthSchema(user=CoreUserSchema(id=2))

    # 未确认映射的周期回落到全局授予，保持存量行为
    assert await resolve_scope_dept_ids(head, mapping_db, period_id=2) == [1]
    assert await resolve_scope_dept_ids(manager, mapping_db, period_id=2) == []

    first = [mapping_row()]  # 组甲：负责人=本人1，EMT=本人2
    preview = await service.preview(1, first)
    await service.confirm(1, first, preview.preview_token)
    second = [mapping_row(department="组乙")]  # 组乙：同样的责任人
    preview = await service.preview(2, second)
    await service.confirm(2, second, preview.preview_token)

    assert await resolve_scope_dept_ids(manager, mapping_db, period_id=1) == [1]
    assert await resolve_scope_dept_ids(manager, mapping_db, period_id=2) == [2]

    # 本人1 的全局 head_id 仍指向组甲；周期2 已确认映射只给组乙，旧授予不得叠加进来
    assert await resolve_scope_dept_ids(head, mapping_db) == [1]
    assert await resolve_scope_dept_ids(head, mapping_db, period_id=2) == [2]
    with pytest.raises(ScopeDeniedError):
        await assert_dept_readable(head, mapping_db, 1, period_id=2)
    await assert_dept_readable(head, mapping_db, 2, period_id=2)


async def test_period_mapping_grants_reach_hrbp_and_party_a(mapping_db):
    """人力BP 与签约甲方此前在解析器里没有分支，映射授予等于空转。"""
    mapping_db.add_all([UserRolesModel(user_id=2, role_id=4), UserRolesModel(user_id=3, role_id=3)])
    await mapping_db.flush()
    auth = AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))
    service = OrgMappingService(auth, mapping_db)
    rows = [
        MappingRow.model_validate(
            {
                "type": "经营体", "system": "运营", "department": "组甲", "bp": "业务主管",
                "dept_head": "", "dept_head_employee_no": "", "emt": "", "contract_party_a": "业务主管",
                "identities": {"hrbp": "ou_verified", "contract_party_a": "ou_verified"},
            }
        )
    ]
    preview = await service.preview(1, rows)
    assert {(grant.role_code, grant.user_id) for grant in preview.added} == {("hrbp", 2), ("contract_party_a", 2)}
    await service.confirm(1, rows, preview.preview_token)

    assert await resolve_scope_dept_ids(AuthSchema(user=CoreUserSchema(id=2)), mapping_db, period_id=1) == [1]


async def test_confirmed_mapping_syncs_profile_and_effective_roles(mapping_db):
    """当前周期确认后：画像责任人快照、有效角色、责任部门与角色持有人数使用同一口径。"""
    from app.modules.perf.org_mapping.crud import effective_roles, responsible_grants, role_holder_counts

    period = await mapping_db.get(PeriodModel, 2)
    period.is_current = True
    await mapping_db.flush()
    service = OrgMappingService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), mapping_db)
    rows = [mapping_row()]
    preview = await service.preview(2, rows)
    await service.confirm(2, rows, preview.preview_token)

    profile = await mapping_db.scalar(select(DeptProfileModel).where(DeptProfileModel.dept_id == 1))
    assert (profile.head_id, profile.head_name) == (1, "负责人")
    assert (profile.party_a_id, profile.party_a_name) == (None, "")
    assert (profile.bp_id, profile.bp_name) == (None, None)

    assert await effective_roles(mapping_db, [1, 2], 2) == {
        1: [("dept_head", "负责人")],
        2: [("emt", "EMT")],
    }
    assert await responsible_grants(mapping_db, [1], 2) == {1: [(1, "组甲", "dept_head", "负责人")]}

    roles = list(await mapping_db.scalars(select(RoleModel).order_by(RoleModel.id)))
    assert await role_holder_counts(mapping_db, roles, 2) == {1: 1, 2: 1, 3: 0, 4: 0}

    readonly = OrgMappingService(
        AuthSchema(user=CoreUserSchema(id=1), permissions=["module_perf:dept:query"]), mapping_db,
    )
    assert (await readonly.detail(2)).can_write is False
    assert (await service.detail(2)).can_write is True


async def test_responsibility_change_revokes_old_scope(mapping_db):
    """责任人变更：旧负责人当前周期范围立即回收，新负责人获得授权，其余授权保留。"""
    period = await mapping_db.get(PeriodModel, 2)
    period.is_current = True
    mapping_db.add(UserModel(id=6, name="新负责人", username="new_head", password="unused"))
    await mapping_db.flush()
    service = OrgMappingService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), mapping_db)

    first = [mapping_row()]
    preview = await service.preview(2, first)
    await service.confirm(2, first, preview.preview_token)
    assert await resolve_scope_dept_ids(AuthSchema(user=CoreUserSchema(id=1)), mapping_db) == [1]

    second = [mapping_row(dept_head="新负责人", dept_head_employee_no="", user_ids={"dept_head": 6})]
    preview = await service.preview(2, second)
    assert [(grant.role_code, grant.user_id) for grant in preview.added] == [("dept_head", 6)]
    assert [(grant.role_code, grant.user_id) for grant in preview.removed] == [("dept_head", 1)]
    await service.confirm(2, second, preview.preview_token)

    assert await mapping_db.get(UserRolesModel, (6, 1)) is not None
    # 旧负责人未指定周期（管理页口径）也按当前周期映射收敛
    assert await resolve_scope_dept_ids(AuthSchema(user=CoreUserSchema(id=1)), mapping_db) == []
    assert await resolve_scope_dept_ids(AuthSchema(user=CoreUserSchema(id=6)), mapping_db) == [1]
    # EMT 等其他有效授权保留
    assert await resolve_scope_dept_ids(AuthSchema(user=CoreUserSchema(id=2)), mapping_db) == [1]


async def test_unmatched_edit_keeps_existing_grant_until_explicit_removal(mapping_db):
    service = OrgMappingService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), mapping_db)
    existing = [mapping_row()]
    first = await service.preview(2, existing)
    await service.confirm(2, existing, first.preview_token)
    unresolved = [mapping_row(emt="其他名字", contract_party_a="甲方", identities={"contract_party_a": "ou_unverified"})]
    second = await service.preview(2, unresolved)
    assert not second.can_confirm and second.removed == []
    with pytest.raises(CustomException, match="未匹配"):
        await service.confirm(2, unresolved, second.preview_token)

    duplicate = await service.preview(2, [mapping_row(), mapping_row()])
    assert not duplicate.can_confirm
    with pytest.raises(CustomException, match="部门或责任人"):
        await service.confirm(2, duplicate.rows, duplicate.preview_token)

    removal = [mapping_row(emt="", identities={})]
    third = await service.preview(2, removal)
    assert [(grant.role_code, grant.user_id) for grant in third.removed] == [("emt", 2)]
    await service.confirm(2, removal, third.preview_token)
    assert [grant.role_code for grant in (await service.detail(2)).grants] == ["dept_head"]


async def test_26h2_blocks_incomplete_mapping_activation_and_old_scope(mapping_db):
    from app.modules.perf.period.period_service import PeriodService

    period = await mapping_db.get(PeriodModel, 2)
    period.period_code = "26H2"
    await mapping_db.flush()
    admin = AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))
    service = OrgMappingService(admin, mapping_db)
    rows = [mapping_row()]
    preview = await service.preview(2, rows)
    assert not preview.can_confirm
    assert {issue.code for issue in preview.issues} >= {"row_count_mismatch", "required_responsibility"}
    with pytest.raises(CustomException):
        await service.confirm(2, rows, preview.preview_token)
    with pytest.raises(CustomException):
        await PeriodService(admin, mapping_db).set_current(2)
    assert await resolve_scope_dept_ids(AuthSchema(user=CoreUserSchema(id=1)), mapping_db, period_id=2) == []


async def test_unconfigured_field_permissions_are_hidden(mapping_db):
    from app.modules.perf.org.field_perm_service import assert_editable_fields, get_field_permissions

    levels = await get_field_permissions(mapping_db, "contract_target", 1, {"unconfigured"})
    assert levels["weight"] == "hidden"
    with pytest.raises(CustomException):
        assert_editable_fields({}, {"weight"})


async def test_mapping_user_options_only_lists_selectable_users(mapping_db):
    mapping_db.add_all(
        [
            UserModel(id=7, name="停用人员", username="disabled_one", password="unused", status=1),
            UserModel(id=8, name="已删人员", username="deleted_one", password="unused", is_deleted=True),
            UserModel(id=9, name="超管", username="root_one", password="unused", is_superuser=True),
        ]
    )
    await mapping_db.flush()
    service = OrgMappingService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), mapping_db)
    options = await service.user_options()
    assert [(item.id, item.name, item.employee_no) for item in options] == [
        (1, "负责人", "00042"),
        (2, "业务主管", None),
        (3, "甲方", None),
    ]


async def test_26h2_internal_user_ids_bind_roles_and_scope_follows_identity(mapping_db):
    from app.modules.perf.period.period_service import PeriodService

    period = await mapping_db.get(PeriodModel, 2)
    period.period_code = "26H2"
    local = UserModel(id=4, name="本地职能人员", username="local_function", password="unused")
    outsider = UserModel(id=5, name="映射外人员", username="outside_function", password="unused")
    ops = RoleModel(id=5, name="运营", code="president_office_ops")
    mapping_db.add_all([local, outsider, ops, UserRolesModel(user_id=5, role_id=5)])
    rows = []
    for index in range(1, 32):
        name = {1: "组甲", 2: "组乙"}.get(index, f"组{index}")
        if index > 2:
            mapping_db.add_all([DeptModel(id=index, name=name, code=f"team{index}"), DeptProfileModel(dept_id=index)])
        rows.append(mapping_row(
            department=name, emt=local.name, bp=local.name, contract_party_a=local.name,
            identities={}, user_ids={"dept_head": 1, "emt": 4, "contract_party_a": 4, "hrbp": 4},
        ))
    await mapping_db.flush()
    auth = AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))
    service = OrgMappingService(auth, mapping_db)
    mismatched = [rows[0].model_copy(update={"user_ids": {**rows[0].user_ids, "hrbp": 5}}), *rows[1:]]
    invalid = await service.preview(2, mismatched)
    assert not invalid.can_confirm
    assert any(issue.field == "bp" and issue.code == "identity_unresolved" for issue in invalid.issues)

    preview = await service.preview(2, rows)
    assert preview.can_confirm and len(preview.grants) == 124
    await service.confirm(2, rows, preview.preview_token)
    for role_id in (2, 3, 4):
        assert await mapping_db.get(UserRolesModel, (4, role_id)) is not None

    result = await PeriodService(auth, mapping_db).set_current(2)
    assert result.is_current
    outsider_auth = AuthSchema(
        user=CoreUserSchema(id=5), identity={"kind": "role", "role_code": "president_office_ops"},
    )
    # 26H2 映射只是验收基线，不是访问门禁：全量角色按身份拿全量范围（见 period_accessible）
    assert await resolve_scope_dept_ids(outsider_auth, mapping_db, period_id=2) is None
    assert await resolve_scope_dept_ids(outsider_auth, mapping_db, period_id=1) is None
    repeat = await service.preview(2, rows)
    assert repeat.can_confirm and repeat.added == repeat.removed == []
