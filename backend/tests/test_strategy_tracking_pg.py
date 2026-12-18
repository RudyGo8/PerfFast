"""P4.3 季度监控与战略指标关联的 PostgreSQL/Redis 验收。

数据一律以 `P43-{uuid4().hex}` 命名；服务层用例结束回滚，提交型用例在 finally 硬删根战略。
"""

import asyncio
import os
import warnings
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from redis.asyncio import ConnectionPool, Redis
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from starlette.requests import Request

from app import create_app
from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.index.schema import IndexCreateSchema
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import StrategyL1TrackingModel, StrategyModel
from app.modules.perf.strategy.strategy_schema import (
    StrategyCreateSchema,
    StrategyDashboardQuery,
    StrategyL1CreateSchema,
    StrategyL2CreateSchema,
    StrategyL2UpdateSchema,
    StrategyTrackingQueryParam,
    StrategyTrackingSaveSchema,
    StrategyTreeQueryParam,
)
from app.modules.perf.strategy.strategy_service import StrategyService
from app.modules.system.auth.service import LoginService
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1", reason="使用现有开发 PostgreSQL 与 Redis"
    ),
]

PERIOD = "2098年度"


@pytest_asyncio.fixture
async def pg():
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        yield engine, async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def _principals(db):
    """真实账号：优先运营身份，管理员与两个不同部门的被考核人必须存在。"""
    active = (
        select(UserModel)
        .join(UserRolesModel)
        .join(RoleModel)
        .where(
            UserModel.status == 0,
            UserModel.is_deleted.is_(False),
            RoleModel.status == 0,
            RoleModel.is_deleted.is_(False),
        )
    )
    ops = await db.scalar(
        active.where(RoleModel.code == "president_office_ops")
        .order_by(UserModel.id)
        .limit(1)
    )
    admin = await db.scalar(
        select(UserModel)
        .where(
            UserModel.is_superuser.is_(True),
            UserModel.status == 0,
            UserModel.is_deleted.is_(False),
        )
        .order_by(UserModel.id)
        .limit(1)
    )
    heads = (
        await db.execute(
            select(UserModel, PeriodRoleGrantModel.dept_id)
            .join(PeriodRoleGrantModel, UserModel.id == PeriodRoleGrantModel.user_id)
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .join(PeriodModel, PeriodModel.id == PeriodRoleGrantModel.period_id)
            .where(
                RoleModel.code == "dept_head",
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
                PeriodModel.is_current.is_(True),
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),
            )
            .order_by(PeriodRoleGrantModel.dept_id, UserModel.id)
        )
    ).all()
    assert admin and heads, "测试库必须包含管理员与 dept_head 用户"
    head, dept_id = heads[0]
    other = next((row for row in heads if row[1] != dept_id), None)
    assert other is not None, "测试库必须包含两个不同部门的 dept_head"
    return ops, admin, (head, dept_id), other


def _auth(user, role, kind="role", dept_id=None):
    return AuthSchema(
        user=CoreUserSchema.model_validate(user),
        identity={"kind": kind, "role_code": role, "dept_id": dept_id},
    )


def _maintainer(ops, admin):
    """优先真实运营身份；当前库缺少运营用户时回落真实超管账号，不新建任何账号。"""
    if ops is not None:
        return _auth(ops, "president_office_ops"), ops, "president_office_ops"
    return _auth(admin, "SUPER_ADMIN", "admin"), admin, "SUPER_ADMIN"


def _item(l1_id, **kwargs):
    item = {"strategy_l1_id": l1_id, "period": PERIOD, "quarter": "q2"}
    item.update(kwargs)
    return item


def _tracking(l1_id, **kwargs):
    return StrategyTrackingSaveSchema(items=[_item(l1_id, **kwargs)])


async def _make_index(
    admin_auth, db, marker, dept_id, *, index_type="战略指标", suffix="index"
):
    return await IndexLibraryService(admin_auth, db).create_application(
        IndexCreateSchema(
            name=f"{marker}-{suffix}",
            index_type=index_type,
            definition="P4.3 验收：季度监控绑定的正式指标口径",
            source_dept_id=dept_id,
            responsible_dept_id=dept_id,
        )
    )


async def _index_ref(db, index_id):
    row = await db.get(IndexLibraryModel, index_id)
    assert row is not None
    return (row.id, row.uuid, row.version, row.code, row.name)


