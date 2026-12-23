"""飞书 OAuth 2.0 授权登录（企业自建应用扫码授权）。

流程依据飞书开放平台官方文档：
- 授权入口：https://accounts.feishu.cn/open-apis/authen/v1/authorize（PKCE S256）
- 换取用户访问令牌：POST https://open.feishu.cn/open-apis/authen/v2/oauth/token
  （授权页仅支持搭配 v2 令牌端点完成 PKCE；v3 端点会返回 20049 PKCE 校验失败）
- 获取授权用户身份：GET https://open.feishu.cn/open-apis/authen/v1/user_info

安全约定：
- `state` 与 PKCE `code_verifier` 存 Redis，回调时原子消费（GET+DEL），重复使用直接失效；
- 只允许白名单内的企业租户（`user_info.tenant_key`）登录，未配置白名单时 fail-closed；
- 身份主键为租户级 `(feishu_tenant_key, feishu_user_id)`，`feishu_open_id` 仅作当前应用缓存，
  登录成功后自动校验并回写；不以姓名/手机号/邮箱匹配，不自动注册、不自动分配角色；
- 回调不在 URL 中携带 JWT：换取登录态后签发 60 秒一次性票据，由前端调用
  `POST /system/auth/oauth/ticket/exchange` 换取系统 JWT；
- 回跳地址只允许 `OAUTH_ALLOWED_HOSTS` 内的来源，防止开放重定向；
- 审计日志（`sys_login_log`）与运行日志均不记录 App Secret、访问令牌、授权码与明文 open_id。
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

import httpx
import ua_parser
from fastapi import Request
from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config.setting import settings
from app.core.base_schema import JWTOutSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.redis_crud import RedisCURD
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel
from app.utils.ip_local_util import IpLocalUtil, get_client_ip

from .oauth_service import _callback_url, _frontend_error_redirect
from .service import LoginService, _write_login_log

FEISHU_LOGIN_TYPE = "oauth_feishu"
FEISHU_STATE_PREFIX = "oauth_state:feishu:"
FEISHU_TICKET_PREFIX = "oauth_ticket:"
FEISHU_TICKET_TTL_SECONDS = 60

_AUTHORIZE_URL = "https://accounts.feishu.cn/open-apis/authen/v1/authorize"
_TOKEN_URL = "https://open.feishu.cn/open-apis/authen/v2/oauth/token"
_USER_INFO_URL = "https://open.feishu.cn/open-apis/authen/v1/user_info"
_TENANT_TOKEN_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
_CONTACT_USER_URL = "https://open.feishu.cn/open-apis/contact/v3/users"

# 飞书开放平台常见错误码 → 前端可读的中文提示（不向用户透出原始错误描述）
_FEISHU_ERROR_MESSAGES: dict[int, str] = {
    20001: "飞书授权参数不完整，请重新登录",
    20002: "飞书登录配置异常，请联系管理员",
    20003: "飞书授权码无效或已使用，请重新登录",
    20004: "飞书授权已过期，请重新登录",
    20005: "飞书授权已失效，请重新登录",
    20008: "飞书用户不存在，无法登录",
    20009: "应用未对当前企业开放，请联系管理员",
    20010: "当前账号无权使用该应用，请联系管理员",
    20021: "飞书账号已离职，无法登录",
    20022: "飞书账号已被冻结，无法登录",
    20023: "飞书账号未注册，无法登录",
    20024: "飞书授权信息不匹配，请重新登录",
    20048: "飞书登录配置异常，请联系管理员",
    20049: "飞书登录校验失败，请重新发起登录",
    20063: "飞书授权请求异常，请重新登录",
    20065: "飞书授权码已使用，请重新登录",
    20066: "飞书账号状态异常，无法登录",
    20069: "飞书登录应用未启用，请联系管理员",
    20071: "飞书回调地址不匹配，请联系管理员",
}


def _require_credentials() -> tuple[str, str]:
    """读取飞书应用凭据；缺失按部署配置不全处理，绝不把密钥写进日志。"""
    app_id = (settings.FEISHU_APP_ID or "").strip()
    app_secret = (settings.FEISHU_APP_SECRET or "").strip()
    if not app_id or not app_secret:
        logger.error("飞书 OAuth 登录未配置（FEISHU_APP_ID / FEISHU_APP_SECRET 为空）")
        raise CustomException(msg="飞书登录配置不完整，请联系管理员")
    return app_id, app_secret


def feishu_callback_url(request: Request) -> str:
    """飞书开放平台登记的授权回调地址；未显式配置时按当前请求地址推导。"""
    configured = (settings.FEISHU_REDIRECT_URI or "").strip()
    if configured:
        return configured
    return _callback_url(request, "feishu")


def _pkce_pair() -> tuple[str, str]:
    """生成 PKCE verifier / S256 challenge（verifier 满足飞书 43–128 位字符集要求）。"""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _validate_frontend_redirect(redirect_uri: str) -> str:
    """校验前端回跳地址：只允许 http(s) 且主机命中 OAUTH_ALLOWED_HOSTS，防止开放重定向。"""
    raw = (redirect_uri or "").strip()
    if not raw or any(char in raw for char in "\r\n\t"):
        raise CustomException(msg="非法的回跳地址")
    try:
        parsed = urlsplit(raw)
    except ValueError:
        raise CustomException(msg="非法的回跳地址")
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise CustomException(msg="非法的回跳地址")
    if parsed.username or parsed.password:
        raise CustomException(msg="非法的回跳地址")
    # 前端使用 Hash 路由（`/#/login?redirect=...`），fragment 属于站内路由，放行但主机仍受白名单约束
    host = (parsed.hostname or "").strip("[]").lower()
    allowed_hosts = settings.OAUTH_ALLOWED_HOSTS or []
    if allowed_hosts == ["*"]:
        return raw
    for entry in allowed_hosts:
        candidate = (entry or "").strip().lower()
        if not candidate:
            continue
        if candidate.startswith("*."):
            base = candidate[2:].strip("[]")
            if host == base or host.endswith("." + base):
                return raw
            continue
        bare = candidate.strip("[]")
        if host == bare or host.endswith("." + bare):
            return raw
    raise CustomException(msg="非法的回跳地址")


def _append_query_param(url: str, key: str, value: str) -> str:
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urlencode({key: value})}"


def _mask_open_id(open_id: str | None) -> str:
    """日志/审计中的飞书 open_id 脱敏展示。"""
    if not open_id:
        return "feishu"
    if len(open_id) <= 8:
        return "feishu_****"
    return f"feishu_{open_id[:4]}****{open_id[-4:]}"


def _error_message(code: Any, default: str) -> str:
    if isinstance(code, int) and code in _FEISHU_ERROR_MESSAGES:
        return _FEISHU_ERROR_MESSAGES[code]
    return default


async def _request_json(
    method: str,
    url: str,
    *,
    default_error: str,
    **kwargs: Any,
) -> dict[str, Any]:
    """请求飞书开放平台并解析 JSON；日志只保留状态码与错误码，不回显请求体/响应体。"""
    timeout = settings.HTTPX_DEFAULT_TIMEOUT
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(method, url, **kwargs)
    except httpx.HTTPError:
        logger.warning("飞书开放平台请求失败: {} {}", method, url)
        raise CustomException(msg="飞书服务暂时不可用，请稍后重试")

    try:
        data = response.json()
    except (json.JSONDecodeError, ValueError):
        logger.warning("飞书开放平台返回非 JSON 响应: status={} url={}", response.status_code, url)
        raise CustomException(msg="飞书服务返回异常，请稍后重试")
    if not isinstance(data, dict):
        logger.warning("飞书开放平台返回格式异常: status={} url={}", response.status_code, url)
        raise CustomException(msg="飞书服务返回异常，请稍后重试")

    code = data.get("code")
    if response.status_code >= 400 or code not in (None, 0):
        logger.warning("飞书开放平台业务失败: status={} code={} url={}", response.status_code, code, url)
        raise CustomException(msg=_error_message(code, default_error))
    return data


async def _exchange_user_access_token(
    *,
    app_id: str,
    app_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> dict[str, Any]:
    """授权码 + PKCE verifier 换取飞书 user_access_token（v2 端点，JSON 提交）。"""
    return await _request_json(
        "POST",
        _TOKEN_URL,
        default_error="飞书授权登录失败，请重新发起登录",
        json={
            "grant_type": "authorization_code",
            "client_id": app_id,
            "client_secret": app_secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        },
    )


async def _fetch_user_info(access_token: str) -> dict[str, Any]:
    """用飞书 user_access_token 获取授权用户身份（open_id / tenant_key 等）。"""
    data = await _request_json(
        "GET",
        _USER_INFO_URL,
        default_error="飞书用户信息获取失败，请重新登录",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    profile = data.get("data")
    if not isinstance(profile, dict):
        raise CustomException(msg="飞书用户信息格式异常，无法登录")
    return profile


def _check_tenant(tenant_key: str) -> None:
    """企业租户白名单校验：未配置可信租户时禁止任何飞书登录。"""
    whitelist = {str(item).strip().casefold() for item in settings.FEISHU_TENANT_WHITELIST if str(item).strip()}
    if not whitelist:
        raise CustomException(msg="飞书登录暂不可用：未配置可信企业租户")
    if not tenant_key or tenant_key.casefold() not in whitelist:
        raise CustomException(msg="仅允许本企业成员使用飞书登录")


async def fetch_feishu_open_id(user_id: str) -> str:
    """按飞书租户级 user_id 查询当前应用下的 open_id（迁移/核验脚本使用）。"""
    app_id, app_secret = _require_credentials()
    token_data = await _request_json(
        "POST",
        _TENANT_TOKEN_URL,
        default_error="飞书应用认证失败，请联系管理员",
        json={"app_id": app_id, "app_secret": app_secret},
    )
    tenant_token = str(token_data.get("tenant_access_token") or "").strip()
    if not tenant_token:
        raise CustomException(msg="飞书应用认证失败，请联系管理员")
    data = await _request_json(
        "GET",
        f"{_CONTACT_USER_URL}/{quote(user_id, safe='')}",
        default_error="飞书用户信息获取失败",
        params={"user_id_type": "user_id"},
        headers={"Authorization": f"Bearer {tenant_token}"},
    )
    payload = data.get("data")
    user = payload.get("user") if isinstance(payload, dict) else None
    open_id = str(user.get("open_id") or "").strip() if isinstance(user, dict) else ""
    if not open_id:
        raise CustomException(msg="飞书用户信息不完整，无法校验身份")
    return open_id


async def _match_bound_user(db: AsyncSession, *, tenant_key: str, user_id: str, open_id: str) -> UserModel:
    """按租户级 `(tenant_key, user_id)` 精确匹配既有用户，并在校验通过后刷新 open_id 缓存。"""
    user = (
        await db.scalars(
            select(UserModel)
            .where(UserModel.feishu_tenant_key == tenant_key, UserModel.feishu_user_id == user_id)
            .options(selectinload(UserModel.roles).selectinload(RoleModel.menus))
            .with_for_update()
        )
    ).first()
    if user is None:
        raise CustomException(msg="该飞书账号未绑定系统用户，请联系管理员")
    if user.is_deleted:
        raise CustomException(msg="该账号已删除，无法登录")
    if user.status != 0:
        raise CustomException(msg="该账号已停用，无法登录")
    if user.employment_status != "active":
        raise CustomException(msg="该账号已离职，无法登录")

    # 两个身份 ID 指向不同账号：拒绝登录并告警，不静默覆盖任何一方绑定。
    holder = await db.scalar(
        select(UserModel.id).where(UserModel.feishu_open_id == open_id, UserModel.id != user.id)
    )
    if holder is not None:
        logger.warning("飞书身份绑定冲突: open_id={} 已绑定到其他账号 id={}", _mask_open_id(open_id), holder)
        raise CustomException(msg="飞书身份绑定冲突，请联系管理员")

    if user.feishu_open_id != open_id:
        user.feishu_open_id = open_id
        try:
            await db.flush()
            # 身份缓存更新提交成功后才能签发登录凭证，避免事务失败却已下发会话。
            await db.commit()
        except IntegrityError:
            await db.rollback()
            logger.warning("飞书身份绑定冲突（唯一约束）: open_id={}", _mask_open_id(open_id))
            raise CustomException(msg="飞书身份绑定冲突，请联系管理员") from None
    return user


async def _write_feishu_login_log(
    request: Request,
    redis: Redis,
    *,
    username: str,
    status: int,
    msg: str,
    db: AsyncSession | None = None,
) -> None:
    """记录飞书登录审计（成功/失败共用），只写入脱敏后的用户名与提示。"""
    ua_result = ua_parser.parse(request.headers.get("user-agent") or "")
    request_ip = get_client_ip(request)
    login_location = await IpLocalUtil.resolve_location(redis, request_ip)
    await _write_login_log(
        username=username[:64] or "feishu",
        status=status,
        login_ip=request_ip,
        login_location=login_location,
        request_os=ua_result.os.family if ua_result.os else "Unknown",
        request_browser=ua_result.user_agent.family if ua_result.user_agent else "Unknown",
        msg=msg[:255],
        db=db,
    )


async def _save_feishu_state(
    *,
    redis: Redis,
    state: str,
    frontend_redirect: str,
    redirect_uri: str,
    code_verifier: str,
) -> None:
    ok = await RedisCURD(redis).set(
        f"{FEISHU_STATE_PREFIX}{state}",
        json.dumps(
            {
                "provider": "feishu",
                "frontend_redirect": frontend_redirect,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            }
        ),
        expire=settings.OAUTH_STATE_TTL,
    )
    if not ok:
        raise CustomException(msg="登录状态保存失败，请重试")


def _parse_state(raw: Any) -> dict[str, Any] | None:
    if not raw:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="ignore")
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


async def start_feishu_login(
    *,
    request: Request,
    redis: Redis,
    redirect_uri: str | None,
) -> str:
    """飞书授权入口：校验回跳地址、生成 state + PKCE，返回飞书官方授权页地址（失败降级为错误重定向）。"""
    fallback = settings.OAUTH_FRONTEND_FALLBACK
    if not settings.FEISHU_LOGIN_ENABLED:
        target = fallback
        if redirect_uri:
            try:
                target = _validate_frontend_redirect(redirect_uri)
            except CustomException:
                target = fallback
        return _frontend_error_redirect(target, "飞书登录未开启")
    try:
        frontend = _validate_frontend_redirect(redirect_uri or "")
    except CustomException as e:
        return _frontend_error_redirect(fallback, e.msg)

    try:
        app_id, _ = _require_credentials()
        callback_url = feishu_callback_url(request)
        code_verifier, code_challenge = _pkce_pair()
        state = secrets.token_urlsafe(32)
        await _save_feishu_state(
            redis=redis,
            state=state,
            frontend_redirect=frontend,
            redirect_uri=callback_url,
            code_verifier=code_verifier,
        )
        params = {
            "client_id": app_id,
            "response_type": "code",
            "redirect_uri": callback_url,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{_AUTHORIZE_URL}?{urlencode(params)}"
    except CustomException as e:
        return _frontend_error_redirect(frontend, e.msg)
    except Exception:
        logger.exception("飞书 OAuth 授权入口处理失败")
        return _frontend_error_redirect(frontend, "登录服务暂时不可用，请稍后重试")


async def finish_feishu_login(
    *,
    request: Request,
    redis: Redis,
    db: AsyncSession,
    code: str | None,
    state: str | None,
    error: str | None = None,
) -> str:
    """飞书回调：原子消费 state → 授权码换取令牌 → 取用户身份 → 租户/绑定/状态校验 → 一次性票据回跳。"""
    fallback = settings.OAUTH_FRONTEND_FALLBACK
    if not settings.FEISHU_LOGIN_ENABLED:
        return _frontend_error_redirect(fallback, "飞书登录未开启")

    raw = await RedisCURD(redis).getdel(f"{FEISHU_STATE_PREFIX}{state}") if state else None
    payload = _parse_state(raw)
    if not payload or payload.get("provider") != "feishu":
        await _write_feishu_login_log(request, redis, username="feishu", status=2, msg="飞书登录状态无效或已过期", db=db)
        return _frontend_error_redirect(fallback, "登录状态已失效，请重新发起飞书登录")

    frontend = str(payload.get("frontend_redirect") or fallback).strip() or fallback
    if error:
        message = "您已取消飞书授权" if error == "access_denied" else "飞书授权失败，请重试"
        await _write_feishu_login_log(request, redis, username="feishu", status=2, msg=message, db=db)
        return _frontend_error_redirect(frontend, message)
    if not code:
        await _write_feishu_login_log(request, redis, username="feishu", status=2, msg="飞书授权被取消或参数不完整", db=db)
        return _frontend_error_redirect(frontend, "授权参数不完整，请重新登录")

    redirect_uri = str(payload.get("redirect_uri") or "").strip()
    code_verifier = str(payload.get("code_verifier") or "").strip()
    if not redirect_uri or not code_verifier:
        await _write_feishu_login_log(request, redis, username="feishu", status=2, msg="飞书登录状态内容不完整", db=db)
        return _frontend_error_redirect(frontend, "登录状态已失效，请重新发起飞书登录")

    open_id_hint: str | None = None
    try:
        app_id, app_secret = _require_credentials()
        token_data = await _exchange_user_access_token(
            app_id=app_id,
            app_secret=app_secret,
            code=code,
            redirect_uri=redirect_uri,
            code_verifier=code_verifier,
        )
        access_token = str(token_data.get("access_token") or "").strip()
        if not access_token:
            raise CustomException(msg="飞书授权登录失败，请重新发起登录")

        profile = await _fetch_user_info(access_token)
        tenant_key = str(profile.get("tenant_key") or "").strip()
        user_id = str(profile.get("user_id") or "").strip()
        open_id = str(profile.get("open_id") or "").strip()
        open_id_hint = open_id or None
        _check_tenant(tenant_key)
        if not user_id:
            raise CustomException(msg="飞书身份信息缺少 user_id，请检查应用权限或联系管理员")
        if not open_id:
            raise CustomException(msg="飞书身份信息缺少 open_id，请联系管理员")

        user = await _match_bound_user(db, tenant_key=tenant_key, user_id=user_id, open_id=open_id)
        user = await LoginService.prepare_user_for_login(db=db, user=user)
        token = await LoginService.create_token(
            request=request,
            redis=redis,
            db=db,
            user=user,
            login_type=FEISHU_LOGIN_TYPE,
        )

        ticket = secrets.token_urlsafe(32)
        saved = await RedisCURD(redis).set(
            f"{FEISHU_TICKET_PREFIX}{ticket}",
            json.dumps(
                {
                    "access_token": token.access_token,
                    "refresh_token": token.refresh_token,
                    "token_type": token.token_type,
                    "expires_in": token.expires_in,
                }
            ),
            expire=FEISHU_TICKET_TTL_SECONDS,
        )
        if not saved:
            raise CustomException(msg="登录票据保存失败，请重试")

        await _write_feishu_login_log(
            request,
            redis,
            username=user.username,
            status=1,
            msg="飞书授权登录成功",
            db=db,
        )
        logger.info("飞书授权登录成功: user={} open_id={}", user.username, _mask_open_id(open_id))
        return _append_query_param(frontend, "oauth_ticket", ticket)
    except CustomException as e:
        await _write_feishu_login_log(request, redis, username=_mask_open_id(open_id_hint), status=2, msg=e.msg, db=db)
        logger.warning("飞书授权登录失败: open_id={} msg={}", _mask_open_id(open_id_hint), e.msg)
        return _frontend_error_redirect(frontend, e.msg)
    except Exception:
        logger.exception("飞书授权登录处理异常: open_id={}", _mask_open_id(open_id_hint))
        await _write_feishu_login_log(request, redis, username=_mask_open_id(open_id_hint), status=2, msg="登录服务暂时不可用")
        return _frontend_error_redirect(frontend, "登录服务暂时不可用，请稍后重试")


async def exchange_feishu_ticket(*, redis: Redis, ticket: str) -> JWTOutSchema:
    """一次性登录票据换取系统 JWT（60 秒有效、原子消费、不可重放）。"""
    raw = await RedisCURD(redis).getdel(f"{FEISHU_TICKET_PREFIX}{ticket}")
    if not raw:
        raise CustomException(msg="登录票据无效或已过期，请重新登录")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="ignore")
    try:
        payload = json.loads(raw)
        return JWTOutSchema(
            access_token=str(payload["access_token"]),
            refresh_token=str(payload["refresh_token"]),
            token_type=str(payload.get("token_type") or settings.TOKEN_TYPE),
            expires_in=int(payload.get("expires_in") or settings.ACCESS_TOKEN_EXPIRE_SECONDS),
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        logger.warning("飞书登录票据内容异常")
        raise CustomException(msg="登录票据无效，请重新登录")
