"""身份切换与普通账号登录的 HTTP 契约（M01/M02）。

这些用例走真实路由与会话（Redis 由 conftest 的内存替身承载），验证：
- 普通 USER 账号可登录、可取当前用户信息，但拿不到绩效业务接口权限；
- 多身份用户能列出自己的身份、切换后按钮角色收敛、退出后恢复服务端默认身份；
- 切换到不属于自己的身份被拒绝。
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config.setting import settings
from app.modules.perf.org.model import DeptProfileModel, UserRoleDeptModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleDeptsModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.utils.password_util import PwdUtil

MULTI_USER = "identity_multi"
MULTI_PASSWORD = "Identity@123"
PLAIN_USER = "identity_plain"
PLAIN_PASSWORD = "Plain@12345"
DEPT_CODE = "E2E-IDENT"


async def _seed_user(
    *, username: str, password: str, role_codes: list[str], with_head_profile: bool, is_superuser: bool = False,
) -> None:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            dept = (await db.execute(select(DeptModel).where(DeptModel.code == DEPT_CODE))).scalars().first()
            if dept is None:
                dept = DeptModel(name="身份测试部", code=DEPT_CODE, status=0, order=1)
                db.add(dept)
                await db.flush()

            roles = (await db.execute(select(RoleModel).where(RoleModel.code.in_(role_codes)))).scalars().all()
            assert {role.code for role in roles} == set(role_codes), "种子角色缺失，无法构造测试用户"

            user = UserModel(
                username=username,
                password=PwdUtil.hash_password(password),
                name=f"{username}-姓名",
                dept_id=dept.id,
                status=0,
                is_superuser=is_superuser,
            )
            db.add(user)
            await db.flush()
            for role in roles:
                db.add(UserRolesModel(user_id=user.id, role_id=role.id))
                db.add(UserRoleDeptModel(user_id=user.id, role_id=role.id, dept_id=dept.id))
            if with_head_profile:
                db.add(DeptProfileModel(dept_id=dept.id, head_id=user.id))
            await db.flush()
    finally:
        await engine.dispose()


def _login(test_client: TestClient, username: str, password: str) -> dict[str, str]:
    response = test_client.post("/system/auth/login", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_plain_user_can_login_but_has_no_business_permission(test_client: TestClient) -> None:
    asyncio.run(_seed_user(username=PLAIN_USER, password=PLAIN_PASSWORD, role_codes=[], with_head_profile=False))
    headers = _login(test_client, PLAIN_USER, PLAIN_PASSWORD)

    current = test_client.get("/system/user/current/info", headers=headers)
    assert current.status_code == 200, current.text
    assert current.json()["data"]["username"] == PLAIN_USER

    forbidden = test_client.get("/perf/user/list", headers=headers)
    assert forbidden.status_code == 403, forbidden.text

    identity = test_client.get("/perf/user/identity/options", headers=headers)
    assert identity.status_code == 200, identity.text
    assert identity.json()["data"]["items"] == []


def test_employee_login_loads_current_user_with_role_audit(test_client: TestClient) -> None:
    employee_no = "00087"
    password = "123456"

    async def seed_employee() -> int:
        engine = create_async_engine(settings.ASYNC_DB_URI)
        try:
            async with AsyncSession(engine) as db, db.begin():
                auditor = await db.scalar(select(UserModel).where(UserModel.username == "super"))
                assert auditor is not None
                dept = DeptModel(name="审计测试部", code="AUDIT-INFO", updated_id=auditor.id)
                role = RoleModel(name="审计测试角色", code="audit_info", updated_id=auditor.id)
                employee = UserModel(
                    username=employee_no,
                    employee_no=employee_no,
                    password=PwdUtil.hash_password(password),
                    name="审计测试员工",
                    created_id=auditor.id,
                    updated_id=auditor.id,
                )
                db.add_all([dept, role, employee])
                await db.flush()
                db.add_all([
                    UserRolesModel(user_id=employee.id, role_id=role.id),
                    RoleDeptsModel(role_id=role.id, dept_id=dept.id),
                ])
                return auditor.id
        finally:
            await engine.dispose()

    auditor_id = asyncio.run(seed_employee())
    headers = _login(test_client, employee_no, password)
    current = test_client.get("/system/user/current/info", headers=headers)
    assert current.status_code == 200, current.text
    data = current.json()["data"]
    assert data["employee_no"] == employee_no
    assert data["created_by"]["id"] == auditor_id
    assert data["updated_by"]["id"] == auditor_id
    [role] = data["roles"]
    assert role["updated_by"]["id"] == auditor_id
    assert role["depts"][0]["updated_by"]["id"] == auditor_id


def test_multi_identity_user_switches_and_resets(test_client: TestClient) -> None:
    asyncio.run(
        _seed_user(
            username=MULTI_USER,
            password=MULTI_PASSWORD,
            role_codes=["dept_head", "emt"],
            with_head_profile=True,
        )
    )
    headers = _login(test_client, MULTI_USER, MULTI_PASSWORD)

    options = test_client.get("/perf/user/identity/options", headers=headers)
    assert options.status_code == 200, options.text
    data = options.json()["data"]
    keys = [item["key"] for item in data["items"]]
    assert len(keys) == 2, data
    assert data["active"] == keys[0]
    assert test_client.get("/perf/user/list", headers=headers).status_code == 403
    assert data["default_key"] == keys[0]

    switched = test_client.post("/perf/user/identity/switch", json={"key": keys[1]}, headers=headers)
    assert switched.status_code == 200, switched.text
    assert switched.json()["data"]["active"] == keys[1]

    current = test_client.get("/system/user/current/info", headers=headers)
    assert current.status_code == 200, current.text
    role_codes = {role["code"] for role in current.json()["data"]["roles"]}
    assert role_codes == {"emt"}, "切换身份后只回显该业务角色，避免按钮权限串权"

    rejected = test_client.post("/perf/user/identity/switch", json={"key": "role:coo:0"}, headers=headers)
    assert rejected.status_code == 403, rejected.text

    reset = test_client.delete("/perf/user/identity", headers=headers)
    assert reset.status_code == 200, reset.text
    assert reset.json()["data"]["active"] == keys[0]


async def _seed_contract_authorization():
    from app.modules.perf.contract.model import ContractModel, ContractTargetModel
    from app.modules.perf.org.model import EditorAuthModel, FieldPermissionModel
    from app.modules.perf.org_mapping.model import PeriodOrgMappingModel
    from app.modules.perf.period.model import PeriodModel
    from app.modules.system.menu.model import MenuModel
    from app.modules.system.role.model import RoleMenusModel

    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            allowed = await db.scalar(select(DeptModel).where(DeptModel.code == DEPT_CODE))
            head = await db.scalar(select(UserModel).where(UserModel.username == "phase1_contract_actor"))
            other = DeptModel(name="权限测试-其他部门", code="PHASE1-OTHER")
            previous = PeriodModel(period_code="test_phase1_prev", name="权限测试-旧周期")
            next_period = PeriodModel(period_code="test_phase1_next", name="权限测试-新周期")
            db.add_all([other, previous, next_period])
            await db.flush()
            permitted = ContractModel(dept_id=allowed.id, period_id=previous.id)
            other_dept = ContractModel(dept_id=other.id, period_id=previous.id, party_b_id=head.id)
            other_cycle = ContractModel(dept_id=allowed.id, period_id=next_period.id, party_b_id=head.id)
            approval = ContractModel(dept_id=other.id, period_id=next_period.id, approval_status="pending_review")
            db.add_all([
                permitted, other_dept, other_cycle, approval,
                PeriodOrgMappingModel(period_id=next_period.id, dept_id=allowed.id, row_number=1, source={}),
                EditorAuthModel(user_id=head.id, dept_id=allowed.id, module="contract"),
                FieldPermissionModel(
                    object_code="contract_target", field_code="weight", target_type="user",
                    target_value=str(head.id), permission_level="hidden",
                ),
            ])
            await db.flush()
            target = ContractTargetModel(contract_id=permitted.id, seq=1, index_name="权限测试指标", index_type="加分项", weight=100)
            db.add(target)
            # Deliberately grant action permissions to the roles. The service must
            # still reject an action that the selected identity cannot perform.
            for role_code, permission in (
                ("editor", "module_perf:contract:submit"),
                ("editor", "module_perf:contract:sign"),
            ):
                role_id = await db.scalar(select(RoleModel.id).where(RoleModel.code == role_code))
                menu_id = await db.scalar(select(MenuModel.id).where(MenuModel.permission == permission).limit(1))
                if await db.get(RoleMenusModel, (role_id, menu_id)) is None:
                    db.add(RoleMenusModel(role_id=role_id, menu_id=menu_id))
            await db.flush()
            return permitted.id, other_dept.id, other_cycle.id, approval.id, target.id, allowed.id, previous.id
    finally:
        await engine.dispose()


def test_contract_authorization_uses_identity_period_and_field_controls(test_client: TestClient) -> None:
    username = "phase1_contract_actor"
    asyncio.run(_seed_user(
        username=username, password=MULTI_PASSWORD,
        role_codes=["dept_head", "editor"], with_head_profile=False,
    ))
    allowed, other_dept, other_cycle, approval, target, dept, period = asyncio.run(_seed_contract_authorization())
    headers = _login(test_client, username, MULTI_PASSWORD)
    api = "/perf/contract"

    detail = test_client.get(f"{api}/detail/{allowed}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["targets"][0]["weight"] is None
    assert detail.json()["data"]["weight_total"] is None
    for denied in (other_dept, other_cycle):
        response = test_client.get(f"{api}/detail/{denied}", headers=headers)
        assert response.status_code == 403, response.text
    listing = test_client.get(f"{api}/list", headers=headers)
    assert listing.status_code == 200, listing.text
    ids = {item["id"] for item in listing.json()["data"]["items"]}
    assert allowed in ids and not {other_dept, other_cycle} & ids

    sheet = test_client.get(f"{api}/target/sheet", params={"dept_id": dept, "period_id": period}, headers=headers)
    assert sheet.status_code == 200, sheet.text
    assert sheet.json()["data"]["field_permissions"]["weight"] == "hidden"
    save = test_client.post(f"{api}/target/save", headers=headers, json={
        "dept_id": dept, "period_id": period, "contract_id": allowed,
        "targets": [{"id": target, "index_name": "权限测试指标", "index_type": "加分项", "weight": "200"}],
    })
    assert save.status_code == 403, save.text

    switch = test_client.post("/perf/user/identity/switch", headers=headers, json={"key": f"dept:editor:{dept}"})
    assert switch.status_code == 200, switch.text
    for action in ("target/submit", "sign"):
        denied = test_client.post(f"{api}/{action}", headers=headers, json={"contract_id": allowed, "party": "b"})
        assert denied.status_code == 403, denied.text

    # 管理员拥有全量数据范围，但审批资格仍按业务角色校验
    asyncio.run(_seed_user(
        username="phase1_super_actor", password=MULTI_PASSWORD,
        role_codes=[], with_head_profile=False, is_superuser=True,
    ))
    super_headers = _login(test_client, "phase1_super_actor", MULTI_PASSWORD)
    super_switch = test_client.post(
        "/perf/user/identity/switch", headers=super_headers, json={"key": "admin:SUPER_ADMIN:0"}
    )
    assert super_switch.status_code == 200, super_switch.text
    response = test_client.get(f"{api}/detail/{approval}", headers=super_headers)
    assert response.status_code == 200, response.text
    denied = test_client.post(f"{api}/approve", headers=super_headers, json={"contract_id": approval})
    assert denied.status_code == 403, denied.text


async def _mapping_fixture():
    from app.modules.perf.period.model import PeriodModel

    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            user = await db.scalar(select(UserModel).where(UserModel.username == "phase1_mapping_actor"))
            user.employee_no = "PHASE1-70001"
            dept = await db.scalar(select(DeptModel).where(DeptModel.code == DEPT_CODE))
            period = PeriodModel(period_code="test_phase1_import", name="测试-映射")
            if await db.scalar(select(DeptProfileModel.id).where(DeptProfileModel.dept_id == dept.id)) is None:
                db.add(DeptProfileModel(dept_id=dept.id))
            db.add(period)
            await db.flush()
            return period.id, [{
                "department": dept.name, "type": "经营体", "system": "测试", "dept_head": user.name,
                "dept_head_employee_no": user.employee_no, "bp": "", "emt": "", "contract_party_a": "",
            }]
    finally:
        await engine.dispose()


def test_mapping_repeat_and_unresolved_requests_are_transactional(
    test_client: TestClient, auth_headers: dict[str, str],
) -> None:
    asyncio.run(_seed_user(
        username="phase1_mapping_actor", password=MULTI_PASSWORD, role_codes=["dept_head"], with_head_profile=False,
    ))
    period, rows = asyncio.run(_mapping_fixture())
    url = f"/perf/org-mapping/{period}"
    unresolved_rows = [dict(rows[0], bp="未核验责任人")]
    preview = test_client.post(f"{url}/preview", headers=auth_headers, json={"rows": unresolved_rows})
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert not data["can_confirm"]
    rejected = test_client.post(f"{url}/confirm", headers=auth_headers, json={
        "rows": unresolved_rows, "preview_token": data["preview_token"],
    })
    assert rejected.status_code == 409, rejected.text

    for expected_added in (1, 0):
        preview = test_client.post(f"{url}/preview", headers=auth_headers, json={"rows": rows})
        assert preview.status_code == 200, preview.text
        data = preview.json()["data"]
        assert data["can_confirm"] and len(data["added"]) == expected_added
        confirmed = test_client.post(f"{url}/confirm", headers=auth_headers, json={
            "rows": rows, "preview_token": data["preview_token"],
        })
        assert confirmed.status_code == 200, confirmed.text
        assert len(confirmed.json()["data"]["grants"]) == 1
    detail = test_client.get(url, headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert len(detail.json()["data"]["rows"]) == len(detail.json()["data"]["grants"]) == 1


def test_superuser_admin_identity_is_default_without_business_roles(test_client: TestClient) -> None:
    """纯管理员没有可切换的业务身份，管理员身份必须直接生效，否则业务接口一直 403。"""
    asyncio.run(_seed_user(
        username="phase1_super_only", password=MULTI_PASSWORD,
        role_codes=[], with_head_profile=False, is_superuser=True,
    ))
    headers = _login(test_client, "phase1_super_only", MULTI_PASSWORD)
    options = test_client.get("/perf/user/identity/options", headers=headers)
    assert options.status_code == 200, options.text
    data = options.json()["data"]
    assert [item["key"] for item in data["items"]] == ["admin:SUPER_ADMIN:0"]
    assert data["active"] == "admin:SUPER_ADMIN:0"
    assert test_client.get("/perf/dashboard", headers=headers).status_code == 200
    assert test_client.get("/perf/user/list", headers=headers).status_code == 200
