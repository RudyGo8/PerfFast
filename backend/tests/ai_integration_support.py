"""AI 集成测试共用辅助：用真实账号复算权限，并在可信 RunContext 中调用工具。

只在 ``AI_INTEGRATION_PG=1`` 的集成测试里使用；不做任何写入。
"""

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import selectinload


async def pick_active_user(db) -> tuple[int, str | None]:
    """挑一个真实有待办的用户：能同时覆盖菜单、待办与身份权限。"""
    row = (
        await db.execute(
            text(
                "select assignee_id, assignee_role from biz_workflow_task "
                "where status = 'pending' and assignee_id is not null "
                "group by assignee_id, assignee_role order by count(*) desc limit 1"
            )
        )
    ).first()
    if row is None:
        pytest.skip("开发库没有 pending 待办，跳过集成验证")
    return int(row[0]), row[1] or None


async def auth_for(db, user_id: int, role_code: str | None):
    """按登录服务同一口径计算权限与菜单：与真实会话一致，不在测试里另造权限。"""
    from app.core.base_schema import AuthSchema, CoreUserSchema
    from app.modules.system.auth.service import LoginService
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.model import UserModel

    user = await db.scalar(
        select(UserModel)
        .options(selectinload(UserModel.roles).selectinload(RoleModel.menus))
        .where(UserModel.id == user_id)
    )
    if user is None:
        pytest.skip("开发库缺少测试用户")
    permissions, menu_ids = LoginService._collect_permissions(user, identity_role_code=role_code or None)
    identity = {"kind": "role", "role_code": role_code, "dept_id": None} if role_code else None
    return AuthSchema(
        user=CoreUserSchema(id=user.id, username=user.username, name=user.name, dept_id=user.dept_id),
        is_admin=False,
        permissions=permissions,
        menu_ids=menu_ids,
        identity=identity,
    )


def context_for(auth):
    from uuid import uuid4

    from app.modules.ai.harness.contracts import Principal, RunContext

    return RunContext(
        principal=Principal(
            user_id=int(auth.user.id),
            username=str(auth.user.username or "integration"),
            permissions=frozenset(auth.permissions),
            is_superuser=False,
            menu_ids=frozenset(auth.menu_ids or ()),
        ),
        allowed_tools=frozenset(),
        task_id=str(uuid4()),
        resolved_scope={"identity": dict(auth.identity or {}), "page_context": {"scene": "assistant"}},
    )


async def call_tool(auth, name: str, arguments: dict) -> dict:
    from app.modules.ai.harness.contracts import current_run
    from app.modules.ai.harness.tools.registry import TOOL_REGISTRY

    spec = TOOL_REGISTRY.get(name)
    assert spec is not None, f"工具未注册：{name}"
    token = current_run.set(context_for(auth))
    try:
        # 业务工具是 StructuredTool（ainvoke 传参数字典），内置工具是普通协程函数。
        if hasattr(spec.tool, "ainvoke"):
            return await spec.tool.ainvoke(arguments)
        return await spec.tool(**arguments)
    finally:
        current_run.reset(token)


def register_all_tools() -> None:
    """注册业务工具与内置知识工具：测试不经过应用启动流程，需显式登记。"""
    from app.modules.ai.agent import tools as _knowledge_tools  # noqa: F401  注册 search_knowledge
    from app.modules.perf.ai_tools import register_perf_tools

    register_perf_tools()
