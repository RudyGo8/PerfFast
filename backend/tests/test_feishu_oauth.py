"""飞书 OAuth 2.0 授权登录：接口契约、安全边界与审计。

走真实路由与 TestClient（Redis 由 conftest 内存替身承载），飞书开放平台 HTTP 调用
通过替换 httpx.AsyncClient 做协议级桩，覆盖：
- providers 开关、未开启/非法回跳地址/配置缺失的错误重定向；
- PKCE S256、state 原子一次性消费、票据 60 秒一次性兑换且 URL 不携带 JWT；
- 租户白名单 fail-closed、未绑定/停用/删除用户拒绝、禁止自动注册；
- 飞书 API 错误码中文提示与登录审计脱敏。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config.setting import settings
from app.core.redis_crud import RedisCURD
from app.modules.system.auth import feishu_oauth_service
from app.modules.system.log.model import LoginLogModel
from app.modules.system.user.model import UserModel
from app.utils.password_util import PwdUtil

FEISHU_OPEN_ID = "ou_test_open_id_0001"
FEISHU_USER_ID = "uid_test_feishu_0001"
FEISHU_TENANT = "tenant_test_001"
APP_ID = "cli_test_feishu_app"
APP_SECRET = "test-feishu-app-secret-not-real"
CALLBACK_URI = "http://127.0.0.1:8001/api/v1/system/auth/oauth/feishu/callback"
FRONTEND_LOGIN = "http://127.0.0.1:5180/#/login?redirect=%2Fdashboard"


@pytest.fixture(autouse=True)
def isolate_sqlite_operation_log(monkeypatch: pytest.MonkeyPatch) -> None:
    """SQLite 下关闭后台操作日志写入，避免与请求事务竞争；登录审计照常写入。"""
    if settings.DATABASE_TYPE == "sqlite":
        monkeypatch.setattr(settings, "OPERATION_RECORD_METHOD", [])


@pytest.fixture
def feishu_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "FEISHU_LOGIN_ENABLED", True)
    monkeypatch.setattr(settings, "FEISHU_APP_ID", APP_ID)
    monkeypatch.setattr(settings, "FEISHU_APP_SECRET", APP_SECRET)
    monkeypatch.setattr(settings, "FEISHU_REDIRECT_URI", CALLBACK_URI)
    monkeypatch.setattr(settings, "FEISHU_TENANT_WHITELIST", [FEISHU_TENANT])


class _FakeResponse:
    def __init__(self, data: object, status_code: int = 200) -> None:
        self._data = data
        self.status_code = status_code
        self.text = json.dumps(data)

    def json(self) -> object:
        return self._data


class _FakeFeishuClient:
    """替身 httpx.AsyncClient：按 URL 分发飞书 token / user_info 响应。"""

    calls: list[tuple[str, str, dict]] = []
    handler = None  # type: ignore[assignment]

    def __init__(self, timeout: float | None = None) -> None:
        self.timeout = timeout

    async def __aenter__(self) -> _FakeFeishuClient:
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def request(self, method: str, url: str, **kwargs: object) -> _FakeResponse:
        type(self).calls.append((method, url, dict(kwargs)))
        return type(self).handler(method, url, kwargs)


def _install_feishu_http(
    monkeypatch: pytest.MonkeyPatch,
    *,
    open_id: str = FEISHU_OPEN_ID,
    user_id: str | None = FEISHU_USER_ID,
    tenant_key: str | None = FEISHU_TENANT,
    token_response: tuple[object, int] | None = None,
    user_info_response: tuple[object, int] | None = None,
    raise_error: Exception | None = None,
) -> list[tuple[str, str, dict]]:
    _FakeFeishuClient.calls = []

    def handler(method: str, url: str, kwargs: dict) -> _FakeResponse:
        if raise_error is not None:
            raise raise_error
        if url == feishu_oauth_service._TOKEN_URL:
            data, status = token_response or (
                {"code": 0, "access_token": "u-feishu-token", "expires_in": 7200, "token_type": "Bearer"},
                200,
            )
            return _FakeResponse(data, status)
        if url == feishu_oauth_service._USER_INFO_URL:
            data, status = user_info_response or (
                {
                    "code": 0,
                    "msg": "success",
                    "data": {"open_id": open_id, "user_id": user_id, "tenant_key": tenant_key, "name": "飞书测试用户"},
                },
                200,
            )
            return _FakeResponse(data, status)
        raise AssertionError(f"unexpected feishu url: {url}")

    _FakeFeishuClient.handler = staticmethod(handler)
    monkeypatch.setattr(feishu_oauth_service.httpx, "AsyncClient", _FakeFeishuClient)
    return _FakeFeishuClient.calls


async def _seed_feishu_user(
    *,
    open_id: str = FEISHU_OPEN_ID,
    user_id: str | None = FEISHU_USER_ID,
    tenant_key: str = FEISHU_TENANT,
    status: int = 0,
    deleted: bool = False,
    employment_status: str = "active",
    username: str | None = None,
    old_open_id: str | None = None,
) -> str:
    """写入测试用户；feishu_open_id 默认等于 open_id，可用 old_open_id 模拟应用切换前的旧缓存。"""
    username = username or f"feishu_user_{uuid4().hex[:8]}"
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            conditions = [UserModel.feishu_open_id == open_id, UserModel.username == username]
            if old_open_id:
                conditions.append(UserModel.feishu_open_id == old_open_id)
            if tenant_key and user_id:
                conditions.append((UserModel.feishu_tenant_key == tenant_key) & (UserModel.feishu_user_id == user_id))
            existing_rows = (await db.execute(select(UserModel).where(or_(*conditions)))).scalars().all()
            for existing in existing_rows:
                await db.delete(existing)
            if existing_rows:
                await db.flush()
            user = UserModel(
                username=username,
                password=PwdUtil.hash_password("Feishu@123"),
                name="飞书测试用户",
                feishu_open_id=old_open_id or open_id,
                feishu_tenant_key=tenant_key,
                feishu_user_id=user_id,
                employment_status=employment_status,
                status=status,
                is_superuser=False,
            )
            if deleted:
                user.is_deleted = True
            db.add(user)
            await db.flush()
        return username
    finally:
        await engine.dispose()


async def _read_user_by_username(username: str) -> UserModel | None:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db:
            return (await db.execute(select(UserModel).where(UserModel.username == username))).scalars().first()
    finally:
        await engine.dispose()


async def _read_login_logs(username_like: str) -> list[LoginLogModel]:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db:
            rows = (await db.execute(select(LoginLogModel).where(LoginLogModel.username.like(f"%{username_like}%")).order_by(LoginLogModel.id.asc()))).scalars().all()
            return list(rows)
    finally:
        await engine.dispose()


def _query(location: str) -> dict[str, str]:
    parsed = urlsplit(location)
    # 前端 Hash 路由的查询串位于 fragment 内（`/#/login?...`）
    raw_query = parsed.query
    if not raw_query and "?" in parsed.fragment:
        raw_query = parsed.fragment.split("?", 1)[1]
    return {key: values[0] for key, values in parse_qs(raw_query).items()}


def _start_login(client: TestClient, redirect_uri: str = FRONTEND_LOGIN) -> str:
    response = client.get(
        "/system/auth/oauth/feishu/login",
        params={"redirect_uri": redirect_uri},
        follow_redirects=False,
    )
    assert response.status_code == 302
    return response.headers["location"]


def _state_from_authorize_url(location: str) -> tuple[str, dict[str, str]]:
    assert location.startswith(feishu_oauth_service._AUTHORIZE_URL + "?")
    params = _query(location)
    return params["state"], params


def _callback(client: TestClient, *, state: str | None, code: str | None = None, error: str | None = None) -> str:
    params: dict[str, str] = {}
    if state is not None:
        params["state"] = state
    if code is not None:
        params["code"] = code
    if error is not None:
        params["error"] = error
    response = client.get("/system/auth/oauth/feishu/callback", params=params, follow_redirects=False)
    assert response.status_code == 302
    return response.headers["location"]


def test_providers_reflect_feishu_switch(test_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "FEISHU_LOGIN_ENABLED", False)
    monkeypatch.setattr(settings, "FEISHU_APP_ID", APP_ID)
    monkeypatch.setattr(settings, "FEISHU_APP_SECRET", APP_SECRET)
    resp = test_client.get("/system/auth/oauth/providers")
    assert resp.status_code == 200, resp.text
    providers = {item["provider"]: item for item in resp.json()["data"]}
    assert providers["feishu"] == {"provider": "feishu", "label": "飞书", "enabled": False}

    monkeypatch.setattr(settings, "FEISHU_LOGIN_ENABLED", True)
    resp = test_client.get("/system/auth/oauth/providers")
    providers = {item["provider"]: item for item in resp.json()["data"]}
    assert providers["feishu"]["enabled"] is True


def test_feishu_login_disabled_or_bad_redirect_degrades_to_error_redirect(test_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "FEISHU_LOGIN_ENABLED", False)
    location = _start_login(test_client)
    assert location.startswith(FRONTEND_LOGIN + "&")
    assert _query(location)["oauth_error"] == "飞书登录未开启"

    monkeypatch.setattr(settings, "FEISHU_LOGIN_ENABLED", True)
    monkeypatch.setattr(settings, "FEISHU_APP_ID", APP_ID)
    monkeypatch.setattr(settings, "FEISHU_APP_SECRET", APP_SECRET)
    location = _start_login(test_client, "https://evil.example.com/login")
    assert location.startswith(settings.OAUTH_FRONTEND_FALLBACK + "?")
    assert _query(location)["oauth_error"] == "非法的回跳地址"

    # 缺少应用密钥：不泄露配置细节，返回中文提示
    monkeypatch.setattr(settings, "FEISHU_APP_SECRET", "")
    location = _start_login(test_client)
    assert _query(location)["oauth_error"] == "飞书登录配置不完整，请联系管理员"


def test_feishu_login_builds_pkce_authorize_url(test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _install_feishu_http(monkeypatch)
    location = _start_login(test_client)
    state, params = _state_from_authorize_url(location)
    assert state
    assert params["client_id"] == APP_ID
    assert params["response_type"] == "code"
    assert params["redirect_uri"] == CALLBACK_URI
    assert params["code_challenge_method"] == "S256"
    assert len(params["code_challenge"]) >= 43

    # 回调内用 state 取回 code_verifier，并与授权 URL 的 challenge 核对 S256
    username = asyncio.run(_seed_feishu_user(open_id=FEISHU_OPEN_ID))
    client = test_client
    token_calls: list[dict] = []

    def handler(method: str, url: str, kwargs: dict) -> _FakeResponse:
        token_calls.append({"method": method, "url": url, "kwargs": kwargs})
        if url == feishu_oauth_service._TOKEN_URL:
            return _FakeResponse({"code": 0, "access_token": "u-token", "expires_in": 7200, "token_type": "Bearer"})
        return _FakeResponse(
            {"code": 0, "data": {"open_id": FEISHU_OPEN_ID, "user_id": FEISHU_USER_ID, "tenant_key": FEISHU_TENANT, "name": "测试"}}
        )

    _FakeFeishuClient.handler = staticmethod(handler)
    monkeypatch.setattr(feishu_oauth_service.httpx, "AsyncClient", _FakeFeishuClient)
    location = _callback(client, state=state, code="auth-code-1")
    assert "oauth_ticket=" in location
    token_call = next(call for call in token_calls if call["url"] == feishu_oauth_service._TOKEN_URL)
    payload = token_call["kwargs"]["json"]
    assert payload["grant_type"] == "authorization_code"
    assert payload["client_id"] == APP_ID
    assert payload["client_secret"] == APP_SECRET
    assert payload["code"] == "auth-code-1"
    assert payload["redirect_uri"] == CALLBACK_URI
    expected_challenge = base64.urlsafe_b64encode(hashlib.sha256(payload["code_verifier"].encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    assert expected_challenge == params["code_challenge"]
    assert asyncio.run(_read_login_logs(username))  # 成功审计存在


def test_feishu_callback_ticket_is_one_time_and_never_puts_jwt_in_url(test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _install_feishu_http(monkeypatch)
    username = asyncio.run(_seed_feishu_user(open_id=FEISHU_OPEN_ID))

    locations: list[tuple[str, int | None]] = []
    original_set = RedisCURD.set

    async def spy_set(self: RedisCURD, key: str, value: object, expire: int | None = None) -> bool:
        locations.append((key, expire))
        return await original_set(self, key, value, expire)

    monkeypatch.setattr(RedisCURD, "set", spy_set)

    state, _ = _state_from_authorize_url(_start_login(test_client))
    callback_location = _callback(test_client, state=state, code="auth-code-2")

    parsed = urlsplit(callback_location)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == "http://127.0.0.1:5180/"
    assert parsed.fragment.startswith("/login?redirect=%2Fdashboard&oauth_ticket=")
    query = _query(callback_location)
    assert query["redirect"] == "/dashboard"
    assert query["oauth_ticket"]
    assert "access_token" not in callback_location
    assert "refresh_token" not in callback_location
    assert "auth-code-2" not in callback_location

    state_key = next(key for key, expire in locations if key.startswith(feishu_oauth_service.FEISHU_STATE_PREFIX))
    ticket_key = next(key for key, expire in locations if key.startswith(feishu_oauth_service.FEISHU_TICKET_PREFIX))
    ttl_by_key = dict(locations)
    assert ttl_by_key[state_key] == settings.OAUTH_STATE_TTL
    assert ttl_by_key[ticket_key] == 60

    ticket = query["oauth_ticket"]
    exchanged = test_client.post("/system/auth/oauth/ticket/exchange", json={"ticket": ticket})
    assert exchanged.status_code == 200, exchanged.text
    data = exchanged.json()["data"]
    assert data["access_token"] and data["refresh_token"] and data["token_type"] == "Bearer"
    assert data["expires_in"] > 0

    # 同一票据二次兑换被拒绝（原子消费）
    replay = test_client.post("/system/auth/oauth/ticket/exchange", json={"ticket": ticket})
    assert replay.status_code == 400
    assert replay.json()["msg"] == "登录票据无效或已过期，请重新登录"

    logs = asyncio.run(_read_login_logs(username))
    assert any(log.status == 1 and log.msg == "飞书授权登录成功" for log in logs)
    assert len(calls) >= 2


def test_feishu_callback_state_is_atomic_and_consumed_once(test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _install_feishu_http(monkeypatch)
    asyncio.run(_seed_feishu_user(open_id=FEISHU_OPEN_ID))
    state, _ = _state_from_authorize_url(_start_login(test_client))

    first = _callback(test_client, state=state, code="auth-code-3")
    assert _query(first).get("oauth_ticket")

    replay = _callback(test_client, state=state, code="auth-code-3")
    assert replay.startswith(settings.OAUTH_FRONTEND_FALLBACK + "?")
    assert _query(replay)["oauth_error"] == "登录状态已失效，请重新发起飞书登录"

    missing = _callback(test_client, state="not-exists", code="auth-code-3")
    assert _query(missing)["oauth_error"] == "登录状态已失效，请重新发起飞书登录"


def test_feishu_callback_cancel_consumes_state(test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _install_feishu_http(monkeypatch)
    state, _ = _state_from_authorize_url(_start_login(test_client))

    canceled = _callback(test_client, state=state, error="access_denied")
    parsed = urlsplit(canceled)
    assert parsed.fragment.startswith("/login?redirect=%2Fdashboard&")
    assert _query(canceled)["oauth_error"] == "您已取消飞书授权"
    assert calls == []

    replay = _callback(test_client, state=state, code="auth-code-4")
    assert _query(replay)["oauth_error"] == "登录状态已失效，请重新发起飞书登录"


@pytest.mark.parametrize(
    ("whitelist", "tenant_key", "expected_error"),
    [
        ([], FEISHU_TENANT, "飞书登录暂不可用：未配置可信企业租户"),
        (["other_tenant"], FEISHU_TENANT, "仅允许本企业成员使用飞书登录"),
    ],
)
def test_feishu_callback_requires_trusted_tenant(
    test_client: TestClient,
    feishu_settings: None,
    monkeypatch: pytest.MonkeyPatch,
    whitelist: list[str],
    tenant_key: str,
    expected_error: str,
) -> None:
    monkeypatch.setattr(settings, "FEISHU_TENANT_WHITELIST", whitelist)
    _install_feishu_http(monkeypatch, tenant_key=tenant_key)
    asyncio.run(_seed_feishu_user(open_id=FEISHU_OPEN_ID))
    state, _ = _state_from_authorize_url(_start_login(test_client))

    location = _callback(test_client, state=state, code="auth-code-5")
    assert _query(location)["oauth_error"] == expected_error
    assert "oauth_ticket" not in _query(location)


def test_feishu_callback_rejects_unbound_disabled_and_deleted_users(test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch) -> None:
    # 未绑定：不自动注册、不按姓名匹配
    open_unbound = "ou_unbound_00000001"
    uid_unbound = "uid_unbound_00000001"
    _install_feishu_http(monkeypatch, open_id=open_unbound, user_id=uid_unbound)
    state, _ = _state_from_authorize_url(_start_login(test_client))
    location = _callback(test_client, state=state, code="auth-code-6")
    assert _query(location)["oauth_error"] == "该飞书账号未绑定系统用户，请联系管理员"
    assert "oauth_ticket" not in _query(location)

    # 停用账号
    open_disabled = "ou_disabled_00000001"
    uid_disabled = "uid_disabled_00000001"
    asyncio.run(_seed_feishu_user(open_id=open_disabled, user_id=uid_disabled, status=1))
    _install_feishu_http(monkeypatch, open_id=open_disabled, user_id=uid_disabled)
    state, _ = _state_from_authorize_url(_start_login(test_client))
    location = _callback(test_client, state=state, code="auth-code-7")
    assert _query(location)["oauth_error"] == "该账号已停用，无法登录"
    assert "oauth_ticket" not in _query(location)

    # 已删除账号
    open_deleted = "ou_deleted_00000001"
    uid_deleted = "uid_deleted_00000001"
    asyncio.run(_seed_feishu_user(open_id=open_deleted, user_id=uid_deleted, deleted=True))
    _install_feishu_http(monkeypatch, open_id=open_deleted, user_id=uid_deleted)
    state, _ = _state_from_authorize_url(_start_login(test_client))
    location = _callback(test_client, state=state, code="auth-code-8")
    assert _query(location)["oauth_error"] == "该账号已删除，无法登录"

    # 离职账号（在职状态独立于人工停用）
    open_resigned = "ou_resigned_0000001"
    uid_resigned = "uid_resigned_0000001"
    asyncio.run(_seed_feishu_user(open_id=open_resigned, user_id=uid_resigned, employment_status="resigned"))
    _install_feishu_http(monkeypatch, open_id=open_resigned, user_id=uid_resigned)
    state, _ = _state_from_authorize_url(_start_login(test_client))
    location = _callback(test_client, state=state, code="auth-code-8b")
    assert _query(location)["oauth_error"] == "该账号已离职，无法登录"

    # 审计：失败日志 username 为脱敏后的 open_id，不落明文
    logs = asyncio.run(_read_login_logs("feishu_"))
    assert logs
    assert all(open_unbound not in (log.username or "") and open_unbound not in (log.msg or "") for log in logs)


@pytest.mark.parametrize(
    ("token_response", "user_info_response", "raise_error", "expected"),
    [
        (({"code": 20003, "error_description": "code invalid"}, 400), None, None, "飞书授权码无效或已使用，请重新登录"),
        (({"code": 20049, "error_description": "pkce"}, 400), None, None, "飞书登录校验失败，请重新发起登录"),
        (None, ({"code": 20005, "msg": "invalid token"}, 400), None, "飞书授权已失效，请重新登录"),
        (None, None, httpx.ConnectError("boom"), "飞书服务暂时不可用，请稍后重试"),
    ],
)
def test_feishu_callback_maps_feishu_api_errors(
    test_client: TestClient,
    feishu_settings: None,
    monkeypatch: pytest.MonkeyPatch,
    token_response: tuple[object, int] | None,
    user_info_response: tuple[object, int] | None,
    raise_error: Exception | None,
    expected: str,
) -> None:
    _install_feishu_http(
        monkeypatch,
        token_response=token_response,
        user_info_response=user_info_response,
        raise_error=raise_error,
    )
    asyncio.run(_seed_feishu_user(open_id=FEISHU_OPEN_ID))
    state, _ = _state_from_authorize_url(_start_login(test_client))

    location = _callback(test_client, state=state, code="auth-code-9")
    assert _query(location)["oauth_error"] == expected
    assert "oauth_ticket" not in _query(location)


def test_ticket_exchange_validates_ticket_presence(test_client: TestClient) -> None:
    short = test_client.post("/system/auth/oauth/ticket/exchange", json={"ticket": "short"})
    assert short.status_code == 422

    unknown = test_client.post("/system/auth/oauth/ticket/exchange", json={"ticket": "x" * 40})
    assert unknown.status_code == 400
    assert unknown.json()["msg"] == "登录票据无效或已过期，请重新登录"


def test_generic_oauth_entry_refuses_feishu(monkeypatch: pytest.MonkeyPatch) -> None:
    """通用 oauth 流程（会按 openid 自动注册）不得承接飞书。"""
    from app.modules.system.auth.oauth_service import start_oauth_login

    async def run() -> str:
        return await start_oauth_login(
            request=None,  # type: ignore[arg-type]
            redis=None,  # type: ignore[arg-type]
            provider="feishu",
            redirect_uri="http://127.0.0.1:5180/login",
        )

    location = asyncio.run(run())
    assert _query(location)["oauth_error"] == "请使用飞书授权登录专用入口"


def test_feishu_login_matches_by_user_id_and_refreshes_open_id_cache(
    test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """更换飞书应用后 open_id 变化：按 tenant_key + user_id 登录成功并自动更新缓存。"""
    old_open_id = "ou_old_app_open_id_0001"
    new_open_id = "ou_new_app_open_id_0001"
    username = asyncio.run(_seed_feishu_user(open_id=new_open_id, old_open_id=old_open_id))
    _install_feishu_http(monkeypatch, open_id=new_open_id)
    state, _ = _state_from_authorize_url(_start_login(test_client))
    location = _callback(test_client, state=state, code="auth-code-open-id")
    assert _query(location).get("oauth_ticket")
    user = asyncio.run(_read_user_by_username(username))
    assert user is not None and user.feishu_open_id == new_open_id


def test_feishu_login_rejects_missing_user_id(
    test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_feishu_http(monkeypatch, user_id=None)
    asyncio.run(_seed_feishu_user())
    state, _ = _state_from_authorize_url(_start_login(test_client))
    location = _callback(test_client, state=state, code="auth-code-no-uid")
    assert _query(location)["oauth_error"] == "飞书身份信息缺少 user_id，请检查应用权限或联系管理员"
    assert "oauth_ticket" not in _query(location)


def test_feishu_login_does_not_fallback_to_open_id(
    test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """迁移后仅按 tenant_key + user_id 匹配：open_id 相同的旧绑定不再兜底放行。"""
    asyncio.run(_seed_feishu_user(open_id=FEISHU_OPEN_ID, user_id="uid_other_account_0001"))
    _install_feishu_http(monkeypatch, open_id=FEISHU_OPEN_ID, user_id=FEISHU_USER_ID)
    state, _ = _state_from_authorize_url(_start_login(test_client))
    location = _callback(test_client, state=state, code="auth-code-no-fallback")
    assert _query(location)["oauth_error"] == "该飞书账号未绑定系统用户，请联系管理员"


def test_feishu_login_rejects_identity_conflict_with_other_account(
    test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """两个身份 ID 指向不同账号：拒绝登录，且不覆盖任何一方绑定。"""
    matched_username = asyncio.run(
        _seed_feishu_user(open_id="ou_matched_old_id_0001", user_id=FEISHU_USER_ID, username=f"matched_{uuid4().hex[:6]}")
    )
    holder_username = asyncio.run(
        _seed_feishu_user(open_id=FEISHU_OPEN_ID, user_id="uid_holder_account_01", username=f"holder_{uuid4().hex[:6]}")
    )
    _install_feishu_http(monkeypatch, open_id=FEISHU_OPEN_ID, user_id=FEISHU_USER_ID)
    state, _ = _state_from_authorize_url(_start_login(test_client))
    location = _callback(test_client, state=state, code="auth-code-conflict")
    assert _query(location)["oauth_error"] == "飞书身份绑定冲突，请联系管理员"
    matched_user = asyncio.run(_read_user_by_username(matched_username))
    holder = asyncio.run(_read_user_by_username(holder_username))
    assert matched_user is not None and matched_user.feishu_open_id == "ou_matched_old_id_0001"
    assert holder is not None and holder.feishu_open_id == FEISHU_OPEN_ID


def test_feishu_login_concurrent_open_id_updates_are_consistent(
    test_client: TestClient, feishu_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """并发回调更新同一账号 open_id：不抛出数据库异常，登录均可完成且缓存一致。"""
    new_open_id = "ou_concurrent_open_0001"
    username = asyncio.run(_seed_feishu_user(open_id="ou_concurrent_old_0001"))
    _install_feishu_http(monkeypatch, open_id=new_open_id)

    # 用两个独立会话并发调用身份匹配（SQLite 下通过 WAL/busy_timeout 串行化写入）
    async def concurrent_two() -> None:
        from sqlalchemy.ext.asyncio import async_sessionmaker

        engine = create_async_engine(settings.ASYNC_DB_URI)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async def one() -> None:
                async with maker() as db:
                    await feishu_oauth_service._match_bound_user(
                        db, tenant_key=FEISHU_TENANT, user_id=FEISHU_USER_ID, open_id=new_open_id
                    )
                    await db.commit()

            await asyncio.gather(one(), one())
        finally:
            await engine.dispose()

    asyncio.run(concurrent_two())
    user = asyncio.run(_read_user_by_username(username))
    assert user is not None and user.feishu_open_id == new_open_id
