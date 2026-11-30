"""绩效业务 · 战略域服务编排。

数据来源是 P2 ETL 从妙搭迁入的真实四表；本层只做查询组装与写入校验，不造数据。

关键口径（与妙搭一致 / 已修正的缺陷）：
- 战略进度 = 下属一级策略 `overall_progress` 档位映射百分比的平均值，再按阈值反推档位；
  战略风险 = 下属一级策略风险严重度最高者（`summary.service.ts:1108-1150`）。
- 一级策略进度/风险直接取自身字段；二级策略在旧库**没有**进度与风险字段，
  妙搭曾在前端写死 `steady_progress/60%/normal`（G3/G4），这里返回空值由前端显示「未跟踪」。
- 树筛选按展示名称（主将姓名 / 承接部门名）匹配，修复妙搭「前端传姓名、后端比 open_id/UUID」（G2）。
- 季度跟踪列表保留妙搭语义：所有 active 一级策略都出现在列表里，未填报的记录用季度目标兜底；
  数据范围按「负责人本人或承接部门在授权范围内」过滤/放行编辑。
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    PROGRESS_GRADE_PERCENT,
    RISK_SEVERITY_ORDER,
    RISK_STATUS_ALIAS,
    TRACKING_QUARTER_RANK,
)
from app.modules.perf.org.scope import resolve_scope_dept_ids
from app.modules.perf.strategy.model import (
    StrategyL1Model,
    StrategyL1TrackingModel,
    StrategyL2Model,
    StrategyModel,
    StrategySupportModel,
)
from app.modules.perf.strategy.strategy_schema import (
    StrategyL1OutSchema,
    StrategyL2OutSchema,
    StrategyOutSchema,
    StrategyStatsOutSchema,
    StrategySupportOutSchema,
    StrategySupportQueryParam,
    StrategySupportSaveSchema,
    StrategyTrackingOutSchema,
    StrategyTrackingQueryParam,
    StrategyTrackingSaveItemSchema,
    StrategyTrackingSaveSchema,
    StrategyTreeQueryParam,
    TrackingBriefOutSchema,
)
from app.modules.system.dept.model import DeptModel

# 战略进度档位阈值（summary.service.ts:1130-1136，逐字复刻）
PROGRESS_GRADE_THRESHOLDS: tuple[tuple[int, str], ...] = (
    (110, "exceeded"),
    (100, "completed"),
    (85, "final_stage"),
    (60, "steady_progress"),
    (35, "mid_execution"),
    (15, "planning"),
)


def progress_percent(grade: str | None) -> int:
    """进度档位 → 百分比；未知档位按 0 处理（妙搭 `getProgressPercent`）。"""
    if not grade:
        return 0
    return int(PROGRESS_GRADE_PERCENT.get(grade, 0))


def progress_grade_from_percent(percent: float) -> str:
    """平均百分比 → 进度档位（妙搭 `buildStrategyNode` 阈值）。"""
    for threshold, grade in PROGRESS_GRADE_THRESHOLDS:
        if percent >= threshold:
            return grade
    return "not_started"


def normalize_risk_status(risk: str | None) -> str:
    """旧数据里的 ahead/severe_delay/paused 归一为标准 6 档。"""
    if not risk:
        return "normal"
    normalized = RISK_STATUS_ALIAS.get(risk, risk)
    return normalized if normalized in RISK_SEVERITY_ORDER else "normal"


class StrategyService:
    """战略域服务：三级树、统计、季度跟踪、战略支撑度。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    # ==================== 战略树 / 统计 ====================

    async def tree(self, query: StrategyTreeQueryParam) -> list[StrategyOutSchema]:
        """战略三级树。`level` 控制展开层级，筛选参数一律按展示名称匹配。

        战略主题与一级策略是公司级主数据（旧系统同口径，不做部门隔离）；只有季度跟踪
        的编辑范围按「负责人 / 承接部门」收口，见 `tracking_page` / `tracking_save`。
        """
        strategy_stmt = select(StrategyModel).where(
            StrategyModel.is_deleted.is_(False),
            StrategyModel.status == "active",
        )
        if query.strategy_owner:
            strategy_stmt = strategy_stmt.where(StrategyModel.leader_name.ilike(f"%{query.strategy_owner.strip()}%"))
        strategies = (await self.db.scalars(strategy_stmt.order_by(StrategyModel.sort_order.asc(), StrategyModel.id.asc()))).all()
        if not strategies:
            return []

        if query.level == "strategy_only":
            return [self._build_strategy_node(row, [], [], {}) for row in strategies]

        l1_stmt = select(StrategyL1Model).where(
            StrategyL1Model.is_deleted.is_(False),
            StrategyL1Model.status == "active",
            StrategyL1Model.strategy_id.in_([row.id for row in strategies]),
        )
        if query.level1_owner:
            l1_stmt = l1_stmt.where(StrategyL1Model.owner_name.ilike(f"%{query.level1_owner.strip()}%"))
        l1_rows = (await self.db.scalars(l1_stmt.order_by(StrategyL1Model.sort_order.asc(), StrategyL1Model.id.asc()))).all()

        latest_tracking = await self._latest_tracking_map([row.id for row in l1_rows])

        if query.level == "strategy_level1":
            return [
                self._build_strategy_node(
                    row,
                    [item for item in l1_rows if item.strategy_id == row.id],
                    l1_rows,
                    latest_tracking,
                )
                for row in strategies
            ]

        l2_rows: list[StrategyL2Model] = []
        if l1_rows:
            l2_stmt = select(StrategyL2Model).where(
                StrategyL2Model.is_deleted.is_(False),
                StrategyL2Model.status == "active",
                StrategyL2Model.level1_id.in_([row.id for row in l1_rows]),
            )
            if query.dept_name:
                # dept_name 是脏文本（含换行附注），用包含匹配把「PPMO」这类短名也命中
                l2_stmt = l2_stmt.where(StrategyL2Model.dept_name.ilike(f"%{query.dept_name.strip()}%"))
            l2_rows = (await self.db.scalars(l2_stmt.order_by(StrategyL2Model.sort_order.asc(), StrategyL2Model.id.asc()))).all()

        if query.dept_name:
            # 部门筛选后只保留有承接二级策略的一级策略与战略（妙搭同口径）
            visible_l1_ids = {row.level1_id for row in l2_rows}
            visible_strategy_ids = {row.strategy_id for row in l1_rows if row.id in visible_l1_ids}
            l1_rows = [row for row in l1_rows if row.id in visible_l1_ids]
            strategies = [row for row in strategies if row.id in visible_strategy_ids]

        l2_by_l1: dict[int, list[StrategyL2Model]] = defaultdict(list)
        for row in l2_rows:
            l2_by_l1[row.level1_id].append(row)

        return [
            self._build_strategy_node(
                row,
                [item for item in l1_rows if item.strategy_id == row.id],
                l1_rows,
                latest_tracking,
                l2_by_l1=l2_by_l1,
            )
            for row in strategies
        ]

    async def stats(self) -> StrategyStatsOutSchema:
        """统计卡片：三级数量 + 主将去重人数（人员列优先按 ID 去重，未解析的按姓名）。"""
        strategy_count = await self._count(StrategyModel)
        level1_count = await self._count(StrategyL1Model)
        level2_count = await self._count(StrategyL2Model)

        rows = (
            await self.db.execute(
                select(StrategyModel.leader_id, StrategyModel.leader_name)
                .where(StrategyModel.is_deleted.is_(False), StrategyModel.status == "active")
                .union_all(
                    select(StrategyL1Model.owner_id, StrategyL1Model.owner_name).where(
                        StrategyL1Model.is_deleted.is_(False), StrategyL1Model.status == "active"
                    )
                )
            )
        ).all()
        owners: set[str] = set()
        for person_id, person_name in rows:
            if person_id:
                owners.add(f"id:{person_id}")
            elif person_name:
                owners.add(f"name:{person_name}")
        return StrategyStatsOutSchema(
            strategy_count=strategy_count,
            level1_count=level1_count,
            level2_count=level2_count,
            owner_count=len(owners),
        )

    async def _count(self, model: Any) -> int:
        stmt = select(func.count(model.id)).where(model.is_deleted.is_(False), model.status == "active")
        return int(await self.db.scalar(stmt) or 0)

    async def _latest_tracking_map(self, l1_ids: list[int]) -> dict[int, StrategyL1TrackingModel]:
        """取每个一级策略「最新一条」季度跟踪（period 最大，季度按 q1<q2<q3<q4<year）。"""
        if not l1_ids:
            return {}
        stmt = select(StrategyL1TrackingModel).where(
            StrategyL1TrackingModel.is_deleted.is_(False),
            StrategyL1TrackingModel.strategy_l1_id.in_(l1_ids),
        )
        rows = (await self.db.scalars(stmt)).all()
        latest: dict[int, StrategyL1TrackingModel] = {}
        for row in rows:
            current = latest.get(row.strategy_l1_id)
            rank = (row.period, TRACKING_QUARTER_RANK.get(row.quarter, 0))
            if current is None or rank > (current.period, TRACKING_QUARTER_RANK.get(current.quarter, 0)):
                latest[row.strategy_l1_id] = row
        return latest

    def _build_strategy_node(
        self,
        row: StrategyModel,
        l1_rows: list[StrategyL1Model],
        all_l1_rows: list[StrategyL1Model],
        latest_tracking: dict[int, StrategyL1TrackingModel],
        l2_by_l1: dict[int, list[StrategyL2Model]] | None = None,
    ) -> StrategyOutSchema:
        """组装战略节点：进度取下属一级策略平均，风险取最高严重度（妙搭同口径）。"""
        own_l1 = [item for item in all_l1_rows if item.strategy_id == row.id]
        percents = [progress_percent(item.overall_progress) for item in own_l1]
        average = sum(percents) / len(percents) if percents else 0
        risk = "normal"
        highest = RISK_SEVERITY_ORDER[risk]
        for item in own_l1:
            candidate = normalize_risk_status(item.risk_status)
            score = RISK_SEVERITY_ORDER.get(candidate, 1)
            if score > highest:
                risk, highest = candidate, score

        node = StrategyOutSchema.model_validate(row)
        node.progress_percent = int(average + 0.5)  # Math.round 半入，避免 Python 银行家舍入
        node.progress_grade = progress_grade_from_percent(average)
        node.risk_status = risk
        node.children = [
            self._build_l1_node(item, (l2_by_l1 or {}).get(item.id, []), latest_tracking.get(item.id)) for item in l1_rows
        ]
        return node

    def _build_l1_node(
        self,
        row: StrategyL1Model,
        l2_rows: list[StrategyL2Model],
        latest: StrategyL1TrackingModel | None,
    ) -> StrategyL1OutSchema:
        node = StrategyL1OutSchema.model_validate(row)
        node.progress_grade = row.overall_progress or "not_started"
        node.progress_percent = progress_percent(row.overall_progress)
        node.risk_status = normalize_risk_status(row.risk_status)
        if latest is not None:
            node.latest_tracking = TrackingBriefOutSchema(
                period=latest.period,
                quarter=latest.quarter,
                progress_grade=latest.progress_grade,
                progress_percent=latest.progress_percent,
                risk_status=normalize_risk_status(latest.risk_status),
            )
        node.children = [StrategyL2OutSchema.model_validate(item) for item in l2_rows]
        return node

    # ==================== 季度跟踪 ====================

    async def tracking_periods(self) -> list[str]:
        """跟踪表里出现过的周期（真实数据驱动，不硬编码年度）。"""
        stmt = (
            select(StrategyL1TrackingModel.period)
            .where(StrategyL1TrackingModel.is_deleted.is_(False))
            .distinct()
            .order_by(StrategyL1TrackingModel.period.desc())
        )
        return [str(item) for item in (await self.db.scalars(stmt)).all()]

    async def tracking_page(
        self,
        page_no: int,
        page_size: int,
        search: StrategyTrackingQueryParam,
    ) -> PageResultSchema[StrategyTrackingOutSchema]:
        """季度跟踪分页列表：所有 active 一级策略都出现，未填报行用季度目标兜底。"""
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        user_id = self.auth.user.id

        l1_stmt = (
            select(StrategyL1Model, StrategyModel.name)
            .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
            .where(
                StrategyL1Model.is_deleted.is_(False),
                StrategyL1Model.status == "active",
                StrategyModel.is_deleted.is_(False),
            )
            .order_by(StrategyL1Model.sort_order.asc(), StrategyL1Model.id.asc())
        )
        l1_rows = (await self.db.execute(l1_stmt)).all()

        tracking_stmt = select(StrategyL1TrackingModel).where(
            StrategyL1TrackingModel.is_deleted.is_(False),
            StrategyL1TrackingModel.period == search.period,
            StrategyL1TrackingModel.quarter == search.quarter,
        )
        if search.dept_id is not None:
            tracking_stmt = tracking_stmt.where(StrategyL1TrackingModel.dept_id == search.dept_id)
        tracking_map = {
            row.strategy_l1_id: row for row in (await self.db.scalars(tracking_stmt)).all()
        }

        items: list[StrategyTrackingOutSchema] = []
        for l1, strategy_name in l1_rows:
            tracking = tracking_map.get(l1.id)
            if scope is not None:
                is_owner = l1.owner_id == user_id
                in_dept = bool(tracking and tracking.dept_id and tracking.dept_id in scope)
                if not (is_owner or in_dept):
                    continue
            editable = scope is None or l1.owner_id == user_id or bool(
                tracking and tracking.dept_id and tracking.dept_id in scope
            )
            default_target = (
                getattr(l1, f"{search.quarter}_target") if search.quarter in ("q1", "q2", "q3", "q4") else l1.annual_target
            )
            items.append(
                StrategyTrackingOutSchema(
                    id=tracking.id if tracking else None,
                    uuid=tracking.uuid if tracking else None,
                    strategy_l1_id=l1.id,
                    strategy_l1_name=l1.name,
                    strategy_name=strategy_name,
                    strategy_target=l1.annual_target,
                    owner_name=l1.owner_name,
                    dept_id=tracking.dept_id if tracking else None,
                    dept_name=tracking.dept_name if tracking else None,
                    period=search.period,
                    quarter=search.quarter,
                    quarterly_target=tracking.quarterly_target if tracking and tracking.quarterly_target else default_target,
                    quarterly_actual=tracking.quarterly_actual if tracking else None,
                    progress_grade=tracking.progress_grade if tracking else "not_started",
                    progress_percent=tracking.progress_percent if tracking else 0,
                    risk_status=normalize_risk_status(tracking.risk_status) if tracking else "normal",
                    risk_description=tracking.risk_description if tracking else None,
                    milestone_note=tracking.milestone_note if tracking else None,
                    recorded=tracking is not None,
                    editable=editable,
                )
            )

        total = len(items)
        offset = (page_no - 1) * page_size
        return PageResultSchema[StrategyTrackingOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=items[offset : offset + page_size],
        )

    async def tracking_save(self, data: StrategyTrackingSaveSchema) -> int:
        """批量 UPSERT 季度跟踪，逐行校验编辑范围（负责人本人 / 授权部门 / 全局角色）。"""
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        user_id = self.auth.user.id

        l1_ids = {item.strategy_l1_id for item in data.items}
        l1_rows = {
            row.id: row
            for row in (
                await self.db.scalars(
                    select(StrategyL1Model).where(
                        StrategyL1Model.id.in_(l1_ids),
                        StrategyL1Model.is_deleted.is_(False),
                    )
                )
            ).all()
        }
        missing = l1_ids - set(l1_rows)
        if missing:
            raise CustomException(msg=f"一级策略不存在：{sorted(missing)}", code=RET.NOT_FOUND.code)

        dept_ids = {item.dept_id for item in data.items if item.dept_id is not None}
        dept_names = await self._dept_name_map(dept_ids)

        saved = 0
        for item in data.items:
            l1 = l1_rows[item.strategy_l1_id]
            if scope is not None:
                is_owner = l1.owner_id == user_id
                in_dept = bool(item.dept_id and item.dept_id in scope)
                if not (is_owner or in_dept):
                    raise CustomException(msg=f"您只能编辑本人负责或本部门的跟踪记录：{l1.name[:30]}", code=RET.FORBIDDEN.code)
            if item.dept_id is not None and item.dept_id not in dept_names:
                raise CustomException(msg=f"承接部门不存在：{item.dept_id}", code=RET.NOT_FOUND.code)

            tracking = await self._get_tracking_for_update(
                strategy_l1_id=item.strategy_l1_id,
                period=item.period,
                quarter=item.quarter,
            )
            if tracking is None:
                tracking = StrategyL1TrackingModel(
                    strategy_l1_id=item.strategy_l1_id,
                    period=item.period,
                    quarter=item.quarter,
                    created_id=user_id,
                    updated_id=user_id,
                )
                self.db.add(tracking)
            self._apply_tracking_fields(tracking, item, dept_names.get(item.dept_id), user_id)
            saved += 1

        await self.db.flush()
        return saved

    async def _get_tracking_for_update(self, strategy_l1_id: int, period: str, quarter: str) -> StrategyL1TrackingModel | None:
        """按唯一键取记录（含软删行：唯一约束不区分软删，命中后恢复而不是再插一条）。"""
        stmt = select(StrategyL1TrackingModel).where(
            StrategyL1TrackingModel.strategy_l1_id == strategy_l1_id,
            StrategyL1TrackingModel.period == period,
            StrategyL1TrackingModel.quarter == quarter,
        )
        row = (await self.db.scalars(stmt)).first()
        if row is not None and row.is_deleted:
            row.is_deleted = False
            row.deleted_time = None
            row.deleted_id = None
        return row

    @staticmethod
    def _apply_tracking_fields(
        tracking: StrategyL1TrackingModel,
        item: StrategyTrackingSaveItemSchema,
        dept_name: str | None,
        user_id: int | None,
    ) -> None:
        tracking.quarterly_target = item.quarterly_target
        tracking.quarterly_actual = item.quarterly_actual
        tracking.progress_grade = item.progress_grade
        tracking.progress_percent = item.progress_percent
        tracking.risk_status = item.risk_status
        tracking.risk_description = item.risk_description
        tracking.milestone_note = item.milestone_note
        tracking.dept_id = item.dept_id
        tracking.dept_name = dept_name
        tracking.updated_id = user_id

    async def _dept_name_map(self, dept_ids: set[int]) -> dict[int, str]:
        if not dept_ids:
            return {}
        rows = (
            await self.db.execute(
                select(DeptModel.id, DeptModel.name).where(DeptModel.id.in_(dept_ids), DeptModel.is_deleted.is_(False))
            )
        ).all()
        return {row.id: row.name for row in rows}

    # ==================== 战略支撑度（G1） ====================

    async def support_page(
        self,
        page_no: int,
        page_size: int,
        search: StrategySupportQueryParam,
    ) -> PageResultSchema[StrategySupportOutSchema]:
        """战略支撑度分页列表（全公司可见，录入/修改由路由权限控制）。"""
        stmt: Select = select(StrategySupportModel).where(StrategySupportModel.is_deleted.is_(False))
        if search.period:
            stmt = stmt.where(StrategySupportModel.period == search.period)
        if search.dept_id is not None:
            stmt = stmt.where(StrategySupportModel.dept_id == search.dept_id)
        if search.dept_name:
            stmt = stmt.where(StrategySupportModel.dept_name.ilike(f"%{search.dept_name.strip()}%"))

        total = int(await self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
        rows = (
            await self.db.scalars(
                stmt.order_by(StrategySupportModel.period.desc(), StrategySupportModel.dept_id.asc())
                .offset((page_no - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return PageResultSchema[StrategySupportOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[StrategySupportOutSchema.from_model(row) for row in rows],
        )

    async def support_save(self, data: StrategySupportSaveSchema) -> StrategySupportOutSchema:
        """按 `dept_id + period` UPSERT 支撑度；求和与绩效加分由响应实时计算。"""
        dept = await self.db.scalar(
            select(DeptModel).where(DeptModel.id == data.dept_id, DeptModel.is_deleted.is_(False))
        )
        if dept is None:
            raise CustomException(msg="所选部门不存在", code=RET.NOT_FOUND.code)

        stmt = select(StrategySupportModel).where(
            StrategySupportModel.dept_id == data.dept_id,
            StrategySupportModel.period == data.period,
        )
        row = (await self.db.scalars(stmt)).first()
        if row is None:
            row = StrategySupportModel(dept_id=data.dept_id, period=data.period, created_id=self.auth.user.id)
            self.db.add(row)
        elif row.is_deleted:
            row.is_deleted = False
            row.deleted_time = None
            row.deleted_id = None

        row.dept_name = dept.name
        for field in (
            "delivery_quality",
            "delivery_timeliness",
            "collaboration_smoothness",
            "business_contract_cooperation",
            "project_score_bonus",
            "strategy_alignment_bonus",
            "non_self_strategy_bonus",
        ):
            setattr(row, field, Decimal(str(getattr(data, field))).quantize(Decimal("0.01")))
        row.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(row)
        return StrategySupportOutSchema.from_model(row)


__all__ = ["StrategyService"]
