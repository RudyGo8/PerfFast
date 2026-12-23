"""历史人员飞书身份迁移服务与迁移脚本测试（隔离 SQLite）。"""

from __future__ import annotations

import importlib
import json
import stat
from typing import Any

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.identity_migration import IdentityMigrationService
from app.modules.system.user.model import UserModel, UserRolesModel
from app.modules.system.user.user_sync_source import WarehouseDepartment, WarehouseUser
from app.utils.password_util import PwdUtil

TENANT = "tenant_migrate_test"


def _row(job: str, name: str, uid: str, *, status: str = "1", depart_id: str | None = None, title: str | None = None) -> WarehouseUser:
    return WarehouseUser(user_id=uid, name=name, job_number=job, depart_id=depart_id, staff_status=status, title=title)


class FakeSource:
    def __init__(self, users: list[WarehouseUser], departments: list[WarehouseDepartment] | None = None) -> None:
        self.users = users
        self.departments = departments or []

    async def fetch_users(self, employee_nos: list[str] | None = None) -> list[WarehouseUser]:
        if employee_nos is not None:
            wanted = set(employee_nos)
            return [row for row in self.users if row.job_number in wanted]
        return list(self.users)

    async def fetch_departments(self) -> list[WarehouseDepartment]:
        return list(self.departments)