async def _tracking_id(db, l1_id, period=PERIOD, quarter="q2"):
    return await db.scalar(
        select(StrategyL1TrackingModel.id).where(
            StrategyL1TrackingModel.strategy_l1_id == l1_id,
            StrategyL1TrackingModel.period == period,
            StrategyL1TrackingModel.quarter == quarter,
            StrategyL1TrackingModel.is_deleted.is_(False),
        )
    )


async def _delete_root(sessions, root_id):
    if root_id is None:
        return
    async with sessions() as db, db.begin():
        await db.execute(delete(StrategyModel).where(StrategyModel.id == root_id))


async def test_tracking_page_defaults_and_row_aggregates(pg):
    _, sessions = pg
    async with sessions() as db:
        try:
            ops, admin, (head, dept_id), (_, other_dept) = await _principals(db)
            manager_auth, _, _ = _maintainer(ops, admin)
            manager = StrategyService(manager_auth, db)
            marker = f"P43-{uuid4().hex}"
            index = await _make_index(
                _auth(admin, "SUPER_ADMIN", "admin"), db, marker, dept_id
            )
            root = await manager.create_strategy(
                StrategyCreateSchema(name=marker, year=2098)
            )
            l1 = await manager.create_l1(
                StrategyL1CreateSchema(
                    strategy_id=root.id,
                    name=marker,
                    q2_target="P4.3 Q2目标",
                    q3_target="P4.3 Q3目标",
                )
            )
            await manager.create_l2(
                StrategyL2CreateSchema(
                    level1_id=l1.id,
                    name=f"{marker}-已绑指标",
                    index_id=index.index_id,
                    host_dept_ids=[dept_id],
                    contract_dept_ids=[dept_id],
                )
            )
            await manager.create_l2(
                StrategyL2CreateSchema(level1_id=l1.id, name=f"{marker}-未绑指标")
            )
            await manager.tracking_save(
                StrategyTrackingSaveSchema(
                    items=[
                        _item(
                            l1.id,
                            quarter="q2",
                            dept_id=dept_id,
                            quarterly_actual="Q2 达成",
                        ),
                        _item(l1.id, quarter="q3", quarterly_actual="Q3 达成"),
                    ]
                )
            )

            page = await manager.tracking_page(
                1, 50, StrategyTrackingQueryParam(period=PERIOD)
            )
            row = next(item for item in page.items if item.strategy_l1_id == l1.id)
            dashboard = await manager.dashboard(StrategyDashboardQuery(period=PERIOD))
            # 季度监控默认回落到本周期最近填报季度；仪表盘默认全年度取最新已填报季度快照。
            assert row.quarter == "q3" and dashboard.quarter == "year"
            assert dashboard.period == PERIOD
            snapshot_row = next(item for item in dashboard.level1 if item.id == l1.id)
            assert (snapshot_row.snapshot.quarter, snapshot_row.snapshot.actual) == (
                "q3",
                "Q3 达成",
            )
            assert row.quarterly_actual == "Q3 达成"
            assert row.quarterly_target == "P4.3 Q3目标"
            assert row.updated_by_name == manager_auth.user.name
            assert (row.level2_count, row.index_bound_count) == (2, 1)
            assert row.revision == 1 and row.recorded
            assert row.editable

            q2_page = await manager.tracking_page(
                1,
                50,
                StrategyTrackingQueryParam(
                    period=PERIOD, quarter="q2", dept_id=dept_id
                ),
            )
            q2_row = next(
                item for item in q2_page.items if item.strategy_l1_id == l1.id
            )
            assert (q2_row.quarter, q2_row.dept_id, q2_row.quarterly_actual) == (
                "q2",
                dept_id,
                "Q2 达成",
            )
            assert q2_row.quarterly_target == "P4.3 Q2目标"

            other_page = await manager.tracking_page(
                1,
                50,
                StrategyTrackingQueryParam(
                    period=PERIOD, quarter="q2", dept_id=other_dept
                ),
            )
            assert other_page.total == 0 and other_page.items == []

            # 未指定部门的记录按主办部门命中：Q3 行没有 dept_id，但 L2 承接部门是 dept_id。
            q3_by_dept = await manager.tracking_page(
                1,
                50,
                StrategyTrackingQueryParam(
                    period=PERIOD, quarter="q3", dept_id=dept_id
                ),
            )
            assert any(
                item.strategy_l1_id == l1.id and item.dept_id is None
                for item in q3_by_dept.items
            )
            # 新增进度评价筛选（未填报 = 无跟踪行）与 5 态风险状态筛选。
            prog_hit = await manager.tracking_page(
                1,
                50,
                StrategyTrackingQueryParam(
                    period=PERIOD, quarter="q2", progress_grade="not_started"
                ),
            )
            assert any(item.strategy_l1_id == l1.id for item in prog_hit.items)
            prog_miss = await manager.tracking_page(
                1,
                50,
                StrategyTrackingQueryParam(
                    period=PERIOD, quarter="q2", progress_grade="unreported"
                ),
            )
            assert all(item.strategy_l1_id != l1.id for item in prog_miss.items)
            risk_hit = await manager.tracking_page(
                1,
                50,
                StrategyTrackingQueryParam(
                    period=PERIOD, quarter="q3", risk_status="normal"
                ),
            )
            assert any(item.strategy_l1_id == l1.id for item in risk_hit.items)
            stats = await manager.tracking_stats(
                StrategyTrackingQueryParam(period=PERIOD, quarter="q3")
            )
            assert stats.recorded >= 1 and stats.normal >= 1
        finally:
            await db.rollback()


