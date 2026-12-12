"""考核周期 · 业务编排。

周期是**全局主数据**（所有业务表通过 `period_id` 引用它），因此这里不使用 `app.core.base_crud`：
CRUDBase 会叠加「创建人/角色部门」数据权限（`app/core/permission.py`），普通角色（`data_scope=1`）
会看不到别人创建的周期，直接导致周期下拉为空。本模块统一用显式 `select`。

事务边界在 HTTP 层（`db_getter` 已开启请求级事务），本层只 `flush` 不 `commit`。
"""

from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.org_mapping.schema import STRICT_PERIOD_CODE

from .model import PeriodModel
from .period_schema import (
    PeriodCreateSchema,
    PeriodOutSchema,
    PeriodQueryParam,
    PeriodUpdateSchema,
    ensure_date_range,
)


class PeriodService:
    """考核周期服务：列表、新建、修改、切换当前周期。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: PeriodQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> PageResultSchema[PeriodOutSchema]:
        """周期分页列表。周期总量是个位数，业务上常一次取全（`page_size=100`）。"""
        stmt = select(PeriodModel).where(PeriodModel.is_deleted.is_(False))
        if search:
            if search.period_code:
                stmt = stmt.where(PeriodModel.period_code.ilike(f"%{search.period_code}%"))
            if search.name:
                stmt = stmt.where(PeriodModel.name.ilike(f"%{search.name}%"))
            if search.status is not None:
                stmt = stmt.where(PeriodModel.status == search.status)
            if search.is_current is not None:
                stmt = stmt.where(PeriodModel.is_current.is_(search.is_current))

        total = (await self.db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
        stmt = stmt.order_by(PeriodModel.period_code.asc(), PeriodModel.id.asc())
        stmt = stmt.offset((page_no - 1) * page_size).limit(page_size)
        rows = (await self.db.execute(stmt)).scalars().all()
        return PageResultSchema[PeriodOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[PeriodOutSchema.model_validate(row) for row in rows],
        )

    async def create(self, data: PeriodCreateSchema) -> PeriodOutSchema:
        """新建周期；编码唯一性显式查库（软删记录也占用编码，故不加 is_deleted 条件）。"""
        await self._ensure_code_unique(period_code=data.period_code)
        ensure_date_range(start_date=data.start_date, end_date=data.end_date)

        user_id = self.auth.user.id
        obj = PeriodModel(**data.model_dump(), created_id=user_id, updated_id=user_id)
        self.db.add(obj)
        await self.db.flush()
        await self.db.refresh(obj)
        # 新周期同步初始化 7 阶段排期模板（函数内导入，避免与阶段服务互相引用）
        from .stage_service import ensure_stages

        await ensure_stages(self.db, obj, user_id)
        return PeriodOutSchema.model_validate(obj)

    async def update(self, id: int, data: PeriodUpdateSchema) -> PeriodOutSchema:
        """修改周期；改编码时重新校验唯一性。"""
        obj = await self._get_or_404(id=id, msg="更新失败，考核周期不存在")
        payload = data.model_dump(exclude_unset=True)

        new_code = payload.get("period_code")
        if new_code is not None and new_code != obj.period_code:
            if STRICT_PERIOD_CODE in {obj.period_code.strip().upper(), new_code.strip().upper()}:
                raise CustomException(msg="26H2 周期编码不可变更", code=RET.CONFLICT.code)
            await self._ensure_code_unique(period_code=new_code, exclude_id=id)

        # 起止日期可能只改一侧，按「新值优先、否则取现值」合并后再校验区间
        ensure_date_range(
            start_date=payload.get("start_date", obj.start_date),
            end_date=payload.get("end_date", obj.end_date),
        )

        for field, value in payload.items():
            setattr(obj, field, value)
        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return PeriodOutSchema.model_validate(obj)

    async def set_current(self, id: int) -> PeriodOutSchema:
        """把指定周期设为当前周期，同事务内把其它周期的 `is_current` 置 False（全局唯一）。

        并发说明：目标行先 `FOR UPDATE` 加锁，清空动作在同一事务内完成。极端并发下
        （两个请求同时把不同周期设为当前）仍建议后续加 `is_current=true` 的部分唯一索引兜底，
        该索引需要迁移，不在本次改动范围。
        """
        stmt = select(PeriodModel).where(PeriodModel.id == id, PeriodModel.is_deleted.is_(False)).with_for_update()
        obj = (await self.db.execute(stmt)).scalars().first()
        if obj is None:
            raise CustomException(msg="考核周期不存在", code=RET.NOT_FOUND.code)

        from app.modules.perf.org_mapping.service import OrgMappingService

        if obj.status != 0:
            raise CustomException(msg="停用的周期不能激活", code=RET.CONFLICT.code)
        await OrgMappingService(self.auth, self.db).require_complete_26h2(obj)
        user_id = self.auth.user.id
        await self.db.execute(
            update(PeriodModel)
            .where(PeriodModel.id != id, PeriodModel.is_current.is_(True))
            .values(is_current=False, updated_id=user_id)
        )
        obj.is_current = True
        obj.updated_id = user_id
        await self.db.flush()
        await self.db.refresh(obj)
        return PeriodOutSchema.model_validate(obj)

    async def _get_or_404(self, id: int, msg: str) -> PeriodModel:
        """按主键取周期，不存在直接抛 404。"""
        stmt = select(PeriodModel).where(PeriodModel.id == id, PeriodModel.is_deleted.is_(False))
        obj = (await self.db.execute(stmt)).scalars().first()
        if obj is None:
            raise CustomException(msg=msg, code=RET.NOT_FOUND.code)
        return obj

    async def _ensure_code_unique(self, period_code: str, exclude_id: int | None = None) -> None:
        """周期编码唯一性校验（含已软删记录，与数据库唯一索引口径一致）。"""
        stmt = select(PeriodModel.id).where(PeriodModel.period_code == period_code)
        if exclude_id is not None:
            stmt = stmt.where(PeriodModel.id != exclude_id)
        if (await self.db.execute(stmt)).scalars().first() is not None:
            raise CustomException(msg=f"周期编码已存在：{period_code}", code=RET.DATAEXIST.code)
