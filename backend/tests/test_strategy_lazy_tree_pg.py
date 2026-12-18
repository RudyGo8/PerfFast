"""策略管理分层懒加载、轻量筛选选项与季度监控查询合并的 PostgreSQL 验收。

覆盖：
- 两层树（`strategy_level1`）的 `child_count`、按需加载的二级策略与完整树逐节点一致；
- 部门筛选 / 包含停用时，两层树、按需加载与完整树口径一致；
- 筛选选项接口只查选项，不跑仪表盘的统计与明细；季度监控列表的查询次数上限；
- 新接口的 HTTP 契约（查询权限即可访问，按一级策略 ID 分组返回）。
"""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from redis.asyncio import ConnectionPool, Redis
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from starlette.requests import Request

from app import create_app
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.strategy_schema import (
    StrategyCreateSchema,
    StrategyDashboardQuery,
    StrategyL1CreateSchema,
    StrategyL2CreateSchema,
    StrategyL2UpdateSchema,
    StrategyTrackingQueryParam,
    StrategyTreeQueryParam,
)
from app.modules.perf.strategy.strategy_service import StrategyService
from app.modules.system.auth.service import LoginService
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1", reason="使用现有开发 PostgreSQL 与 Redis"
    ),
]


@pytest_asyncio.fixture
async def pg():
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        yield engine, async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def _principals(db):
    roles = (
        select(UserModel)
        .join(UserRolesModel)
        .join(RoleModel)
        .where(UserModel.status == 0, UserModel.is_deleted.is_(False))
        .order_by(UserModel.id)
    )
    ops = await db.scalar(
        roles.where(RoleModel.code == "president_office_ops").limit(1)
    )
    heads = (
        await db.execute(
            select(UserModel, PeriodRoleGrantModel.dept_id)
            .join(PeriodRoleGrantModel, UserModel.id == PeriodRoleGrantModel.user_id)
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .join(PeriodModel, PeriodModel.id == PeriodRoleGrantModel.period_id)
            .where(
                RoleModel.code == "dept_head",
                PeriodModel.is_current.is_(True),
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),
            )
            .order_by(PeriodRoleGrantModel.dept_id)
        )
    ).all()
    assert ops and heads, "测试库必须包含运营与 dept_head 用户"
    return ops, heads[0]


def _auth(user, role, kind="role", dept_id=None):
    return AuthSchema(
        user=CoreUserSchema.model_validate(user),
        identity={"kind": kind, "role_code": role, "dept_id": dept_id},
    )


def _brief(node):
    """两层树里的一级策略去掉子节点与统计字段，用于和完整树逐字段比对。"""
    return node.model_dump(exclude={"children", "child_count"})


async def test_two_layer_tree_and_children_match_full_tree(pg):
    _, sessions = pg
    async with sessions() as db:
        try:
            ops, (_, dept_id) = await _principals(db)
            dept_name = (await db.get(DeptModel, dept_id)).name
            manager = StrategyService(_auth(ops, "president_office_ops"), db)
            marker = f"P51-{uuid4().hex}"
            root = await manager.create_strategy(
                StrategyCreateSchema(name=marker, year=2098)
            )
            l1 = await manager.create_l1(
                StrategyL1CreateSchema(strategy_id=root.id, name=marker)
            )
            empty = await manager.create_l1(
                StrategyL1CreateSchema(strategy_id=root.id, name=f"{marker}-空")
            )
            await manager.create_l2(
                StrategyL2CreateSchema(
                    level1_id=l1.id,
                    name=f"{marker}-甲",
                    host_dept_ids=[dept_id],
                    contract_dept_ids=[dept_id],
                )
            )
            inactive = await manager.create_l2(
                StrategyL2CreateSchema(level1_id=l1.id, name=f"{marker}-乙")
            )
            await manager.update_l2(
                inactive.id, StrategyL2UpdateSchema(status="inactive")
            )

            full = next(
                item
                for item in await manager.tree(
                    StrategyTreeQueryParam(year=2098, level="full")
                )
                if item.id == root.id
            )
            brief = next(
                item
                for item in await manager.tree(
                    StrategyTreeQueryParam(year=2098, level="strategy_level1")
                )
                if item.id == root.id
            )
            assert [child.child_count for child in brief.children] == [1, 0]
            assert all(child.children == [] for child in brief.children)
            assert [_brief(child) for child in brief.children] == [
                _brief(child) for child in full.children
            ]

            children = await manager.l2_children([l1.id, empty.id])
            assert children == {l1.id: full.children[0].children, empty.id: []}

            with_inactive = next(
                item
                for item in await manager.tree(
                    StrategyTreeQueryParam(
                        year=2098, level="strategy_level1", include_inactive=True
                    )
                )
                if item.id == root.id
            )
            full_inactive = next(
                item
                for item in await manager.tree(
                    StrategyTreeQueryParam(
                        year=2098, level="full", include_inactive=True
                    )
                )
                if item.id == root.id
            )
            assert [child.child_count for child in with_inactive.children] == [2, 0]
            assert (await manager.l2_children([l1.id], include_inactive=True))[
                l1.id
            ] == full_inactive.children[0].children

            by_dept = next(
                item
                for item in await manager.tree(
                    StrategyTreeQueryParam(
                        year=2098, level="strategy_level1", dept_name=dept_name
                    )
                )
                if item.id == root.id
            )
            assert [child.id for child in by_dept.children] == [l1.id]
            assert by_dept.children[0].child_count == 1
            assert (await manager.l2_children([l1.id], dept_name=dept_name))[
                l1.id
            ] == full.children[0].children
        finally:
            await db.rollback()