async def test_tracking_history_versions_and_field_changes(pg):
    _, sessions = pg
    async with sessions() as db:
        try:
            ops, admin, _, _ = await _principals(db)
            manager_auth, _, _ = _maintainer(ops, admin)
            manager = StrategyService(manager_auth, db)
            marker = f"P43-{uuid4().hex}"
            root = await manager.create_strategy(
                StrategyCreateSchema(name=marker, year=2098)
            )
            l1 = await manager.create_l1(
                StrategyL1CreateSchema(strategy_id=root.id, name=marker)
            )

            await manager.tracking_save(
                _tracking(
                    l1.id,
                    expected_revision=0,
                    quarterly_actual="第一版",
                    progress_grade="planning",
                    progress_percent=20,
                    risk_status="normal",
                )
            )
            await manager.tracking_save(
                _tracking(l1.id, expected_revision=1, quarterly_actual="第二版")
            )
            await manager.tracking_save(
                _tracking(l1.id, expected_revision=2, quarterly_actual="第三版")
            )

            tracking_id = await _tracking_id(db, l1.id)
            assert tracking_id is not None
            history = await manager.tracking_history(tracking_id)
            assert [
                (row.revision, row.snapshot.quarterly_actual) for row in history
            ] == [
                (3, "第三版"),
                (2, "第二版"),
                (1, "第一版"),
            ]
            assert all(row.updated_by_name for row in history)
            assert [
                (change.field, change.before, change.after)
                for change in history[0].changes
            ] == [
                ("quarterly_actual", "第二版", "第三版"),
            ]
            assert [change.field for change in history[1].changes] == [
                "quarterly_actual"
            ]
            assert history[1].changes[0].before == "第一版"
            assert history[2].changes == []

            # 内容未变的重复保存不新增版本，也不产生空 revision。
            await manager.tracking_save(
                _tracking(l1.id, expected_revision=3, quarterly_actual="第三版")
            )
            repeated = await manager.tracking_history(tracking_id)
            assert [
                (row.revision, row.snapshot.quarterly_actual) for row in repeated
            ] == [
                (3, "第三版"),
                (2, "第二版"),
                (1, "第一版"),
            ]
        finally:
            await db.rollback()


async def test_tracking_period_cannot_cross_strategy_year(pg):
    _, sessions = pg
    async with sessions() as db:
        try:
            ops, admin, _, _ = await _principals(db)
            manager_auth, _, _ = _maintainer(ops, admin)
            manager = StrategyService(manager_auth, db)
            marker = f"P43-{uuid4().hex}"
            root = await manager.create_strategy(
                StrategyCreateSchema(name=marker, year=2098)
            )
            l1 = await manager.create_l1(
                StrategyL1CreateSchema(strategy_id=root.id, name=marker)
            )
            await manager.tracking_save(_tracking(l1.id, quarterly_actual="2098 正常"))

            with pytest.raises(CustomException) as crossed:
                await manager.tracking_save(
                    _tracking(l1.id, period="2097年度", quarterly_actual="2097 越界")
                )
            assert crossed.value.code in (RET.PARAMERR.code, RET.CONFLICT.code)

            tree = await manager.tree(StrategyTreeQueryParam(year=2097))
            assert not any(node.id == root.id for node in tree)
            page = await manager.tracking_page(
                1, 50, StrategyTrackingQueryParam(period="2097年度", quarter="q2")
            )
            assert not any(item.strategy_l1_id == l1.id for item in page.items)

            same_year = await manager.tracking_page(
                1, 50, StrategyTrackingQueryParam(period=PERIOD, quarter="q2")
            )
            assert any(item.strategy_l1_id == l1.id for item in same_year.items)
        finally:
            await db.rollback()


