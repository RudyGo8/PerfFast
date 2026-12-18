"""核对并同步明确考核周期的组织责任映射。"""

import hmac
import json
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import AUDIT_MODULE_PERMISSION, AUDIT_TYPE_UPDATE, ORG_INDEX_TYPES, ROLE_PRESIDENT_OFFICE_OPS
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import get_user_role_codes, resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

from .model import PeriodOrgMappingModel, PeriodRoleGrantModel
from .schema import (
    MAX_ROWS,
    STRICT_DEPARTMENT_COUNT,
    STRICT_PERIOD_CODE,
    GrantView,
    MappingIssue,
    MappingPreview,
    MappingResult,
    MappingRow,
    MappingUserOption,
    PeriodOption,
    RoleCode,
)

SHEET_NAME = "26年下半年-人员（部门）映射表"
HEADERS = ("类型", "体系", "部门", "所属BP", "部门负责人", "部门负责人.工号", "分管EMT(负责人)", "签约甲方")
SOURCE_FIELDS = ("type", "system", "department", "bp", "dept_head", "dept_head_employee_no", "emt", "contract_party_a")
RESPONSIBILITIES: dict[RoleCode, str] = {"hrbp": "bp", "dept_head": "dept_head", "emt": "emt", "contract_party_a": "contract_party_a"}
EDIT_PERMISSIONS = {"module_perf:dept:edit", "module_perf:user:assign"}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024
MAX_WORKBOOK_SIZE = 64 * 1024 * 1024
FEISHU_OPEN_ID = re.compile(r"ou_[A-Za-z0-9_-]{1,61}\Z")


def normalized(value: str | None) -> str:
    return unicodedata.normalize("NFKC", value or "").strip()


def cell_text(cell) -> str:
    value = cell.value
    if isinstance(value, int) and re.fullmatch(r"0{1,64}", cell.number_format or ""):
        return str(value).zfill(len(cell.number_format))
    return "" if value is None else str(value)


