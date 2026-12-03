"""数据需求（数据合集）· 业务编排。

数据范围：`resolve_scope_dept_ids(..., module='data_collection')` 解析可访问部门，
`None` 不限制；否则限定「承接部门 ∈ 可访问部门 或 承接负责人 = 本人」——
旧系统 `data_provider` 只看本人承接、`dept_head/editor` 看本部门 + 被授权部门，语义一致。

写入权限（旧 `DataCollectionService.updateDataDemand` 的两段式口径）：
- 运营/管理员（`FULL_SCOPE_ROLES` 或超管）：基础信息段 + 填报段全可改；
- 承接负责人本人：只能改填报段（更新说明 / 附件 / 数据链接 / 部门内备注）；
- 其他人：403。状态流转独立成 `change_status`，按 `DEMAND_STATUS_TRANSITIONS` 白名单校验。

每次写操作在同一事务内调用 `record_audit_log`（before/after 行级快照），
审计行与业务变更一起提交/回滚。
"""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import (
    AUDIT_MODULE_DEMAND,
    AUDIT_TYPE_CREATE,
    AUDIT_TYPE_UPDATE,
    DEMAND_COMPLETED,
    DEMAND_PENDING_TAKEOVER,
    DEMAND_STATUS_TRANSITIONS,
    FULL_SCOPE_ROLES,
    MODULE_DATA_COLLECTION,
    OBJECT_DATA_COLLECTION,
    ROLE_DATA_PROVIDER,
    ROLE_EDITOR,
)
from app.modules.perf.org.field_perm_service import assert_editable_fields, effective_field_permissions, mask_hidden_fields
from app.modules.perf.org.scope import get_user_role_codes, period_accessible, period_dept_scope_filter, resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

from .demand_schema import (
    DataDemandCreateSchema,
    DataDemandOutSchema,
    DataDemandQueryParam,
    DataDemandStatusSchema,
    DataDemandUpdateSchema,
)
from .model import DataDemandModel

TARGET_TYPE_DATA_DEMAND = "data_demand"

# 承接负责人本人可改的填报段字段（旧 PROVIDER_EDITABLE_FIELDS）
PROVIDER_EDITABLE_FIELDS: frozenset[str] = frozenset(
    {"update_note", "attachments", "data_links", "dept_internal_note"}
)

DEMAND_FIELDS = {
    "demandName": ("demand_content",),
    "demandDesc": ("demand_description",),
    "supportIndices": ("supporting_indexes",),
    "provideDept": ("provider_dept_id", "provider_dept_name"),
    "owner": ("owner_id", "owner_name"),
    "status": ("status", "submitted_at"),
    "updateNotes": ("update_note",),
    "dataAttachments": ("attachments",),
    "dataLinks": ("data_links",),
    "remark": ("remark", "dept_internal_note"),
}


def _same(current: Any, new: Any) -> bool:
    """比较提交值与库内值是否等价；时间按同一时刻比较（未带时区按 UTC），避免同一时刻被判成"已修改"。"""
    if isinstance(current, datetime) and isinstance(new, datetime):
        left = current if current.tzinfo else current.replace(tzinfo=UTC)
        right = new if new.tzinfo else new.replace(tzinfo=UTC)
        return left == right
    return current == new


