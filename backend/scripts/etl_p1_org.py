"""P1 数据试迁移：妙搭源数据（只读）→ PerfFast 目标库（仅既有表）。

迁移范围：
1. org_departments      → sys_dept + biz_dept_profile
2. users                → sys_user
3. user_roles           → sys_user_roles + biz_user_role_dept
4. field_permissions    → biz_field_permission
5. editor_authorizations → biz_editor_auth
6. schedule + system_config → biz_period + biz_schedule

附加一步 `sys_role` 业务角色补齐：`sys_user_roles.role_id` 依赖 8 个业务角色行，
目标库缺失时（P1-13 尚未落地）按 `constants.ALL_ROLES` 幂等补齐，已存在的角色码不动。

约束：不建表、不改列、不 import 业务 service；全程单事务，--apply 任一步失败整体回滚；
--dry-run 不执行任何 INSERT（只分配负数占位主键用于统计）。每个目标表按业务唯一键判重，
重复执行只累加"跳过"。

执行顺序：本脚本必须**第一个**跑（P2 评价迁移若先跑，会把 26H1 建成非当前周期）。
目标库可用 `--target-url`（或 `PERFFAST_TARGET_URL`）覆盖，默认读 `env/.env.dev`。

用法：cd backend && uv run python -m scripts.etl_p1_org [--dry-run | --apply] [--data-dir DIR] [--target-url URL]
"""

import argparse
import asyncio
import json
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import func, select

from app.config.setting import settings
from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.constants import (
    ALL_EDITOR_MODULES,
    ALL_ROLES,
    LEGACY_MODULE_ALIAS,
    SCHEDULE_NOT_STARTED,
    TARGET_TYPE_ROLE,
    TARGET_TYPE_USER,
)
from app.modules.perf.org.model import (
    DeptProfileModel,
    EditorAuthModel,
    FeishuDeptModel,
    FieldPermissionModel,
    UserRoleDeptModel,
)
from app.modules.perf.period.model import PeriodModel, ScheduleModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel  # noqa: F401  RoleModel 关系映射依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.utils.password_util import PwdUtil

DATA_DIR = Path(os.getenv("MIAODA_DATA_DIR", "/tmp/audit/miaoda/data"))
ERROR_LOG = Path(__file__).resolve().with_name("etl_p1_org.errors.log")

# 迁移部门编码：由源部门 uuid 派生，重跑或导出顺序变化都不影响业务键（旧实现按行号 D001… 不稳定）。
DEPARTMENT_CODE_PREFIX = "D-"

SOURCE_FILES = (
    "org_departments",
    "feishu_departments",
    "users",
    "user_roles",
    "field_permissions",
    "editor_authorizations",
    "schedule",
    "system_config",
)

# 验收助手：测试账号，不迁移（其 user_roles 两行会落异常）
EXCLUDED_OPEN_IDS = frozenset({"1861259123509369"})
FALLBACK_CURRENT_PERIOD = "26H1"
STATUS_MAP = {"active": 0, "inactive": 1}

# sys_role 业务角色名（docs/plans/perffast-migration-plan.md §2.2）
ROLE_NAMES = {
    "dept_head": "部门负责人",
    "editor": "编制人",
    "emt": "EMT分管领导",
    "coo": "COO",
    "ceo": "CEO",
    "president_office_ops": "总裁办运营",
    "system_admin": "系统管理员",
    "data_provider": "数据提供方",
    "hrbp": "人力BP",
    "contract_party_a": "签约甲方",
}

STAT_TABLES = (
    "sys_role",
    "sys_dept",
    "biz_dept_profile",
    "biz_feishu_dept",
    "sys_user",
    "sys_user_roles",
    "biz_user_role_dept",
    "biz_field_permission",
    "biz_editor_auth",
    "biz_period",
    "biz_schedule",
)


