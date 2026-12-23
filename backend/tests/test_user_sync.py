"""人员主数据同步服务（数仓 → sys_user）单元测试。

使用隔离 SQLite 数据库与假数仓数据源，覆盖新员工建号、幂等、调岗、离职/复职、
人工停用与管理员保护、冲突、保护阈值、单双人同步及定时互斥。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.exceptions import CustomException
from app.core.redis_crud import RedisCURD
from app.modules.perf.org.model import UserRoleDeptModel
from app.modules.system.auth.service import LoginService
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user import user_sync_service as sync_module
from app.modules.system.user.model import UserModel, UserRolesModel, UserSyncLogModel
from app.modules.system.user.schema import UserCreateSchema, UserUpdateSchema
from app.modules.system.user.user_sync_service import UserSyncService, run_user_sync_with_lock
from app.modules.system.user.user_sync_source import WarehouseDepartment, WarehouseUser
from app.utils.password_util import PwdUtil

TENANT = "tenant_sync_test"


def _row(
    job_number: str,
    name: str,
    user_id: str | None = None,
    *,
    depart_id: str | None = None,
    staff_status: str = "1",
) -> WarehouseUser:
    return WarehouseUser(
        user_id=user_id or f"uid_{job_number}",
        name=name,
        job_number=job_number,
        depart_id=depart_id,
        staff_status=staff_status,
    )


class FakeSource:
    def __init__(
        self,
        users: list[WarehouseUser] | None = None,
        departments: list[WarehouseDepartment] | None = None,
        *,
        fail: bool = False,
    ) -> None:
        self.users = list(users or [])
        self.departments = list(departments or [])
        self.fail = fail

    async def fetch_users(self, employee_nos: list[str] | None = None) -> list[WarehouseUser]:
        if self.fail:
            raise RuntimeError("warehouse down")
        if employee_nos is not None:
            wanted = set(employee_nos)
            return [row for row in self.users if row.job_number in wanted]
        return list(self.users)

    async def fetch_departments(self) -> list[WarehouseDepartment]:
        if self.fail:
            raise RuntimeError("warehouse down")
        return list(self.departments)


@pytest.fixture
async def env(tmp_path, monkeypatch: pytest.MonkeyPatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'sync.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(MappedBase.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(settings, "USER_SYNC_TENANT_KEY", TENANT)
    monkeypatch.setattr(settings, "USER_SYNC_ACTIVE_STAFF_STATUS", "1")
    monkeypatch.setattr(settings, "USER_SYNC_RESIGNED_STAFF_STATUS", "2")
    monkeypatch.setattr(settings, "USER_SYNC_AUTO_CREATE", False)
    monkeypatch.setattr(settings, "USER_SYNC_SCOPE_DEPARTMENT_IDS", [])
    monkeypatch.setattr(settings, "USER_SYNC_SCOPE_EMPLOYEE_NOS", [])
    monkeypatch.setattr(settings, "USER_SYNC_MAX_DEACTIVATE_RATIO", 0.2)
    monkeypatch.setattr(settings, "USER_SYNC_FETCH_RETRIES", 0)
    monkeypatch.setattr(settings, "USER_SYNC_TIMEOUT_SECONDS", 5.0)
    yield engine, maker
    await engine.dispose()


async def _add_user(maker, *, username: str, name: str = "测试用户", **kwargs: Any) -> int:
    async with maker() as db, db.begin():
        user = UserModel(
            username=username,
            password=PwdUtil.hash_password("NotDefault@123"),
            name=name,
            **kwargs,
        )
        db.add(user)
        await db.flush()
        return user.id


async def _get_user(maker, user_id: int) -> UserModel | None:
    async with maker() as db:
        return (
            await db.scalars(
                select(UserModel)
                .options(selectinload_roles())
                .where(UserModel.id == user_id)
                .execution_options(populate_existing=True)
            )
        ).first()


def selectinload_roles():
    from sqlalchemy.orm import selectinload

    return selectinload(UserModel.roles)


async def _sync_logs(maker) -> list[UserSyncLogModel]:
    async with maker() as db:
        return list((await db.scalars(select(UserSyncLogModel).order_by(UserSyncLogModel.id))).all())


def _service(env, source: FakeSource) -> UserSyncService:
    _engine, maker = env
    return UserSyncService(source=source, session_factory=maker)


async def test_new_employee_created_only_in_configured_scope(env, monkeypatch: pytest.MonkeyPatch) -> None:
    _engine, maker = env
    monkeypatch.setattr(settings, "USER_SYNC_AUTO_CREATE", True)
    monkeypatch.setattr(settings, "USER_SYNC_SCOPE_EMPLOYEE_NOS", ["00088"])
    source = FakeSource([_row("00088", "新人甲"), _row("00099", "范围外")])

    report = await _service(env, source).sync(mode="incremental", dry_run=False, trigger="test")
    assert report.status == "success"
    assert report.created_count == 1
    assert report.skipped_count == 1
    assert report.details["skip_reasons"] == {"not_in_scope": 1}

    async with maker() as db:
        user = (await db.scalars(select(UserModel).where(UserModel.username == "00088"))).first()
        assert user is not None
        assert user.employee_no == "00088"  # 保留前导零
        assert user.feishu_tenant_key == TENANT and user.feishu_user_id == "uid_00088"
        assert user.employment_status == "active" and user.status == 0 and not user.is_superuser
        assert user.last_sync_at is not None
        assert not PwdUtil.verify_password("123456", user.password)
        assert not PwdUtil.verify_password("NotDefault@123", user.password)
        assert (await db.scalar(select(func.count()).select_from(UserRolesModel).where(UserRolesModel.user_id == user.id))) == 0
        assert (await db.scalars(select(UserModel).where(UserModel.username == "00099"))).first() is None

    logs = await _sync_logs(maker)
    assert len(logs) == 1 and logs[0].status == "success" and logs[0].created_count == 1


async def test_auto_create_disabled_by_default(env) -> None:
    _engine, maker = env
    report = await _service(env, FakeSource([_row("00088", "新人甲")])).sync(mode="incremental", dry_run=False)
    assert report.created_count == 0 and report.skipped_count == 1
    assert report.details["skip_reasons"] == {"create_disabled": 1}
    async with maker() as db:
        assert await db.scalar(select(func.count()).select_from(UserModel)) == 0


async def test_duplicate_and_missing_warehouse_identity_are_conflicts(env, monkeypatch: pytest.MonkeyPatch) -> None:
    _engine, maker = env
    user_id = await _add_user(
        maker,
        username="100",
        name="原名",
        employee_no="100",
        feishu_tenant_key=TENANT,
        feishu_user_id="uid_100",
    )
    source = FakeSource(
        [
            _row("100", "重复一", "uid_100"),
            _row("100", "重复二", "uid_100b"),
            _row("101", "重复用户ID一", "uid_dup"),
            _row("102", "重复用户ID二", "uid_dup"),
            WarehouseUser(user_id="uid_empty_job", name="缺工号", job_number="", depart_id=None, staff_status="1"),
        ]
    )
    report = await _service(env, source).sync(mode="incremental", dry_run=False)
    assert report.conflict_count == 4
    assert report.details["skip_reasons"]["missing_identity_fields"] == 1
    assert report.details["skip_reasons"]["duplicate_job_number"] == 2
    assert report.details["skip_reasons"]["duplicate_user_id"] == 2
    user = await _get_user(maker, user_id)
    assert user is not None and user.name == "原名"


async def test_unbound_account_with_different_name_is_not_bound(env) -> None:
    _engine, maker = env
    user_id = await _add_user(maker, username="1234", name="测试责任权限人员", employee_no="1234")
    report = await _service(env, FakeSource([_row("1234", "孙溪溪", "uid_1234")])).sync(mode="incremental", dry_run=False)
    assert report.conflict_count == 1 and report.details["skip_reasons"] == {"name_mismatch": 1}
    user = await _get_user(maker, user_id)
    assert user is not None and user.name == "测试责任权限人员"
    assert user.feishu_tenant_key is None and user.feishu_user_id is None


async def test_repeated_sync_is_idempotent_and_issues_no_update(env) -> None:
    engine, maker = env
    user_id = await _add_user(
        maker,
        username="200",
        name="稳定用户",
        employee_no="200",
        feishu_tenant_key=TENANT,
        feishu_user_id="uid_200",
    )
    source = FakeSource([_row("200", "稳定用户")])
    statements: list[str] = []

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _capture(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        if statement.lstrip().upper().startswith("UPDATE SYS_USER "):
            statements.append(statement)

    report = await _service(env, source).sync(mode="incremental", dry_run=False)
    assert report.updated_count == 0 and report.unchanged_count == 1
    report2 = await _service(env, source).sync(mode="full", dry_run=False)
    assert report2.updated_count == 0 and report2.unchanged_count == 1
    assert statements == []
    user = await _get_user(maker, user_id)
    assert user is not None and user.name == "稳定用户"


async def test_resigned_user_disabled_for_login_and_sessions_revoked_without_physical_delete(env) -> None:
    _engine, maker = env
    async with maker() as db, db.begin():
        role = RoleModel(id=1, name="被考核人/经营合约乙方", code="dept_head", duty_code="dept_head")
        db.add(role)
        await db.flush()
    user_id = await _add_user(
        maker,
        username="300",
        name="离职用户",
        employee_no="300",
        feishu_tenant_key=TENANT,
        feishu_user_id="uid_300",
    )
    async with maker() as db, db.begin():
        db.add(UserRolesModel(user_id=user_id, role_id=1))

    settings.USER_SYNC_MAX_DEACTIVATE_RATIO = 1.0
    report = await _service(env, FakeSource([_row("300", "离职用户", staff_status="2")])).sync(mode="incremental", dry_run=False)
    assert report.deactivated_count == 1
    assert report.status == "success"
    async with maker() as db:
        user = (
            await db.scalars(
                select(UserModel).options(selectinload_roles()).where(UserModel.id == user_id).execution_options(populate_existing=True)
            )
        ).first()
        assert user is not None
        assert user.employment_status == "resigned" and user.status == 0 and not user.is_deleted
        assert user.auth_revision == 1
        assert [role.code for role in user.roles] == ["dept_head"]  # 角色/历史关系保留，不物理删除
        assert LoginService.session_is_active(user, {"auth_revision": 0}) is False
        with pytest.raises(CustomException, match="已离职"):
            await LoginService.prepare_user_for_login(db, user)


async def test_manual_disable_is_never_overwritten(env, monkeypatch: pytest.MonkeyPatch) -> None:
    _engine, maker = env
    monkeypatch.setattr(settings, "USER_SYNC_MAX_DEACTIVATE_RATIO", 1.0)
    user_id = await _add_user(
        maker,
        username="400",
        name="停用用户",
        employee_no="400",
        feishu_tenant_key=TENANT,
        feishu_user_id="uid_400",
        status=1,
    )
    report = await _service(env, FakeSource([_row("400", "停用用户改名")])).sync(mode="incremental", dry_run=False)
    assert report.updated_count == 1
    user = await _get_user(maker, user_id)
    assert user is not None and user.name == "停用用户改名" and user.status == 1

    report = await _service(env, FakeSource([_row("400", "停用用户改名", staff_status="2")])).sync(mode="incremental", dry_run=False)
    assert report.deactivated_count == 1
    user = await _get_user(maker, user_id)
    assert user is not None and user.status == 1 and user.employment_status == "resigned"

    report = await _service(env, FakeSource([_row("400", "停用用户改名")])).sync(mode="incremental", dry_run=False)
    assert report.updated_count == 1
    user = await _get_user(maker, user_id)
    assert user is not None and user.status == 1 and user.employment_status == "active"


async def test_admin_account_is_protected(env) -> None:
    _engine, maker = env
    user_id = await _add_user(
        maker,
        username="777",
        name="应急管理员",
        employee_no="777",
        feishu_tenant_key=TENANT,
        feishu_user_id="uid_777",
        is_superuser=True,
    )
    report = await _service(env, FakeSource([_row("777", "改名尝试", staff_status="2")])).sync(mode="full", dry_run=False)
    assert report.skipped_count == 1 and report.details["skip_reasons"] == {"protected_account": 1}
    user = await _get_user(maker, user_id)
    assert user is not None and user.name == "应急管理员" and user.employment_status == "active" and user.status == 0


async def test_transfer_updates_dept_and_lists_old_dept_grants_for_review(env) -> None:
    _engine, maker = env
    async with maker() as db, db.begin():
        db.add(DeptModel(id=1, name="旧部门", code="OLD"))
        db.add(DeptModel(id=2, name="新部门", code="NEW"))
        db.add(RoleModel(id=1, name="被考核人/经营合约乙方", code="dept_head", duty_code="dept_head"))
        await db.flush()
    user_id = await _add_user(
        maker,
        username="500",
        name="调岗用户",
        employee_no="500",
        feishu_tenant_key=TENANT,
        feishu_user_id="uid_500",
        dept_id=1,
    )
    async with maker() as db, db.begin():
        db.add(UserRoleDeptModel(user_id=user_id, role_id=1, dept_id=1))

    departments = [WarehouseDepartment("od-new", "新部门", "0", "1")]
    report = await _service(env, FakeSource([_row("500", "调岗用户", depart_id="od-new")], departments)).sync(mode="incremental", dry_run=False)
    assert report.status == "success" and report.updated_count == 1
    user = await _get_user(maker, user_id)
    assert user is not None and user.dept_id == 2
    assert any(
        item["type"] == "role_dept_grant" and item["dept_id"] == 1 and item["new_dept_id"] == 2 for item in report.review_grants
    )
    async with maker() as db:
        # 原部门授权不自动撤销，只输出复核清单
        grants = (await db.scalars(select(UserRoleDeptModel).where(UserRoleDeptModel.user_id == user_id))).all()
        assert len(grants) == 1 and grants[0].dept_id == 1


async def test_rehire_does_not_auto_restore_roles_or_manual_status(env) -> None:
    _engine, maker = env
    async with maker() as db, db.begin():
        db.add(RoleModel(id=1, name="被考核人/经营合约乙方", code="dept_head", duty_code="dept_head"))
        await db.flush()
    privileged_id = await _add_user(
        maker,
        username="600",
        name="有角色历史",
        employee_no="600",
        feishu_tenant_key=TENANT,
        feishu_user_id="uid_600",
        employment_status="resigned",
    )
    plain_id = await _add_user(
        maker,
        username="601",
        name="普通历史",
        employee_no="601",
        feishu_tenant_key=TENANT,
        feishu_user_id="uid_601",
        employment_status="resigned",
    )
    async with maker() as db, db.begin():
        db.add(UserRolesModel(user_id=privileged_id, role_id=1))

    source = FakeSource([_row("600", "有角色历史"), _row("601", "普通历史")])
    report = await _service(env, source).sync(mode="incremental", dry_run=False)
    assert report.details["skip_reasons"].get("rehire_review_required") == 1
    privileged = await _get_user(maker, privileged_id)
    plain = await _get_user(maker, plain_id)
    assert privileged is not None and privileged.employment_status == "resigned"
    assert plain is not None and plain.employment_status == "active"


async def test_warehouse_protection_blocks_failure_empty_drop_and_mass_deactivation(env) -> None:
    _engine, maker = env
    ids = [
        await _add_user(
            maker,
            username=f"700{i}",
            name=f"受管用户{i}",
            employee_no=f"700{i}",
            feishu_tenant_key=TENANT,
            feishu_user_id=f"uid_700{i}",
        )
        for i in range(4)
    ]

    failed = await _service(env, FakeSource(fail=True)).sync(mode="full", dry_run=False)
    assert failed.status == "failed" and "拉取失败" in (failed.error or "")
    logs = await _sync_logs(maker)
    assert logs[-1].status == "failed"

    empty = await _service(env, FakeSource([])).sync(mode="full", dry_run=False)
    assert empty.status == "blocked" and "空人员数据" in (empty.error or "")

    drop = await _service(env, FakeSource([_row("7000", "受管用户0")])).sync(mode="full", dry_run=False)
    assert drop.status == "blocked" and "异常下降" in (drop.error or "")

    mass = await _service(
        env, FakeSource([_row(f"700{i}", f"受管用户{i}", staff_status="2") for i in range(4)])
    ).sync(mode="full", dry_run=False)
    assert mass.status == "blocked" and "保护阈值" in (mass.error or "")
    for user_id in ids:
        user = await _get_user(maker, user_id)
        assert user is not None and user.employment_status == "active"


async def test_single_batch_and_dry_run_semantics(env) -> None:
    _engine, maker = env
    id_a = await _add_user(maker, username="801", name="甲", employee_no="801", feishu_tenant_key=TENANT, feishu_user_id="uid_801")
    id_b = await _add_user(maker, username="802", name="乙", employee_no="802", feishu_tenant_key=TENANT, feishu_user_id="uid_802")
    source = FakeSource([_row("801", "甲改"), _row("802", "乙改")])

    dry = await _service(env, source).sync(mode="single", employee_nos=["801"], dry_run=True)
    assert dry.status == "success" and dry.updated_count == 1
    assert (await _get_user(maker, id_a)).name == "甲"  # dry-run 不写库
    assert await _sync_logs(maker) == []

    single = await _service(env, source).sync(mode="single", employee_nos=["801"], dry_run=False)
    assert single.status == "success" and single.updated_count == 1
    assert (await _get_user(maker, id_a)).name == "甲改"
    assert (await _get_user(maker, id_b)).name == "乙"

    missing = await _service(env, source).sync(mode="single", employee_nos=["999"], dry_run=True)
    assert missing.skipped_count == 1 and missing.details["skip_reasons"] == {"not_found": 1}

    batch = await _service(env, source).sync(mode="batch", employee_nos=["801", "802"], dry_run=False)
    assert batch.updated_count == 1  # 801 已是最新，仅 802 更新
    assert (await _get_user(maker, id_b)).name == "乙改"


async def test_scheduler_mutex_prevents_duplicate_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    class _FakeService:
        async def sync(self, **kwargs: Any):
            calls.append(kwargs)
            return sync_module.SyncReport(
                task_no="T1", trigger=kwargs["trigger"], mode=kwargs["mode"], dry_run=kwargs["dry_run"]
            )

    async def locked(self, key: str, expire: int):
        return False, ""

    monkeypatch.setattr(RedisCURD, "lock", locked)
    result = await run_user_sync_with_lock(_FakeService(), mode="incremental", redis=object())
    assert result is None and calls == []

    unlocked: list[tuple[str, str]] = []

    async def acquired(self, key: str, expire: int):
        return True, "token-1"

    async def unlock(self, key: str, value: str):
        unlocked.append((key, value))
        return True

    monkeypatch.setattr(RedisCURD, "lock", acquired)
    monkeypatch.setattr(RedisCURD, "unlock", unlock)
    result = await run_user_sync_with_lock(_FakeService(), mode="incremental", redis=object())
    assert result is not None
    assert calls and calls[0]["dry_run"] is False and calls[0]["trigger"] == "scheduler"
    assert unlocked == [(sync_module.USER_SYNC_LOCK_KEY, "token-1")]


def test_identity_fields_are_not_writable_via_user_schemas() -> None:
    for schema in (UserCreateSchema, UserUpdateSchema):
        assert "feishu_user_id" not in schema.model_fields
        assert "feishu_tenant_key" not in schema.model_fields
        assert "feishu_open_id" not in schema.model_fields
        assert "employment_status" not in schema.model_fields
    parsed = UserUpdateSchema.model_validate({"name": "新名字", "feishu_user_id": "uid_hack", "employee_no": "0001"})
    dumped = parsed.model_dump(exclude_unset=True)
    assert "feishu_user_id" not in dumped and dumped["employee_no"] == "0001"
