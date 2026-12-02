"""身份切换与普通账号登录的 HTTP 契约（M01/M02）。

这些用例走真实路由与会话（Redis 由 conftest 的内存替身承载），验证：
- 普通 USER 账号可登录、可取当前用户信息，但拿不到绩效业务接口权限；
- 多身份用户能列出自己的身份、切换后按钮角色收敛、退出后恢复聚合；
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
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.utils.password_util import PwdUtil

MULTI_USER = "identity_multi"
MULTI_PASSWORD = "Identity@123"
PLAIN_USER = "identity_plain"
PLAIN_PASSWORD = "Plain@12345"
DEPT_CODE = "E2E-IDENT"


async def _seed_user(*, username: str, password: str, role_codes: list[str], with_head_profile: bool) -> None:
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
    asyncio.run(_seed_user(username=PLAIN_USER, password=PLAIN_PASSWORD, role_codes=["USER"], with_head_profile=False))
    headers = _login(test_client, PLAIN_USER, PLAIN_PASSWORD)

    current = test_client.get("/system/user/current/info", headers=headers)
    assert current.status_code == 200, current.text
    assert current.json()["data"]["username"] == PLAIN_USER

    forbidden = test_client.get("/perf/user/list", headers=headers)
    assert forbidden.status_code == 403, forbidden.text

    identity = test_client.get("/perf/user/identity/options", headers=headers)
    assert identity.status_code == 200, identity.text
    assert identity.json()["data"]["items"] == []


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
    assert data["active"] is None
    assert data["default_key"] == keys[0]

    switched = test_client.post("/perf/user/identity/switch", json={"key": keys[0]}, headers=headers)
    assert switched.status_code == 200, switched.text
    assert switched.json()["data"]["active"] == keys[0]

    current = test_client.get("/system/user/current/info", headers=headers)
    assert current.status_code == 200, current.text
    role_codes = {role["code"] for role in current.json()["data"]["roles"]}
    assert role_codes == {"dept_head"}, "切换身份后只回显该业务角色，避免按钮权限串权"

    rejected = test_client.post("/perf/user/identity/switch", json={"key": "role:system_admin:0"}, headers=headers)
    assert rejected.status_code == 403, rejected.text

    reset = test_client.delete("/perf/user/identity", headers=headers)
    assert reset.status_code == 200, reset.text
    assert reset.json()["data"]["active"] is None