@dataclass
class Stat:
    """单表计数：读取 = 新增 + 跳过 + 异常。"""

    table: str
    read: int = 0
    new: int = 0
    skipped: int = 0
    errors: int = 0

    def row(self) -> str:
        return f"  {self.table:<22} 读取 {self.read:>4}   新增 {self.new:>4}   跳过 {self.skipped:>4}   异常 {self.errors:>4}"


class Writer:
    """--apply 时执行 INSERT 并回填主键；--dry-run 只分配负数占位主键，不碰数据库。"""

    def __init__(self, session, apply: bool) -> None:
        self.session = session
        self.apply = apply
        self._placeholder = 0

    async def insert(self, obj) -> int | None:
        if not self.apply:
            self._placeholder -= 1
            if hasattr(obj, "id"):
                obj.id = self._placeholder
            return self._placeholder
        self.session.add(obj)
        await self.session.flush()
        return getattr(obj, "id", None)


def load_source(data_dir: Path) -> dict[str, list[dict]]:
    missing = [name for name in SOURCE_FILES if not (data_dir / f"{name}.jsonl").is_file()]
    if missing:
        raise SystemExit(f"源数据缺失：{', '.join(f'{name}.jsonl' for name in missing)}（目录 {data_dir}）")
    source = {}
    for name in SOURCE_FILES:
        lines = (data_dir / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
        source[name] = [json.loads(line) for line in lines if line.strip()]
    return source


def fail(stats: dict[str, Stat], errors: list[str], table: str, message: str) -> None:
    stats[table].errors += 1
    errors.append(f"[{table}] {message}")


def status_value(raw: str | None) -> int | None:
    return STATUS_MAP.get(raw)


def as_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def as_datetime(value: str | None) -> datetime | None:
    """解析源 JSONL 的 ISO 时间戳（带 +08:00 时区）。"""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def source_times(row: dict) -> tuple[datetime, datetime]:
    """源 `_created_at` / `_updated_at` → 目标 timezone-aware 时间；缺失时用当前时间兜底。"""
    created = as_datetime(row.get("_created_at")) or datetime.now(UTC)
    return created, as_datetime(row.get("_updated_at")) or created


async def load_existing(session) -> dict:
    """预载目标库既有行，全部幂等判断都在内存里做（会话 autoflush=False，避免反复查询看不到未提交行）。"""
    period_rows = {period.period_code: period for period in (await session.scalars(select(PeriodModel))).all()}
    return {
        "role": {role.code: role.id for role in (await session.scalars(select(RoleModel))).all()},
        "dept": {dept.code: dept.id for dept in (await session.scalars(select(DeptModel))).all()},
        "user": {user.username: user.id for user in (await session.scalars(select(UserModel))).all()},
        "profile_dept": set(await session.scalars(select(DeptProfileModel.dept_id))),
        "feishu_dept": set(await session.scalars(select(FeishuDeptModel.open_department_id))),
        "user_role": {(link.user_id, link.role_id) for link in (await session.scalars(select(UserRolesModel))).all()},
        "user_role_dept": {(item.user_id, item.role_id, item.dept_id) for item in (await session.scalars(select(UserRoleDeptModel))).all()},
        "field_perm": {(item.object_code, item.field_code, item.target_type, item.target_value) for item in (await session.scalars(select(FieldPermissionModel))).all()},
        "editor_auth": {(item.dept_id, item.user_id, item.module) for item in (await session.scalars(select(EditorAuthModel))).all()},
        "period": {code: period.id for code, period in period_rows.items()},
        "period_rows": period_rows,
        "has_current_period": any(period.is_current and not period.is_deleted for period in period_rows.values()),
        "schedule": {(task.period_id, task.sort_order) for task in (await session.scalars(select(ScheduleModel))).all()},
    }


async def scalar_count(session, model, *conditions) -> int:
    stmt = select(func.count()).select_from(model)
    for condition in conditions:
        stmt = stmt.where(condition)
    return int(await session.scalar(stmt) or 0)


async def baseline_counts(session) -> dict[str, int]:
    return {
        "sys_dept": await scalar_count(session, DeptModel),
        "sys_dept_migrated": await scalar_count(session, DeptModel, DeptModel.code.like(f"{DEPARTMENT_CODE_PREFIX}%")),
        "biz_dept_profile": await scalar_count(session, DeptProfileModel),
        "biz_feishu_dept": await scalar_count(session, FeishuDeptModel),
        "sys_user": await scalar_count(session, UserModel, UserModel.username.like("ou\\_%")),
        "sys_user_total": await scalar_count(session, UserModel),
        "sys_user_roles": await scalar_count(session, UserRolesModel),
        "biz_user_role_dept": await scalar_count(session, UserRoleDeptModel),
        "biz_field_permission": await scalar_count(session, FieldPermissionModel),
        "biz_editor_auth": await scalar_count(session, EditorAuthModel),
        "biz_period": await scalar_count(session, PeriodModel),
        "biz_schedule": await scalar_count(session, ScheduleModel),
    }


async def ensure_business_roles(existing: dict, writer: Writer, stats: dict[str, Stat]) -> None:
    for order, code in enumerate(ALL_ROLES, start=1):
        stats["sys_role"].read += 1
        if code in existing["role"]:
            stats["sys_role"].skipped += 1
            continue
        role = RoleModel(name=ROLE_NAMES[code], code=code, order=order * 10, status=0, data_scope=1, description="绩效业务角色（ETL 补齐）")
        existing["role"][code] = await writer.insert(role)
        stats["sys_role"].new += 1


async def migrate_departments(rows: list[dict], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]) -> dict[str, int]:
    """sys_dept：code 由源部门 uuid 派生（旧 employee_id 有重复），父子关系一律挂根。"""
    dept_by_uuid: dict[str, int] = {}
    for row in rows:
        stat = stats["sys_dept"]
        stat.read += 1
        code = f"{DEPARTMENT_CODE_PREFIX}{row['id']}"
        if code in existing["dept"]:
            dept_by_uuid[row["id"]] = existing["dept"][code]
            stat.skipped += 1
            continue
        status = status_value(row.get("status"))
        if status is None:
            fail(stats, errors, "sys_dept", f"id={row['id']} dept_name={row['dept_name']} status={row.get('status')!r} 非法")
            continue
        created, updated = source_times(row)
        dept = DeptModel(
            name=row["dept_name"],
            code=code,
            order=int(row.get("sort_order") or 0),
            status=status,
            parent_id=None,
            created_time=created,
            updated_time=updated,
        )
        dept_id = await writer.insert(dept)
        existing["dept"][code] = dept_id
        dept_by_uuid[row["id"]] = dept_id
        stat.new += 1
    return dept_by_uuid


