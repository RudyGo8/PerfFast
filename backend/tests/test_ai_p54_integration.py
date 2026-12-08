"""P5.4 真实数据验证：导航、待办助理与制度检索对真实 PostgreSQL 执行。

默认跳过；显式开启后连接开发库（只读，不写入任何业务数据）：

    AI_INTEGRATION_PG=1 ENVIRONMENT=dev \
    DATABASE_HOST=127.0.0.1 DATABASE_PORT=5436 DATABASE_NAME=perf_fast \
    uv run pytest tests/test_ai_p54_integration.py -q

覆盖：真实菜单/权限下的页面导航、真实待办的风险与优先级、知识入库与引用、
以及「工具可用集合由身份权限决定」这一授权口径。
"""

import asyncio
import os

import pytest

from ai_integration_support import auth_for, call_tool, pick_active_user, register_all_tools

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1",
    reason="集成测试需要真实 PostgreSQL：设置 AI_INTEGRATION_PG=1 后运行",
)


@pytest.fixture(scope="module", autouse=True)
def _tools():
    register_all_tools()


async def _subject(db):
    user_id, role_code = await pick_active_user(db)
    return await auth_for(db, user_id, role_code)


def test_navigation_returns_only_accessible_pages():
    """导航结果必须落在当前身份可访问的真实页面上，且路径来自菜单。"""
    from app.core.database import async_db_session
    from app.modules.perf.ai_tools.navigation import _pages
    from app.modules.system.user.service import UserService

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            pages = _pages(await UserService(auth, db).menus())
            payload = await call_tool(auth, "perf_navigate", {"query": "打开待办中心页面"})
            return pages, payload, auth

    pages, payload, auth = asyncio.run(run())
    assert payload["status"] == "ok"
    accessible = {item["path"] for item in pages}
    returned = {item["path"] for item in payload["data"]["items"]}
    assert returned, "真实菜单里应能匹配到待办中心"
    assert returned <= accessible, "导航不能返回当前身份无权访问的页面"
    assert all(path.startswith("/") for path in returned)
    assert "module_ai:agent:query" in auth.permissions


def test_navigation_refuses_page_without_permission():
    """无权限页面不进入结果：用系统用户管理页做对照（业务角色没有该菜单）。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            payload = await call_tool(auth, "perf_navigate", {"query": "用户管理页面"})
            return auth, payload

    auth, payload = asyncio.run(run())
    if "module_system:user:query" in auth.permissions:
        pytest.skip("该测试用户本身拥有系统用户权限，无法做无权对照")
    paths = {item["path"] for item in payload["data"]["items"]}
    assert "/system/user" not in paths


def test_todo_brief_uses_real_inbox_data():
    """待办摘要的数量、状态与风险必须来自真实待办，且不修改任何数据。"""
    from sqlalchemy import text

    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            user_id = int(auth.user.id)
            before = (
                await db.execute(
                    text("select count(*) from biz_workflow_task where status = 'pending' and assignee_id = :uid"),
                    {"uid": user_id},
                )
            ).scalar()
            payload = await call_tool(auth, "perf_todo_brief", {"limit": 20})
            after = (
                await db.execute(
                    text("select count(*) from biz_workflow_task where status = 'pending' and assignee_id = :uid"),
                    {"uid": user_id},
                )
            ).scalar()
            return payload, before, after

    payload, before, after = asyncio.run(run())
    assert payload["status"] == "ok", payload.get("error")
    summary = payload["data"]["summary"]
    assert summary["total"] >= 1, "选中的用户应有 pending 待办"
    assert summary["analyzed"] >= 1
    assert before == after, "待办助理不得修改业务状态"
    for item in payload["data"]["items"]:
        assert item["risk"] in {"overdue", "due_soon", "normal", "unknown"}
        assert item["priority"] in {"high", "medium", "low"}
        assert isinstance(item["score"], int)
        assert item["path"] == "" or item["path"].startswith("/")
    assert payload["answer"]
    assert any(fact["metric"] == "我的待办总数" for fact in payload["facts"])


def test_knowledge_search_is_available_and_honest():
    """知识库检索可用时返回真实命中；没有制度原文时如实返回空，不报错。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            return await call_tool(auth, "search_knowledge", {"query": "经营合约管理制度", "top_k": 3})

    payload = asyncio.run(run())
    assert payload["status"] in {"ok", "empty", "unavailable"}
    assert "hits" in payload["data"]
    for hit in payload["data"]["hits"]:
        assert hit["filename"], "命中必须带来源文件名"


def test_knowledge_ingest_and_cite_real_document():
    """真实入库 → 混合检索 → 引用：命中必须带文件名、原文与入库时间，结束后清理。"""
    from uuid import uuid4

    from app.core.database import async_db_session
    from app.modules.ai.rag.service import RagService

    filename = f"p54-verify-{uuid4().hex[:8]}.txt"
    content = (
        "经营合约管理制度（验证用原文摘录）\n"
        "第一条 经营合约按考核周期编制，由责任部门发起，经业务初审、运营复核后提交审批。\n"
        "第二条 合约目标条数必须与指标库口径一致，指标变更需走变更审批流程。\n"
        "第三条 审批节点未在周期结束日期前完成处理的，视为逾期，纳入周期性风险提示。\n"
    )

    async def run():
        async with async_db_session() as db:
            await RagService.ingest_document(db, filename=filename, content=content, file_type="txt")
            await db.commit()
        try:
            async with async_db_session() as db:
                return await RagService.search(db, query="合约目标条数与指标库口径", top_k=5)
        finally:
            async with async_db_session() as db:
                await RagService.delete_document(db, filename=filename)
                await db.commit()

    result = asyncio.run(run())
    hits = [hit for hit in result["hits"] if hit["filename"] == filename]
    assert hits, "应能检索到刚入库的文档"
    assert hits[0]["parent_text"], "命中必须能回溯父块原文"
    assert hits[0]["indexed_at"], "命中必须带真实入库时间作为来源版本"
    assert filename in result["sources"]


def test_authorized_tools_follow_identity_permissions():
    """工具可用集合由身份权限决定：导航与待办都要求各自声明的权限。"""
    from app.core.database import async_db_session
    from app.modules.ai.harness.contracts import Principal
    from app.modules.ai.harness.tools.registry import TOOL_REGISTRY

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            principal = Principal(
                user_id=int(auth.user.id),
                username=str(auth.user.username or "integration"),
                permissions=frozenset(auth.permissions),
            )
            return auth, TOOL_REGISTRY.authorized_names(principal)

    auth, allowed = asyncio.run(run())
    assert "perf_navigate" in allowed
    assert ("perf_todo_brief" in allowed) is ("module_perf:inbox:query" in auth.permissions)
