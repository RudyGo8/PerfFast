"""P4.1 对当前 PostgreSQL/Redis 的验收，业务写入回滚或按本轮 ID 清理。"""

import asyncio
import os
from datetime import date
from time import perf_counter
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from redis.asyncio import ConnectionPool, Redis
from sqlalchemy import delete, event, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from starlette.requests import Request

from app import create_app
from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.schema import IndexCreateSchema
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import StrategyModel
from app.modules.perf.strategy.strategy_schema import (
    StrategyCreateSchema,
    StrategyDashboardQuery,
    StrategyL1CreateSchema,
    StrategyL2CreateSchema,
    StrategyL2UpdateSchema,
    StrategyTrackingQueryParam,
    StrategyTrackingSaveSchema,
    StrategyTreeQueryParam,
    StrategyUpdateSchema,
)
from app.modules.perf.strategy.strategy_service import StrategyService
from app.modules.system.auth.service import LoginService
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(os.getenv("AI_INTEGRATION_PG") != "1", reason="使用现有开发 PostgreSQL 与 Redis"),
]


@pytest_asyncio.fixture
async def pg():
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        yield engine, async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def _principals(db):
    roles = select(UserModel).join(UserRolesModel).join(RoleModel).where(UserModel.status == 0, UserModel.is_deleted.is_(False)).order_by(UserModel.id)
    ops = await db.scalar(roles.where(RoleModel.code == "president_office_ops").limit(1))
    admin = await db.scalar(select(UserModel).where(UserModel.is_superuser.is_(True), UserModel.status == 0, UserModel.is_deleted.is_(False)).limit(1))
    heads = (
        await db.execute(
            select(UserModel, PeriodRoleGrantModel.dept_id)
            .join(PeriodRoleGrantModel, UserModel.id == PeriodRoleGrantModel.user_id)
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .join(PeriodModel, PeriodModel.id == PeriodRoleGrantModel.period_id)
            .where(RoleModel.code == "dept_head", PeriodModel.is_current.is_(True), UserModel.status == 0, UserModel.is_deleted.is_(False))
            .order_by(PeriodRoleGrantModel.dept_id)
        )
    ).all()
    assert ops and admin and len(heads) >= 2
    return ops, admin, heads[0], heads[1]


def _auth(user, role, kind="role", dept_id=None):
    return AuthSchema(
        user=CoreUserSchema.model_validate(user),
        identity={"kind": kind, "role_code": role, "dept_id": dept_id},
    )


def _tracking(l1_id, **kwargs):
    return StrategyTrackingSaveSchema(
        items=[
            {
                "strategy_l1_id": l1_id,
                "period": "2098",
                "quarter": "Q2",
                **kwargs,
            }
        ]
    )