async def test_tracking_write_scope_rejects_non_maintainer_and_other_dept(pg):
    _, sessions = pg
    async with sessions() as db:
        try:
            ops, admin, (head, dept_id), (_, other_dept) = await _principals(db)
            manager_auth, _, _ = _maintainer(ops, admin)
            manager = StrategyService(manager_auth, db)
            reader = StrategyService(_auth(head, "dept_head", "dept", dept_id), db)
            marker = f"P43-{uuid4().hex}"
            root = await manager.create_strategy(
                StrategyCreateSchema(name=marker, year=2098)
            )
            owned = await manager.create_l1(
                StrategyL1CreateSchema(
                    strategy_id=root.id, name=f"{marker}-本人", owner_id=head.id
                )
            )
            hosted = await manager.create_l1(
                StrategyL1CreateSchema(strategy_id=root.id, name=f"{marker}-本部门")
            )
            await manager.create_l2(
                StrategyL2CreateSchema(
                    level1_id=hosted.id,
                    name=f"{marker}-本部门承接",
                    host_dept_ids=[dept_id],
                )
            )
            other = await manager.create_l1(
                StrategyL1CreateSchema(strategy_id=root.id, name=f"{marker}-其他部门")
            )
            await manager.create_l2(
                StrategyL2CreateSchema(
                    level1_id=other.id,
                    name=f"{marker}-其他承接",
                    host_dept_ids=[other_dept],
                )
            )
            plain = await manager.create_l1(
                StrategyL1CreateSchema(strategy_id=root.id, name=f"{marker}-无承接")
            )
            await manager.tracking_save(
                StrategyTrackingSaveSchema(
                    items=[
                        _item(owned.id, quarterly_actual="本人填报"),
                        _item(
                            hosted.id, dept_id=dept_id, quarterly_actual="本部门填报"
                        ),
                        _item(
                            other.id,
                            dept_id=other_dept,
                            quarterly_actual="其他部门填报",
                        ),
                        _item(plain.id, quarterly_actual="未指定部门"),
                    ]
                )
            )

            with pytest.raises(CustomException) as denied:
                await reader.tracking_save(
                    _tracking(hosted.id, quarterly_actual="越权写入")
                )
            assert denied.value.code == RET.FORBIDDEN.code

            page = await reader.tracking_page(
                1, 50, StrategyTrackingQueryParam(period=PERIOD, quarter="q2")
            )
            # 本人（owner）与主办部门各保留一行；其他部门、无承接且无归属的行不可见。
            assert {item.strategy_l1_id for item in page.items} == {owned.id, hosted.id}
            assert all(not item.editable for item in page.items)

            with pytest.raises(CustomException) as unrelated:
                await manager.tracking_save(
                    _tracking(plain.id, dept_id=dept_id, quarterly_actual="未承接部门")
                )
            assert unrelated.value.code == RET.PARAMERR.code
        finally:
            await db.rollback()