async def migrate_users(rows: list[dict], dept_by_uuid: dict[str, int], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]) -> dict[str, int]:
    """sys_user：username=open_id；密码写不可用的随机哈希（明文即弃）。"""
    user_by_username = dict(existing["user"])
    for row in rows:
        stat = stats["sys_user"]
        stat.read += 1
        open_id = row["open_id"]
        if open_id in EXCLUDED_OPEN_IDS:
            stat.skipped += 1
            continue
        if open_id in existing["user"]:
            stat.skipped += 1
            continue
        status = status_value(row.get("status"))
        if status is None:
            fail(stats, errors, "sys_user", f"id={row['id']} open_id={open_id} status={row.get('status')!r} 非法")
            continue
        dept_id = None
        if row.get("dept_id"):
            dept_id = dept_by_uuid.get(row["dept_id"])
            if dept_id is None:
                fail(stats, errors, "sys_user", f"id={row['id']} open_id={open_id} dept_id={row['dept_id']} 未映射到 sys_dept")
                continue
        password = await PwdUtil.ahash_password(secrets.token_urlsafe(32))
        created, updated = source_times(row)
        user = UserModel(
            username=open_id,
            feishu_open_id=open_id if open_id.startswith("ou_") else None,
            name=row["name"],
            password=password,
            status=status,
            dept_id=dept_id,
            is_superuser=False,
            created_time=created,
            updated_time=updated,
        )
        user_id = await writer.insert(user)
        existing["user"][open_id] = user_id
        user_by_username[open_id] = user_id
        stat.new += 1
    return user_by_username


