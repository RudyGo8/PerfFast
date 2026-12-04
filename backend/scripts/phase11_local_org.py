"""Apply the authoritative 26H2 workbook using local user IDs and preserve historical records."""

import argparse
import asyncio
import hashlib
import json
import secrets
import tarfile
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select

import app.api.v1.routers  # noqa: F401
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import ALL_ROLES
from app.modules.perf.org.field_perm_service import FieldPermService
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org_mapping.schema import STRICT_DEPARTMENT_COUNT, STRICT_PERIOD_CODE
from app.modules.perf.org_mapping.service import RESPONSIBILITIES, OrgMappingService, normalized, read_mapping_workbook
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.period.period_service import PeriodService
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel
from app.utils.password_util import PwdUtil

SYSTEM_ACCOUNTS = {"super"}
STANDARD_ROLES = set(ALL_ROLES) | {"SUPER_ADMIN"}


def stable_code(prefix: str, key: str) -> str:
    return f"{prefix}-{hashlib.sha256(key.encode()).hexdigest()[:16]}"


def archive_rows(archive: tarfile.TarFile, name: str) -> list[dict]:
    source = archive.extractfile(f"./data/{name}.jsonl")
    if source is None:
        raise ValueError(f"归档缺少 {name} 数据")
    with source:
        return [json.loads(line) for line in source]


