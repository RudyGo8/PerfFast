"""P2.5 统一审批与待办中心 · 查询服务。

查询口径（与 Flowable TaskQuery / Camunda Task REST 一致的最小集合）：
- 我的待办：当前轮次、状态为待处理，处理人是本人或命中本人角色；
- 我的已办：本人作为操作人留下审批记录（含驳回）；
- 我发起的：本人提交的业务单据/流程实例；
- 抄送我的：P2.2 Outbox `workflow.cc.sent` 事件中的收件人。

分页与计数使用**同一个 UNION 子查询**，因此列表与数量天然同口径；
每页固定查询次数：列表 + 计数 + 周期/部门/提交人名称批量回填，不随页大小增长。
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import ApprovalInstanceModel
from app.modules.perf.org.scope import get_user_role_codes
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

from .constants import INBOX_KINDS, KIND_CC, KIND_DONE, KIND_INITIATED, KIND_TODO
from .schema import (
    InboxCountSchema,
    InboxDetailSchema,
    InboxFlowMetaSchema,
    InboxItemSchema,
    InboxKindOptionSchema,
    InboxMetaSchema,
    InboxQueryParam,
    InboxStatusOptionSchema,
)
from .sources import (
    BUSINESS_SOURCES,
    ENGINE_SOURCE,
    ENGINE_STATUS_META,
    InboxContext,
    get_business_source,
    load_cc_events,
)

KIND_LABELS = {
    KIND_TODO: "我的待办",
    KIND_DONE: "我的已办",
    KIND_INITIATED: "我发起的",
    KIND_CC: "抄送我的",
}


class InboxService:
    """统一任务查询、流程详情与工作台待办数量。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession, *, role_codes: set[str] | None = None) -> None:
        self.auth = auth
        self.db = db
        self._role_codes = role_codes

    # ------------------------------------------------------------------ #
    # 查询
    # ------------------------------------------------------------------ #
    async def page(
        self,
        kind: str,
        *,
        page_no: int = 1,
        page_size: int = 20,
        search: InboxQueryParam | None = None,
    ) -> PageResultSchema[InboxItemSchema]:
        """按分类分页；`kind` 必须是 `INBOX_KINDS` 之一。"""
        self._ensure_kind(kind)
        search = search or InboxQueryParam()
        ctx = await self._context()
        if kind == KIND_CC:
            return await self._cc_page(ctx, page_no=page_no, page_size=page_size, search=search)

        selects = await self._selects(ctx, kind, biz_id=None)
        if not selects:
            return PageResultSchema[InboxItemSchema](page_no=page_no, page_size=page_size, total=0, items=[])
        union_subq = union_all(*selects).subquery()
        conditions = self._conditions(union_subq, search)
        total = (
            await self.db.execute(select(func.count()).select_from(union_subq).where(*conditions))
        ).scalar() or 0
        stmt = (
            select(union_subq)
            .where(*conditions)
            .order_by(
                union_subq.c.sort_time.desc().nullslast(),
                union_subq.c.biz_id.desc(),
                union_subq.c.biz_type.asc(),
            )
            .offset((page_no - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self.db.execute(stmt)).all()
        items = [self._to_item(row) for row in rows]
        await self._decorate(ctx, items)
        return PageResultSchema[InboxItemSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=items,
        )

    async def counts(self) -> InboxCountSchema:
        """四类数量；与各自列表使用同一查询构造。"""
        ctx = await self._context()
        result = InboxCountSchema()
        for kind in (KIND_TODO, KIND_DONE, KIND_INITIATED):
            selects = await self._selects(ctx, kind, biz_id=None)
            if selects:
                union_subq = union_all(*selects).subquery()
                setattr(
                    result,
                    kind,
                    (await self.db.execute(select(func.count()).select_from(union_subq))).scalar() or 0,
                )
        result.cc = len(await load_cc_events(ctx))
        return result

    async def detail(
        self,
        biz_type: str,
        biz_id: int,
        *,
        instance_id: int | None = None,
    ) -> InboxDetailSchema:
        """流程详情；业务来源与引擎来源分别组装，敏感明细仍回原业务页面。"""
        ctx = await self._context()
        source = get_business_source(biz_type)
        if source is not None:
            item = await self._find_item(ctx, source, biz_id)
            if item is not None:
                payload = await source.detail(ctx, biz_id)
                await self._decorate(ctx, [item])
                return InboxDetailSchema(item=item, **asdict(payload))
            # 业务类型也可能运行在通用引擎上（如仅被抄送）：回落到引擎详情。
            if instance_id is None:
                raise CustomException(msg="无权查看该流程", code=RET.FORBIDDEN.code)
        item, payload = await ENGINE_SOURCE.detail(
            ctx, biz_type=biz_type, biz_id=biz_id, instance_id=instance_id
        )
        await self._decorate(ctx, [item])
        return InboxDetailSchema(item=item, **asdict(payload))

    def meta(self) -> InboxMetaSchema:
        """筛选项元数据；纯静态，不查库。"""
        return InboxMetaSchema(
            flows=[
                InboxFlowMetaSchema(
                    biz_type=source.meta.biz_type,
                    label=source.meta.label,
                    detail_path=source.meta.detail_path,
                    statuses=[
                        InboxStatusOptionSchema(value=value, label=meta.label)
                        for value, meta in source.meta.statuses.items()
                    ],
                )
                for source in BUSINESS_SOURCES
            ],
            kinds=[
                InboxKindOptionSchema(value=kind, label=KIND_LABELS[kind]) for kind in INBOX_KINDS
            ],
        )

    # ------------------------------------------------------------------ #
    # 内部
    # ------------------------------------------------------------------ #
    async def _context(self) -> InboxContext:
        user = self.auth.user
        if user is None or not user.id:
            raise CustomException(msg="未登录", code=RET.UNAUTHORIZED.code)
        role_codes = self._role_codes
        if role_codes is None:
            role_codes = await get_user_role_codes(self.auth, self.db)
        return InboxContext(
            auth=self.auth,
            db=self.db,
            user_id=user.id,
            role_codes=frozenset(role_codes),
        )

    @staticmethod
    def _ensure_kind(kind: str) -> None:
        if kind not in INBOX_KINDS:
            raise CustomException(msg=f"未知的待办分类：{kind}", code=RET.PARAMERR.code)

    async def _selects(self, ctx: InboxContext, kind: str, *, biz_id: int | None) -> list[Select]:
        """业务来源 + 引擎来源的选择集；同一对象由引擎侧排除，不会重复。"""
        selects: list[Select] = []
        for source in (*BUSINESS_SOURCES, ENGINE_SOURCE):
            selects.extend(await source.selects(ctx, kind, biz_id))
        return selects

    async def _find_item(self, ctx: InboxContext, source: Any, biz_id: int) -> InboxItemSchema | None:
        for kind in (KIND_TODO, KIND_DONE, KIND_INITIATED):
            for select_ in await source.selects(ctx, kind, biz_id):
                row = (await self.db.execute(select_.limit(1))).first()
                if row is not None:
                    return self._to_item(row)
        return None

    def _to_item(self, row: Any) -> InboxItemSchema:
        source = get_business_source(row.biz_type)
        if source is not None:
            status_meta = source.meta.statuses.get(row.status)
            label = source.meta.label
            detail_path = source.meta.detail_path
        else:
            status_meta = ENGINE_STATUS_META.get(row.status)
            label = row.biz_type
            detail_path = None
        title = row.title or f"{row.biz_type}#{row.biz_id}"
        return InboxItemSchema(
            key=f"{row.biz_type}:{row.biz_id}:{row.instance_id or ''}",
            biz_type=row.biz_type,
            biz_type_label=label,
            biz_id=row.biz_id,
            instance_id=row.instance_id,
            title=title,
            period_id=row.period_id,
            dept_id=row.dept_id,
            dept_name=row.dept_name,
            status=row.status,
            status_label=(status_meta.label if status_meta else row.status),
            node_label=row.node_label or (status_meta.node if status_meta else None),
            submitter_id=row.submitter_id,
            submitter_name=row.submitter_name,
            submitted_at=row.submitted_at,
            acted_at=row.acted_at,
            round_no=row.round_no or 1,
            total_rounds=row.total_rounds,
            detail_path=detail_path,
        )

    @staticmethod
    def _conditions(union_subq: Any, search: InboxQueryParam) -> list[Any]:
        conditions: list[Any] = []
        if search.flow_type:
            conditions.append(union_subq.c.biz_type == search.flow_type)
        if search.keyword:
            conditions.append(union_subq.c.title.ilike(f"%{search.keyword}%"))
        if search.period_id is not None:
            conditions.append(union_subq.c.period_id == search.period_id)
        if search.dept_id is not None:
            conditions.append(union_subq.c.dept_id == search.dept_id)
        if search.status:
            values = [part.strip() for part in search.status.split(",") if part.strip()]
            conditions.append(union_subq.c.status.in_(values) if values else union_subq.c.status.is_(None))
        if search.start_time is not None:
            conditions.append(union_subq.c.sort_time >= _aware(search.start_time))
        if search.end_time is not None:
            conditions.append(union_subq.c.sort_time <= _aware(search.end_time))
        return conditions

    async def _cc_page(
        self,
        ctx: InboxContext,
        *,
        page_no: int,
        page_size: int,
        search: InboxQueryParam,
    ) -> PageResultSchema[InboxItemSchema]:
        """抄送列表：Outbox 事件按收件人过滤后在内存分页（事件量小且有扫描上限）。"""
        events = await load_cc_events(ctx)
        if not events:
            return PageResultSchema[InboxItemSchema](page_no=page_no, page_size=page_size, total=0, items=[])
        instance_ids = sorted({event.instance_id for event in events})
        instances = {
            row.id: row
            for row in (
                await self.db.execute(
                    select(ApprovalInstanceModel).where(
                        ApprovalInstanceModel.id.in_(instance_ids),
                        ApprovalInstanceModel.is_deleted.is_(False),
                    )
                )
            ).scalars().all()
        }
        items: list[InboxItemSchema] = []
        for event in events:
            instance = instances.get(event.instance_id)
            if instance is None:
                continue
            source = get_business_source(instance.biz_type)
            item = InboxItemSchema(
                key=f"cc:{event.outbox_id}",
                biz_type=instance.biz_type,
                biz_type_label=source.meta.label if source else instance.biz_type,
                biz_id=instance.biz_id,
                instance_id=instance.id,
                title=instance.biz_title or f"{instance.biz_type}#{instance.biz_id}",
                period_id=instance.period_id,
                dept_id=instance.dept_id,
                status=KIND_CC,
                status_label="抄送",
                node_label=event.node_key,
                submitter_id=instance.submitter_id,
                submitted_at=event.created_at or instance.submitted_at,
                round_no=instance.round,
                detail_path=source.meta.detail_path if source else None,
            )
            if self._cc_matches(item, search):
                items.append(item)
        items.sort(key=lambda item: _aware(item.submitted_at) if item.submitted_at else _aware(datetime.min), reverse=True)
        total = len(items)
        page = items[(page_no - 1) * page_size : page_no * page_size]
        await self._decorate(ctx, page)
        return PageResultSchema[InboxItemSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=page,
        )

    @staticmethod
    def _cc_matches(item: InboxItemSchema, search: InboxQueryParam) -> bool:
        if search.flow_type and item.biz_type != search.flow_type:
            return False
        if search.keyword and search.keyword not in (item.title or ""):
            return False
        if search.period_id is not None and item.period_id != search.period_id:
            return False
        if search.dept_id is not None and item.dept_id != search.dept_id:
            return False
        if search.status:
            values = [part.strip() for part in search.status.split(",") if part.strip()]
            if values and KIND_CC not in values:
                return False
        if search.start_time is not None and (
            item.submitted_at is None or _aware(item.submitted_at) < _aware(search.start_time)
        ):
            return False
        if search.end_time is not None and (
            item.submitted_at is None or _aware(item.submitted_at) > _aware(search.end_time)
        ):
            return False
        return True

    async def _decorate(self, ctx: InboxContext, items: list[InboxItemSchema]) -> None:
        """批量回填周期编码/部门名/提交人姓名，避免逐行查询。"""
        if not items:
            return
        period_ids = {item.period_id for item in items if item.period_id}
        dept_ids = {item.dept_id for item in items if item.dept_id and not item.dept_name}
        user_ids = {item.submitter_id for item in items if item.submitter_id and not item.submitter_name}
        period_codes: dict[int, str] = {}
        dept_names: dict[int, str] = {}
        user_names: dict[int, str] = {}
        if period_ids:
            rows = (
                await ctx.db.execute(
                    select(PeriodModel.id, PeriodModel.period_code).where(PeriodModel.id.in_(period_ids))
                )
            ).all()
            period_codes = {row.id: row.period_code for row in rows}
        if dept_ids:
            rows = (
                await ctx.db.execute(select(DeptModel.id, DeptModel.name).where(DeptModel.id.in_(dept_ids)))
            ).all()
            dept_names = {row.id: row.name for row in rows}
        if user_ids:
            rows = (
                await ctx.db.execute(select(UserModel.id, UserModel.name).where(UserModel.id.in_(user_ids)))
            ).all()
            user_names = {row.id: row.name for row in rows}
        for item in items:
            if item.period_id:
                item.period_code = period_codes.get(item.period_id)
            if item.dept_id and not item.dept_name:
                item.dept_name = dept_names.get(item.dept_id)
            if item.submitter_id and not item.submitter_name:
                item.submitter_name = user_names.get(item.submitter_id)


def _aware(value: datetime) -> datetime:
    """SQLite 返回的 naive 时间按 UTC 处理，避免与带时区的查询参数比较报错。"""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


__all__ = ["InboxService"]
