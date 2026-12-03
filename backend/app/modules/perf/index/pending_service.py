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
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.system.dept.model import DeptModel

from .change_service import allocate_index_code, create_change_record
from .constants import (
    CHANGE_ACTIVE_STATUSES,
    CHANGE_CREATE,
    INDEX_TYPES,
    PENDING_STATUS_MAP,
    STATUS_PENDING,
    STATUS_PENDING_OPS,
    STATUS_REJECTED,
    index_code_prefix,
    index_type_filter_values,
    normalize_index_type,
)
from .model import IndexChangeModel
from .schema import (
    PendingIndexCreateSchema,
    PendingIndexOutSchema,
    PendingIndexQueryParam,
    PendingIndexSubmitSchema,
    PendingIndexUpdateSchema,
)

# 候选可编辑/可删除/可提交的状态
_CANDIDATE_EDITABLE = (STATUS_PENDING, STATUS_REJECTED)

# 表单字段 → after_data JSON 键（旧系统 camelCase）
_FIELD_MAP = {
    "index_name": "name",
    "index_type": "indexType",
    "measurement_dimension": "measurementDimension",
    "annual_target_value": "annualTargetValue",
    "weight": "weight",
    "cap_score": "capScore",
    "source_contract_name": "sourceContractName",
    "source_dept_name": "sourceDeptName",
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
        ]
        if search:
            if search.index_name:
                conditions.append(IndexChangeModel.index_name.ilike(f"%{search.index_name}%"))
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
            if search.source:
                keyword = f"%{search.source}%"
                conditions.append(
                    or_(
                        IndexChangeModel.after_data["sourceContractName"].as_string().ilike(keyword),
                        IndexChangeModel.after_data["sourceDeptName"].as_string().ilike(keyword),
                    )
                )

        total = (await self.db.execute(select(func.count()).select_from(IndexChangeModel).where(*conditions))).scalar() or 0
        stmt = select(IndexChangeModel).where(*conditions).order_by(IndexChangeModel.created_time.desc(), IndexChangeModel.id.desc()).offset((page_no - 1) * page_size).limit(page_size)
        rows = (await self.db.execute(stmt)).scalars().all()
        return PageResultSchema[PendingIndexOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[PendingIndexOutSchema.from_model(row) for row in rows],
        )

    async def create(self, data: PendingIndexCreateSchema) -> PendingIndexOutSchema:
        """手工新建候选（待收录，不发起审批）。"""
        after = self._build_after(data.model_dump(exclude_unset=True))
        after["creatorName"] = self.auth.user.name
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
        )
        return PendingIndexOutSchema.from_model(obj)

    async def update(self, id: int, data: PendingIndexUpdateSchema) -> PendingIndexOutSchema:
        obj = await self._get_candidate_or_404(id)
        self._assert_editable(obj, "审批中不可编辑")

        patch = data.model_dump(exclude_unset=True)
        after = dict(obj.after_data or {})
        after.update(self._build_after(patch))
        if "index_name" in patch and patch["index_name"]:
            obj.index_name = patch["index_name"]
        obj.after_data = after
        # 旧系统口径：已驳回的候选再次编辑后回到「待收录」
        if obj.status == STATUS_REJECTED:
            obj.status = STATUS_PENDING
            self._clear_approvals(obj)
        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return PendingIndexOutSchema.from_model(obj)

    async def delete(self, ids: list[int]) -> int:
        if not ids:
            raise CustomException(msg="请选择要删除的候选", code=RET.PARAMERR.code)
        count = 0
        for candidate_id in sorted(set(ids)):
            obj = await self._get_candidate_or_404(candidate_id)
            self._assert_editable(obj, "审批中不可删除")
            obj.is_deleted = True
            obj.deleted_time = datetime.now(UTC)
            obj.deleted_id = self.auth.user.id
            count += 1
        await self.db.flush()
        return count

    async def submit(self, data: PendingIndexSubmitSchema) -> PendingIndexOutSchema:
        """发起收录审批（总裁办单级），通过后按预留编号落指标库。"""
        obj = await self._get_candidate_or_404(data.id)
        self._assert_editable(obj, "当前状态不可发起收录审批")

        after = dict(obj.after_data or {})
        index_type = normalize_index_type(str(after.get("indexType") or ""))
        if index_type not in INDEX_TYPES:
            raise CustomException(msg=f"指标类型无效：{index_type!r}，请先修正候选指标", code=RET.PARAMERR.code)
        after["indexType"] = index_type
        after["category"] = data.category or "未分类"
        after["definition"] = data.definition
        after["attribute"] = data.attribute
        after["dataSourceId"] = data.source_dept_id
        after["dataSourceName"] = await self._dept_name(data.source_dept_id)
        after["isPendingIndexInclusion"] = True
        # 已驳回候选再次提交沿用原编号；类型改了才重新分配（旧编号作废不复用）
        code = str(after.get("code") or "").strip()
        if not code.startswith(index_code_prefix(index_type)):
            after["code"] = await allocate_index_code(self.db, index_type)
        obj.after_data = after
        obj.status = STATUS_PENDING_OPS
        obj.current_round = 1
        obj.total_rounds = 1
        obj.applied_at = datetime.now(UTC)
        obj.applicant_id = self.auth.user.id
        obj.applicant_name = self.auth.user.name
        obj.updated_id = self.auth.user.id
        self._clear_approvals(obj)
        await self.db.flush()
        await self.db.refresh(obj)
        return PendingIndexOutSchema.from_model(obj)

    # ------------------------------------------------------------------ #
    # 内部辅助
    # ------------------------------------------------------------------ #
    async def _get_candidate_or_404(self, id: int) -> IndexChangeModel:
        stmt = select(IndexChangeModel).where(
            IndexChangeModel.id == id,
            IndexChangeModel.is_pending_inclusion.is_(True),
            IndexChangeModel.is_deleted.is_(False),  # noqa: E712
        )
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

    async def _dept_name(self, dept_id: int | None) -> str | None:
        """取数源部门名称；部门不存在时直接拒绝，避免审批通过后落库失败。"""
        if dept_id is None:
            return None
        name = await self.db.scalar(
            select(DeptModel.name).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))  # noqa: E712
        )
        if name is None:
            raise CustomException(msg=f"取数源部门不存在: {dept_id}", code=RET.PARAMERR.code)
        return name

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