async def migrate_dept_profiles(
    rows: list[dict], dept_by_uuid: dict[str, int], user_by_username: dict[str, int], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]
) -> dict[str, int]:
    """biz_dept_profile：人员列写 *_id（查 sys_user.username=open_id）+ *_name 快照，查不到只留快照。"""
    links = {"head": 0, "party_a": 0, "bp": 0}
    for row in rows:
        stat = stats["biz_dept_profile"]
        stat.read += 1
        dept_id = dept_by_uuid.get(row["id"])
        if dept_id is None:
            fail(stats, errors, "biz_dept_profile", f"id={row['id']} dept_name={row['dept_name']} 未映射到 sys_dept")
            continue
        head_id = user_by_username.get(row.get("head_open_id"))
        party_a_id = user_by_username.get(row.get("party_a_open_id"))
        bp_id = user_by_username.get(row.get("bp_open_id"))
        links["head"] += 1 if head_id else 0
        links["party_a"] += 1 if party_a_id else 0
        links["bp"] += 1 if bp_id else 0
        if dept_id in existing["profile_dept"]:
            stat.skipped += 1
            continue
        created, updated = source_times(row)
        profile = DeptProfileModel(
            dept_id=dept_id,
            dept_type=row.get("dept_type") or "",
            system_name=row.get("system_name"),
            head_id=head_id,
            head_name=row.get("head_name") or "",
            party_a_id=party_a_id,
            party_a_name=row.get("party_a_name") or "",
            bp_id=bp_id,
            bp_name=row.get("bp_name"),
            legacy_no=str(row["employee_id"]) if row.get("employee_id") else None,
            created_time=created,
            updated_time=updated,
        )
        await writer.insert(profile)
        existing["profile_dept"].add(dept_id)
        stat.new += 1
    return links


async def migrate_user_roles(rows: list[dict], dept_by_uuid: dict[str, int], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]) -> None:
    """user_roles：(user, role) 去重进 sys_user_roles，带部门的另进 biz_user_role_dept。"""
    for row in rows:
        stats["sys_user_roles"].read += 1
        stats["biz_user_role_dept"].read += 1
        open_id, role_code = row["user_open_id"], row["role_code"]
        if open_id in EXCLUDED_OPEN_IDS:
            # 验收助手是测试账号，其授权行属于计划内排除，不计入异常（否则 exit code 永远为 1）。
            stats["sys_user_roles"].skipped += 1
            stats["biz_user_role_dept"].skipped += 1
            continue
        user_id = existing["user"].get(open_id)
        role_id = existing["role"].get(role_code)
        if role_code not in ALL_ROLES:
            reason = f"id={row['id']} role_code={role_code!r} 不在 ALL_ROLES，跳过 open_id={open_id}"
        elif user_id is None:
            reason = f"id={row['id']} open_id={open_id} 未迁移为 sys_user（源数据缺用户），跳过 role={role_code}"
        elif role_id is None:
            reason = f"id={row['id']} role_code={role_code} 在 sys_role 中不存在，跳过 open_id={open_id}"
        else:
            reason = ""
        if reason:
            for table in ("sys_user_roles", "biz_user_role_dept"):
                fail(stats, errors, table, reason)
            continue

        pair = (user_id, role_id)
        if pair in existing["user_role"]:
            stats["sys_user_roles"].skipped += 1
        else:
            await writer.insert(UserRolesModel(user_id=user_id, role_id=role_id))
            existing["user_role"].add(pair)
            stats["sys_user_roles"].new += 1

        if not row.get("dept_id"):
            stats["biz_user_role_dept"].skipped += 1
            continue
        dept_id = dept_by_uuid.get(row["dept_id"])
        if dept_id is None:
            fail(stats, errors, "biz_user_role_dept", f"id={row['id']} dept_id={row['dept_id']} 未映射到 sys_dept，跳过 open_id={open_id} role={role_code}")
            continue
        triple = (user_id, role_id, dept_id)
        if triple in existing["user_role_dept"]:
            stats["biz_user_role_dept"].skipped += 1
            continue
        created, updated = source_times(row)
        await writer.insert(
            UserRoleDeptModel(
                user_id=user_id,
                role_id=role_id,
                dept_id=dept_id,
                created_time=created,
                updated_time=updated,
            )
        )
        existing["user_role_dept"].add(triple)
        stats["biz_user_role_dept"].new += 1


