"""考核排期 · 业务编排。

排期是**全局主数据**（与周期同理），不使用 `app.core.base_crud`，避免叠加「创建人/部门」数据权限后
普通角色看不到别人建的排期；本模块统一用显式 `select`。

事务边界在 HTTP 层（`db_getter` 已开启请求级事务），本层只 `flush` 不 `commit`。
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    SCHEDULE_COMPLETED,
    SCHEDULE_IN_PROGRESS,
    SCHEDULE_NOT_STARTED,
    SCHEDULE_OVERDUE,
)
from app.modules.system.user.model import UserModel

from .model import PeriodModel, ScheduleModel
from .period_schema import ensure_date_range
from .schedule_schema import (
    ScheduleCreateSchema,
    ScheduleOutSchema,
    ScheduleProgressSchema,
    ScheduleQueryParam,
    ScheduleStatusSchema,
    ScheduleUpdateSchema,
)


def _to_out(obj: ScheduleModel) -> ScheduleOutSchema:
    """ORM → 响应模型，并补派生字段 `is_overdue`（未完成且结束日期已过）。"""
    item = ScheduleOutSchema.model_validate(obj)
    item.is_overdue = bool(obj.status != SCHEDULE_COMPLETED and obj.end_date is not None and obj.end_date < date.today())
    return item


class ScheduleService:
    """排期任务服务：列表、新建、修改、批量重排、状态更新。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: ScheduleQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> PageResultSchema[ScheduleOutSchema]:
        """按周期分页查询排期，按 `sort_order` 升序返回（phase 分组由前端按返回顺序归并）。

        `is_overdue` 是派生值（未完成 且 结束日期已过），不落库——旧数据显示层与统计各自算了一遍，
        新系统收敛到一处计算，避免两处漂移。
        """
        stmt = select(ScheduleModel).where(ScheduleModel.is_deleted.is_(False))
        if search:
            if search.period_id is not None:
                stmt = stmt.where(ScheduleModel.period_id == search.period_id)
            if search.phase:
                stmt = stmt.where(ScheduleModel.phase == search.phase)
            if search.owner_role:
                stmt = stmt.where(ScheduleModel.owner_role == search.owner_role)
            if search.status == SCHEDULE_OVERDUE:
                # 逾期是派生态：未完成且结束日期已过（与 _to_out 同一口径）
                stmt = stmt.where(
                    ScheduleModel.status != SCHEDULE_COMPLETED,
                    ScheduleModel.end_date.is_not(None),
                    ScheduleModel.end_date < date.today(),
                )
            elif search.status:
                stmt = stmt.where(ScheduleModel.status == search.status)
            if search.task_name:
                stmt = stmt.where(ScheduleModel.task_name.ilike(f"%{search.task_name}%"))

        total = (await self.db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
        stmt = stmt.order_by(ScheduleModel.sort_order.asc(), ScheduleModel.id.asc())
        stmt = stmt.offset((page_no - 1) * page_size).limit(page_size)

        rows = (await self.db.execute(stmt)).scalars().all()
        return PageResultSchema[ScheduleOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[_to_out(row) for row in rows],
        )

    async def create(self, data: ScheduleCreateSchema) -> ScheduleOutSchema:
        """新建排期任务；`sort_order` 留空时追加到该周期末尾。"""
        await self._get_period_or_404(data.period_id, require_active=True)
        ensure_date_range(data.start_date, data.end_date)

        payload = data.model_dump()
        if payload["sort_order"] is None:
            payload["sort_order"] = await self._next_sort_order(period_id=data.period_id)
        payload["owner_name"] = await self._resolve_owner_name(
            owner_id=payload.get("owner_id"), fallback=payload.get("owner_name")
        )

        user_id = self.auth.user.id
        obj = ScheduleModel(**payload, created_id=user_id, updated_id=user_id)
        self.db.add(obj)
        await self.db.flush()
        await self.db.refresh(obj)
        return _to_out(obj)

    async def update(self, id: int, data: ScheduleUpdateSchema) -> ScheduleOutSchema:
        """修改排期任务；换周期时校验目标周期存在且启用，起止日期按合并结果校验。"""
        obj = await self._get_or_404(id=id, msg="更新失败，排期任务不存在")
        payload = data.model_dump(exclude_unset=True)

        new_period_id = payload.get("period_id")
        if new_period_id is not None and new_period_id != obj.period_id:
            await self._get_period_or_404(new_period_id, require_active=True)
        ensure_date_range(
            start_date=payload.get("start_date", obj.start_date),
            end_date=payload.get("end_date", obj.end_date),
        )
        if "owner_id" in payload:
            payload["owner_name"] = await self._resolve_owner_name(
                owner_id=payload["owner_id"], fallback=payload.get("owner_name", obj.owner_name)
            )

        for field, value in payload.items():
            setattr(obj, field, value)
        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return _to_out(obj)

    async def delete(self, id: int) -> None:
        """逻辑删除排期任务（运营修正误建任务；历史周期数据不做物理删除）。"""
        obj = await self._get_or_404(id=id, msg="删除失败，排期任务不存在")
        obj.is_deleted = True
        obj.deleted_time = datetime.now(UTC)
        obj.deleted_id = self.auth.user.id
        obj.updated_id = self.auth.user.id
        await self.db.flush()

    async def progress(self, period_id: int) -> ScheduleProgressSchema:
        """排期进度概览：与列表同一口径（逾期为未完成且结束日期已过）。"""
        period = await self._get_period_or_404(period_id)
        rows = (
            await self.db.execute(
                select(ScheduleModel.status, ScheduleModel.end_date).where(
                    ScheduleModel.period_id == period_id,
                    ScheduleModel.is_deleted.is_(False),
                )
            )
        ).all()
        today = date.today()
        counts = {SCHEDULE_NOT_STARTED: 0, SCHEDULE_IN_PROGRESS: 0, SCHEDULE_COMPLETED: 0}
        overdue = 0
        for status, end_date in rows:
            if status in counts:
                counts[status] += 1
            if status != SCHEDULE_COMPLETED and end_date is not None and end_date < today:
                overdue += 1
        total = len(rows)
        return ScheduleProgressSchema(
            period_id=period.id,
            period_code=period.period_code,
            total=total,
            not_started=counts[SCHEDULE_NOT_STARTED],
            in_progress=counts[SCHEDULE_IN_PROGRESS],
            completed=counts[SCHEDULE_COMPLETED],
            overdue=overdue,
            completion_rate=round(counts[SCHEDULE_COMPLETED] * 100 / total, 2) if total else 0.0,
        )

    async def reorder(self, ids: list[int]) -> None:
        """按传入顺序把 `sort_order` 重写为 1..N。

        旧系统只比对「查到的行数 == 传入长度」，传入重复 ID 可绕过校验；这里先显式拒绝重复 ID，
        再要求同一周期且覆盖该周期全部任务——只重排一部分会让未提交任务的序号与 1..N 冲突。
        """
        if len(set(ids)) != len(ids):
            raise CustomException(msg="排序参数包含重复的排期任务ID", code=RET.PARAMERR.code)

        rows = (
            await self.db.execute(
                select(ScheduleModel.id, ScheduleModel.period_id).where(
                    ScheduleModel.id.in_(ids), ScheduleModel.is_deleted.is_(False)
                )
            )
        ).all()
        if len(rows) != len(ids):
            raise CustomException(msg="部分排期任务不存在", code=RET.PARAMERR.code)
        period_ids = {period_id for _, period_id in rows}
        if len(period_ids) != 1:
            raise CustomException(msg="一次只能重排同一考核周期内的任务", code=RET.PARAMERR.code)
        period_id = period_ids.pop()
        total = await self.db.scalar(
            select(func.count()).select_from(ScheduleModel).where(
                ScheduleModel.period_id == period_id, ScheduleModel.is_deleted.is_(False),
            )
        )
        if total != len(ids):
            raise CustomException(msg="请提交该考核周期的全部任务排序", code=RET.PARAMERR.code)

        user_id = self.auth.user.id
        for index, schedule_id in enumerate(ids, start=1):
            await self.db.execute(
                update(ScheduleModel).where(ScheduleModel.id == schedule_id).values(sort_order=index, updated_id=user_id)
            )
        await self.db.flush()

    async def set_status(self, id: int, data: ScheduleStatusSchema) -> ScheduleOutSchema:
        """更新任务状态；3 个持久值之间自由流转（旧系统无任何前置守卫，保持一致）。"""
        obj = await self._get_or_404(id=id, msg="更新失败，排期任务不存在")
        obj.status = data.status
        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return _to_out(obj)

    async def _get_or_404(self, id: int, msg: str) -> ScheduleModel:
        """按主键取排期任务，不存在直接抛 404。"""
        stmt = select(ScheduleModel).where(ScheduleModel.id == id, ScheduleModel.is_deleted.is_(False))
        obj = (await self.db.execute(stmt)).scalars().first()
        if obj is None:
            raise CustomException(msg=msg, code=RET.NOT_FOUND.code)
        return obj

    async def _get_period_or_404(self, period_id: int, *, require_active: bool = False) -> PeriodModel:
        """校验排期归属的考核周期存在；新建/换周期时还要求周期处于启用状态。"""
        stmt = select(PeriodModel).where(PeriodModel.id == period_id, PeriodModel.is_deleted.is_(False))
        if require_active:
            stmt = stmt.where(PeriodModel.status == 0)
        period = (await self.db.execute(stmt)).scalars().first()
        if period is None:
            raise CustomException(
                msg="考核周期不存在或已停用" if require_active else "考核周期不存在",
                code=RET.NOT_FOUND.code,
            )
        return period

    async def _resolve_owner_name(self, owner_id: int | None, fallback: str | None) -> str | None:
        """负责人以用户表为准回填姓名快照；未指定负责人时保留原文本（兼容历史数据）。"""
        if owner_id is None:
            return fallback
        user = await self.db.scalar(
            select(UserModel).where(
                UserModel.id == owner_id, UserModel.status == 0, UserModel.is_deleted.is_(False)
            )
        )
        if user is None:
            raise CustomException(msg="所选责任用户不存在或已停用", code=RET.NOT_FOUND.code)
        return user.name

    async def _next_sort_order(self, period_id: int) -> int:
        """该周期当前最大序号 + 1（无任务时为 1）。"""
        stmt = select(func.max(ScheduleModel.sort_order)).where(
            ScheduleModel.period_id == period_id,
            ScheduleModel.is_deleted.is_(False),
        )
        return ((await self.db.execute(stmt)).scalar() or 0) + 1