async def reconcile(workbook_path: Path, archive_path: Path, apply: bool) -> None:
    rows = read_mapping_workbook(workbook_path.read_bytes())
    department_names = {normalized(row.department) for row in rows}
    roster = {normalized(getattr(row, field)) for row in rows for field in RESPONSIBILITIES.values()}
    if len(rows) != STRICT_DEPARTMENT_COUNT or len(department_names) != len(rows) or len(roster) != 44 or "" in roster:
        raise ValueError("原表应包含 31 个唯一部门、44 名业务人员和 124 项非空责任")

    with tarfile.open(archive_path) as archive:
        legacy_depts = archive_rows(archive, "org_departments")
        legacy_people = archive_rows(archive, "users")

    head_numbers = {normalized(row.dept_head): normalized(row.dept_head_employee_no) for row in rows}
    async with async_db_session() as db, db.begin():
        period_query = select(PeriodModel).where(
            PeriodModel.period_code == STRICT_PERIOD_CODE, PeriodModel.is_deleted.is_(False),
        )
        period = await db.scalar(period_query.with_for_update() if apply else period_query)
        if period is None or period.status != 0:
            raise ValueError("找不到启用的 26H2 周期")
        roles = set(await db.scalars(select(RoleModel.code).where(RoleModel.status == 0, RoleModel.is_deleted.is_(False))))
        if not STANDARD_ROLES <= roles:
            raise ValueError(f"缺少标准角色：{', '.join(sorted(STANDARD_ROLES - roles))}")

        users = (await db.scalars(select(UserModel).order_by(UserModel.id))).all()
        active = [user for user in users if user.status == 0 and not user.is_deleted]
        system = {user.username: user for user in active if user.username in SYSTEM_ACCOUNTS}
        if set(system) != SYSTEM_ACCOUNTS or not system["super"].is_superuser:
            raise ValueError("系统账号不完整")
        operator = system["super"]
        existing_by_name = defaultdict(list)
        for user in users:
            existing_by_name[normalized(user.name)].append(user)
        archive_keys = defaultdict(set)
        for row in legacy_people:
            if row["status"] == "active":
                archive_keys[normalized(row["name"])].add(row["open_id"])

        resolved_users: dict[str, UserModel] = {}
        new_users = []
        restored_users = []
        for name in sorted(roster):
            existing = existing_by_name[name]
            number = head_numbers.get(name)
            local_code = stable_code("pbc26", name)
            if existing:
                anchored = [
                    user for user in existing
                    if not user.is_deleted and user.status == 0 and not user.is_superuser
                    and user.username not in SYSTEM_ACCOUNTS
                    and (
                        user.username == local_code
                        or (number and user.employee_no == number)
                        or (len(archive_keys[name]) == 1 and user.username in archive_keys[name])
                    )
                ]
                if not anchored:
                    # 存量库曾把已入册账号软删除：按归档 open_id 唯一命中时原地恢复，
                    # 保留用户 ID、密码与历史业务关联，避免重建重复账号。
                    anchored = [
                        user for user in existing
                        if user.is_deleted and user.status == 0 and not user.is_superuser
                        and user.username not in SYSTEM_ACCOUNTS
                        and len(archive_keys[name]) == 1 and user.username in archive_keys[name]
                    ]
                    if len(anchored) == 1:
                        restored_users.append(name)
                        if apply:
                            anchored[0].is_deleted = False
                            anchored[0].deleted_time = None
                            anchored[0].updated_id = operator.id
                if len(anchored) != 1:
                    raise ValueError(f"{name} 的既有账号缺少唯一已校验的本地绑定")
                resolved_users[name] = anchored[0]
            else:
                if any(user.username == local_code or (number and user.employee_no == number) for user in users):
                    raise ValueError(f"{name} 的本地账号编码或工号已被占用")
                new_users.append(name)
                if apply:
                    user = UserModel(
                        username=local_code, name=name, employee_no=number or None,
                        password=PwdUtil.hash_password(secrets.token_urlsafe(32)), status=0,
                        description="26H2 人员映射表核对入册；首次使用由管理员重置密码",
                    )
                    db.add(user)
                    resolved_users[name] = user

        departments = (await db.scalars(select(DeptModel).order_by(DeptModel.id))).all()
        profiles = {profile.dept_id: profile for profile in await db.scalars(select(DeptProfileModel))}
        by_code = {dept.code: dept for dept in departments}
        exact = defaultdict(list)
        for dept in departments:
            if dept.status == 0 and not dept.is_deleted:
                exact[normalized(dept.name)].append(dept)
        old_dept_anchors = defaultdict(list)
        for row in legacy_depts:
            anchor = (normalized(row["head_name"]), normalized(str(row["employee_id"] or "")))
            old_dept_anchors[anchor].append(row)

        dept_ids = set()
        renamed = []
        created = []
        for row in rows:
            name = normalized(row.department)
            matches = exact[name]
            if not matches:
                anchor = (normalized(row.dept_head), normalized(row.dept_head_employee_no))
                old = old_dept_anchors[anchor] if all(anchor) else []
                if len(old) > 1:
                    raise ValueError(f"{name} 匹配到多个归档部门")
                if old:
                    historical = by_code.get(f"D-{old[0]['id']}")
                    if not historical or historical.status or historical.is_deleted or normalized(historical.name) in department_names:
                        raise ValueError(f"{name} 的归档部门无法唯一承继")
                    matches = [historical]
                    renamed.append((historical.id, historical.name, name))
                    if apply:
                        historical.name = name
                else:
                    code = stable_code("pbc26-dept", name)
                    if code in by_code:
                        raise ValueError(f"{name} 的部门编码已被占用")
                    created.append(name)
                    if apply:
                        dept = DeptModel(name=name, code=code, status=0)
                        db.add(dept)
                        await db.flush()
                        matches = [dept]
            if not matches:
                continue
            if len(matches) != 1 or matches[0].id in dept_ids:
                raise ValueError(f"{name} 重复使用部门 ID")
            dept = matches[0]
            dept_ids.add(dept.id)
            if apply:
                profile = profiles.get(dept.id)
                if profile is None:
                    profile = DeptProfileModel(dept_id=dept.id)
                    db.add(profile)
                elif profile.is_deleted:
                    raise ValueError(f"{name} 的既有部门画像已归档")
                profile.dept_type = row.type
                profile.system_name = row.system

        print(f"目标业务人员 {len(roster)}，系统账号 {len(system)}，本地新建候选 {len(new_users)}：{'、'.join(new_users) or '无'}")
        print(f"软删账号恢复候选 {len(restored_users)}：{'、'.join(restored_users) or '无'}")
        print(f"目标考核部门 {len(rows)}，保留原 ID 的改名 {len(renamed)}，新增 {len(created)}")
        for dept_id, previous, current in renamed:
            print(f"保留部门 ID {dept_id}：{previous} → {current}")
        print("新建部门：" + ("、".join(created) or "无"))
        roster_ids = {person.id for person in resolved_users.values()}
        outside_people = [f"{u.name}（ID {u.id}）" for u in active if u.username not in SYSTEM_ACCOUNTS and u.id not in roster_ids]
        print("映射外启用账号：" + ("、".join(outside_people) or "无"))
        print("映射外启用部门：" + ("、".join(f"{d.name}（ID {d.id}）" for d in departments if not d.is_deleted and not d.status and d.id not in dept_ids) or "无"))
        if not apply:
            print("只读预演，不写入用户、部门、权限或周期。")
            return

        await db.flush()
        for row in rows:
            row.user_ids = {
                role: resolved_users[normalized(getattr(row, field))].id for role, field in RESPONSIBILITIES.items()
            }

        auth = AuthSchema(user=CoreUserSchema.model_validate(operator))
        mapping = OrgMappingService(auth, db)
        preview = await mapping.preview(period.id, rows)
        print(f"服务端预览：{len(preview.rows)} 行，{len(preview.grants)} 条责任，新增 {len(preview.added)}，移除 {len(preview.removed)}")
        if not preview.can_confirm:
            for issue in preview.issues:
                print(f"映射阻断：{issue.row} {issue.field} {issue.code}")
            raise ValueError("映射未通过服务端核验，全部变更回滚")

        await mapping.confirm(period.id, rows, preview.preview_token)
        heads = {}
        for grant in preview.grants:
            if grant.role_code != "dept_head":
                continue
            if grant.user_id in heads:
                raise ValueError(f"用户 ID {grant.user_id} 对应多个负责人部门")
            heads[grant.user_id] = grant.dept_id
        department_changes = []
        for user in resolved_users.values():
            dept_id = heads.get(user.id)
            if dept_id is not None and user.dept_id != dept_id:
                department_changes.append({"user_id": user.id, "before": user.dept_id, "after": dept_id})
                user.dept_id = dept_id
                user.updated_id = operator.id
        if department_changes:
            await record_audit_log(
                db, operator_id=operator.id, operator_name=operator.name,
                operation_module="permission", operation_type="update",
                target_type="period", target_id=period.id, target_name=period.name,
                change_summary="按已确认的 26H2 负责人映射核对用户所属部门",
                before_data={"users": [{"id": row["user_id"], "dept_id": row["before"]} for row in department_changes]},
                after_data={"users": [{"id": row["user_id"], "dept_id": row["after"]} for row in department_changes]},
            )
        print(f"负责人所属部门更新 {len(department_changes)} 人：{department_changes}")
        field_defaults = await FieldPermService(auth, db).init_defaults()
        print(f"字段权限基线新增 {field_defaults.inserted} 项。")
        if not period.is_current:
            await PeriodService(auth, db).set_current(period.id)
            await record_audit_log(
                db, operator_id=operator.id, operator_name=operator.name,
                operation_module="permission", operation_type="update",
                target_type="period", target_id=period.id, target_name=period.name,
                change_summary="根据 26H2 原始名册核对本地账号与部门并激活周期",
                after_data={"local_accounts": new_users, "renamed_departments": renamed, "new_departments": created, "grants": len(preview.grants)},
            )
        print(f"26H2 已核验并激活，正式责任关系 {len(preview.grants)} 条。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(reconcile(args.workbook, args.archive, args.apply))