def read_mapping_workbook(raw: bytes) -> list[MappingRow]:
    if len(raw) > MAX_UPLOAD_SIZE:
        raise CustomException(msg="工作簿超过上传大小限制", code=RET.PARAMERR.code)
    try:
        with ZipFile(BytesIO(raw)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > MAX_WORKBOOK_SIZE:
                raise CustomException(msg="工作簿超过解压大小限制", code=RET.PARAMERR.code)
        workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    except (BadZipFile, InvalidFileException, OSError, KeyError, ValueError):
        raise CustomException(msg="无法读取 Excel 工作簿", code=RET.PARAMERR.code) from None

    try:
        if SHEET_NAME not in workbook and len(workbook.sheetnames) != 1:
            raise CustomException(msg=f"工作簿缺少命名表页「{SHEET_NAME}」", code=RET.PARAMERR.code)
        sheet = workbook[SHEET_NAME] if SHEET_NAME in workbook else workbook.worksheets[0]
        # Some producers declare a 1×1 worksheet despite containing all source columns.
        sheet.reset_dimensions()
        cells = sheet.iter_rows(max_col=len(HEADERS))
        header = next(cells, ())
        titles = tuple(cell_text(cell) for cell in header)
        if len(titles) != len(HEADERS) or titles[0] not in ("组织类型", "类型") or titles[1] != "体系" or titles[2] != "部门" or titles[3] not in ("所属BP", "人力BP") or titles[4:] != HEADERS[4:]:
            raise CustomException(msg="映射表的八列标题或顺序与模板不符", code=RET.PARAMERR.code)
        rows = []
        for row_number, row in enumerate(cells, start=1):
            if row_number > MAX_ROWS:
                raise CustomException(msg=f"映射表不能超过 {MAX_ROWS} 行", code=RET.PARAMERR.code)
            values = [cell_text(cell) for cell in row]
            if any(values):
                rows.append(MappingRow.model_validate(dict(zip(SOURCE_FIELDS, values, strict=True))))
        if not rows:
            raise CustomException(msg="映射表没有人员记录", code=RET.PARAMERR.code)
        return rows
    except (ValueError, ValidationError, OSError, BadZipFile):
        raise CustomException(msg="人员映射表包含无效内容", code=RET.PARAMERR.code) from None
    finally:
        workbook.close()


@dataclass(frozen=True)
class PlannedMapping:
    preview: MappingPreview
    departments: dict[int, int]


class OrgMappingService:
    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def periods(self) -> list[PeriodOption]:
        periods = await self.db.scalars(
            select(PeriodModel).where(PeriodModel.is_deleted.is_(False)).order_by(PeriodModel.is_current.desc(), PeriodModel.start_date.desc(), PeriodModel.period_code.desc())
        )
        return [PeriodOption(id=period.id, status=period.status, period_code=period.period_code, name=period.name, is_current=period.is_current) for period in periods]

    async def _period(self, period_id: int, lock: bool = False) -> PeriodModel:
        statement = select(PeriodModel).where(PeriodModel.id == period_id, PeriodModel.is_deleted.is_(False))
        if lock:
            statement = statement.with_for_update()
        period = await self.db.scalar(statement)
        if period is None:
            raise CustomException(msg="考核周期不存在", code=RET.NOT_FOUND.code)
        return period

    async def _can_edit(self, period: PeriodModel | None = None) -> bool:
        if has_admin_privilege(self.auth):
            return period is None or period.status == 0
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        return (
            "module_perf:dept:edit" in self.auth.permissions
            and (ROLE_PRESIDENT_OFFICE_OPS in await get_user_role_codes(self.auth, self.db)
                 or EDIT_PERMISSIONS.issubset(self.auth.permissions))
            and scope is None
            and (period is None or period.status == 0)
        )

    async def _require_editor(self) -> None:
        if not await self._can_edit():
            raise CustomException(msg="当前用户无权同步完整周期人员映射", code=RET.FORBIDDEN.code)

    async def user_options(self) -> list[MappingUserOption]:
        await self._require_editor()
        rows = (
            await self.db.execute(
                select(UserModel.id, UserModel.name, UserModel.employee_no)
                .where(UserModel.is_deleted.is_(False), UserModel.status == 0, UserModel.is_superuser.is_(False))
                .order_by(UserModel.id)
            )
        ).all()
        return [MappingUserOption(id=user_id, name=name, employee_no=employee_no) for user_id, name, employee_no in rows]

    async def detail(self, period_id: int) -> MappingResult:
        period = await self._period(period_id)
        scope = await resolve_scope_dept_ids(self.auth, self.db, period_id=period_id)
        mappings, grants = await self._current(period_id, scope=scope)
        return MappingResult(
            rows=[MappingRow.model_validate(row.source) for row in mappings],
            grants=grants,
            confirmed=await self._confirmed(period_id),
            can_write=await self._can_edit(period),
        )

    async def _confirmed(self, period_id: int) -> bool:
        """该周期是否已确认过人员映射（按确认行判断，不看授权行是否为空）。"""
        return await self.db.scalar(
            select(PeriodOrgMappingModel.period_id).where(PeriodOrgMappingModel.period_id == period_id).limit(1)
        ) is not None

    async def _current(self, period_id: int, scope: list[int] | None = None):
        mapping_query = select(PeriodOrgMappingModel).where(PeriodOrgMappingModel.period_id == period_id).order_by(PeriodOrgMappingModel.row_number)
        grant_query = (
            select(PeriodRoleGrantModel.dept_id, DeptModel.name, PeriodRoleGrantModel.user_id, UserModel.name, RoleModel.duty_code, RoleModel.id)
            .join(DeptModel, DeptModel.id == PeriodRoleGrantModel.dept_id)
            .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .where(PeriodRoleGrantModel.period_id == period_id, RoleModel.duty_code.in_(RESPONSIBILITIES))
            .order_by(PeriodRoleGrantModel.dept_id, RoleModel.duty_code, RoleModel.id)
        )
        if scope is not None:
            mapping_query = mapping_query.where(PeriodOrgMappingModel.dept_id.in_(scope))
            grant_query = grant_query.where(PeriodRoleGrantModel.dept_id.in_(scope))
        mappings = (await self.db.scalars(mapping_query)).all()
        grants = [
            GrantView(dept_id=dept_id, department=department, user_id=user_id, user_name=user_name, role_code=duty, role_id=role_id)
            for dept_id, department, user_id, user_name, duty, role_id in await self.db.execute(grant_query)
        ]
        return mappings, grants

    async def preview(self, period_id: int, rows: list[MappingRow]) -> MappingPreview:
        await self._require_editor()
        period = await self._period(period_id)
        return (await self._plan(period, rows)).preview

    async def _plan(self, period: PeriodModel, rows: list[MappingRow], lock: bool = False) -> PlannedMapping:
        period_id = period.id
        strict = period.period_code.strip().upper() == STRICT_PERIOD_CODE
        current_rows, current_grants = await self._current(period_id)
        previous = {(grant.dept_id, grant.role_code): grant for grant in current_grants}
        role_query = (
            select(RoleModel)
            .where(
                RoleModel.duty_code.in_(RESPONSIBILITIES),
                RoleModel.is_deleted.is_(False),
                RoleModel.status == 0,
            )
            .order_by(RoleModel.id)
        )
        # Match only authorized identity metadata, never a display-name-only hit.
        identities = {normalized(key) for row in rows for key in row.identities.values() if key}
        employee_numbers = {normalized(row.dept_head_employee_no) for row in rows if row.dept_head_employee_no}
        employee_numbers.update(value for value in identities if not FEISHU_OPEN_ID.fullmatch(value))
        feishu_open_ids = {value for value in identities if FEISHU_OPEN_ID.fullmatch(value)}
        resolved_user_ids = {user_id for row in rows for user_id in row.user_ids.values()}
        resolved_user_ids.update(grant.user_id for grant in current_grants)
        user_query = (
            select(UserModel)
            .where(
                UserModel.is_deleted.is_(False),
                UserModel.status == 0,
                or_(
                    UserModel.employee_no.in_(employee_numbers),
                    UserModel.feishu_open_id.in_(feishu_open_ids),
                    UserModel.id.in_(resolved_user_ids),
                ),
            )
            .order_by(UserModel.id)
        )
        dept_query = (
            select(DeptModel)
            .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
            .where(DeptModel.is_deleted.is_(False), DeptModel.status == 0, DeptProfileModel.is_deleted.is_(False))
            .order_by(DeptModel.id)
        )
        roles_by_duty: dict[str, list[RoleModel]] = defaultdict(list)
        for role in await self.db.scalars(role_query.with_for_update(read=True) if lock else role_query):
            roles_by_duty[role.duty_code].append(role)
        users = (await self.db.scalars(user_query.with_for_update(read=True) if lock else user_query)).all()
        departments = (await self.db.scalars(dept_query.with_for_update(read=True) if lock else dept_query)).all()

        by_employee: dict[str, list[UserModel]] = defaultdict(list)
        by_feishu: dict[str, list[UserModel]] = defaultdict(list)
        by_department: dict[str, list[DeptModel]] = defaultdict(list)
        users_by_id = {user.id: user for user in users if not user.is_superuser}
        eligible_user_ids = set(users_by_id)
        memberships: dict[int, set[int]] = defaultdict(set)
        if eligible_user_ids:
            membership_query = select(UserRolesModel.user_id, UserRolesModel.role_id).where(UserRolesModel.user_id.in_(eligible_user_ids))
            if lock:
                membership_query = membership_query.with_for_update(read=True)
            for user_id, role_id in await self.db.execute(membership_query):
                memberships[user_id].add(role_id)
        for user in users:
            if user.employee_no:
                by_employee[normalized(user.employee_no)].append(user)
            if user.feishu_open_id:
                by_feishu[normalized(user.feishu_open_id)].append(user)
        for department in departments:
            by_department[normalized(department.name)].append(department)

        duplicates = Counter(normalized(row.department) for row in rows)
        issues: list[MappingIssue] = []
        if strict and not current_rows and len(rows) != STRICT_DEPARTMENT_COUNT:
            issues.append(MappingIssue(
                row=0, field="department", code="row_count_mismatch",
                message=f"26H2 必须包含 {STRICT_DEPARTMENT_COUNT} 个考核部门。",
            ))
        desired: dict[tuple[int, RoleCode], GrantView] = {}
        resolved: dict[int, int] = {}
        for number, row in enumerate(rows, start=1):
            if row.type not in ORG_INDEX_TYPES:
                issues.append(MappingIssue(row=number, field="组织类型", code="invalid_org_type", message="请选择经营体、有战略指标-非经营体或无战略指标-非经营体。"))
            if strict:
                for field in RESPONSIBILITIES.values():
                    if not normalized(getattr(row, field)):
                        issues.append(MappingIssue(
                            row=number, field=field, code="required_responsibility", message="26H2 责任人不能为空。",
                        ))
            department_key = normalized(row.department)
            dept_matches = by_department[department_key] if department_key else []
            if len(dept_matches) != 1 or duplicates[department_key] > 1:
                issues.append(
                    MappingIssue(
                        row=number,
                        field="department",
                        code="department_conflict" if dept_matches else "department_unmatched",
                        message="部门缺失、重名、重复或未匹配到唯一启用部门，请先核对部门名称。",
                    )
                )
                continue
            department = dept_matches[0]
            resolved[number] = department.id
            for role_code, field in RESPONSIBILITIES.items():
                source_name = normalized(getattr(row, field))
                identity = normalized(row.identities.get(role_code))
                employee = normalized(row.dept_head_employee_no) if role_code == "dept_head" else ""
                selected = row.user_ids.get(role_code)
                if not any((source_name, identity, employee, selected)) or (strict and not source_name):
                    continue
                key = (department.id, role_code)
                prior = previous.get(key)
                if selected is None and not identity and not employee and prior and normalized(prior.user_name) == source_name:
                    selected = prior.user_id
                matches = []
                if selected is not None:
                    matches.append([users_by_id[selected]] if selected in users_by_id else [])
                if employee and (selected is None or by_employee[employee] or normalized(users_by_id[selected].employee_no if selected in users_by_id else None)):
                    matches.append(by_employee[employee])
                if identity and (not strict or selected is None):
                    matches.append((by_feishu if FEISHU_OPEN_ID.fullmatch(identity) else by_employee)[identity])
                candidates = {match[0].id: match[0] for match in matches if len(match) == 1}
                user = next(iter(candidates.values())) if len(candidates) == 1 else None
                duty_roles = roles_by_duty.get(role_code, [])
                eligible_role_ids = {role.id for role in duty_roles}
                role_id = None
                if user and user.id in eligible_user_ids:
                    held = memberships[user.id]
                    if prior and prior.user_id == user.id and prior.role_id in held & eligible_role_ids:
                        role_id = prior.role_id
                    if role_id is None:
                        role_id = next((role.id for role in duty_roles if role.id in held and role.code == role_code), None)
                    if strict:
                        role_id = next((role.id for role in duty_roles if role.code == role_code), None)
                    elif role_id is None:
                        role_id = next((role.id for role in duty_roles if role.id in held), None)
                    if role_id is None:
                        # 映射确认负责建立角色绑定：未持有同职责自定义角色时使用内置职责角色。
                        role_id = next((role.id for role in duty_roles if role.code == role_code), None)
                if role_id is None or not matches or any(len(match) != 1 for match in matches) or user is None or (source_name and source_name != normalized(user.name)):
                    issues.append(
                        MappingIssue(
                            row=number,
                            field=field,
                            code="identity_unresolved",
                            message="姓名、工号或已核验飞书身份未能唯一一致匹配，未新增授权。如存在仍有效的旧授权，将暂时保留。",
                        )
                    )
                    if prior and prior.user_id in eligible_user_ids and prior.role_id in eligible_role_ids & memberships[prior.user_id]:
                        desired[key] = prior
                    continue
                desired[key] = GrantView(
                    dept_id=department.id,
                    department=department.name,
                    user_id=user.id,
                    user_name=user.name,
                    role_code=role_code,
                    role_id=role_id,
                )

        def grant_keys(values: Iterable[GrantView]):
            return {(grant.dept_id, grant.role_code, grant.user_id, grant.role_id): grant for grant in values}

        old = grant_keys(current_grants)
        new = grant_keys(desired.values())
        added = [new[key] for key in sorted(new.keys() - old.keys())]
        removed = [old[key] for key in sorted(old.keys() - new.keys())]
        grant_list = [new[key] for key in sorted(new)]
        can_confirm = bool(rows) and not issues and (
            not strict or len(grant_list) == len(rows) * len(RESPONSIBILITIES)
        )
        payload = {
            "operator": self.auth.user.id,
            "period": period_id,
            "rows": [row.model_dump() for row in rows],
            "dept_ids": resolved,
            "prior_rows": [row.source for row in current_rows],
            "prior_grants": sorted(old),
            "grants": sorted(new),
            "issues": [issue.model_dump() for issue in issues],
        }
        token = hmac.new(settings.SECRET_KEY.encode(), json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(), "sha256").hexdigest()
        return PlannedMapping(
            MappingPreview(
                rows=rows,
                grants=grant_list,
                added=added,
                removed=removed,
                issues=issues,
                can_confirm=can_confirm,
                preview_token=token,
                confirmed=bool(current_rows),
            ),
            resolved,
        )

    async def require_complete_26h2(self, period: PeriodModel) -> None:
        if period.period_code.strip().upper() != STRICT_PERIOD_CODE:
            return
        mappings, grants = await self._current(period.id)
        plan = await self._plan(period, [MappingRow.model_validate(row.source) for row in mappings], lock=True)
        if not plan.preview.can_confirm or plan.preview.added or plan.preview.removed:
            raise CustomException(msg="26H2 需要先确认部门映射及每个部门的四项责任授权", code=RET.CONFLICT.code)
        for user_id, role_id in {(grant.user_id, grant.role_id) for grant in grants}:
            if await self.db.get(UserRolesModel, (user_id, role_id)) is None:
                raise CustomException(msg="26H2 责任角色已失效，请重新核对人员映射", code=RET.CONFLICT.code)

    async def confirm(self, period_id: int, rows: list[MappingRow], preview_token: str) -> MappingResult:
        await self._require_editor()
        period = await self._period(period_id, lock=True)
        if period.status != 0:
            raise CustomException(msg="已停用的考核周期不能修改映射", code=RET.FORBIDDEN.code)
        plan = await self._plan(period, rows, lock=True)
        preview = plan.preview
        if not hmac.compare_digest(preview.preview_token, preview_token):
            raise CustomException(msg="映射或授权已变化，请重新预览", code=RET.CONFLICT.code)
        if not preview.can_confirm:
            raise CustomException(msg="部门或责任人存在未匹配或冲突，请修正后重新预览", code=RET.CONFLICT.code)
        # 确认即同步用户角色绑定：责任角色由本页维护，其他入口不得重复授予。
        bound = 0
        for user_id, role_id in sorted({(grant.user_id, grant.role_id) for grant in preview.grants}):
            if await self.db.get(UserRolesModel, (user_id, role_id)) is None:
                self.db.add(UserRolesModel(user_id=user_id, role_id=role_id))
                bound += 1
        await self.db.flush()

        existing, _ = await self._current(period_id)
        rows_changed = [row.source for row in existing] != [row.model_dump() for row in rows] or any(
            row.dept_id != plan.departments[row.row_number] for row in existing
        )
        if rows_changed:
            await self.db.execute(delete(PeriodOrgMappingModel).where(PeriodOrgMappingModel.period_id == period_id))
            self.db.add_all([PeriodOrgMappingModel(period_id=period_id, row_number=index, dept_id=plan.departments[index], source=row.model_dump()) for index, row in enumerate(rows, start=1)])

        # Only mutate mapping-owned records for this cycle. Leave existing workflows and manual grants intact.
        for grant in preview.removed:
            await self.db.execute(
                delete(PeriodRoleGrantModel).where(
                    PeriodRoleGrantModel.period_id == period_id,
                    PeriodRoleGrantModel.dept_id == grant.dept_id,
                    PeriodRoleGrantModel.role_id == grant.role_id,
                )
            )
        self.db.add_all([PeriodRoleGrantModel(period_id=period_id, dept_id=grant.dept_id, role_id=grant.role_id, user_id=grant.user_id) for grant in preview.added])
        profiles_changed = await self._sync_dept_profiles(period, plan, preview.grants)
        grants_changed = bool(preview.added or preview.removed)
        if not (rows_changed or grants_changed or profiles_changed or bound):
            return MappingResult(rows=rows, grants=preview.grants, confirmed=bool(existing), can_write=True)
        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or "",
            operation_module=AUDIT_MODULE_PERMISSION,
            operation_type=AUDIT_TYPE_UPDATE,
            target_type="period_org_mapping",
            target_id=period_id,
            change_summary="确认周期人员部门映射",
            before_data={"rows": len(existing), "removed_grants": len(preview.removed)},
            after_data={
                "rows": len(rows),
                "added_grants": len(preview.added),
                "bound_roles": bound,
                "synced_profiles": profiles_changed,
            },
        )
        return MappingResult(rows=rows, grants=preview.grants, confirmed=True, can_write=True)

    async def _sync_dept_profiles(self, period: PeriodModel, plan: PlannedMapping, grants: list[GrantView]) -> int:
        """当前周期确认后，把三类责任人快照同步到部门画像。

        画像不再单独编辑责任关系；合约/评审等旧读路径仍按画像快照取默认值，
        所以确认时必须把最新责任关系落到画像，历史周期不回溯改写。
        """
        if not period.is_current or not plan.departments:
            return 0
        dept_ids = set(plan.departments.values())
        profiles = {
            profile.dept_id: profile
            for profile in await self.db.scalars(
                select(DeptProfileModel).where(
                    DeptProfileModel.dept_id.in_(dept_ids),
                    DeptProfileModel.is_deleted.is_(False),
                )
            )
        }
        people: dict[int, dict[str, tuple[int, str]]] = defaultdict(dict)
        for grant in grants:
            people[grant.dept_id][grant.role_code] = (grant.user_id, grant.user_name)
        changed = 0
        for dept_id, profile in profiles.items():
            assignments = people.get(dept_id, {})
            values = {
                "head_id": assignments.get("dept_head", (None, ""))[0],
                "head_name": assignments.get("dept_head", (None, ""))[1],
                "party_a_id": assignments.get("contract_party_a", (None, ""))[0],
                "party_a_name": assignments.get("contract_party_a", (None, ""))[1],
                "bp_id": assignments.get("hrbp", (None, ""))[0],
                "bp_name": assignments.get("hrbp", (None, ""))[1] or None,
            }
            if all(getattr(profile, field) == value for field, value in values.items()):
                continue
            for field, value in values.items():
                setattr(profile, field, value)
            profile.updated_id = self.auth.user.id
            changed += 1
        return changed