async def migrate_field_permissions(rows: list[dict], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]) -> None:
    for row in rows:
        stat = stats["biz_field_permission"]
        stat.read += 1
        target_type, target_value = row["target_type"], row["target_value"]
        if target_type not in (TARGET_TYPE_ROLE, TARGET_TYPE_USER):
            fail(stats, errors, "biz_field_permission", f"id={row['id']} target_type={target_type!r} 非法")
            continue
        if target_type == TARGET_TYPE_ROLE and target_value not in ALL_ROLES:
            fail(stats, errors, "biz_field_permission", f"id={row['id']} target_value={target_value!r} 不是业务角色码")
            continue
        key = (row["object_code"], row["field_code"], target_type, target_value)
        if key in existing["field_perm"]:
            stat.skipped += 1
            continue
        created, updated = source_times(row)
        item = FieldPermissionModel(
            object_code=row["object_code"],
            field_code=row["field_code"],
            target_type=target_type,
            target_value=target_value,
            permission_level=row["permission_level"],
            created_time=created,
            updated_time=updated,
        )
        await writer.insert(item)
        existing["field_perm"].add(key)
        stat.new += 1


async def migrate_feishu_depts(rows: list[dict], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]) -> None:
    """feishu_departments：全公司组织树只读镜像。

    与 `sys_dept`（只放 32 个考核部门）刻意分离。`parent_open_department_id` 保留原值而不建 FK：
    280 行里存在指向自身根/空父的节点，建自引用外键会让导入顺序敏感且容易整批失败。
    """
    for row in rows:
        stat = stats["biz_feishu_dept"]
        stat.read += 1
        open_id = row.get("open_department_id")
        if not open_id:
            fail(stats, errors, "biz_feishu_dept", f"id={row.get('id')} 缺 open_department_id")
            continue
        if open_id in existing["feishu_dept"]:
            stat.skipped += 1
            continue
        dept_path = row.get("dept_path")
        created, updated = source_times(row)
        item = FeishuDeptModel(
            uuid=str(row["id"]) if row.get("id") else None,
            open_department_id=open_id,
            department_id=row.get("department_id"),
            name=row.get("name") or "",
            parent_open_department_id=row.get("parent_open_department_id"),
            leader_open_id=row.get("leader_open_id"),
            leader_name=row.get("leader_name"),
            member_count=int(row.get("member_count") or 0),
            dept_path=list(dept_path) if isinstance(dept_path, list) else None,
            dept_level=int(row.get("dept_level") or 0),
            status=row.get("status") or "active",
            sync_batch=row.get("sync_batch"),
            created_time=created,
            updated_time=updated,
        )
        await writer.insert(item)
        existing["feishu_dept"].add(open_id)
        stat.new += 1