async def test_filter_options_and_tracking_query_budget(pg):
    engine, sessions = pg
    statements: list[str] = []

    def track(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    async def count_selects(run):
        # 每个场景用独立会话：请求级范围缓存不会跨场景复用，计数即真实查询次数
        async with sessions() as db:
            ops, _ = await _principals(db)
            statements.clear()
            event.listen(engine.sync_engine, "before_cursor_execute", track)
            try:
                return await run(
                    StrategyService(_auth(ops, "president_office_ops"), db)
                )
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", track)

    period = (await count_selects(lambda manager: manager.tracking_periods()))[0]
    options = await count_selects(lambda manager: manager.filter_options())
    options_queries = len(statements)
    await count_selects(
        lambda manager: manager.dashboard(
            StrategyDashboardQuery(period=period, include_options=True)
        )
    )
    dashboard_queries = len(statements)
    page = await count_selects(
        lambda manager: manager.tracking_page(
            1, 20, StrategyTrackingQueryParam(period=period)
        )
    )
    first_page_queries = len(statements)
    await count_selects(
        lambda manager: manager.tracking_page(
            1,
            20,
            StrategyTrackingQueryParam(period=period, quarter=page.items[0].quarter),
        )
    )
    quarter_queries = len(statements)

    assert options.periods and options.periods[0] == period
    assert options_queries <= 5 and options_queries < dashboard_queries
    # 角色解析 1 次 + 季度回落 1 次 + 列表（含总数/更新人/指标统计）1 次
    assert first_page_queries <= 3
    assert quarter_queries <= 2
    assert page.total >= len(page.items)


async def test_lazy_tree_http_contract(pg):
    _, sessions = pg
    api = create_app()
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [],
            "client": ("127.0.0.1", 0),
        }
    )
    tokens = []
    async with Redis.from_pool(
        ConnectionPool.from_url(settings.REDIS_URI, decode_responses=True)
    ) as redis, sessions() as db:
        api.state.redis = redis
        ops, (head, dept_id) = await _principals(db)
        try:
            async with AsyncClient(
                transport=ASGITransport(app=api), base_url="http://127.0.0.1"
            ) as client:
                for user, role in [(head, "dept_head"), (ops, "president_office_ops")]:
                    loaded = await db.scalar(
                        select(UserModel)
                        .where(UserModel.id == user.id)
                        .options(
                            selectinload(UserModel.roles).selectinload(RoleModel.menus)
                        )
                    )
                    token = await LoginService.create_token(
                        request, redis, db, loaded, "local-p51", login_location="local"
                    )
                    tokens.append(token.access_token)
                    client.headers["Authorization"] = f"Bearer {token.access_token}"
                    identities = (
                        await client.get("/perf/user/identity/options")
                    ).json()["data"]["items"]
                    identity = next(
                        item
                        for item in identities
                        if item["role_code"] == role
                        and (item["dept_id"] == dept_id or role != "dept_head")
                    )
                    assert (
                        await client.post(
                            "/perf/user/identity/switch", json={"key": identity["key"]}
                        )
                    ).status_code == 200

                    options = await client.get("/perf/strategy/filter-options")
                    assert options.status_code == 200
                    assert options.json()["data"]["periods"]

                    tree = (
                        await client.get(
                            "/perf/strategy/tree", params={"level": "strategy_level1"}
                        )
                    ).json()["data"]
                    level1_ids = [
                        child["id"] for node in tree for child in node["children"]
                    ]
                    assert level1_ids
                    children = await client.get(
                        "/perf/strategy/l2/children",
                        params={"level1_ids": level1_ids[:2]},
                    )
                    assert children.status_code == 200
                    payload = children.json()["data"]
                    assert set(payload) == {
                        str(level1_id) for level1_id in level1_ids[:2]
                    }
                    assert all(isinstance(rows, list) for rows in payload.values())

                    unknown = await client.get(
                        "/perf/strategy/l2/children", params={"level1_ids": 999_999_999}
                    )
                    assert unknown.status_code == 200 and unknown.json()["data"] == {
                        "999999999": []
                    }
                    assert (
                        await client.get("/perf/strategy/l2/children")
                    ).status_code == 422
        finally:
            for token in tokens:
                await LoginService.logout(redis, token)
