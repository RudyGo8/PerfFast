"""数据需求（数据合集）· 业务编排。

数据范围：`resolve_scope_dept_ids(..., module='data_collection')` 解析可访问部门，
`None` 不限制；否则限定「承接部门 ∈ 可访问部门 或 承接负责人 = 本人 或 涉及应用部门 ∈ 可访问部门」
——`data_provider` 只看本人承接、`dept_head/editor` 看本部门 + 被授权部门，语义与 P1 一致。

写入权限（旧 `DataCollectionService.updateDataDemand` 的两段式口径）：
- 运营/管理员：基础信息段 + 填报段全可改；
- 承接负责人本人 / 被授权的辅助编辑者：只能改填报段（更新说明 / 附件 / 数据链接 / 部门内备注）；
- 其他人：403。状态流转独立成 `change_status`，按 `DEMAND_STATUS_TRANSITIONS` 白名单校验。

P6.1 新增的运营闭环（分配、反馈、进度、历史、P7 证据）都复用上面这一套范围与字段权限，
不另建第二套授权判断。历史记录直接读取业务审计（Frappe `Version` 的「只在字段真正变化时
记录」口径），不新增流水表。
"""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, asc, delete, desc, exists, false, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.constants import (
    AUDIT_MODULE_DEMAND,
    AUDIT_TYPE_APPROVE,
    AUDIT_TYPE_CREATE,
    AUDIT_TYPE_DELETE,
    AUDIT_TYPE_REJECT,
    AUDIT_TYPE_SUBMIT,
    AUDIT_TYPE_UPDATE,
    DEMAND_COMPLETED,
    DEMAND_OVERDUE,
    DEMAND_PENDING_TAKEOVER,
    DEMAND_SOURCE_OPS,
    DEMAND_STATUS_TRANSITIONS,
    DEMAND_UPDATING,
    FULL_SCOPE_ROLES,
    MODULE_DATA_COLLECTION,
    OBJECT_DATA_COLLECTION,
    ROLE_DATA_PROVIDER,
    ROLE_EDITOR,
    ROLE_PRESIDENT_OFFICE_OPS,
)
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.org.field_perm_service import assert_editable_fields, effective_field_permissions, mask_hidden_fields
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel
from app.modules.perf.org.scope import (
    get_user_role_codes,
    period_accessible,
    period_dept_scope_filter,
    resolve_scope_dept_ids,
)
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

from .demand_schema import (
    DataDemandAssignSchema,
    DataDemandCreateSchema,
    DataDemandOutSchema,
    DataDemandQueryParam,
    DataDemandStatusSchema,
    DataDemandUpdateSchema,
    DemandAttachmentSchema,
    DemandDataLinkSchema,
    DemandEvidenceItemSchema,
    DemandEvidenceSchema,
    DemandFieldChangeSchema,
    DemandHistorySchema,
    DemandIndexRefSchema,
    DemandProgressDeptSchema,
    DemandProgressSchema,
    DwTableCreateSchema,
    DwTableOutSchema,
)
from .model import DataDemandDeptModel, DataDemandIndexModel, DataDemandModel, DwTableCatalogModel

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
    "dataSource": ("data_source",),
    "feedback": ("feedback", "feedback_by_id", "feedback_by_name", "feedback_at"),
    "updateNotes": ("update_note",),
    "dataAttachments": ("attachments",),
    "dataLinks": ("data_links",),
    "remark": ("remark", "dept_internal_note"),
}

# 历史记录字段中文名（只展示业务字段；部门内部备注属于承接方内部信息，不进历史）
HISTORY_FIELD_LABELS = {
    "period_id": "考核周期",
    "source_type": "数据来源类型",
    "demand_content": "数据需求",
    "demand_description": "需求说明",
    "category": "需求分类",
    "data_source": "数据来源",
    "supporting_indexes": "支撑指标",
    "applied_depts": "涉及应用部门",
    "provider_dept_id": "提供部门ID",
    "provider_dept_name": "提供部门",
    "owner_id": "负责人ID",
    "owner_name": "负责人",
    "deadline": "截止时间",
    "submitted_at": "提交时间",
    "status": "状态",
    "remark": "运营备注",
    "feedback": "运营反馈",
    "feedback_by_name": "反馈人",
    "feedback_at": "反馈时间",
    "update_note": "更新说明",
    "attachments": "数据附件",
    "data_links": "数据连接",
}

HISTORY_OPERATION_LABELS = {
    AUDIT_TYPE_CREATE: "新建",
    AUDIT_TYPE_UPDATE: "修改",
    AUDIT_TYPE_SUBMIT: "提交",
    AUDIT_TYPE_APPROVE: "通过",
    AUDIT_TYPE_REJECT: "驳回",
    AUDIT_TYPE_DELETE: "删除",
}

STATUS_LABELS = {
    DEMAND_PENDING_TAKEOVER: "待承接",
    DEMAND_UPDATING: "更新中",
    DEMAND_COMPLETED: "已完成",
    DEMAND_OVERDUE: "已逾期",
}