async def test_strategy_contract_history_and_scope(pg):
    _, sessions = pg
    async with sessions() as db:
        ops, admin, (head, dept_id), (_, other_dept) = await _principals(db)
        manager = StrategyService(_auth(ops, "president_office_ops"), db)
        reader = StrategyService(_auth(head, "dept_head", "dept", dept_id), db)
        administrator = _auth(admin, "SUPER_ADMIN", "admin")
        marker = f"P41-{uuid4().hex}"
        index = await IndexLibraryService(administrator, db).create_application(
            IndexCreateSchema(
                name=marker,
                index_type="战略指标",
                definition="测试口径",
                source_dept_id=dept_id,
                responsible_dept_id=dept_id,
            )
        )
        root = await manager.create_strategy(StrategyCreateSchema(name=marker, year=2098))
        with pytest.raises(CustomException) as duplicate:
            async with db.begin_nested():
                await manager.create_strategy(StrategyCreateSchema(name=marker, year=2098))
        assert duplicate.value.code == RET.CONFLICT.code
        l1 = await manager.create_l1(
            StrategyL1CreateSchema(
                strategy_id=root.id,
                name=marker,
                q2_target="二季度目标",
                measurement_dimension="测试维度",
            )
        )
        l2 = await manager.create_l2(
            StrategyL2CreateSchema(
                level1_id=l1.id,
                name=marker,
                index_id=index.index_id,
                host_dept_ids=[dept_id],
                contract_dept_ids=[dept_id, dept_id],
                annual_target="年度目标",
            )
        )
        unchanged = await manager.update_l2(l2.id, StrategyL2UpdateSchema(contract_dept_ids=[dept_id]))
        assert (unchanged.uuid, unchanged.version) == (l2.uuid, l2.version)
        scoped = await reader.contract_options(dept_id, year=2098)
        option = next(option for option in scoped if option.id == l2.id)
        assert option.uuid == l2.uuid and option.index.id == index.index_id and option.index.usable
        assert sum(option.id == l2.id for option in scoped) == 1
        period = PeriodModel(period_code=marker[-10:], name=marker, start_date=date(2098, 1, 1))
        db.add(period)
        await db.flush()
        contract = ContractModel(period_id=period.id, dept_id=dept_id)
        db.add(contract)
        await db.flush()
        contract_service = ContractService(administrator, db)
        # 旧导入以策略 UUID 写目标，一次与多次同步都应保留原行。
        imported = ContractTargetModel(
            contract_id=contract.id,
            seq=1,
            source="strategy",
            strategy_level2_id=l2.uuid,
            index_name=marker,
            index_type="战略指标",
        )
        db.add(imported)
        await db.flush()
        for _ in range(2):
            await contract_service._ensure_strategy_targets(contract)
        targets = await contract_service._targets(contract.id)
        assert [row.uuid for row in targets] == [imported.uuid]

        with pytest.raises(CustomException) as denied:
            await reader.contract_options(other_dept, year=2098)
        assert denied.value.code == RET.FORBIDDEN.code
        with pytest.raises(CustomException) as denied:
            await reader.tracking_save(_tracking(l1.id, quarterly_actual="未授权写入"))
        assert denied.value.code == RET.FORBIDDEN.code

        first = _tracking(l1.id, expected_revision=0, dept_id=dept_id, quarterly_actual="首次", progress_percent=43, progress_grade="mid_execution", risk_status="severe_delay", risk_description="需协调纠偏")
        await manager.tracking_save(first)
        with pytest.raises(CustomException) as stale:
            await manager.tracking_save(first)
        assert stale.value.code == RET.CONFLICT.code
        with pytest.raises(CustomException) as unrelated:
            await manager.tracking_save(_tracking(l1.id, dept_id=other_dept))
        assert unrelated.value.code == RET.PARAMERR.code
        await manager.tracking_save(_tracking(l1.id, expected_revision=1, quarterly_actual="复核"))
        await manager.tracking_save(_tracking(l1.id, expected_revision=2, quarterly_actual="复核"))
        page = await manager.tracking_page(1, 200, StrategyTrackingQueryParam(period="2098年", quarter="q2"))
        tracking = next(item for item in page.items if item.strategy_l1_id == l1.id)
        assert tracking.revision == 2 and tracking.dept_id == dept_id
        assert tracking.quarterly_target == "二季度目标"
        history = await manager.tracking_history(tracking.id)
        assert [(row.revision, row.snapshot.quarterly_actual) for row in history] == [(2, "复核"), (1, "首次")]
        assert await reader.tracking_history(tracking.id)
        await manager.tracking_save(_tracking(l1.id, quarter="q1", quarterly_actual="未单独指定部门"))
        host_page = await reader.tracking_page(
            1, 200, StrategyTrackingQueryParam(period="2098", quarter="q1", dept_id=dept_id)
        )
        host_tracking = next(item for item in host_page.items if item.strategy_l1_id == l1.id)
        assert host_tracking.dept_id is None and not host_tracking.editable
        assert await reader.tracking_history(host_tracking.id)

        tree = await manager.tree(StrategyTreeQueryParam(year=2098, quarter="q2"))
        saved = next(node for node in tree if node.id == root.id)
        assert saved.progress_percent == 43 and saved.children[0].risk_status == "severe"
        dashboard = await manager.dashboard(StrategyDashboardQuery(year=2098, quarter="q2"))
        row = next(item for item in dashboard.level1 if item.id == l1.id)
        assert (row.snapshot.percent, row.snapshot.actual, row.snapshot.risk) == (43, "复核", "severe")
        assert not any(node.id == root.id for node in await manager.tree(StrategyTreeQueryParam(year=2097)))
        await db.rollback()