@pytest.fixture
async def env(tmp_path, monkeypatch: pytest.MonkeyPatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'migrate.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(MappedBase.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(settings, "USER_SYNC_TENANT_KEY", TENANT)
    monkeypatch.setattr(settings, "USER_SYNC_ACTIVE_STAFF_STATUS", "1")
    monkeypatch.setattr(settings, "USER_SYNC_RESIGNED_STAFF_STATUS", "2")
    monkeypatch.setattr(settings, "USER_SYNC_FETCH_RETRIES", 0)
    monkeypatch.setattr(settings, "USER_SYNC_TIMEOUT_SECONDS", 5.0)
    yield engine, maker
    await engine.dispose()


async def _add_user(maker, *, username: str, name: str, **kwargs: Any) -> int:
    async with maker() as db, db.begin():
        user = UserModel(username=username, password=PwdUtil.hash_password("KeepMyPwd@123"), name=name, **kwargs)
        db.add(user)
        await db.flush()
        return user.id


async def _user(maker, user_id: int) -> UserModel:
    async with maker() as db:
        user = await db.get(UserModel, user_id)
        assert user is not None
        return user


def _service(env, source: FakeSource, *, resolver=None) -> IdentityMigrationService:
    _engine, maker = env
    return IdentityMigrationService(source=source, session_factory=maker, open_id_resolver=resolver)


async def test_dry_run_precheck_matches_exact_keys_and_does_not_write(env) -> None:
    _engine, maker = env
    legacy_id = await _add_user(maker, username="5", name="旧账号", feishu_open_id="ou_old_5_00000001")
    zero_id = await _add_user(maker, username="00087", name="带零工号", employee_no="00087")
    unmatched_id = await _add_user(maker, username="777", name="不在数仓", employee_no="777")
    await _add_user(maker, username="alice", name="同名", employee_no=None)
    admin_id = await _add_user(maker, username="super", name="超级管理员", is_superuser=True)
    disabled_id = await _add_user(maker, username="999", name="停用账号", employee_no="999", status=1)
    await _add_user(maker, username="888", name="被删账号", employee_no="888", is_deleted=True)

    resolved = {"uid_5": "ou_new_5_00000001", "uid_00087": "ou_new_00087"}
    calls: list[str] = []

    async def resolver(uid: str) -> str:
        calls.append(uid)
        return resolved[uid]

    source = FakeSource(
        [
            _row("5", "旧账号", "uid_5"),
            _row("00087", "带零工号", "uid_00087"),
            _row("888", "被删账号", "uid_888"),
            _row("999", "停用账号", "uid_999"),
            _row("111", "同名", "uid_111"),  # 仅姓名相同不得匹配
        ]
    )
    report = await _service(env, source, resolver=resolver).run(apply=False)
    assert report.status == "ok"
    assert report.pending == 2 and report.matched == 2
    assert report.by_match == {"legacy_username": 1, "employee_no": 1}
    assert sorted(calls) == ["uid_00087", "uid_5"]
    reasons = {(item["user_id"], item["reason"]) for item in report.exceptions}
    assert (unmatched_id, "not_in_warehouse") in reasons
    assert (disabled_id, "account_disabled") in reasons
    diff_by_id = {item["user_id"]: item for item in report.diffs}
    assert diff_by_id[legacy_id]["changes"]["employee_no"] == {"old": None, "new": "5"}
    assert diff_by_id[legacy_id]["changes"]["feishu_tenant_key"] == {"old": None, "new": TENANT}
    assert diff_by_id[legacy_id]["changes"]["feishu_user_id"] == {"old": None, "new": "uid_5"}
    assert diff_by_id[legacy_id]["changes"]["feishu_open_id"] == {"old": "ou_o****0001", "new": "ou_n****0001"}
    assert diff_by_id[zero_id]["changes"]["feishu_user_id"]["new"] == "uid_00087"
    # dry-run 不写库、不产生备份
    assert (await _user(maker, legacy_id)).feishu_tenant_key is None
    assert (await _user(maker, admin_id)).feishu_tenant_key is None
    assert report.backup_file is None


async def test_apply_backfills_identity_writes_backup_and_is_idempotent(env, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _engine, maker = env
    user_id = await _add_user(maker, username="00088", name="迁移用户", employee_no="00088", feishu_open_id="ou_old_00088")
    async with maker() as db, db.begin():
        role = RoleModel(id=1, name="被考核人/经营合约乙方", code="dept_head", duty_code="dept_head")
        db.add(role)
        await db.flush()
        db.add(UserRolesModel(user_id=user_id, role_id=1))
    before = await _user(maker, user_id)
    password_before = before.password

    async def resolver(uid: str) -> str:
        return "ou_new_00088"

    source = FakeSource([_row("00088", "迁移用户", "uid_00088")])
    backup_file = tmp_path / "backup.json"
    report = await _service(env, source, resolver=resolver).run(apply=True, backup_file=str(backup_file))
    assert report.status == "ok" and report.applied == 1
    assert report.consistency == {"pending_after": 0, "applied": True, "conflicts_after": 0, "unchanged_after": 1}

    after = await _user(maker, user_id)
    assert after.feishu_tenant_key == TENANT and after.feishu_user_id == "uid_00088"
    assert after.employee_no == "00088" and after.feishu_open_id == "ou_new_00088"
    assert after.password == password_before and PwdUtil.verify_password("KeepMyPwd@123", after.password)
    async with maker() as db:
        roles = (await db.scalars(select(UserRolesModel).where(UserRolesModel.user_id == user_id))).all()
        assert [row.role_id for row in roles] == [1]
    assert backup_file.exists()
    assert stat.S_IMODE(backup_file.stat().st_mode) == 0o600
    backup = json.loads(backup_file.read_text(encoding="utf-8"))
    assert backup["rows"][0]["user_id"] == user_id and backup["rows"][0]["feishu_open_id"] == "ou_old_00088"

    second = await _service(env, source, resolver=resolver).run(apply=True, backup_file=str(tmp_path / "backup2.json"))
    assert second.pending == 0 and second.applied == 0 and second.unchanged == 1
    assert not (tmp_path / "backup2.json").exists()


async def test_conflicts_and_skips_are_reported_without_overwrite(env) -> None:
    _engine, maker = env
    tenant_conflict_id = await _add_user(
        maker, username="1", name="租户冲突", employee_no="1", feishu_tenant_key="other_tenant"
    )
    uid_conflict_id = await _add_user(maker, username="2", name="用户ID冲突", employee_no="2", feishu_user_id="uid_old_2")
    owner_id = await _add_user(
        maker, username="301", name="身份归属者", employee_no="301", feishu_tenant_key=TENANT, feishu_user_id="uid_conflict"
    )
    identity_conflict_id = await _add_user(maker, username="3", name="身份冲突", employee_no="3")
    job_dup_id = await _add_user(maker, username="4", name="重复工号", employee_no="4")
    resigned_id = await _add_user(maker, username="5", name="数仓已离职", employee_no="5")
    unknown_id = await _add_user(maker, username="6", name="未知状态", employee_no="6")
    admin_id = await _add_user(maker, username="super", name="管理员", is_superuser=True, employee_no="7")
    open_conflict_id = await _add_user(maker, username="8", name="open冲突", employee_no="8")
    await _add_user(maker, username="holder", name="占用open", feishu_open_id="ou_occupied")

    async def resolver(uid: str) -> str:
        return "ou_occupied" if uid == "uid_8" else f"ou_ok_{uid}"

    source = FakeSource(
        [
            _row("1", "租户冲突", "uid_1"),
            _row("2", "用户ID冲突", "uid_2"),
            _row("3", "身份冲突", "uid_conflict"),
            _row("4", "重复工号A", "uid_4a"),
            _row("4", "重复工号B", "uid_4b"),
            _row("5", "数仓已离职", "uid_5", status="2"),
            _row("6", "未知状态", "uid_6", status="9"),
            _row("7", "管理员", "uid_7"),
            _row("8", "open冲突", "uid_8"),
        ]
    )
    report = await _service(env, source, resolver=resolver).run(apply=False)
    reasons = {item["reason"] for item in report.exceptions}
    assert {
        "tenant_conflict",
        "user_id_conflict",
        "identity_owner_conflict",
        "duplicate_warehouse_job_number",
        "warehouse_resigned",
        "unknown_staff_status",
        "protected_admin",
        "open_id_conflict",
    } <= reasons
    assert report.pending == 0
    for user_id in (tenant_conflict_id, uid_conflict_id, job_dup_id, resigned_id, unknown_id, admin_id, open_conflict_id):
        user = await _user(maker, user_id)
        assert user.feishu_tenant_key in (None, "other_tenant")
        assert user.feishu_open_id != "ou_occupied"
    owner = await _user(maker, owner_id)
    assert owner.feishu_user_id == "uid_conflict"
    identity_conflict = await _user(maker, identity_conflict_id)
    assert identity_conflict.feishu_user_id is None


async def test_name_mismatch_is_conflict_and_not_bound(env) -> None:
    _engine, maker = env
    test_account_id = await _add_user(maker, username="123", name="测试责任权限人员", employee_no="1234")
    report = await _service(env, FakeSource([_row("1234", "孙溪溪", "uid_1234")])).run(apply=True)
    assert report.pending == 0 and report.conflicts == 1
    assert any(item["user_id"] == test_account_id and item["reason"] == "name_mismatch" for item in report.exceptions)
    user = await _user(maker, test_account_id)
    assert user.feishu_tenant_key is None and user.feishu_user_id is None


async def test_open_id_verification_failure_is_warning_only(env) -> None:
    _engine, maker = env
    user_id = await _add_user(maker, username="900", name="待核验", employee_no="900")

    async def resolver(_uid: str) -> str:
        raise RuntimeError("feishu api denied")

    report = await _service(env, FakeSource([_row("900", "待核验", "uid_900")]), resolver=resolver).run(apply=False)
    assert report.pending == 1
    assert any(item["reason"] == "open_id_unverified" for item in report.warnings)
    assert "feishu_open_id" not in report.diffs[0]["changes"]

    applied = await _service(env, FakeSource([_row("900", "待核验", "uid_900")]), resolver=resolver).run(apply=True)
    assert applied.applied == 1
    user = await _user(maker, user_id)
    assert user.feishu_user_id == "uid_900" and user.feishu_open_id is None


async def test_role_review_reports_missing_roles_without_auto_grant(env) -> None:
    _engine, maker = env
    async with maker() as db, db.begin():
        db.add(DeptModel(id=22, name="AI创新中心", code="AI"))
        db.add(PeriodModel(id=1, period_code="26H2", name="26H2", is_current=True))
        db.add(RoleModel(id=1, name="被考核人/经营合约乙方", code="dept_head", duty_code="dept_head"))
        holder_id = await _add_user_same_session(db, username="head", name="部门负责人")
        db.add(PeriodRoleGrantModel(period_id=1, dept_id=22, role_id=1, user_id=holder_id))
        await db.flush()
    target_id = await _add_user(maker, username="2377", name="葛超", employee_no="2377")

    departments = [
        WarehouseDepartment("od-ai", "AI创新部", "od-ai-center", "1"),
        WarehouseDepartment("od-ai-center", "AI创新中心", "0", "1"),
    ]
    source = FakeSource(
        [_row("2377", "葛超", "e57178eg", depart_id="od-ai", title="AI应用开发工程师")],
        departments,
    )
    report = await _service(env, source).run(apply=True)
    assert report.applied == 1
    review = next(item for item in report.role_review if item["user_id"] == target_id)
    assert review["mapped_dept_id"] == 22 and review["existing_role_codes"] == []
    assert review["recommendation"].startswith("不自动授予业务角色")
    assert any(grant["holder_name"] == "部门负责人" for grant in review["responsibility_grants"])
    async with maker() as db:
        assert await db.scalar(select(func.count()).select_from(UserRolesModel).where(UserRolesModel.user_id == target_id)) == 0


async def _add_user_same_session(db, *, username: str, name: str) -> int:
    user = UserModel(username=username, password="unused", name=name)
    db.add(user)
    await db.flush()
    return user.id


def test_migration_upgrade_and_downgrade_on_sqlite(monkeypatch: pytest.MonkeyPatch) -> None:
    migration = importlib.import_module("app.alembic.versions.2026_12_23_1200_user_feishu_identity_sync")
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE sys_user (id INTEGER PRIMARY KEY, username VARCHAR(64) NOT NULL, name VARCHAR(32) NOT NULL, "
                "employee_no VARCHAR(64), feishu_open_id VARCHAR(64))"
            )
        )
        conn.execute(sa.text("INSERT INTO sys_user (id, username, name, employee_no) VALUES (1, '5', '李准', '5')"))

    with engine.begin() as conn:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(conn)))
        migration.upgrade()
        columns = {row[1] for row in conn.execute(sa.text("PRAGMA table_info('sys_user')")).all()}
        assert {"feishu_tenant_key", "feishu_user_id", "employment_status", "last_sync_at"} <= columns
        row = conn.execute(sa.text("SELECT username, employment_status FROM sys_user WHERE id = 1")).one()
        assert tuple(row) == ("5", "active")
        tables = {row[0] for row in conn.execute(sa.text("SELECT name FROM sqlite_master WHERE type='table'")).all()}
        assert "sys_user_sync_log" in tables
        conn.execute(
            sa.text("INSERT INTO sys_user (username, name, feishu_tenant_key, feishu_user_id) VALUES ('a', 'A', 't1', 'u1')")
        )

    with engine.begin() as conn:
        with pytest.raises(IntegrityError):
            conn.execute(
                sa.text("INSERT INTO sys_user (username, name, feishu_tenant_key, feishu_user_id) VALUES ('b', 'B', 't1', 'u1')")
            )

    with engine.begin() as conn:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(conn)))
        migration.downgrade()
        columns_after = {row[1] for row in conn.execute(sa.text("PRAGMA table_info('sys_user')")).all()}
        assert not {"feishu_tenant_key", "feishu_user_id", "employment_status", "last_sync_at"} & columns_after
        tables_after = {row[0] for row in conn.execute(sa.text("SELECT name FROM sqlite_master WHERE type='table'")).all()}
        assert "sys_user_sync_log" not in tables_after
        assert conn.execute(sa.text("SELECT username FROM sys_user WHERE id = 1")).scalar() == "5"
