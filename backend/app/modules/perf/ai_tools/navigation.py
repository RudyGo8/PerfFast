"""自然语言导航：按真实菜单、路由与权限定位可跳转页面。

约束：

- 页面来源只有 ``sys_menu`` 中当前用户可访问的菜单，不硬编码任何路由；
- 只取启用、未隐藏、有组件路径的菜单页，路径按父级目录链拼成站内绝对路径；
  父级目录未被授权时该页面跳过，因为用户本来也无法从菜单进入；
- 匹配只读菜单文本（标题、父级目录、路由名），不猜测不存在的页面；
- 结果同时给出确定性答复与导航产物，前端只负责跳转。
"""

from __future__ import annotations

import re

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.locale import english
from app.core.logger import logger
from app.modules.ai.harness.artifact import build_navigation, register_artifact_extractor
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolSpec
from app.modules.system.menu.schema import MenuOutSchema
from app.modules.system.user.service import UserService

from .context import error_payload, ok_payload, resolve_scope, tool_auth

NAVIGATION_TOOL = "perf_navigate"

# 提问里的动作词与场景词不参与匹配，只保留业务对象本身。
_NOISE = re.compile(
    r"(请|帮我|帮忙|麻烦|我想要|我要|我想|需要|查看|打开|进入|跳转到|跳到|跳转|带我去|去|一下|页面|界面|模块|菜单|功能|"
    r"本季度|当前季度|这个季度|本周期|当前|的)"
)
# 低于该分数视为不相关，宁可回答「没找到」也不猜页面。
_MIN_SCORE = 30
_MAX_ITEMS = 5


class NavigateInput(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="用户想打开的功能或业务对象描述")


def _normalize(text: str) -> str:
    return _NOISE.sub("", (text or "").strip()).strip()


def _full_path(menu: MenuOutSchema, by_id: dict[int, MenuOutSchema]) -> str:
    """按父级链拼站内绝对路径；任一层缺失（未授权）时返回空串。"""
    parts: list[str] = []
    current: MenuOutSchema = menu
    seen: set[int] = set()
    while True:
        if current.id in seen:
            return ""
        seen.add(current.id)
        route = (current.route_path or "").strip()
        if not route:
            return ""
        parts.append(route)
        if not current.parent_id:
            break
        parent = by_id.get(current.parent_id)
        if parent is None:
            # 父级目录不在当前用户的授权菜单里：该页面无法从菜单进入，不返回。
            return ""
        current = parent
    path = ""
    for part in reversed(parts):
        path = part.rstrip("/") if part.startswith("/") else f"{path}/{part.strip('/')}"
    return path if path.startswith("/") else ""


def _pages(menus: list[MenuOutSchema]) -> list[dict]:
    """可跳转页面：类型 2、启用、未隐藏、有组件，且父级链完整。"""
    by_id = {menu.id: menu for menu in menus}
    pages = []
    for menu in menus:
        if menu.type != 2 or menu.status != 0 or menu.hidden or not (menu.component_path or "").strip():
            continue
        path = _full_path(menu, by_id)
        if not path:
            continue
        parent = by_id.get(menu.parent_id) if menu.parent_id else None
        pages.append(
            {
                "menu_id": menu.id,
                "title": menu.title or menu.name,
                "path": path,
                "route_name": menu.route_name or "",
                "category": (parent.title or parent.name) if parent is not None else "",
                "permission": menu.permission or "",
                "order": menu.order,
            }
        )
    return pages


def _score(query: str, text: str) -> int:
    """确定性打分：完全一致 > 被提问包含 > 字符重合比例。"""
    if not text:
        return 0
    if text == query:
        return 100
    if len(text) >= 2 and text in query:
        return 90 + min(len(text), 8)
    return int(50 * len(set(query) & set(text)) / max(1, len(set(query))))


def match_pages(pages: list[dict], query: str) -> list[dict]:
    """按标题与父级目录匹配；标题命中优先，父级命中作为兜底召回。"""
    normalized = _normalize(query)
    self_review = normalized.rstrip("。！!").lower() in {"填自评", "填写自评", "填报自评", "自评", "open self-assessment"}
    scored = []
    for page in pages:
        if self_review:
            # 菜单显示为「完成情况录入」，只匹配授权页面中的自评入口。
            score = 100 if page.get("route_name") == "ModulePerfSelfEvaluation" else 0
        elif normalized.startswith("/"):
            score = 100 if page["path"].startswith(normalized.rstrip("/")) else 0
        else:
            score = max(_score(normalized, page["title"]), int(_score(normalized, page["category"]) * 0.9))
        if score >= _MIN_SCORE:
            scored.append({**page, "score": score})
    scored.sort(key=lambda item: (-item["score"], item["order"], item["menu_id"]))
    return scored[:_MAX_ITEMS]


def _answer(items: list[dict], query: str) -> str:
    if english():
        if not items:
            return f'No accessible pages match "{query}". Check the sidebar for available pages.'
        return "Open a matching page below: " + ", ".join(item["title"] for item in items)
    if not items:
        return f"没有找到与「{query}」匹配且你有权访问的页面，可以在左侧菜单中查看可用功能。"
    names = "、".join(item["title"] for item in items)
    return f"为你找到 {len(items)} 个可访问页面：{names}。可在下方卡片中直接打开。"


async def accessible_pages(db, auth) -> list[dict]:
    """当前用户可访问的页面清单；导航、待办等工具共用同一口径。"""
    return _pages(await UserService(auth, db).menus())


async def _navigate(**kwargs) -> dict:
    data = NavigateInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            items = match_pages(await accessible_pages(db, tool_auth()), data.query)
        return ok_payload(
            scope,
            {"items": items, "total": len(items), "query": data.query},
            source_table="sys_menu",
            answer=_answer(items, data.query),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={NAVIGATION_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


@register_artifact_extractor(NAVIGATION_TOOL)
def _navigation_artifact(payload: dict):
    """导航结果转导航产物；无命中或非成功状态不产出，避免空卡片。"""
    if payload.get("status") != "ok":
        return []
    items = (payload.get("data") or {}).get("items") or []
    if not items:
        return []
    try:
        return [
            build_navigation(
                [
                    {
                        "title": item["title"],
                        "path": item["path"],
                        "subtitle": item.get("category") or "",
                        "reason": "菜单名称匹配",
                        "permission": item.get("permission") or "",
                    }
                    for item in items
                ]
            )
        ]
    except ValueError:
        # 路径不合法（站外或畸形）时放弃导航产物，正文仍如实说明未找到。
        return []


def register_navigation_tool() -> None:
    """注册导航工具；重复调用保持幂等。"""
    if TOOL_REGISTRY.get(NAVIGATION_TOOL) is None:
        tool = StructuredTool.from_function(
            coroutine=_navigate,
            name=NAVIGATION_TOOL,
            description="按用户描述定位其有权访问的业务页面，返回真实路由与导航卡片；不返回无权页面。",
            args_schema=NavigateInput,
        )
        TOOL_REGISTRY.register(
            ToolSpec(
                name=NAVIGATION_TOOL,
                tool=tool,
                description="按用户描述定位其有权访问的业务页面，返回真实路由与导航卡片；不返回无权页面。",
                tags=["导航", "菜单", "路由", "只读"],
                required_permissions=frozenset({"module_ai:agent:query"}),
                side_effect="read",
                timeout_seconds=settings.AI_HARNESS_TOOL_TIMEOUT_SECONDS,
            )
        )