async def test_l2_index_contract_tree_options_and_validation(pg):
    _, sessions = pg
    async with sessions() as db:
        try:
            ops, admin, (_, dept_id), _ = await _principals(db)
            manager_auth, _, _ = _maintainer(ops, admin)
            admin_auth = _auth(admin, "SUPER_ADMIN", "admin")
            manager = StrategyService(manager_auth, db)
            marker = f"P43-{uuid4().hex}"
            first = await _make_index(admin_auth, db, marker, dept_id, suffix="first")
            second = await _make_index(admin_auth, db, marker, dept_id, suffix="second")
            non_strategy = await _make_index(
                admin_auth, db, marker, dept_id, index_type="业务指标", suffix="biz"
            )
            expired = await _make_index(
                admin_auth, db, marker, dept_id, suffix="expired"
            )
            expired_row = await db.get(IndexLibraryModel, expired.index_id)
            assert expired_row is not None
            expired_row.expired_at = datetime.now(UTC) - timedelta(days=1)
            await db.flush()
            first_ref = await _index_ref(db, first.index_id)
            second_ref = await _index_ref(db, second.index_id)

            root = await manager.create_strategy(
                StrategyCreateSchema(name=marker, year=2098)
            )
            l1 = await manager.create_l1(
                StrategyL1CreateSchema(strategy_id=root.id, name=marker)
            )
            l2 = await manager.create_l2(
                StrategyL2CreateSchema(
                    level1_id=l1.id,
                    name=marker,
                    index_id=first.index_id,
                    host_dept_ids=[dept_id],
                    contract_dept_ids=[dept_id],
                )
            )
            assert l2.index is not None
            assert (
                l2.index.id,
                l2.index.uuid,
                l2.index.version,
                l2.index.code,
                l2.index.name,
                l2.index.usable,
            ) == (
                *first_ref,
                True,
            )

            tree = await manager.tree(StrategyTreeQueryParam(year=2098, level="full"))
            root_node = next(node for node in tree if node.id == root.id)
            l2_node = next(
                child
                for l1_node in root_node.children
                for child in l1_node.children
                if child.id == l2.id
            )
            assert l2_node.index is not None
            assert (
                l2_node.index.id,
                l2_node.index.uuid,
                l2_node.index.version,
                l2_node.index.code,
                l2_node.index.name,
                l2_node.index.usable,
            ) == (
                *first_ref,
                True,
            )

            options = await manager.contract_options(dept_id, year=2098)
            option = next(item for item in options if item.id == l2.id)
            assert (option.uuid, option.version) == (l2.uuid, l2.version)
            assert option.index is not None
            assert (
                option.index.id,
                option.index.uuid,
                option.index.version,
                option.index.code,
                option.index.name,
                option.index.usable,
            ) == (
                *first_ref,
                True,
            )

            # 绑定同一个指标不算变更；换另一个正式指标才 +1，并同步到合约选项。
            unchanged = await manager.update_l2(
                l2.id, StrategyL2UpdateSchema(index_id=first.index_id)
            )
            assert unchanged.version == l2.version
            changed = await manager.update_l2(
                l2.id, StrategyL2UpdateSchema(index_id=second.index_id)
            )
            assert changed.version == l2.version + 1
            assert changed.index is not None and changed.index.id == second_ref[0]
            synced = next(
                item
                for item in await manager.contract_options(dept_id, year=2098)
                if item.id == l2.id
            )
            assert synced.version == changed.version
            assert synced.index is not None
            assert (
                synced.index.id,
                synced.index.uuid,
                synced.index.version,
                synced.index.code,
                synced.index.name,
                synced.index.usable,
            ) == (
                *second_ref,
                True,
            )

            for label, bad_index in (
                ("不存在", 999_999_999),
                ("非战略", non_strategy.index_id),
                ("已失效", expired.index_id),
            ):
                with pytest.raises(CustomException) as invalid:
                    await manager.create_l2(
                        StrategyL2CreateSchema(
                            level1_id=l1.id,
                            name=f"{marker}-{label}",
                            index_id=bad_index,
                        )
                    )
                assert invalid.value.code == RET.PARAMERR.code, label

            with pytest.raises(CustomException) as invalid_update:
                await manager.update_l2(
                    l2.id, StrategyL2UpdateSchema(index_id=non_strategy.index_id)
                )
            assert invalid_update.value.code == RET.PARAMERR.code
            assert (
                await manager.update_l2(
                    l2.id, StrategyL2UpdateSchema(index_id=second.index_id)
                )
            ).version == changed.version
        finally:
            await db.rollback()


async def test_concurrent_first_tracking_write_conflicts(pg):
    _, sessions = pg
    root_id = None
    l1_id = None
    principal = None
    async with sessions() as setup, setup.begin():
        ops, admin, _, _ = await _principals(setup)
        manager_auth, _, _ = _maintainer(ops, admin)
        manager = StrategyService(manager_auth, setup)
        root = await manager.create_strategy(
            StrategyCreateSchema(name=f"P43-{uuid4().hex}", year=2098)
        )
        l1 = await manager.create_l1(
            StrategyL1CreateSchema(strategy_id=root.id, name="P43 并发")
        )
        root_id, l1_id, principal = root.id, l1.id, manager.auth
    try:

        async def submit(actual):
            try:
                async with sessions() as db, db.begin():
                    await StrategyService(principal, db).tracking_save(
                        _tracking(l1_id, expected_revision=0, quarterly_actual=actual)
                    )
                return RET.OK.code
            except CustomException as exc:
                return exc.code

        assert sorted(await asyncio.gather(submit("甲"), submit("乙"))) == sorted(
            [RET.OK.code, RET.CONFLICT.code]
        )
        async with sessions() as db:
            rows = (
                await db.execute(
                    select(
                        StrategyL1TrackingModel.revision,
                        StrategyL1TrackingModel.quarterly_actual,
                    ).where(
                        StrategyL1TrackingModel.strategy_l1_id == l1_id,
                        StrategyL1TrackingModel.is_deleted.is_(False),
                    )
                )
            ).all()
            assert len(rows) == 1 and rows[0].revision == 1
    finally:
        await _delete_root(sessions, root_id)


