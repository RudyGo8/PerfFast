"""待确认指标库 · 业务编排。

旧表 `pending_index_library` 已废弃（迁移时 0 行），语义改由 `biz_index_change` 承载：
`is_pending_inclusion=True` 的行就是候选池条目。状态映射：
`pending` 待收录 / `pending_ops|pending_emt|pending_coo` 审批中 / `approved` 已收录 / `rejected` 已驳回。

候选来源（旧系统）是合约签约后沉淀的 manual 指标；合约模块未上线前，本页也支持手工新建候选。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.workflow_constants import INSTANCE_REJECTED
from app.modules.perf.constants import ROLE_INDEX_COLLAB, ROLE_PRESIDENT_OFFICE_OPS
from app.modules.perf.org.scope import get_user_role_codes
from app.modules.perf.period.model import PeriodModel

from .change_service import (
    acquire_transaction_lock,
    allocate_index_code,
    append_history,
    applicant_identity,
    apply_direct_change,
    create_change_record,
    current_period_id,
    first_level_dept_id_by_name,
    index_change_read_conditions,
    request_fingerprint,
    resolve_responsible_dept,
    validate_required_fields,
    validate_source_dept,
)
from .constants import (
    CHANGE_ACTIVE_STATUSES,
    CHANGE_CREATE,
    INDEX_TYPES,
    PENDING_STATUS_MAP,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_PENDING_WORKFLOW,
    STATUS_REJECTED,
    WORKFLOW_SCENE_INCLUSION,
    index_code_prefix,
    index_type_filter_values,
    normalize_index_name,
    normalize_index_type,
)
from .library_service import IndexLibraryService
from .model import IndexChangeModel, IndexLibraryModel
from .schema import (
    PendingIndexCreateSchema,
    PendingIndexOutSchema,
    PendingIndexQueryParam,
    PendingIndexStatisticsSchema,
    PendingIndexSubmitSchema,
    PendingIndexUpdateSchema,
)
from .workflow_adapter import (
    approval_round_count,
    require_index_workflow,
    resubmit_index_change,
    start_index_change_workflow,
    workflow_instance_for_change,
)

# 候选可编辑/可删除/可提交的状态
_CANDIDATE_EDITABLE = (STATUS_PENDING, STATUS_REJECTED)

# 表单字段 → after_data JSON 键（旧系统 camelCase）
_FIELD_MAP = {
    "index_name": "name",
    "index_type": "indexType",
    "attribute": "attribute",
    "definition": "definition",
    "measurement_dimension": "measurementDimension",
    "annual_target_value": "annualTargetValue",
    "weight": "weight",
    "cap_score": "capScore",
    "source_type": "sourceType",
    "source_contract_id": "sourceContractId",
    "source_contract_uuid": "sourceContractUuid",
    "source_contract_name": "sourceContractName",
    "source_dept_name": "sourceDeptName",
    "owner_dept_id": "ownerDeptId",
    "owner_dept_name": "ownerDeptName",
}


class PendingIndexService:
    """待确认指标（候选池）服务。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: PendingIndexQueryParam | None = None,
    ) -> PageResultSchema[PendingIndexOutSchema]:
        conditions = [
            IndexChangeModel.is_deleted.is_(False),  # noqa: E712
            IndexChangeModel.is_pending_inclusion.is_(True),
            *await index_change_read_conditions(self.auth, self.db),
        ]
        if search:
            if search.keyword:
                keyword = f"%{search.keyword.strip()}%"
                conditions.append(
                    or_(
                        IndexChangeModel.index_name.ilike(keyword),
                        IndexChangeModel.after_data["definition"].as_string().ilike(keyword),
                        IndexChangeModel.after_data["measurementDimension"].as_string().ilike(keyword),
                        IndexChangeModel.after_data["creatorName"].as_string().ilike(keyword),
                        IndexChangeModel.applicant_name.ilike(keyword),
                    )
                )
            if search.index_type:
                # 候选池可能残留旧类型全称，筛选同时命中简称与旧名
                conditions.append(IndexChangeModel.after_data["indexType"].as_string().in_(index_type_filter_values(search.index_type)))
            if search.status:
                mapped = PENDING_STATUS_MAP.get(search.status)
                if mapped is None:
                    raise CustomException(msg=f"未知状态：{search.status}", code=RET.PARAMERR.code)
                if search.status == "in_approval":
                    conditions.append(IndexChangeModel.status.in_(CHANGE_ACTIVE_STATUSES))
                else:
                    conditions.append(IndexChangeModel.status == mapped)
            if search.period_code:
                period_id = await self.db.scalar(select(PeriodModel.id).where(PeriodModel.period_code == search.period_code))
                if period_id is None:
                    raise CustomException(msg=f"未知周期：{search.period_code}", code=RET.PARAMERR.code)
                conditions.append(IndexChangeModel.period_id == period_id)
            if search.source_dept_id:
                conditions.append(IndexChangeModel.responsible_dept_id == search.source_dept_id)

        total = (await self.db.execute(select(func.count()).select_from(IndexChangeModel).where(*conditions))).scalar() or 0
        stmt = select(IndexChangeModel).where(*conditions).order_by(IndexChangeModel.created_time.desc(), IndexChangeModel.id.desc()).offset((page_no - 1) * page_size).limit(page_size)
        rows = list((await self.db.execute(stmt)).scalars().all())
        items = [PendingIndexOutSchema.from_model(row) for row in rows]
        await self._fill_list_extras(rows, items)
        return PageResultSchema[PendingIndexOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=items,
        )

    async def statistics(self) -> PendingIndexStatisticsSchema:
        """统计卡：状态计数与查重命中数（与列表同口径的数据范围）。"""
        conditions = [
            IndexChangeModel.is_deleted.is_(False),  # noqa: E712
            IndexChangeModel.is_pending_inclusion.is_(True),
            *await index_change_read_conditions(self.auth, self.db),
        ]
        rows = (
            await self.db.execute(
                select(IndexChangeModel.status, func.count()).where(*conditions).group_by(IndexChangeModel.status)
            )
        ).all()
        counts = dict(rows)
        active_names = select(IndexLibraryModel.name_norm).where(
            IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
            IndexLibraryModel.status == 0,
            IndexLibraryModel.name_norm.isnot(None),
        )
        ai_flagged = (
            await self.db.scalar(
                select(func.count())
                .select_from(IndexChangeModel)
                .where(
                    *conditions,
                    IndexChangeModel.index_id.is_(None),
                    IndexChangeModel.name_norm.in_(active_names),
                )
            )
        ) or 0
        return PendingIndexStatisticsSchema(
            pending=counts.get(STATUS_PENDING, 0),
            in_approval=sum(counts.get(status, 0) for status in CHANGE_ACTIVE_STATUSES),
            approved=counts.get(STATUS_APPROVED, 0),
            ai_flagged=ai_flagged,
        )

    async def create(self, data: PendingIndexCreateSchema) -> PendingIndexOutSchema:
        """手工新建候选（待收录，不发起审批）。"""
        patch = data.model_dump(exclude_unset=True)
        after = self._build_after(patch)
        after.setdefault("sourceType", "manual")
        after["creatorId"] = self.auth.user.id
        after["creatorName"] = self.auth.user.name
        await self._apply_reference_depts(after, patch)
        if not after.get("ownerDeptId"):
            after["ownerDeptId"] = await first_level_dept_id_by_name(self.db, after.get("ownerDeptName"))
        applicant_dept_name, applicant_role_names, identity = await applicant_identity(self.db, self.auth)
        obj = await create_change_record(
            self.db,
            applicant_id=self.auth.user.id,
            applicant_name=self.auth.user.name,
            change_type=CHANGE_CREATE,
            index_name=data.index_name,
            after_data=after,
            is_pending_inclusion=True,
            total_rounds=1,
            status=STATUS_PENDING,
            name_norm=normalize_index_name(data.index_name),
            period_id=await current_period_id(self.db),
            responsible_dept_id=after.get("ownerDeptId"),
            responsible_dept_name=after.get("ownerDeptName"),
            index_creator_id=self.auth.user.id,
            index_creator_name=self.auth.user.name,
            applicant_dept_name=applicant_dept_name,
            applicant_role_names=applicant_role_names,
            applicant_identity=identity,
            history_action="create",
            submit_count=0,
        )
        return PendingIndexOutSchema.from_model(obj)

    async def update(self, id: int, data: PendingIndexUpdateSchema) -> PendingIndexOutSchema:
        await self._assert_manager()
        obj = await self._get_candidate_or_404(id, for_update=True)
        self._assert_editable(obj, "审批中不可编辑")

        patch = data.model_dump(exclude_unset=True)
        after = dict(obj.after_data or {})
        after.update(self._build_after(patch))
        await self._apply_reference_depts(after, patch)
        if ("owner_dept_id" in patch or "owner_dept_name" in patch) and not after.get("ownerDeptId"):
            after["ownerDeptId"] = await first_level_dept_id_by_name(self.db, after.get("ownerDeptName"))
        if "index_name" in patch and patch["index_name"]:
            obj.index_name = patch["index_name"]
            obj.name_norm = normalize_index_name(patch["index_name"])
        obj.after_data = after
        # 旧系统口径：已驳回的候选再次编辑后回到「待收录」，审批记录进入历史
        if obj.status == STATUS_REJECTED:
            from_status = obj.status
            obj.status = STATUS_PENDING
            self._clear_approvals(obj)
            append_history(
                obj,
                "edit",
                operator_id=self.auth.user.id,
                operator_name=self.auth.user.name,
                from_status=from_status,
                reason="驳回后重新编辑",
                detail={"fields": sorted(patch)},
            )
        else:
            append_history(
                obj,
                "edit",
                operator_id=self.auth.user.id,
                operator_name=self.auth.user.name,
                detail={"fields": sorted(patch)},
            )
        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return PendingIndexOutSchema.from_model(obj)

    async def delete(self, ids: list[int]) -> int:
        if not ids:
            raise CustomException(msg="请选择要删除的候选", code=RET.PARAMERR.code)
        await self._assert_manager()
        count = 0
        for candidate_id in sorted(set(ids)):
            obj = await self._get_candidate_or_404(candidate_id, for_update=True)
            self._assert_editable(obj, "审批中不可删除")
            obj.is_deleted = True
            obj.deleted_time = datetime.now(UTC)
            obj.deleted_id = self.auth.user.id
            count += 1
        await self.db.flush()
        return count

    async def submit(self, data: PendingIndexSubmitSchema) -> PendingIndexOutSchema:
        """发起收录审批，通过后按预留编号落指标库。

        复用新增指标的字段校验、编号与查重规则：生效库内不允许重名，
        命中生效指标或在途新增申请都直接拒绝；同名校验与状态变更由行锁 + advisory lock
        串行化，避免并发重复收录。收录走独立场景 `index_inclusion`；未配置该流程
        时拒绝，不回退旧单级审批。
        """
        await self._assert_inclusion_submitter()
        obj = await self._get_candidate_or_404(data.id, for_update=True)
        self._assert_editable(obj, "当前状态不可发起收录审批")

        after = dict(obj.after_data or {})
        name = str(after.get("name") or obj.index_name or "").strip()
        index_type = normalize_index_type(str(after.get("indexType") or ""))
        if index_type not in INDEX_TYPES:
            raise CustomException(msg=f"指标类型无效：{index_type!r}，请先修正候选指标", code=RET.PARAMERR.code)
        after["indexType"] = index_type
        after["category"] = data.category or "未分类"
        after["definition"] = data.definition
        after["attribute"] = data.attribute
        after["dataSourceId"] = data.source_dept_id
        after["dataSourceName"] = await validate_source_dept(self.db, data.source_dept_id)
        after["isPendingIndexInclusion"] = True
        validate_required_fields(after)

        existing_instance = await workflow_instance_for_change(self.db, obj.id)
        rejected_resubmit = existing_instance is not None and existing_instance.status == INSTANCE_REJECTED
        # 驳回实例在同一实例上重提，不再要求当前定义仍启用；新申请必须命中场景流程。
        # 候选可由任一总裁办运营/管理员维护，重提时把实例提交人更新为当前经办人，
        # 由引擎按当前身份继续校验，不伪造历史审批记录。
        workflow = (
            None
            if has_admin_privilege(self.auth) or rejected_resubmit
            else await require_index_workflow(self.db, WORKFLOW_SCENE_INCLUSION)
        )

        owner_dept_id = data.responsible_dept_id or after.get("ownerDeptId")
        if not owner_dept_id:
            owner_dept_id = await first_level_dept_id_by_name(self.db, after.get("ownerDeptName"))
        responsible_dept_id, responsible_dept_name = await resolve_responsible_dept(
            self.db, self.auth, owner_dept_id, fallback_id=data.source_dept_id
        )
        after["ownerDeptId"] = responsible_dept_id
        after["ownerDeptName"] = responsible_dept_name
        creator_id = after.get("creatorId") or obj.applicant_id or self.auth.user.id
        creator_name = after.get("creatorName") or obj.applicant_name or self.auth.user.name
        after["creatorId"] = creator_id
        after["creatorName"] = creator_name

        name_norm = normalize_index_name(name)
        await acquire_transaction_lock(self.db, f"perf:index:name:{name_norm}")
        duplicate = await IndexLibraryService(self.auth, self.db).check_duplicate(name)
        if duplicate.has_in_flight:
            raise CustomException(
                msg="该指标已有在途的新增/收录申请，请勿重复提交",
                code=RET.CONFLICT.code,
                data=duplicate.model_dump(),
            )
        if duplicate.matches:
            # 1207 评审口径：生效库内不允许重名（已废弃不阻断），同名只能对已有指标发起变更
            first = duplicate.matches[0]
            raise CustomException(
                msg=f"指标名称「{first.name}」（{first.code or '无编号'}）已存在生效指标，不能重复收录，请对已有指标发起变更",
                code=RET.CONFLICT.code,
                data=duplicate.model_dump(),
            )

        # 已驳回候选再次提交沿用原编号；类型改了才重新分配（旧编号作废不复用）
        code = str(after.get("code") or "").strip()
        if not code.startswith(index_code_prefix(index_type)):
            after["code"] = await allocate_index_code(self.db, index_type)
        fingerprint = request_fingerprint(
            WORKFLOW_SCENE_INCLUSION,
            {
                "candidate_id": obj.id,
                "name": name,
                "index_type": index_type,
                "category": after["category"],
                "attribute": after["attribute"],
                "source_dept_id": data.source_dept_id,
                "responsible_dept_id": responsible_dept_id,
                "definition": data.definition,
            },
        )
        applicant_dept_name, applicant_role_names, identity = await applicant_identity(self.db, self.auth)
        previous_status = obj.status
        obj.after_data = after
        obj.name_norm = name_norm
        if not rejected_resubmit:
            # 同实例重提由 resubmit_index_change 统一递增，避免重复计数。
            obj.submit_count = (obj.submit_count if obj.submit_count is not None else 0) + 1
        obj.applied_at = datetime.now(UTC)
        obj.period_id = await current_period_id(self.db)
        obj.responsible_dept_id = responsible_dept_id
        obj.responsible_dept_name = responsible_dept_name
        obj.index_creator_id = creator_id
        obj.index_creator_name = creator_name
        obj.applicant_dept_name = applicant_dept_name
        obj.applicant_role_names = applicant_role_names
        obj.applicant_identity = identity
        obj.request_fingerprint = fingerprint
        obj.updated_id = self.auth.user.id
        self._clear_approvals(obj)

        if has_admin_privilege(self.auth):
            obj.status = STATUS_APPROVED
            obj.current_round = 0
            obj.total_rounds = 0
            append_history(
                obj,
                "direct_inclusion",
                operator_id=self.auth.user.id,
                operator_name=self.auth.user.name,
                from_status=previous_status,
                detail={"code": after.get("code")},
            )
            await self.db.flush()
            await apply_direct_change(self.db, self.auth, obj)
            await self.db.refresh(obj)
            return PendingIndexOutSchema.from_model(obj)

        if rejected_resubmit:
            obj.status = STATUS_REJECTED
            obj.applicant_id = self.auth.user.id
            obj.applicant_name = self.auth.user.name
            existing_instance.submitter_id = self.auth.user.id
            existing_instance.dept_id = responsible_dept_id
            await self.db.flush()
            await resubmit_index_change(self.db, self.auth, obj, history_action="submit")
        else:
            obj.status = STATUS_PENDING_WORKFLOW
            obj.current_round = 1
            obj.applicant_id = self.auth.user.id
            obj.applicant_name = self.auth.user.name
            if workflow is not None:
                obj.total_rounds = approval_round_count(workflow[1])
            append_history(
                obj,
                "submit",
                operator_id=self.auth.user.id,
                operator_name=self.auth.user.name,
                from_status=previous_status,
                detail={"code": after.get("code")},
            )
            await self.db.flush()
            await start_index_change_workflow(
                self.db,
                self.auth,
                obj,
                definition_code=workflow[0].code,
                dept_id=responsible_dept_id,
                period_id=obj.period_id,
            )
        await self.db.flush()
        await self.db.refresh(obj)
        return PendingIndexOutSchema.from_model(obj)

    async def _assert_manager(self) -> None:
        """候选编辑/删除仅管理员或总裁办运营；与接口权限独立，防止越权调用。"""
        if has_admin_privilege(self.auth):
            return
        if ROLE_PRESIDENT_OFFICE_OPS in await get_user_role_codes(self.auth, self.db):
            return
        raise CustomException(msg="仅管理员或总裁办运营可维护待确认指标", code=RET.FORBIDDEN.code)

    async def _assert_inclusion_submitter(self) -> None:
        """发起收录审批：管理员、总裁办运营与指标协同管理人员均可（1.3 流程图）。"""
        if has_admin_privilege(self.auth):
            return
        roles = await get_user_role_codes(self.auth, self.db)
        if roles & {ROLE_PRESIDENT_OFFICE_OPS, ROLE_INDEX_COLLAB}:
            return
        raise CustomException(
            msg="仅管理员、总裁办运营或指标协同管理人员可发起收录审批",
            code=RET.FORBIDDEN.code,
        )

    # ------------------------------------------------------------------ #
    # 内部辅助
    # ------------------------------------------------------------------ #
    async def _apply_reference_depts(self, after: dict[str, Any], patch: dict[str, Any]) -> None:
        """推荐应用组织与取数源：校验一级部门，同时落 ID 与名称快照。"""
        if patch.get("owner_dept_id"):
            after["ownerDeptId"] = int(patch["owner_dept_id"])
            after["ownerDeptName"] = await validate_source_dept(self.db, patch["owner_dept_id"], label="推荐应用组织")
        if patch.get("source_dept_id"):
            after["dataSourceId"] = int(patch["source_dept_id"])
            after["dataSourceName"] = await validate_source_dept(self.db, patch["source_dept_id"])

    async def _fill_list_extras(self, rows: list[IndexChangeModel], items: list[PendingIndexOutSchema]) -> None:
        """补齐列表展示字段：来源周期与查重预检结论（批量查询，避免逐行 N+1）。"""
        period_ids = {row.period_id for row in rows if row.period_id}
        period_map: dict[int, PeriodModel] = {}
        if period_ids:
            periods = (await self.db.execute(select(PeriodModel).where(PeriodModel.id.in_(period_ids)))).scalars().all()
            period_map = {period.id: period for period in periods}

        norms = {row.name_norm for row in rows if row.name_norm}
        library_by_norm: dict[str, IndexLibraryModel] = {}
        inflight_by_norm: dict[str, list[IndexChangeModel]] = {}
        if norms:
            library_rows = (
                await self.db.execute(
                    select(IndexLibraryModel).where(
                        IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
                        IndexLibraryModel.status == 0,
                        or_(IndexLibraryModel.name_norm.in_(norms), IndexLibraryModel.name_norm.is_(None)),
                    )
                )
            ).scalars().all()
            for library in library_rows:
                library_by_norm.setdefault(library.name_norm or normalize_index_name(library.name), library)
            inflight_rows = (
                await self.db.execute(
                    select(IndexChangeModel).where(
                        IndexChangeModel.is_deleted.is_(False),  # noqa: E712
                        IndexChangeModel.change_type == CHANGE_CREATE,
                        IndexChangeModel.status.in_(CHANGE_ACTIVE_STATUSES),
                        IndexChangeModel.name_norm.in_(norms),
                    )
                )
            ).scalars().all()
            for application in inflight_rows:
                inflight_by_norm.setdefault(application.name_norm, []).append(application)

        for row, item in zip(rows, items, strict=True):
            period = period_map.get(row.period_id)
            if period is not None:
                item.source_period_code = period.period_code
                item.source_period_name = period.name
            if row.index_id:
                # 已收录的候选就是指标库里的那条，不再提示重复
                continue
            library = library_by_norm.get(row.name_norm)
            if library is not None:
                item.duplicate_status = "duplicate"
                item.duplicate_code = library.code
                item.duplicate_name = library.name
                continue
            for application in inflight_by_norm.get(row.name_norm, []):
                if application.id != row.id:
                    item.duplicate_status = "in_flight"
                    item.duplicate_code = application.change_no
                    item.duplicate_name = application.index_name
                    break

    async def _get_candidate_or_404(self, id: int, for_update: bool = False) -> IndexChangeModel:
        stmt = select(IndexChangeModel).where(
            IndexChangeModel.id == id,
            IndexChangeModel.is_pending_inclusion.is_(True),
            IndexChangeModel.is_deleted.is_(False),  # noqa: E712
        )
        if for_update:
            stmt = stmt.with_for_update()
        obj = (await self.db.execute(stmt)).scalars().first()
        if obj is None:
            raise CustomException(msg="待确认指标不存在", code=RET.NOT_FOUND.code)
        return obj

    @staticmethod
    def _assert_editable(obj: IndexChangeModel, message: str) -> None:
        if obj.status not in _CANDIDATE_EDITABLE:
            raise CustomException(msg=message, code=RET.CONFLICT.code)

    @staticmethod
    def _build_after(patch: dict[str, Any]) -> dict[str, Any]:
        after: dict[str, Any] = {}
        for source_field, target_field in _FIELD_MAP.items():
            if source_field in patch:
                after[target_field] = patch[source_field]
        return after

    @staticmethod
    def _clear_approvals(obj: IndexChangeModel) -> None:
        obj.ops_approver_id = None
        obj.ops_approver_name = None
        obj.ops_approved_at = None
        obj.ops_reject_reason = None
        obj.emt_approver_id = None
        obj.emt_approver_name = None
        obj.emt_approved_at = None
        obj.emt_reject_reason = None
        obj.coo_approver_id = None
        obj.coo_approver_name = None
        obj.coo_approved_at = None
        obj.coo_reject_reason = None


__all__ = ["PendingIndexService"]