async def test_tracking_first_write_is_serialized_and_batch_queries_are_bounded(pg):
    engine, sessions = pg
    root_id = None
    async with sessions() as setup, setup.begin():
        ops, admin, _, _ = await _principals(setup)
        manager = StrategyService(_auth(ops, "president_office_ops"), setup)
        principal = manager.auth
        root = await manager.create_strategy(StrategyCreateSchema(name=f"P41-{uuid4().hex}", year=2098))
        root_id = root.id
        l1 = await manager.create_l1(StrategyL1CreateSchema(strategy_id=root.id, name="并发"))
    try:

        async def submit(actual):
            try:
                async with sessions() as db, db.begin():
                    await StrategyService(principal, db).tracking_save(_tracking(l1.id, expected_revision=0, quarterly_actual=actual))
                return RET.OK.code
            except CustomException as exc:
                return exc.code

        assert sorted(await asyncio.gather(submit("甲"), submit("乙"))) == sorted([RET.OK.code, RET.CONFLICT.code])
        async with sessions() as db:
            manager = StrategyService(_auth(admin, "SUPER_ADMIN", "admin"), db)
            rows = [await manager.create_l1(StrategyL1CreateSchema(strategy_id=root_id, name=f"批量 {i}")) for i in range(25)]
            batch = StrategyTrackingSaveSchema(items=[{"strategy_l1_id": row.id, "period": "2098年度", "quarter": quarter} for row in rows for quarter in ("q1", "q2", "q3", "q4")])
            read_queries = 0

            def count_reads(conn, cursor, statement, params, context, executemany):
                nonlocal read_queries
                if statement.lstrip().upper().startswith("SELECT"):
                    read_queries += 1

            event.listen(engine.sync_engine, "before_cursor_execute", count_reads)
            start = perf_counter()
            try:
                assert await manager.tracking_save(batch) == 100
                assert read_queries <= 3
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", count_reads)
            print(f"100 quarterly rows: {read_queries} SELECTs, {(perf_counter() - start) * 1000:.1f} ms")
            await db.rollback()
    finally:
        async with sessions() as db, db.begin():
            await db.execute(delete(StrategyModel).where(StrategyModel.id == root_id))


async def test_strategy_real_identity_http_and_role_menu_matrix(pg):
    _, sessions = pg
    api = create_app()
    request = Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("127.0.0.1", 0)})
    tokens = []
    async with Redis.from_pool(ConnectionPool.from_url(settings.REDIS_URI, decode_responses=True)) as redis, sessions() as db:
        api.state.redis = redis
        ops, _, (head, dept_id), _ = await _principals(db)
        grants = (
            await db.execute(
                text("""
            SELECT r.code, m.permission FROM sys_role r
            JOIN sys_role_menus rm ON rm.role_id = r.id JOIN sys_menu m ON m.id = rm.menu_id
            WHERE r.status = 0 AND NOT r.is_deleted AND m.status = 0 AND NOT m.is_deleted
              AND m.permission IN ('module_perf:strategy:query', 'module_perf:strategy:maintain')
        """)
            )
        ).all()
        assert len({code for code, perm in grants if perm.endswith(":query")}) == 13
        assert {code for code, perm in grants if perm.endswith(":maintain")} == {
            "SUPER_ADMIN",
            "president_office_ops",
            "strategy_admin",
        }
        try:
            async with AsyncClient(transport=ASGITransport(app=api), base_url="http://127.0.0.1") as client:
                for uid, role in [(head.id, "dept_head"), (ops.id, "president_office_ops")]:
                    user = await db.scalar(
                        select(UserModel)
                        .where(UserModel.id == uid)
                        .options(
                            selectinload(UserModel.roles).selectinload(RoleModel.menus),
                        )
                    )
                    token = await LoginService.create_token(request, redis, db, user, "local-p41", login_location="local")
                    tokens.append(token.access_token)
                    client.headers["Authorization"] = f"Bearer {token.access_token}"
                    identities = (await client.get("/perf/user/identity/options")).json()["data"]["items"]
                    identity = next(x for x in identities if x["role_code"] == role and (x["dept_id"] == dept_id or role != "dept_head"))
                    switched = await client.post("/perf/user/identity/switch", json={"key": identity["key"]})
                    assert switched.status_code == 200
                    response = await client.get("/perf/strategy/tree", params={"year": 2026, "quarter": "q2"})
                    assert response.status_code == 200
                    assert response.json()["data"]
                    response = await client.get(
                        "/perf/strategy/tracking",
                        params={
                            "period": "2026",
                            "quarter": "q2",
                            "page_size": 5,
                        },
                    )
                    assert response.status_code == 200
                    assert all(row["editable"] == (role == "president_office_ops") for row in response.json()["data"]["items"])
                    if role == "dept_head":
                        response = await client.post(
                            "/perf/strategy/tracking/save",
                            json={
                                "items": [
                                    {
                                        "strategy_l1_id": 1,
                                        "period": "2026年度",
                                        "quarter": "q2",
                                    }
                                ]
                            },
                        )
                        assert response.status_code == 403
        finally:
            for token in tokens:
                await LoginService.logout(redis, token)