class DataDemandService:
    """数据需求服务：分页查询、新建、修改、状态流转。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: DataDemandQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[DataDemandOutSchema]:
        """分页查询数据需求，默认按更新时间倒序。"""
        stmt = await self._base_stmt(search=search)

        total = await self.db.scalar(stmt.with_only_columns(func.count(DataDemandModel.id)).order_by(None)) or 0
        offset = (page_no - 1) * page_size
        rows = (await self.db.execute(stmt.order_by(*self._parse_order(order_by)).offset(offset).limit(page_size))).all()

        levels = await effective_field_permissions(self.db, self.auth, OBJECT_DATA_COLLECTION)
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=[mask_hidden_fields(self._row_to_out(row), levels, DEMAND_FIELDS) for row in rows],
        )

    async def create(self, data: DataDemandCreateSchema) -> DataDemandOutSchema:
        """新建数据需求（状态默认「待承接」）。"""
        if not has_admin_privilege(self.auth) and not await self._is_admin_role():
            raise CustomException(msg="当前身份不可新建数据需求", code=RET.FORBIDDEN.code)
        await self._assert_fields(data.model_fields_set)
        await self._ensure_period(period_id=data.period_id)
        if not await period_accessible(self.auth, self.db, data.period_id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
        provider_dept_name = await self._resolve_dept_name(dept_id=data.provider_dept_id)
        owner_name = await self._resolve_owner_name(owner_id=data.owner_id)
        applied_depts = await self._resolve_applied_depts(dept_ids=data.applied_dept_ids)

        user_id = self.auth.user.id
        status = data.status or DEMAND_PENDING_TAKEOVER
        row = DataDemandModel(
            period_id=data.period_id,
            demand_content=data.demand_content,
            demand_description=data.demand_description,
            category=data.category,
            supporting_indexes=data.supporting_indexes or [],
            applied_depts=applied_depts,
            provider_dept_id=data.provider_dept_id,
            provider_dept_name=provider_dept_name,
            owner_id=data.owner_id,
            owner_name=owner_name,
            deadline=data.deadline,
            status=status,
            remark=data.remark,
            update_note=data.update_note,
            attachments=[],
            data_links=[],
            created_id=user_id,
            updated_id=user_id,
        )
        self.db.add(row)
        await self.db.flush()

        await record_audit_log(
            self.db,
            operator_id=user_id,
            operator_name=self.auth.user.name or "",
            operation_module=AUDIT_MODULE_DEMAND,
            operation_type=AUDIT_TYPE_CREATE,
            target_type=TARGET_TYPE_DATA_DEMAND,
            target_id=row.id,
            target_name=row.demand_content,
            change_summary=f"新建数据需求：{row.demand_content}",
            after_data=self._snapshot(row),
        )
        return await self._to_out(id=row.id)

    async def update(self, id: int, data: DataDemandUpdateSchema) -> DataDemandOutSchema:
        """修改数据需求（承接负责人本人只能改填报段；无实际变更时不写审计）。"""
        row = await self._get_or_404(id=id)
        payload = data.model_dump(exclude_unset=True)
        # 入参是部门 ID 列表，落库是 [{dept_id, dept_name}] 快照，先解析成列值再参与差异比较
        applied_dept_ids = payload.pop("applied_dept_ids", None)
        changed = {field: value for field, value in payload.items() if not _same(getattr(row, field), value)}
        if applied_dept_ids is not None:
            applied_depts = await self._resolve_applied_depts(dept_ids=applied_dept_ids)
            if not _same(row.applied_depts or [], applied_depts):
                changed["applied_depts"] = applied_depts
        # 鉴权必须先于「无变更」早退：否则提交与当前值相同的入参即可拿回任意一条记录，
        # 把无-op 更新变成越权读通道。
        await self._assert_can_edit(row=row, fields=changed.keys())
        await self._assert_fields(changed.keys())
        if not changed:
            return await self._to_out(id=id)

        # before 快照必须在任何字段变更（含部门/负责人姓名快照解析）之前取
        before = self._snapshot(row)

        if "period_id" in changed:
            await self._ensure_period(period_id=changed["period_id"])
            if not await period_accessible(self.auth, self.db, changed["period_id"]):
                raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
        if "provider_dept_id" in changed:
            row.provider_dept_name = await self._resolve_dept_name(dept_id=changed["provider_dept_id"])
        if "owner_id" in changed:
            row.owner_name = await self._resolve_owner_name(owner_id=changed["owner_id"])

        for field, value in changed.items():
            setattr(row, field, value)
        row.updated_id = self.auth.user.id
        await self.db.flush()

        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or "",
            operation_module=AUDIT_MODULE_DEMAND,
            operation_type=AUDIT_TYPE_UPDATE,
            target_type=TARGET_TYPE_DATA_DEMAND,
            target_id=row.id,
            target_name=row.demand_content,
            change_summary=f"修改数据需求：{row.demand_content}",
            before_data=before,
            after_data=self._snapshot(row),
        )
        return await self._to_out(id=id)

    async def change_status(self, id: int, data: DataDemandStatusSchema) -> DataDemandOutSchema:
        """状态流转：按白名单校验（待承接→更新中/已逾期，更新中→已完成/已逾期，已逾期→更新中/已完成，已完成→更新中）。"""
        row = await self._get_or_404(id=id)
        # 状态与字段同口径鉴权：仅运营/管理员或承接负责人本人可改状态。
        # 缺少这一步时，任何持有 demand:status 权限的账号都能改动任意一条数据需求的状态。
        if ROLE_EDITOR in await get_user_role_codes(self.auth, self.db):
            raise CustomException(msg="辅助编辑者不可流转数据需求", code=RET.FORBIDDEN.code)
        await self._assert_can_edit(row=row, fields=())
        await self._assert_fields({"status"})
        allowed = DEMAND_STATUS_TRANSITIONS.get(row.status, ())
        if data.status not in allowed:
            raise CustomException(
                msg=f"状态不允许从「{row.status}」流转到「{data.status}」",
                code=RET.CONFLICT.code,
            )

        before = self._snapshot(row)
        previous = row.status
        row.status = data.status
        # 首次完成时补提交时间；流转回更新中不清空（保留最近一次提交时间）
        if data.status == DEMAND_COMPLETED and row.submitted_at is None:
            row.submitted_at = datetime.now(UTC)
        row.updated_id = self.auth.user.id
        await self.db.flush()

        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or "",
            operation_module=AUDIT_MODULE_DEMAND,
            operation_type=AUDIT_TYPE_UPDATE,
            target_type=TARGET_TYPE_DATA_DEMAND,
            target_id=row.id,
            target_name=row.demand_content,
            change_summary=f"状态流转：{previous} → {data.status}",
            before_data=before,
            after_data=self._snapshot(row),
        )
        return await self._to_out(id=id)

    # ── 内部方法 ──────────────────────────────────────────────────────

    async def _base_stmt(self, search: DataDemandQueryParam | None) -> Any:
        """构造数据需求 + 周期编码查询，套用筛选条件与数据范围。"""
        stmt = select(DataDemandModel, PeriodModel.period_code).outerjoin(
            PeriodModel, PeriodModel.id == DataDemandModel.period_id
        )
        stmt = stmt.where(DataDemandModel.is_deleted == False)  # noqa: E712

        levels = await effective_field_permissions(self.db, self.auth, OBJECT_DATA_COLLECTION)
        if search is not None:
            if search.period_code:
                stmt = stmt.where(PeriodModel.period_code == search.period_code)
            if search.category:
                stmt = stmt.where(DataDemandModel.category == search.category)
            if search.status and levels.get("status") != "hidden":
                stmt = stmt.where(DataDemandModel.status == search.status)
            if search.provider_dept_id is not None and levels.get("provideDept") != "hidden":
                stmt = stmt.where(DataDemandModel.provider_dept_id == search.provider_dept_id)
            if search.owner_id is not None and levels.get("owner") != "hidden":
                stmt = stmt.where(DataDemandModel.owner_id == search.owner_id)
            if search.keyword:
                like = f"%{search.keyword}%"
                filters = [
                    column.ilike(like) for code, column in (
                        ("demandName", DataDemandModel.demand_content),
                        ("demandDesc", DataDemandModel.demand_description),
                    ) if levels.get(code) != "hidden"
                ]
                stmt = stmt.where(or_(DataDemandModel.id < 0, *filters))

        scope_filter = await period_dept_scope_filter(
            self.auth, self.db, DataDemandModel.period_id, DataDemandModel.provider_dept_id, MODULE_DATA_COLLECTION,
        )
        if ROLE_DATA_PROVIDER in await get_user_role_codes(self.auth, self.db):
            periods = await self.db.scalars(select(PeriodModel.id).where(PeriodModel.is_deleted.is_(False)))
            own_periods = [pid for pid in periods if await period_accessible(self.auth, self.db, pid)]
            scope_filter = or_(
                scope_filter, (DataDemandModel.owner_id == self.auth.user.id) & DataDemandModel.period_id.in_(own_periods),
            )
        stmt = stmt.where(scope_filter)
        return stmt

    async def _to_out(self, id: int) -> DataDemandOutSchema:
        """按 ID 组装响应（不做数据范围校验，写操作已在上游校验归属）。"""
        row = (
            await self.db.execute(
                select(DataDemandModel, PeriodModel.period_code)
                .outerjoin(PeriodModel, PeriodModel.id == DataDemandModel.period_id)
                .where(DataDemandModel.id == id, DataDemandModel.is_deleted == False)  # noqa: E712
            )
        ).first()
        if row is None:
            raise CustomException(msg="数据需求不存在", code=RET.NOT_FOUND.code)
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_DATA_COLLECTION)
        return mask_hidden_fields(self._row_to_out(row), levels, DEMAND_FIELDS)

    @staticmethod
    def _row_to_out(row: Any) -> DataDemandOutSchema:
        """(`biz_data_demand`, `period_code`) 行 → 响应对象。"""
        demand, period_code = row
        result = DataDemandOutSchema.model_validate(demand)
        result.period_code = period_code
        result.supporting_indexes = demand.supporting_indexes or []
        result.applied_depts = demand.applied_depts or []
        result.attachments = demand.attachments or []
        result.data_links = demand.data_links or []
        return result

    async def _get_or_404(self, id: int) -> DataDemandModel:
        """按 ID 取未删除的数据需求，不存在抛 404。"""
        row = await self.db.scalar(
            select(DataDemandModel).where(DataDemandModel.id == id, DataDemandModel.is_deleted == False)  # noqa: E712
        )
        if row is None:
            raise CustomException(msg="数据需求不存在", code=RET.NOT_FOUND.code)
        return row

    async def _assert_can_edit(self, row: DataDemandModel, fields: Iterable[str]) -> None:
        """写权限校验：管理员不限字段，承接负责人本人只能改填报段。"""
        user = self.auth.user
        if not await period_accessible(self.auth, self.db, row.period_id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
        if user.id and (has_admin_privilege(self.auth) or await self._is_admin_role()):
            return
        role_codes = await get_user_role_codes(self.auth, self.db)
        scope = await resolve_scope_dept_ids(self.auth, self.db, MODULE_DATA_COLLECTION, row.period_id)
        eligible_editor = ROLE_EDITOR in role_codes and row.provider_dept_id in (scope or [])
        owns_demand = ROLE_DATA_PROVIDER in role_codes and row.owner_id == user.id
        if eligible_editor or owns_demand:
            forbidden = set(fields) - PROVIDER_EDITABLE_FIELDS
            if forbidden:
                raise CustomException(
                    msg=f"承接负责人只能修改填报段字段：{', '.join(sorted(PROVIDER_EDITABLE_FIELDS))}",
                    code=RET.FORBIDDEN.code,
                )
            return
        raise CustomException(msg="无权修改该数据需求", code=RET.FORBIDDEN.code)

    async def _assert_fields(self, names: Iterable[str]) -> None:
        changed = set(names)
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_DATA_COLLECTION)
        assert_editable_fields(levels, {code for code, fields in DEMAND_FIELDS.items() if changed.intersection(fields)})

    async def _is_admin_role(self) -> bool:
        """当前用户是否持有全量数据范围角色（运营/管理员等）。"""
        role_codes = await get_user_role_codes(self.auth, self.db)
        return bool(role_codes & FULL_SCOPE_ROLES)

    async def _ensure_period(self, period_id: int) -> None:
        """校验考核周期存在且未删除。"""
        exist_id = await self.db.scalar(
            select(PeriodModel.id).where(PeriodModel.id == period_id, PeriodModel.is_deleted == False)  # noqa: E712
        )
        if exist_id is None:
            raise CustomException(msg="所选考核周期不存在")

    async def _resolve_dept_name(self, dept_id: int | None) -> str | None:
        """按部门 ID 取名称快照；未指定返回 None。"""
        if dept_id is None:
            return None
        dept = await self.db.scalar(select(DeptModel).where(DeptModel.id == dept_id, DeptModel.is_deleted == False))  # noqa: E712
        if dept is None:
            raise CustomException(msg="所选承接部门不存在")
        return dept.name

    async def _resolve_applied_depts(self, dept_ids: list[int] | None) -> list[dict[str, Any]]:
        """把「涉及应用部门」ID 列表解析成 `[{dept_id, dept_name}]` 快照（去重保序）。"""
        ids = list(dict.fromkeys(dept_ids or []))
        if not ids:
            return []
        rows = (
            await self.db.execute(
                select(DeptModel.id, DeptModel.name).where(DeptModel.id.in_(ids), DeptModel.is_deleted == False)  # noqa: E712
            )
        ).all()
        names = dict(rows)
        missing = [dept_id for dept_id in ids if dept_id not in names]
        if missing:
            raise CustomException(msg=f"所选涉及应用部门不存在：{missing}")
        return [{"dept_id": dept_id, "dept_name": names[dept_id]} for dept_id in ids]

    async def _resolve_owner_name(self, owner_id: int | None) -> str | None:
        """按用户 ID 取姓名快照；未指定返回 None。"""
        if owner_id is None:
            return None
        user = await self.db.scalar(select(UserModel).where(UserModel.id == owner_id, UserModel.is_deleted == False))  # noqa: E712
        if user is None:
            raise CustomException(msg="所选承接负责人不存在")
        return user.name

    @staticmethod
    def _snapshot(row: DataDemandModel) -> dict[str, Any]:
        """行级快照（审计 before/after 用），只取业务字段，不含 ORM 内部状态。"""
        return {
            "period_id": row.period_id,
            "demand_content": row.demand_content,
            "demand_description": row.demand_description,
            "category": row.category,
            "supporting_indexes": row.supporting_indexes or [],
            "applied_depts": row.applied_depts or [],
            "provider_dept_id": row.provider_dept_id,
            "provider_dept_name": row.provider_dept_name,
            "owner_id": row.owner_id,
            "owner_name": row.owner_name,
            "deadline": row.deadline.isoformat() if row.deadline else None,
            "submitted_at": row.submitted_at.isoformat() if row.submitted_at else None,
            "status": row.status,
            "remark": row.remark,
            "update_note": row.update_note,
            "attachments": row.attachments or [],
            "data_links": row.data_links or [],
            "dept_internal_note": row.dept_internal_note,
        }

    @staticmethod
    def _parse_order(order_by: list[dict[str, str]] | None) -> list[Any]:
        """解析排序参数，仅接受本表列；兜底按更新时间 + 主键倒序（稳定分页）。"""
        columns: list[Any] = []
        for item in order_by or []:
            for field, direction in item.items():
                if field not in DataDemandModel.__table__.columns:
                    continue
                column = getattr(DataDemandModel, field)
                columns.append(desc(column) if str(direction).lower() == "desc" else asc(column))
        if not columns:
            return [DataDemandModel.updated_time.desc(), DataDemandModel.id.desc()]
        return [*columns, DataDemandModel.id.desc()]