async def migrate_editor_auth(rows: list[dict], dept_by_uuid: dict[str, int], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]) -> None:
    """editor_authorizations：editor_open_ids × authorized_modules 展开为行，模块码先过别名表。"""
    for row in rows:
        dept_id = dept_by_uuid.get(row.get("dept_id"))
        for open_id in row.get("editor_open_ids") or []:
            for raw_module in row.get("authorized_modules") or []:
                stat = stats["biz_editor_auth"]
                stat.read += 1
                module = LEGACY_MODULE_ALIAS.get(raw_module, raw_module)
                user_id = existing["user"].get(open_id)
                if user_id is None:
                    # 源数据只授权了非 ou_ 测试身份，迁移后无对应用户；计划内排除，不计入异常。
                    stat.skipped += 1
                    continue
                if dept_id is None:
                    fail(stats, errors, "biz_editor_auth", f"id={row['id']} dept_id={row.get('dept_id')} 未映射到 sys_dept，跳过 editor={open_id}")
                    continue
                if module not in ALL_EDITOR_MODULES:
                    fail(stats, errors, "biz_editor_auth", f"id={row['id']} 模块码 {raw_module!r} 不在 ALL_EDITOR_MODULES，跳过 editor={open_id}")
                    continue
                key = (dept_id, user_id, module)
                if key in existing["editor_auth"]:
                    stat.skipped += 1
                    continue
                status = status_value(row.get("status"))
                created, updated = source_times(row)
                await writer.insert(
                    EditorAuthModel(
                        dept_id=dept_id,
                        user_id=user_id,
                        module=module,
                        status=0 if status is None else status,
                        created_time=created,
                        updated_time=updated,
                    )
                )
                existing["editor_auth"].add(key)
                stat.new += 1


async def migrate_periods(schedule_rows: list[dict], config_rows: list[dict], existing: dict, writer: Writer, stats: dict[str, Stat]) -> str:
    """biz_period：schedule.period 去重；is_current 优先取 system_config.current_period，匹配不到回退 26H1。"""
    codes = list(dict.fromkeys(row["period"] for row in schedule_rows))
    period_times: dict[str, list[datetime | None]] = {}
    for row in schedule_rows:
        created, updated = as_datetime(row.get("_created_at")), as_datetime(row.get("_updated_at")) or as_datetime(row.get("_created_at"))
        current = period_times.setdefault(row["period"], [created, updated])
        current[0] = min(filter(None, (current[0], created)), default=None)
        current[1] = max(filter(None, (current[1], updated)), default=None)
    configured = next((row["config_value"] for row in config_rows if row.get("config_key") == "current_period"), None)
    current_code = configured if configured in codes else FALLBACK_CURRENT_PERIOD
    if configured != current_code:
        print(f"  ! system_config.current_period={configured!r} 未匹配排期周期 {codes}，按规则回退 {current_code}")
    for code in codes:
        stat = stats["biz_period"]
        stat.read += 1
        if code in existing["period"]:
            stat.skipped += 1
            continue
        created = period_times[code][0] or datetime.now(UTC)
        updated = period_times[code][1] or created
        period = PeriodModel(
            period_code=code,
            name=code,
            is_current=code == current_code,
            status=0,
            created_time=created,
            updated_time=updated,
        )
        existing["period"][code] = await writer.insert(period)
        existing["period_rows"][code] = period
        stat.new += 1
    # 执行顺序防呆：若评价迁移先跑，26H1 会被建成 status=1 / is_current=False，P1 再跑只会跳过，
    # 结果全库没有当前周期。这里发现「无当前周期」时把目标周期扶正（可重复执行，已有当前周期则不动）。
    if not any(period.is_current and not period.is_deleted for period in existing["period_rows"].values()):
        target = existing["period_rows"].get(current_code)
        if target is not None:
            target.is_current = True
            target.status = 0
            print(f"  ! 目标库无当前周期，已将 {current_code} 标记为当前（请确保 P1 先于评价迁移执行）")
    return current_code


async def migrate_schedules(rows: list[dict], existing: dict, writer: Writer, stats: dict[str, Stat], errors: list[str]) -> None:
    for row in sorted(rows, key=lambda item: int(item["sort_order"])):
        stat = stats["biz_schedule"]
        stat.read += 1
        period_id = existing["period"].get(row["period"])
        if period_id is None:
            fail(stats, errors, "biz_schedule", f"id={row['id']} period={row['period']} 未生成 biz_period，跳过 task={row['task_name']}")
            continue
        key = (period_id, int(row["sort_order"]))
        if key in existing["schedule"]:
            stat.skipped += 1
            continue
        owner_id = existing["user"].get(row["owner_open_id"]) if row.get("owner_open_id") else None
        created, updated = source_times(row)
        task = ScheduleModel(
            period_id=period_id,
            phase=row["phase"],
            task_name=row["task_name"],
            start_date=as_date(row.get("start_date")),
            end_date=as_date(row.get("end_date")),
            work_days=row.get("work_days"),
            owner_role=row.get("owner_role"),
            owner_id=owner_id,
            owner_name=row.get("owner_name"),
            status=row.get("status") or SCHEDULE_NOT_STARTED,
            remark=row.get("remark"),
            sort_order=int(row["sort_order"]),
            created_time=created,
            updated_time=updated,
        )
        await writer.insert(task)
        existing["schedule"].add(key)
        stat.new += 1