async def test_strategy_management_options_and_tree_contract(pg):
    """策略管理页数据来源：人员选项仅维护角色可取，三级树返回维护所需字段。"""
    _, sessions = pg
    async with sessions() as db:
        ops, admin, (head, dept_id), _ = await _principals(db)
        manager = StrategyService(_auth(ops, "president_office_ops"), db)
        reader = StrategyService(_auth(head, "dept_head", "dept", dept_id), db)

        users = await manager.user_options()
        assert users and all(item.value > 0 and item.label for item in users)
        assert len({item.value for item in users}) == len(users)
        with pytest.raises(CustomException) as forbidden:
            await reader.user_options()
        assert forbidden.value.code == RET.FORBIDDEN.code

        tree = await manager.tree(StrategyTreeQueryParam(year=2026, level="full"))
        assert tree
        l1_nodes = [l1 for theme in tree for l1 in theme.children]
        assert l1_nodes
        assert all(hasattr(node, "annual_target") and hasattr(node, "q1_progress_desc") for node in l1_nodes)
        l2_nodes = [l2 for l1 in l1_nodes for l2 in l1.children]
        assert l2_nodes and all(isinstance(node.depts, list) for node in l2_nodes)
        # 只读角色可读树，但不能维护
        assert await reader.tree(StrategyTreeQueryParam(year=2026, level="strategy_only"))


async def test_inactive_strategy_is_hidden_then_reenabled_with_reported_flag(pg):
    """停用后默认不可见，维护入口带出后可重新启用；未填报由 reported 显式标记。"""
    _, sessions = pg
    async with sessions() as db:
        ops, _, _, _ = await _principals(db)
        manager = StrategyService(_auth(ops, "president_office_ops"), db)
        marker = f"P42-{uuid4().hex}"
        root = await manager.create_strategy(StrategyCreateSchema(name=marker, year=2097))
        await manager.create_l1(StrategyL1CreateSchema(strategy_id=root.id, name=marker))

        active_tree = await manager.tree(StrategyTreeQueryParam(year=2097))
        node = next(item for item in active_tree if item.id == root.id)
        assert node.children[0].reported is False

        await manager.update_strategy(root.id, StrategyUpdateSchema(status="inactive"))
        assert not [item for item in await manager.tree(StrategyTreeQueryParam(year=2097)) if item.id == root.id]

        maintained = await manager.tree(StrategyTreeQueryParam(year=2097, include_inactive=True))
        hidden = next(item for item in maintained if item.id == root.id)
        assert hidden.status == "inactive" and hidden.children[0].reported is False

        await manager.update_strategy(root.id, StrategyUpdateSchema(status="active"))
        assert [item for item in await manager.tree(StrategyTreeQueryParam(year=2097)) if item.id == root.id]
        await db.rollback()