def _same(current: Any, new: Any) -> bool:
    """比较提交值与库内值是否等价；时间按同一时刻比较（未带时区按 UTC），避免同一时刻被判成"已修改"。"""
    if isinstance(current, datetime) and isinstance(new, datetime):
        left = current if current.tzinfo else current.replace(tzinfo=UTC)
        right = new if new.tzinfo else new.replace(tzinfo=UTC)
        return left == right
    return current == new


def _is_overdue(deadline: datetime | None, status: str) -> bool:
    """派生逾期：未完成且截止时间已过（与排期 `is_overdue` 同一口径）。"""
    if deadline is None or status == DEMAND_COMPLETED:
        return False
    value = deadline if deadline.tzinfo else deadline.replace(tzinfo=UTC)
    return value < datetime.now(UTC)


def _index_key(refs: Iterable[DemandIndexRefSchema] | list[dict[str, Any]]) -> list[tuple]:
    """支撑指标快照的稳定比较键（顺序无关，避免前端换序被判成修改）。"""
    key: list[tuple] = []
    for ref in refs:
        if isinstance(ref, dict):
            key.append((ref.get("index_id"), ref.get("index_uuid"), ref.get("index_name"), ref.get("index_code")))
        else:
            key.append((ref.index_id, ref.index_uuid, ref.index_name, ref.index_code))
    return sorted(key, key=lambda item: (item[0] or 0, item[1] or ""))