async def print_summary(session, baseline: dict[str, int], stats: dict[str, Stat], links: dict[str, int], apply: bool) -> bool:
    def projected(key: str, stat_key: str) -> int:
        return baseline[key] + stats[stat_key].new

    if apply:
        dept_migrated = await scalar_count(session, DeptModel, DeptModel.code.like(f"{DEPARTMENT_CODE_PREFIX}%"))
        dept_profile = await scalar_count(session, DeptProfileModel)
        feishu_dept = await scalar_count(session, FeishuDeptModel)
        user_migrated = await scalar_count(session, UserModel, UserModel.username.like("ou\\_%"))
        user_total = await scalar_count(session, UserModel)
        dept_total = await scalar_count(session, DeptModel)
        user_roles = await scalar_count(session, UserRolesModel)
        role_dept = await scalar_count(session, UserRoleDeptModel)
        field_perm = await scalar_count(session, FieldPermissionModel)
        editor_auth = await scalar_count(session, EditorAuthModel)
        periods = await scalar_count(session, PeriodModel)
        schedules = await scalar_count(session, ScheduleModel)
        title = "校验摘要（库内实际值）"
    else:
        dept_migrated = projected("sys_dept_migrated", "sys_dept")
        dept_profile = projected("biz_dept_profile", "biz_dept_profile")
        feishu_dept = projected("biz_feishu_dept", "biz_feishu_dept")
        user_migrated = projected("sys_user", "sys_user")
        user_total = projected("sys_user_total", "sys_user")
        dept_total = projected("sys_dept", "sys_dept")
        user_roles = projected("sys_user_roles", "sys_user_roles")
        role_dept = projected("biz_user_role_dept", "biz_user_role_dept")
        field_perm = projected("biz_field_permission", "biz_field_permission")
        editor_auth = projected("biz_editor_auth", "biz_editor_auth")
        periods = projected("biz_period", "biz_period")
        schedules = projected("biz_schedule", "biz_schedule")
        title = "校验摘要（dry-run 预计值，未写库）"

    # (标签, 实际值, 迁移应达到的基线, 是否允许超出)：允许超出的表会被页面/接口写入新行，属正常增长
    checks = [
        ("sys_dept（迁移部门数，code=D-<uuid>）", dept_migrated, 32, False),
        ("biz_dept_profile（部门业务属性）", dept_profile, 32, True),
        ("biz_feishu_dept（飞书组织树镜像）", feishu_dept, 280, True),
        ("sys_user（ou_ 账号 / 迁移人数）", user_migrated, 45, False),
        ("biz_user_role_dept", role_dept, 91, True),
        ("biz_field_permission", field_perm, 180, True),
        ("biz_schedule", schedules, 13, True),
        ("biz_period", periods, 1, True),
        ("biz_editor_auth", editor_auth, 0, True),
    ]
    print(f"\n{title}")
    ok = True
    for label, actual, expected, allow_more in checks:
        passed = actual >= expected if allow_more else actual == expected
        ok = ok and passed
        flag = f">= {expected}" if allow_more else f"= {expected}"
        print(f"  {label} = {actual}   期望 {flag}   {'OK' if passed else 'FAIL'}")
    print(f"  sys_dept 表内合计（迁移 32 + 基线系统部门） = {dept_total}")
    print(f"  sys_user 表内合计（新增 45 + 基线 3 账号） = {user_total}")
    print(f"  sys_user_roles 表内合计（本次新增 {stats['sys_user_roles'].new}） = {user_roles}")
    print(f"  人员关联解析：head_id={links['head']} / party_a_id={links['party_a']} / bp_id={links['bp']}（非空行数，其余为源数据缺失或指向未迁移用户）")
    return ok