async def test_strategy_tracking_http_identities(pg):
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
        ops, admin, (head, dept_id), _ = await _principals(db)
        _, maintainer_user, maintainer_role = _maintainer(ops, admin)
        if ops is None:
            warnings.warn(
                "当前开发库缺少 president_office_ops 用户（P4.1 同环境同样失败），"
                "HTTP 维护身份回落真实超管账号；运营账号恢复后本用例自动覆盖运营身份。",
                stacklevel=1,
            )
        options_dept = await db.scalar(text("""
                SELECT m.dept_id FROM biz_strategy_l2_dept_map m
                JOIN biz_strategy_l2 l2 ON l2.id = m.strategy_l2_id AND NOT l2.is_deleted AND l2.status = 'active'
                JOIN biz_strategy_l1 l1 ON l1.id = l2.level1_id AND NOT l1.is_deleted AND l1.status = 'active'
                JOIN biz_strategy s ON s.id = l1.strategy_id AND NOT s.is_deleted AND s.status = 'active'
                WHERE m.relation = 'contract' AND NOT m.is_deleted
                GROUP BY m.dept_id ORDER BY count(*) DESC, m.dept_id LIMIT 1
            """))
        assert options_dept is not None, "测试库必须存在已承接战略的部门"
        try:
            async with AsyncClient(
                transport=ASGITransport(app=api), base_url="http://127.0.0.1"
            ) as client:

                async def login(user, purpose):
                    loaded = await db.scalar(
                        select(UserModel)
                        .where(UserModel.id == user.id)
                        .options(
                            selectinload(UserModel.roles).selectinload(RoleModel.menus)
                        )
                    )
                    assert loaded is not None
                    token = await LoginService.create_token(
                        request,
                        redis,
                        db,
                        loaded,
                        f"local-p43-{purpose}",
                        login_location="local",
                    )
                    tokens.append(token.access_token)
                    client.headers["Authorization"] = f"Bearer {token.access_token}"
                    response = await client.get("/perf/user/identity/options")
                    assert response.status_code == 200
                    return response.json()["data"]["items"]

                # 被考核人：只能读本部门行，保存入口被权限门禁拦截。
                identities = await login(head, "head")
                identity = next(
                    item
                    for item in identities
                    if item["role_code"] == "dept_head" and item["dept_id"] == dept_id
                )
                assert (
                    await client.post(
                        "/perf/user/identity/switch", json={"key": identity["key"]}
                    )
                ).status_code == 200
                tracking = await client.get(
                    "/perf/strategy/tracking",
                    params={"period": "2026", "quarter": "q2", "page_size": 20},
                )
                assert tracking.status_code == 200
                items = tracking.json()["data"]["items"]
                assert items and all(row["editable"] is False for row in items)
                denied = await client.post(
                    "/perf/strategy/tracking/save",
                    json={
                        "items": [
                            {"strategy_l1_id": 1, "period": "2026年度", "quarter": "q2"}
                        ]
                    },
                )
                assert denied.status_code == 403

                # 维护身份：运营（或当前库缺失时的超管）可读取合约选项与完整战略树。
                identities = await login(maintainer_user, "maintainer")
                identity = next(
                    item for item in identities if item["role_code"] == maintainer_role
                )
                assert (
                    await client.post(
                        "/perf/user/identity/switch", json={"key": identity["key"]}
                    )
                ).status_code == 200
                options = await client.get(
                    "/perf/strategy/options", params={"dept_id": options_dept}
                )
                assert options.status_code == 200
                rows = options.json()["data"]
                assert rows
                assert all({"uuid", "version", "index"} <= set(row) for row in rows)
                assert all(row["uuid"] and row["version"] >= 1 for row in rows)
                tree = await client.get(
                    "/perf/strategy/tree", params={"level": "full", "year": 2026}
                )
                assert tree.status_code == 200
                roots = tree.json()["data"]
                assert roots and all(root["year"] == 2026 for root in roots)
                l2_nodes = [
                    child
                    for root in roots
                    for l1 in root["children"]
                    for child in l1["children"]
                ]
                assert l2_nodes and all("index" in node for node in l2_nodes)
        finally:
            for token in tokens:
                await LoginService.logout(redis, token)
            await db.rollback()