class DataDemandService:
    """数据需求服务：分页、新建、修改、分配、状态流转、进度、历史与 P7 证据。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    # ── 查询 ──────────────────────────────────────────────────────────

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

    async def progress(self, search: DataDemandQueryParam) -> DemandProgressSchema:
        """进度概览：口径与列表一致（同一筛选条件、数据范围与派生逾期规则）。"""
        period = await self._resolve_period(search.period_code)
        stmt = await self._base_stmt(search=search)
        stmt = stmt.with_only_columns(
            DataDemandModel.status,
            DataDemandModel.provider_dept_id,
            DataDemandModel.provider_dept_name,
            DataDemandModel.deadline,
        ).where(DataDemandModel.period_id == period.id)
        rows = (await self.db.execute(stmt)).all()

        counts = {
            DEMAND_PENDING_TAKEOVER: 0,
            DEMAND_UPDATING: 0,
            DEMAND_COMPLETED: 0,
            DEMAND_OVERDUE: 0,
        }
        by_dept: dict[int | None, DemandProgressDeptSchema] = {}
        total = 0
        overdue_total = 0
        for status, dept_id, dept_name, deadline in rows:
            total += 1
            overdue = status == DEMAND_OVERDUE or _is_overdue(deadline, status)
            overdue_total += 1 if overdue else 0
            if status in counts:
                counts[status] += 1
            group = by_dept.get(dept_id)
            if group is None:
                group = DemandProgressDeptSchema(dept_id=dept_id, dept_name=dept_name or "未分配")
                by_dept[dept_id] = group
            group.total += 1
            if status == DEMAND_COMPLETED:
                group.completed += 1
            if overdue:
                group.overdue += 1
        completed = counts[DEMAND_COMPLETED]
        return DemandProgressSchema(
            period_id=period.id,
            period_code=period.period_code,
            total=total,
            pending_takeover=counts[DEMAND_PENDING_TAKEOVER],
            updating=counts[DEMAND_UPDATING],
            completed=completed,
            overdue=overdue_total,
            completion_rate=round(completed * 100 / total, 2) if total else 0.0,
            by_dept=sorted(by_dept.values(), key=lambda item: (-item.total, item.dept_id or 0)),
        )

    async def history(self, id: int) -> list[DemandHistorySchema]:
        """历史记录：读取 `biz_audit_log` 中该数据需求的 before/after 快照。"""
        row = await self._get_or_404(id=id)
        await self._assert_can_read(row)
        logs = (
            await self.db.scalars(
                select(AuditLogModel)
                .where(
                    AuditLogModel.operation_module == AUDIT_MODULE_DEMAND,
                    AuditLogModel.target_type == TARGET_TYPE_DATA_DEMAND,
                    AuditLogModel.target_id == str(id),
                )
                .order_by(AuditLogModel.id.desc())
            )
        ).all()
        return [
            DemandHistorySchema(
                id=log.id,
                operation_type=log.operation_type,
                operation_label=HISTORY_OPERATION_LABELS.get(log.operation_type, log.operation_type),
                operator_id=log.operator_id,
                operator_name=log.operator_name or "",
                operated_at=log.operated_time,
                summary=log.change_summary,
                changes=self._diff(before=log.before_data, after=log.after_data),
            )
            for log in logs
        ]

    async def evidence(
        self,
        period_code: str,
        dept_id: int | None = None,
        index_uuid: str | None = None,
        index_id: int | None = None,
        index_name: str | None = None,
    ) -> DemandEvidenceSchema:
        """P7 稳定接口契约：按周期/部门/指标返回可引用的数据合集证据。

        只读，不推进任何状态；P7 的合约自评、初审、校准都从这里取证据，
        不再各自拼 SQL（避免三个页面出现三套口径）。手工指标没有指标库 UUID 时，
        P7 可传 `index_name` 兜底匹配（名称快照口径）。
        """
        period = await self._resolve_period(period_code)
        scope = await resolve_scope_dept_ids(self.auth, self.db, MODULE_DATA_COLLECTION, period.id)
        if dept_id is not None and scope is not None and dept_id not in scope:
            # 数据提供人没有部门授予，但本人承接的需求应可被 P7 引用（与列表 owner 范围一致）。
            role_codes = await get_user_role_codes(self.auth, self.db)
            owns = False
            if ROLE_DATA_PROVIDER in role_codes:
                owns = await self.db.scalar(
                    select(DataDemandModel.id).where(
                        DataDemandModel.period_id == period.id,
                        DataDemandModel.provider_dept_id == dept_id,
                        DataDemandModel.owner_id == self.auth.user.id,
                        DataDemandModel.is_deleted.is_(False),
                    ).limit(1)
                ) is not None
            if not owns:
                raise CustomException(msg="无权访问该数据", code=RET.FORBIDDEN.code)

        stmt = select(DataDemandModel).where(
            DataDemandModel.period_id == period.id,
            DataDemandModel.is_deleted.is_(False),
        )
        stmt = stmt.where(await self._scope_filter())
        if dept_id is not None:
            stmt = stmt.where(
                or_(
                    DataDemandModel.provider_dept_id == dept_id,
                    exists(
                        select(DataDemandDeptModel.id).where(
                            DataDemandDeptModel.demand_id == DataDemandModel.id,
                            DataDemandDeptModel.dept_id == dept_id,
                        )
                    ),
                )
            )
        if index_uuid:
            stmt = stmt.where(
                exists(
                    select(DataDemandIndexModel.id).where(
                        DataDemandIndexModel.demand_id == DataDemandModel.id,
                        DataDemandIndexModel.index_uuid == index_uuid,
                    )
                )
            )
        elif index_id is not None:
            stmt = stmt.where(
                exists(
                    select(DataDemandIndexModel.id).where(
                        DataDemandIndexModel.demand_id == DataDemandModel.id,
                        DataDemandIndexModel.index_id == index_id,
                    )
                )
            )
        rows = (await self.db.scalars(stmt.order_by(DataDemandModel.id.desc()))).all()
        if index_name and not index_uuid and index_id is None:
            rows = [
                row for row in rows
                if any(ref.get("index_name") == index_name for ref in (row.supporting_indexes or []))
            ]

        items: list[DemandEvidenceItemSchema] = []
        for row in rows:
            applied_ids = {dept.get("dept_id") for dept in (row.applied_depts or [])}
            if dept_id is None:
                relation = "provider"
            else:
                applied = dept_id in applied_ids
                provider = row.provider_dept_id == dept_id
                relation = "both" if applied and provider else "applied" if applied else "provider"
            items.append(
                DemandEvidenceItemSchema(
                    demand_id=row.id,
                    period_id=row.period_id,
                    period_code=period.period_code,
                    demand_content=row.demand_content,
                    data_source=row.data_source,
                    status=row.status,
                    is_overdue=row.status == DEMAND_OVERDUE or _is_overdue(row.deadline, row.status),
                    provider_dept_id=row.provider_dept_id,
                    provider_dept_name=row.provider_dept_name,
                    owner_name=row.owner_name,
                    submitted_at=row.submitted_at,
                    update_note=row.update_note,
                    attachments=row.attachments or [],
                    data_links=row.data_links or [],
                    supporting_indexes=row.supporting_indexes or [],
                    relation=relation,
                )
            )
        return DemandEvidenceSchema(period_code=period.period_code, dept_id=dept_id, items=items)

    # ── 写入 ──────────────────────────────────────────────────────────

    async def create(self, data: DataDemandCreateSchema) -> DataDemandOutSchema:
        """新建数据需求（状态默认「待承接」）。"""
        if not has_admin_privilege(self.auth) and not await self._is_admin_role():
            raise CustomException(msg="当前身份不可新建数据需求", code=RET.FORBIDDEN.code)
        await self._assert_fields(data.model_fields_set)
        await self._ensure_period(period_id=data.period_id)
        if not await period_accessible(self.auth, self.db, data.period_id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
        user_id = self.auth.user.id
        status = data.status or DEMAND_PENDING_TAKEOVER
        provider_dept_id = data.provider_dept_id
        owner_id = data.owner_id
        remark = data.remark
        if data.source_type == DEMAND_SOURCE_OPS:
            # 运营直传：跳过派单，承接部门/负责人默认取运营本人，直接归档为「已完成」
            if not (data.attachments or data.data_links):
                raise CustomException(msg="请至少上传附件或填写在线文档链接", code=RET.PARAMERR.code)
            provider_dept_id = provider_dept_id or self.auth.user.dept_id
            owner_id = owner_id or user_id
            status = DEMAND_COMPLETED
            remark = remark or "运营直接归档"

        provider_dept_name = await self._resolve_dept_name(dept_id=provider_dept_id)
        owner_name = await self._resolve_owner_name(owner_id=owner_id)
        applied_depts = await self._resolve_applied_depts(dept_ids=data.applied_dept_ids)
        supporting_indexes = await self._resolve_index_refs(data.supporting_indexes, require_active=True)

        # 新建即完成必须与状态流转同一口径：没有填报内容就没有可引用的证据，
        # 否则绕过 `change_status` 的校验直接造出一条「已完成但无数据」的记录。
        if status == DEMAND_COMPLETED and not (
            (data.update_note or "").strip() or data.attachments or data.data_links
        ):
            raise CustomException(
                msg="请先填写承接说明、上传数据附件或数据链接后再提交",
                code=RET.CONFLICT.code,
            )
        row = DataDemandModel(
            period_id=data.period_id,
            source_type=data.source_type,
            demand_content=data.demand_content,
            demand_description=data.demand_description,
            category=data.category,
            data_source=data.data_source,
            supporting_indexes=supporting_indexes,
            applied_depts=applied_depts,
            provider_dept_id=provider_dept_id,
            provider_dept_name=provider_dept_name,
            owner_id=owner_id,
            owner_name=owner_name,
            deadline=data.deadline,
            submitted_at=datetime.now(UTC) if status == DEMAND_COMPLETED else None,
            status=status,
            remark=remark,
            update_note=data.update_note,
            attachments=[item.model_dump() for item in data.attachments],
            data_links=[item.model_dump() for item in data.data_links],
            dept_internal_note=data.dept_internal_note,
            created_id=user_id,
            updated_id=user_id,
        )
        self.db.add(row)
        await self.db.flush()
        await self._sync_children(row=row, supporting_indexes=supporting_indexes, applied_depts=applied_depts)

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
        # 入参是部门 ID 列表/指标引用，落库是快照，先解析成列值再参与差异比较
        applied_dept_ids = payload.pop("applied_dept_ids", None)
        index_refs = payload.pop("supporting_indexes", None)
        changed = {field: value for field, value in payload.items() if not _same(getattr(row, field), value)}
        if applied_dept_ids is not None:
            applied_depts = await self._resolve_applied_depts(dept_ids=applied_dept_ids)
            if _index_key(row.applied_depts or []) != _index_key(applied_depts):
                changed["applied_depts"] = applied_depts
        if index_refs is not None:
            supporting_indexes = await self._resolve_index_refs(index_refs, require_active=False)
            if _index_key(row.supporting_indexes or []) != _index_key(supporting_indexes):
                changed["supporting_indexes"] = supporting_indexes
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
            row.provider_dept_name = await self._resolve_dept_name(dept_id=changed["provider_dept_id"], require_active=True)
        if "owner_id" in changed:
            row.owner_name = await self._resolve_owner_name(owner_id=changed["owner_id"], require_active=True)

        for field, value in changed.items():
            setattr(row, field, value)
        row.updated_id = self.auth.user.id
        await self.db.flush()
        if "supporting_indexes" in changed or "applied_depts" in changed:
            await self._sync_children(
                row=row,
                supporting_indexes=row.supporting_indexes or [],
                applied_depts=row.applied_depts or [],
            )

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

    async def assign(self, id: int, data: DataDemandAssignSchema) -> DataDemandOutSchema:
        """分配数据需求：运营把需求指派给承接部门/负责人。

        参考 Frappe `ToDo` 的分配语义：分配动作本身留痕（审计摘要 + 负责人快照），
        负责人留空时按部门负责人自动带出；不伪造负责人。部门负责人只有同时具备填报权
        （数据提供人，或该部门的数据合集辅助编辑者）才会被带出，否则保留「待认领」，
        避免出现被指派但改不了任何字段的死角。
        """
        row = await self._get_or_404(id=id)
        if not await self._is_ops():
            raise CustomException(msg="当前身份不可分配数据需求", code=RET.FORBIDDEN.code)
        if not await period_accessible(self.auth, self.db, row.period_id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
        await self._assert_fields({"provider_dept_id", "owner_id", "deadline"})

        before = self._snapshot(row)
        provider_dept_name = await self._resolve_dept_name(dept_id=data.provider_dept_id, require_active=True)
        owner_id = data.owner_id
        owner_name: str | None = None
        if owner_id is not None:
            owner_name = await self._resolve_owner_name(owner_id=owner_id, require_active=True)
        else:
            head = await self.db.scalar(
                select(DeptProfileModel.head_id)
                .join(UserModel, UserModel.id == DeptProfileModel.head_id)
                .where(
                    DeptProfileModel.dept_id == data.provider_dept_id,
                    DeptProfileModel.is_deleted.is_(False),
                    UserModel.status == 0,
                    UserModel.is_deleted.is_(False),
                )
            )
            if head is not None and await self._can_fill_dept(user_id=head, dept_id=data.provider_dept_id,
                                                               period_id=row.period_id):
                owner_id = head
                owner_name = await self._resolve_owner_name(owner_id=head)

        row.provider_dept_id = data.provider_dept_id
        row.provider_dept_name = provider_dept_name
        row.owner_id = owner_id
        row.owner_name = owner_name
        if data.deadline is not None:
            row.deadline = data.deadline
        previous = row.status
        if row.status in (DEMAND_PENDING_TAKEOVER, DEMAND_OVERDUE):
            row.status = DEMAND_UPDATING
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
            change_summary=(
                f"分配数据需求：{provider_dept_name or '—'} / {owner_name or '待认领'}"
                + (f"（状态 {previous} → {row.status}）" if previous != row.status else "")
            ),
            before_data=before,
            after_data=self._snapshot(row),
        )
        return await self._to_out(id=id)

    async def change_status(self, id: int, data: DataDemandStatusSchema) -> DataDemandOutSchema:
        """状态流转：按白名单校验（待承接→更新中/已逾期，更新中→已完成/已逾期，已逾期→更新中/已完成，已完成→更新中）。"""
        row = await self._get_or_404(id=id)
        role_codes = await get_user_role_codes(self.auth, self.db)
        # 状态与字段同口径鉴权：仅运营/管理员或承接负责人本人可改状态。
        # 缺少这一步时，任何持有 demand:status 权限的账号都能改动任意一条数据需求的状态。
        if ROLE_EDITOR in role_codes:
            raise CustomException(msg="辅助编辑者不可流转数据需求", code=RET.FORBIDDEN.code)
        await self._assert_can_edit(row=row, fields=())
        await self._assert_fields({"status"})
        if data.feedback and not await self._is_ops():
            raise CustomException(msg="仅总裁办运营可填写运营反馈", code=RET.FORBIDDEN.code)
        allowed = DEMAND_STATUS_TRANSITIONS.get(row.status, ())
        if data.status not in allowed:
            raise CustomException(
                msg=f"状态不允许从「{row.status}」流转到「{data.status}」",
                code=RET.CONFLICT.code,
            )
        if data.status == DEMAND_COMPLETED and not self._has_evidence(row):
            raise CustomException(
                msg="请先填写承接说明、上传数据附件或数据链接后再提交",
                code=RET.CONFLICT.code,
            )

        before = self._snapshot(row)
        previous = row.status
        row.status = data.status
        # 提交时间取最近一次完成时间；退回补充后再次完成会刷新
        if data.status == DEMAND_COMPLETED:
            row.submitted_at = datetime.now(UTC)
        if data.feedback:
            row.feedback = data.feedback
            row.feedback_by_id = self.auth.user.id
            row.feedback_by_name = self.auth.user.name or ""
            row.feedback_at = datetime.now(UTC)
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
            change_summary=(
                f"状态流转：{previous} → {data.status}"
                + (f"，反馈：{data.feedback}" if data.feedback else "")
            ),
            before_data=before,
            after_data=self._snapshot(row),
        )
        return await self._to_out(id=id)

    async def delete(self, id: int) -> None:
        """删除单据（运营修正误建；逻辑删除并留痕）。"""
        row = await self._get_or_404(id=id)
        if not await self._is_ops():
            raise CustomException(msg="仅总裁办运营可删除数据单据", code=RET.FORBIDDEN.code)
        if not await period_accessible(self.auth, self.db, row.period_id):
            raise CustomException(msg="当前身份无权访问该周期", code=RET.FORBIDDEN.code)
        before = self._snapshot(row)
        row.is_deleted = True
        row.deleted_time = datetime.now(UTC)
        row.deleted_id = self.auth.user.id
        await self.db.flush()
        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or "",
            operation_module=AUDIT_MODULE_DEMAND,
            operation_type=AUDIT_TYPE_DELETE,
            target_type=TARGET_TYPE_DATA_DEMAND,
            target_id=row.id,
            target_name=row.demand_content,
            change_summary=f"删除数据单据：{row.demand_content}",
            before_data=before,
        )

    # ── 数仓表目录 ────────────────────────────────────────────────────

    async def dw_tables(self) -> list[DwTableOutSchema]:
        """数仓表目录（供「数仓数据对接」勾选）。"""
        rows = (
            await self.db.scalars(
                select(DwTableCatalogModel)
                .where(DwTableCatalogModel.is_deleted.is_(False))
                .order_by(DwTableCatalogModel.id)
            )
        ).all()
        return [DwTableOutSchema.model_validate(row) for row in rows]

    async def dw_table_create(self, data: DwTableCreateSchema) -> DwTableOutSchema:
        """新增数仓表目录条目（运营维护）。"""
        await self._assert_ops()
        exists = await self.db.scalar(select(DwTableCatalogModel.id).where(DwTableCatalogModel.name == data.name))
        if exists is not None:
            raise CustomException(msg=f"数仓表名已存在：{data.name}", code=RET.DATAEXIST.code)
        row = DwTableCatalogModel(
            name=data.name,
            domain=data.domain,
            description=data.description,
            created_id=self.auth.user.id,
            updated_id=self.auth.user.id,
        )
        self.db.add(row)
        await self.db.flush()
        return DwTableOutSchema.model_validate(row)

    async def dw_table_delete(self, id: int) -> None:
        """移除数仓表目录条目（逻辑删除）。"""
        await self._assert_ops()
        row = await self.db.scalar(
            select(DwTableCatalogModel).where(DwTableCatalogModel.id == id, DwTableCatalogModel.is_deleted.is_(False))
        )
        if row is None:
            raise CustomException(msg="数仓表目录条目不存在", code=RET.NOT_FOUND.code)
        row.is_deleted = True
        row.deleted_time = datetime.now(UTC)
        row.deleted_id = self.auth.user.id
        await self.db.flush()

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
            if search.source_type:
                stmt = stmt.where(DataDemandModel.source_type == search.source_type)
            if search.category:
                stmt = stmt.where(DataDemandModel.category == search.category)
            if search.status and levels.get("status") != "hidden":
                stmt = self._apply_status_filter(stmt, search.status)
            if search.provider_dept_id is not None and levels.get("provideDept") != "hidden":
                stmt = stmt.where(DataDemandModel.provider_dept_id == search.provider_dept_id)
            if search.applied_dept_id is not None:
                stmt = stmt.where(
                    exists(
                        select(DataDemandDeptModel.id).where(
                            DataDemandDeptModel.demand_id == DataDemandModel.id,
                            DataDemandDeptModel.dept_id == search.applied_dept_id,
                        )
                    )
                )
            if search.owner_id is not None and levels.get("owner") != "hidden":
                stmt = stmt.where(DataDemandModel.owner_id == search.owner_id)
            if search.overdue_only:
                stmt = self._apply_status_filter(stmt, DEMAND_OVERDUE)
            if search.keyword:
                like = f"%{search.keyword}%"
                filters = [
                    column.ilike(like) for code, column in (
                        ("demandName", DataDemandModel.demand_content),
                        ("demandDesc", DataDemandModel.demand_description),
                        ("owner", DataDemandModel.owner_name),
                        ("provideDept", DataDemandModel.provider_dept_name),
                    ) if levels.get(code) != "hidden"
                ]
                stmt = stmt.where(or_(DataDemandModel.id < 0, *filters))

        return await self._apply_scope(stmt)

    async def _apply_scope(self, stmt: Any) -> Any:
        """套用数据范围：承接部门 / 涉及应用部门 / 本人承接。"""
        return stmt.where(await self._scope_filter())

    async def _scope_filter(self) -> Any:
        """列表、进度、证据共用的数据范围表达式。

        承接部门走 P1 的统一解析；涉及应用部门是数据合集特有的可见面（应用部门需要
        看到自己消费的数据），与 `evidence(relation='applied')` 保持同一口径；数据提供人
        没有部门授予，只看本人承接的有效周期需求。
        """
        provider_filter = await period_dept_scope_filter(
            self.auth, self.db, DataDemandModel.period_id, DataDemandModel.provider_dept_id, MODULE_DATA_COLLECTION,
        )
        filters = [provider_filter, await self._applied_dept_filter()]
        role_codes = await get_user_role_codes(self.auth, self.db)
        if ROLE_DATA_PROVIDER in role_codes:
            active_periods = select(PeriodModel.id).where(
                PeriodModel.is_deleted.is_(False), PeriodModel.status == 0,
            )
            filters.append(
                and_(DataDemandModel.owner_id == self.auth.user.id, DataDemandModel.period_id.in_(active_periods))
            )
        return or_(*filters)

    async def _applied_dept_filter(self) -> Any:
        """涉及应用部门的数据范围，按周期解析（与 `period_dept_scope_filter` 同构）。"""
        if await resolve_scope_dept_ids(self.auth, self.db, MODULE_DATA_COLLECTION, None) is None:
            return true()
        periods = await self.db.scalars(select(PeriodModel.id).where(PeriodModel.is_deleted.is_(False)))
        filters: list[Any] = []
        for period_id in periods:
            scope = await resolve_scope_dept_ids(self.auth, self.db, MODULE_DATA_COLLECTION, period_id)
            if scope is None:
                filters.append(DataDemandModel.period_id == period_id)
            elif scope:
                filters.append(
                    and_(
                        DataDemandModel.period_id == period_id,
                        exists(
                            select(DataDemandDeptModel.id).where(
                                DataDemandDeptModel.demand_id == DataDemandModel.id,
                                DataDemandDeptModel.dept_id.in_(scope),
                            )
                        ),
                    )
                )
        return or_(false(), *filters)

    @staticmethod
    def _apply_status_filter(stmt: Any, status: str) -> Any:
        """状态筛选：`已逾期` 同时覆盖手工状态与派生逾期，避免筛不到实际超期的数据。"""
        if status == DEMAND_OVERDUE:
            return stmt.where(
                or_(
                    DataDemandModel.status == DEMAND_OVERDUE,
                    and_(
                        DataDemandModel.status != DEMAND_COMPLETED,
                        DataDemandModel.deadline.is_not(None),
                        DataDemandModel.deadline < func.now(),
                    ),
                )
            )
        return stmt.where(DataDemandModel.status == status)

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
        """(`biz_data_demand`, `period_code`) 行 → 响应对象（旧 JSON 结构按别名兼容）。"""
        demand, period_code = row
        result = DataDemandOutSchema.model_validate(demand)
        result.period_code = period_code
        result.supporting_indexes = [DemandIndexRefSchema.model_validate(ref) for ref in (demand.supporting_indexes or [])]
        result.applied_depts = demand.applied_depts or []
        result.attachments = [DemandAttachmentSchema.model_validate(ref) for ref in (demand.attachments or [])]
        result.data_links = [DemandDataLinkSchema.model_validate(ref) for ref in (demand.data_links or [])]
        result.is_overdue = demand.status == DEMAND_OVERDUE or _is_overdue(demand.deadline, demand.status)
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

    async def _assert_can_read(self, row: DataDemandModel) -> None:
        """读权限校验：管理员/运营不限，其余按承接部门、应用部门与本人承接判断。"""
        if has_admin_privilege(self.auth) or await self._is_admin_role():
            return
        if not await period_accessible(self.auth, self.db, row.period_id):
            raise CustomException(msg="无权访问该数据", code=RET.FORBIDDEN.code)
        if row.owner_id == self.auth.user.id and ROLE_DATA_PROVIDER in await get_user_role_codes(self.auth, self.db):
            return
        scope = await resolve_scope_dept_ids(self.auth, self.db, MODULE_DATA_COLLECTION, row.period_id)
        if scope is None:
            return
        if row.provider_dept_id in scope:
            return
        applied_dept_ids = {dept.get("dept_id") for dept in (row.applied_depts or [])}
        if applied_dept_ids & set(scope):
            return
        raise CustomException(msg="无权访问该数据", code=RET.FORBIDDEN.code)

    async def _assert_fields(self, names: Iterable[str]) -> None:
        changed = set(names)
        levels = await effective_field_permissions(self.db, self.auth, OBJECT_DATA_COLLECTION)
        assert_editable_fields(levels, {code for code, fields in DEMAND_FIELDS.items() if changed.intersection(fields)})

    async def _is_admin_role(self) -> bool:
        """当前用户是否持有全量数据范围角色（运营/COO/CEO/财务）。"""
        role_codes = await get_user_role_codes(self.auth, self.db)
        return bool(role_codes & FULL_SCOPE_ROLES)

    async def _assert_ops(self) -> None:
        """运营/管理员专属动作（数仓目录维护）。"""
        if not await self._is_ops():
            raise CustomException(msg="仅总裁办运营可维护数仓表目录", code=RET.FORBIDDEN.code)

    async def _is_ops(self) -> bool:
        """运营/管理员：数据需求的分配与反馈动作。

        不复用 `FULL_SCOPE_ROLES`：COO/CEO/财务可查看全部数据，但数据需求的发起与
        退回只由总裁办运营执行（需求文档「数据合集」权限矩阵）。
        """
        if has_admin_privilege(self.auth):
            return True
        role_codes = await get_user_role_codes(self.auth, self.db)
        return ROLE_PRESIDENT_OFFICE_OPS in role_codes

    @staticmethod
    def _has_evidence(row: DataDemandModel) -> bool:
        """是否已具备可提交的填报内容（说明/附件/链接任一即可）。"""
        return bool((row.update_note or "").strip() or row.attachments or row.data_links)

    async def _resolve_period(self, period_code: str | None) -> PeriodModel:
        """按编码取启用中的周期；编码为空时回落到当前周期。"""
        stmt = select(PeriodModel).where(PeriodModel.is_deleted.is_(False), PeriodModel.status == 0)
        stmt = stmt.where(PeriodModel.period_code == period_code) if period_code else stmt.where(
            PeriodModel.is_current.is_(True)
        )
        period = (await self.db.scalars(stmt.order_by(PeriodModel.id).limit(1))).first()
        if period is None:
            raise CustomException(msg="考核周期不存在或已停用", code=RET.NOT_FOUND.code)
        return period

    async def _ensure_period(self, period_id: int) -> None:
        """校验考核周期存在且未删除。"""
        exist_id = await self.db.scalar(
            select(PeriodModel.id).where(PeriodModel.id == period_id, PeriodModel.is_deleted == False)  # noqa: E712
        )
        if exist_id is None:
            raise CustomException(msg="所选考核周期不存在")

    async def _resolve_dept_name(self, dept_id: int | None, require_active: bool = False) -> str | None:
        """按部门 ID 取名称快照；未指定返回 None。"""
        if dept_id is None:
            return None
        stmt = select(DeptModel).where(DeptModel.id == dept_id, DeptModel.is_deleted == False)  # noqa: E712
        if require_active:
            stmt = stmt.where(DeptModel.status == 0)
        dept = await self.db.scalar(stmt)
        if dept is None:
            raise CustomException(msg="所选承接部门不存在或已停用")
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

    async def _can_fill_dept(self, user_id: int, dept_id: int, period_id: int) -> bool:
        """指定用户在该部门是否具备填报权：数据提供人，或该部门的数据合集辅助编辑者。

        与字段权限基线（`BASELINE_EDIT_ROLES['data_collection']`）和 `_assert_can_edit`
        同一口径：部门负责人若两者都不是，只能查看，不能作为承接负责人带出。
        """
        provider = await self.db.scalar(
            select(UserRolesModel.user_id)
            .join(RoleModel, RoleModel.id == UserRolesModel.role_id)
            .where(
                UserRolesModel.user_id == user_id,
                RoleModel.duty_code == ROLE_DATA_PROVIDER,
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
            )
            .limit(1)
        )
        if provider is not None:
            return True
        editor_grant = await self.db.scalar(
            select(EditorAuthModel.id).where(
                EditorAuthModel.user_id == user_id,
                EditorAuthModel.dept_id == dept_id,
                EditorAuthModel.module == MODULE_DATA_COLLECTION,
                EditorAuthModel.status == 0,
                EditorAuthModel.is_deleted.is_(False),
                or_(EditorAuthModel.period_id.is_(None), EditorAuthModel.period_id == period_id),
            ).limit(1)
        )
        return editor_grant is not None

    async def _resolve_owner_name(self, owner_id: int | None, require_active: bool = False) -> str | None:
        """按用户 ID 取姓名快照；未指定返回 None。"""
        if owner_id is None:
            return None
        stmt = select(UserModel).where(UserModel.id == owner_id, UserModel.is_deleted == False)  # noqa: E712
        if require_active:
            stmt = stmt.where(UserModel.status == 0)
        user = await self.db.scalar(stmt)
        if user is None:
            raise CustomException(msg="所选承接负责人不存在或已停用")
        return user.name

    async def _resolve_index_refs(
        self, refs: list[DemandIndexRefSchema] | None, *, require_active: bool
    ) -> list[dict[str, Any]]:
        """把指标引用解析成指标库快照，输入只认 ID/UUID，名称与编号以指标库为准。"""
        if not refs:
            return []
        ids = {ref.index_id for ref in refs if ref.index_id}
        uuids = {ref.index_uuid for ref in refs if ref.index_uuid}
        stmt = select(IndexLibraryModel).where(IndexLibraryModel.is_deleted.is_(False))
        if require_active:
            stmt = stmt.where(IndexLibraryModel.status == 0)
        cond = []
        if ids:
            cond.append(IndexLibraryModel.id.in_(ids))
        if uuids:
            cond.append(IndexLibraryModel.uuid.in_(uuids))
        rows = (await self.db.scalars(stmt.where(or_(*cond)))).all() if cond else []
        by_id = {row.id: row for row in rows}
        by_uuid = {row.uuid: row for row in rows}

        result: list[dict[str, Any]] = []
        seen: set[int] = set()
        for ref in refs:
            row = by_id.get(ref.index_id) if ref.index_id else None
            if row is None and ref.index_uuid:
                row = by_uuid.get(ref.index_uuid)
            if row is None:
                raise CustomException(msg=f"支撑指标不存在或已停用：{ref.index_id or ref.index_uuid}")
            if row.id in seen:
                continue
            seen.add(row.id)
            result.append(
                {
                    "index_id": row.id,
                    "index_uuid": row.uuid,
                    "index_name": row.name,
                    "index_code": row.code,
                }
            )
        return result

    async def _sync_children(
        self, row: DataDemandModel, supporting_indexes: list[dict[str, Any]], applied_depts: list[dict[str, Any]]
    ) -> None:
        """同步指标/应用部门关联表（全量替换，与 JSON 快照同一事务）。"""
        await self.db.execute(delete(DataDemandIndexModel).where(DataDemandIndexModel.demand_id == row.id))
        await self.db.execute(delete(DataDemandDeptModel).where(DataDemandDeptModel.demand_id == row.id))
        for ref in supporting_indexes:
            if not ref.get("index_id"):
                continue
            self.db.add(
                DataDemandIndexModel(
                    demand_id=row.id,
                    index_id=ref["index_id"],
                    index_uuid=ref.get("index_uuid"),
                    index_name=ref.get("index_name") or "",
                    index_code=ref.get("index_code"),
                    created_id=self.auth.user.id,
                    updated_id=self.auth.user.id,
                )
            )
        for dept in applied_depts:
            if not dept.get("dept_id"):
                continue
            self.db.add(
                DataDemandDeptModel(
                    demand_id=row.id,
                    dept_id=dept["dept_id"],
                    created_id=self.auth.user.id,
                    updated_id=self.auth.user.id,
                )
            )
        await self.db.flush()

    @staticmethod
    def _snapshot(row: DataDemandModel) -> dict[str, Any]:
        """行级快照（审计 before/after 用），只取业务字段，不含 ORM 内部状态。"""
        return {
            "period_id": row.period_id,
            "source_type": row.source_type,
            "demand_content": row.demand_content,
            "demand_description": row.demand_description,
            "category": row.category,
            "data_source": row.data_source,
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
            "feedback": row.feedback,
            "feedback_by_id": row.feedback_by_id,
            "feedback_by_name": row.feedback_by_name,
            "feedback_at": row.feedback_at.isoformat() if row.feedback_at else None,
            "update_note": row.update_note,
            "attachments": row.attachments or [],
            "data_links": row.data_links or [],
        }

    @staticmethod
    def _diff(before: dict[str, Any] | None, after: dict[str, Any] | None) -> list[DemandFieldChangeSchema]:
        """字段级差异，口径对齐 Frappe `Version.get_diff`：只记录真正变化的字段。"""
        if not before or not after:
            return []
        changes: list[DemandFieldChangeSchema] = []
        for field, label in HISTORY_FIELD_LABELS.items():
            old, new = before.get(field), after.get(field)
            if field == "status":
                old = STATUS_LABELS.get(old, old) if old else old
                new = STATUS_LABELS.get(new, new) if new else new
            if old == new:
                continue
            changes.append(DemandFieldChangeSchema(field=field, label=label, before=old, after=new))
        return changes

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