def write_error_log(errors: list[str], apply: bool) -> None:
    if not errors:
        ERROR_LOG.unlink(missing_ok=True)
        return
    header = f"# ETL P1 {'apply' if apply else 'dry-run'} 异常明细"
    ERROR_LOG.write_text("\n".join([header, *errors]) + "\n", encoding="utf-8")


async def run(apply: bool, data_dir: Path, target_url: str | None = None) -> int:
    source = load_source(data_dir)
    target_engine, target_session = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    print(f"源数据：{data_dir}")
    print(f"目标库：{target_url or f'{settings.DATABASE_TYPE} {settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}'}")
    print(f"模式：{'--apply（写库）' if apply else '--dry-run（只统计，不写库）'}")
    print("顺序：P1 必须先于 P2 执行（P1 建部门/人员/周期），再按 contract → strategy → review → index → audit_demand 运行")

    stats = {table: Stat(table) for table in STAT_TABLES}
    errors: list[str] = []

    async with target_session() as session:
        baseline = await baseline_counts(session)
        existing = await load_existing(session)
        writer = Writer(session, apply)

        print("\n[1/7] 部门 org_departments → sys_dept")
        dept_by_uuid = await migrate_departments(source["org_departments"], existing, writer, stats, errors)
        print("      业务角色 sys_role 补齐（sys_user_roles 依赖）")
        await ensure_business_roles(existing, writer, stats)
        print("[2/7] 飞书组织树 feishu_departments → biz_feishu_dept")
        await migrate_feishu_depts(source["feishu_departments"], existing, writer, stats, errors)
        print("[3/7] 人员 users → sys_user")
        user_by_username = await migrate_users(source["users"], dept_by_uuid, existing, writer, stats, errors)
        print("      部门业务属性 biz_dept_profile（人员 ID 依赖第 3 步）")
        links = await migrate_dept_profiles(source["org_departments"], dept_by_uuid, user_by_username, existing, writer, stats, errors)
        print("[4/7] 角色 user_roles → sys_user_roles + biz_user_role_dept")
        await migrate_user_roles(source["user_roles"], dept_by_uuid, existing, writer, stats, errors)
        print("[5/7] 字段权限 field_permissions → biz_field_permission")
        await migrate_field_permissions(source["field_permissions"], existing, writer, stats, errors)
        print("[6/7] 编制授权 editor_authorizations → biz_editor_auth")
        await migrate_editor_auth(source["editor_authorizations"], dept_by_uuid, existing, writer, stats, errors)
        print("[7/7] 周期与排期 schedule + system_config → biz_period + biz_schedule")
        await migrate_periods(source["schedule"], source["system_config"], existing, writer, stats)
        await migrate_schedules(source["schedule"], existing, writer, stats, errors)

        if apply:
            await session.commit()
        else:
            await session.rollback()

        print("\n表计数（读取 = 新增 + 跳过 + 异常）")
        for table in STAT_TABLES:
            print(stats[table].row())

        ok = await print_summary(session, baseline, stats, links, apply)

    if target_engine is not None:
        await target_engine.dispose()
    write_error_log(errors, apply)
    print(f"\n异常明细：{ERROR_LOG}（{len(errors)} 条）" if errors else "\n异常明细：无，未生成 etl_p1_org.errors.log")
    if errors:
        for line in errors:
            print(f"  - {line}")
    return 0 if ok and not errors else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="PerfFast P1 数据试迁移（妙搭 → 本地库），默认 --dry-run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只统计不写库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入目标库")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help=f"源数据目录（默认 {DATA_DIR}）")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings（env/.env.dev）",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(apply=args.apply, data_dir=args.data_dir, target_url=args.target_url)))


if __name__ == "__main__":
    main()
