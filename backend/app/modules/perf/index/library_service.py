"""指标库 · 业务编排。

指标新增/修改/删除都**不直接落库**，而是生成 `biz_index_change` 审批单，
由指标变更审批页按三轮流程通过后才写入指标库（复刻旧系统口径）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.model import DeptProfileModel
from app.modules.system.dept.model import DeptModel

from .change_service import create_change_record, index_snapshot
from .constants import CHANGE_CREATE, CHANGE_DELETE, CHANGE_UPDATE, INDEX_TYPES
from .model import IndexLibraryDeptModel, IndexLibraryModel
from .schema import (
    IndexChangeOutSchema,
    IndexCreateSchema,
    IndexDeptOption,
    IndexMetaItem,
    IndexMetaOutSchema,
    IndexOutSchema,
    IndexQueryParam,
    IndexUpdateSchema,
)


class IndexLibraryService:
    """指标库查询与变更申请。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: IndexQueryParam | None = None,
    ) -> PageResultSchema[IndexOutSchema]:
        conditions = [IndexLibraryModel.is_deleted.is_(False)]  # noqa: E712
        if search:
            if search.name:
                conditions.append(IndexLibraryModel.name.ilike(f"%{search.name}%"))
            if search.index_type:
                conditions.append(IndexLibraryModel.index_type == search.index_type)
            if search.category:
                conditions.append(IndexLibraryModel.category == search.category)
            if search.status is not None:
                conditions.append(IndexLibraryModel.status == search.status)
            if search.dept_id is not None:
                conditions.append(IndexLibraryModel.id.in_(select(IndexLibraryDeptModel.index_id).where(IndexLibraryDeptModel.dept_id == search.dept_id)))

        total = (await self.db.execute(select(func.count()).select_from(IndexLibraryModel).where(*conditions))).scalar() or 0
        stmt = select(IndexLibraryModel).where(*conditions).order_by(IndexLibraryModel.sort_order.asc(), IndexLibraryModel.name.asc()).offset((page_no - 1) * page_size).limit(page_size)
        rows = (await self.db.execute(stmt)).scalars().all()
        dept_map = await self._dept_pairs_by_index([row.id for row in rows])
        return PageResultSchema[IndexOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[IndexOutSchema.from_model(row, dept_map.get(row.id)) for row in rows],
        )

    async def detail(self, id: int) -> IndexOutSchema:
        row = await self._get_or_404(id)
        dept_map = await self._dept_pairs_by_index([id])
        return IndexOutSchema.from_model(row, dept_map.get(id))

    async def meta(self) -> IndexMetaOutSchema:
        """筛选/表单选项：4 类标准类型 + 库内分类 + 考核部门。"""
        type_counts = dict(
            (
                await self.db.execute(
                    select(IndexLibraryModel.index_type, func.count())
                    .where(IndexLibraryModel.is_deleted.is_(False), IndexLibraryModel.status == 0)  # noqa: E712
                    .group_by(IndexLibraryModel.index_type)
                )
            ).all()
        )
        category_rows = (
            await self.db.execute(
                select(IndexLibraryModel.category, func.count())
                .where(IndexLibraryModel.is_deleted.is_(False), IndexLibraryModel.status == 0)  # noqa: E712
                .group_by(IndexLibraryModel.category)
                .order_by(func.count().desc(), IndexLibraryModel.category.asc())
            )
        ).all()
        dept_rows = (
            await self.db.execute(
                select(DeptModel.id, DeptModel.name)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(
                    DeptModel.is_deleted.is_(False),  # noqa: E712
                    DeptModel.status == 0,
                    DeptModel.code.like("D%"),
                )
                .order_by(DeptModel.id)
            )
        ).all()
        return IndexMetaOutSchema(
            types=[IndexMetaItem(label=name, count=int(type_counts.get(name, 0))) for name in INDEX_TYPES],
            categories=[IndexMetaItem(label=category, count=int(count)) for category, count in category_rows],
            depts=[IndexDeptOption(value=dept_id, label=name) for dept_id, name in dept_rows],
        )

    async def create_application(self, data: IndexCreateSchema) -> IndexChangeOutSchema:
        """新增指标申请：提交后进入三轮审批，不直接写指标库。"""
        await self._validate_depts(data.dept_ids)
        dept_names = await self._dept_names(data.dept_ids)
        after: dict[str, Any] = {
            "name": data.name,
            "indexType": data.index_type,
            "category": data.category,
            "depts": "、".join(dept_names) if dept_names else None,
            "deptIds": data.dept_ids,
            "definition": data.definition,
            "targetRef": data.target_ref,
            "history": data.history,
            "status": data.status,
        }
        obj = await create_change_record(
            self.db,
            applicant_id=self.auth.user.id,
            applicant_name=self.auth.user.name,
            change_type=CHANGE_CREATE,
            index_name=data.name,
            after_data=after,
            total_rounds=3,
            applied_at=datetime.now(UTC),
        )
        return IndexChangeOutSchema.model_validate(obj)

    async def update_application(self, id: int, data: IndexUpdateSchema) -> IndexChangeOutSchema:
        """修改指标申请：before/after 双快照，审批通过后按 after 覆盖。"""
        index = await self._get_or_404(id)
        before = index_snapshot(index, await self._dept_ids(id))
        after = dict(before)

        payload = data.model_dump(exclude_unset=True)
        field_map = {
            "name": "name",
            "index_type": "indexType",
            "category": "category",
            "definition": "definition",
            "target_ref": "targetRef",
            "history": "history",
            "status": "status",
        }
        for source_field, target_field in field_map.items():
            if source_field in payload:
                after[target_field] = payload[source_field]
        if data.dept_ids is not None:
            await self._validate_depts(data.dept_ids)
            dept_names = await self._dept_names(data.dept_ids)
            after["deptIds"] = data.dept_ids
            after["depts"] = "、".join(dept_names) if dept_names else None

        obj = await create_change_record(
            self.db,
            applicant_id=self.auth.user.id,
            applicant_name=self.auth.user.name,
            change_type=CHANGE_UPDATE,
            index_id=index.id,
            index_name=str(after.get("name") or index.name),
            before_data=before,
            after_data=after,
            total_rounds=3,
            applied_at=datetime.now(UTC),
        )
        return IndexChangeOutSchema.model_validate(obj)

    async def delete_applications(self, ids: list[int]) -> int:
        """删除指标申请：每个指标生成一张审批单，通过后置为停用（逻辑删除）。"""
        if not ids:
            raise CustomException(msg="请选择要删除的指标", code=RET.PARAMERR.code)
        count = 0
        for index_id in sorted(set(ids)):
            index = await self._get_or_404(index_id)
            if index.status == 1:
                continue
            before = index_snapshot(index, await self._dept_ids(index_id))
            await create_change_record(
                self.db,
                applicant_id=self.auth.user.id,
                applicant_name=self.auth.user.name,
                change_type=CHANGE_DELETE,
                index_id=index.id,
                index_name=index.name,
                before_data=before,
                total_rounds=3,
                applied_at=datetime.now(UTC),
            )
            count += 1
        return count

    # ------------------------------------------------------------------ #
    # 内部辅助
    # ------------------------------------------------------------------ #
    async def _get_or_404(self, id: int) -> IndexLibraryModel:
        stmt = select(IndexLibraryModel).where(
            IndexLibraryModel.id == id,
            IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
        )
        row = (await self.db.execute(stmt)).scalars().first()
        if row is None:
            raise CustomException(msg="指标不存在", code=RET.NOT_FOUND.code)
        return row

    async def _validate_depts(self, dept_ids: list[int]) -> None:
        if not dept_ids:
            return
        ids = sorted(set(dept_ids))
        existing = (
            (await self.db.execute(select(DeptModel.id).where(DeptModel.id.in_(ids), DeptModel.is_deleted.is_(False))))  # noqa: E712
            .scalars()
            .all()
        )
        missing = sorted(set(ids) - set(existing))
        if missing:
            raise CustomException(msg=f"部门不存在: {missing}", code=RET.PARAMERR.code)

    async def _dept_names(self, dept_ids: list[int]) -> list[str]:
        if not dept_ids:
            return []
        rows = (await self.db.execute(select(DeptModel.name).where(DeptModel.id.in_(sorted(set(dept_ids)))).order_by(DeptModel.id))).scalars().all()
        return list(rows)

    async def _dept_ids(self, index_id: int) -> list[int]:
        rows = (await self.db.execute(select(IndexLibraryDeptModel.dept_id).where(IndexLibraryDeptModel.index_id == index_id).order_by(IndexLibraryDeptModel.dept_id))).scalars().all()
        return list(rows)

    async def _dept_pairs_by_index(self, index_ids: list[int]) -> dict[int, list[tuple[int, str]]]:
        """批量取指标 → 部门对，避免列表页 N+1。"""
        if not index_ids:
            return {}
        rows = (
            await self.db.execute(
                select(IndexLibraryDeptModel.index_id, DeptModel.id, DeptModel.name)
                .join(DeptModel, DeptModel.id == IndexLibraryDeptModel.dept_id)
                .where(IndexLibraryDeptModel.index_id.in_(index_ids))
                .order_by(IndexLibraryDeptModel.index_id, DeptModel.id)
            )
        ).all()
        result: dict[int, list[tuple[int, str]]] = {}
        for index_id, dept_id, dept_name in rows:
            result.setdefault(index_id, []).append((dept_id, dept_name))
        return result


__all__ = ["IndexLibraryService"]
