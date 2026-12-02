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
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import Select, and_, delete, func, or_, select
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
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import resolve_scope_dept_ids
from app.modules.perf.strategy.model import (
    StrategyL1Model,
    StrategyL1TrackingModel,
    StrategyL2DeptModel,
    StrategyL2Model,
    StrategyModel,
    StrategySupportModel,
)
from app.modules.perf.strategy.strategy_schema import (
    DEPT_RELATION_CONTRACT,
    DEPT_RELATION_HOST,
    DashboardNodeLevel,
    DashboardState,
    StrategyContractOptionSchema,
    StrategyCreateSchema,
    StrategyDashboardDetail,
    StrategyDashboardOptions,
    StrategyDashboardOut,
    StrategyDashboardQuery,
    StrategyDashboardRow,
    StrategyDashboardTheme,
    StrategyDashboardTrend,
    StrategyDeptOptionSchema,
    StrategyDeptRefSchema,
    StrategyL1CreateSchema,
    StrategyL1OutSchema,
    StrategyL1UpdateSchema,
    StrategyL2CreateSchema,
    StrategyL2OutSchema,
    StrategyL2UpdateSchema,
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
    StrategyUpdateSchema,
    TrackedQuarter,
    TrackingBriefOutSchema,
)
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

# 战略进度档位阈值（summary.service.ts:1130-1136，逐字复刻）
DASHBOARD_QUARTERS: tuple[TrackedQuarter, ...] = ("q1", "q2", "q3", "q4")
DASHBOARD_COMPLETE_GRADES = ("completed", "exceeded")
DASHBOARD_RISK_STATES = ("attention", "warning", "risk")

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
            return [self._build_strategy_node(row, [], {}) for row in strategies]

        l1_stmt = select(StrategyL1Model).where(
            StrategyL1Model.is_deleted.is_(False),
            StrategyL1Model.status == "active",
            StrategyL1Model.strategy_id.in_([row.id for row in strategies]),
        )
        if query.level1_owner:
            l1_stmt = l1_stmt.where(StrategyL1Model.owner_name.ilike(f"%{query.level1_owner.strip()}%"))
        l1_rows = (await self.db.scalars(l1_stmt.order_by(StrategyL1Model.sort_order.asc(), StrategyL1Model.id.asc()))).all()

        latest_tracking = await self._latest_tracking_map([row.id for row in l1_rows])

        l1_by_strategy: dict[int, list[StrategyL1Model]] = defaultdict(list)
        for row in l1_rows:
            l1_by_strategy[row.strategy_id].append(row)

        if query.level == "strategy_level1":
            return [
                self._build_strategy_node(row, l1_by_strategy.get(row.id, []), latest_tracking)
                for row in strategies
            ]

        l2_rows: list[StrategyL2Model] = []
        if l1_rows:
            l2_stmt = select(StrategyL2Model).where(
                StrategyL2Model.level1_id.in_([row.id for row in l1_rows]),
                *self._active_l2_filters(query),
            )
            l2_rows = (await self.db.scalars(l2_stmt.order_by(StrategyL2Model.sort_order.asc(), StrategyL2Model.id.asc()))).all()

        if query.dept_name:
            # 部门筛选后只保留有承接二级策略的一级策略与战略（妙搭同口径）
            visible_l1_ids = {row.level1_id for row in l2_rows}
            visible_strategy_ids = {row.strategy_id for row in l1_rows if row.id in visible_l1_ids}
            l1_rows = [row for row in l1_rows if row.id in visible_l1_ids]
            strategies = [row for row in strategies if row.id in visible_strategy_ids]
            l1_by_strategy = defaultdict(list)
            for row in l1_rows:
                l1_by_strategy[row.strategy_id].append(row)

        l2_by_l1: dict[int, list[StrategyL2Model]] = defaultdict(list)
        for row in l2_rows:
            l2_by_l1[row.level1_id].append(row)
        dept_map = await self._l2_dept_map([row.id for row in l2_rows])

        return [
            self._build_strategy_node(
                row,
                l1_by_strategy.get(row.id, []),
                latest_tracking,
                l2_by_l1=l2_by_l1,
                dept_map=dept_map,
            )
            for row in strategies
        ]

    async def dashboard(self, query: StrategyDashboardQuery) -> StrategyDashboardOut:
        """总览只查询计数所需字段与根节点，执行状态筛选只作用于明细树。"""
        period, quarter, periods = await self._dashboard_period(query)
        themes = (await self.db.execute(
            select(StrategyModel.id, StrategyModel.name, StrategyModel.leader_id, StrategyModel.leader_name)
            .where(*self._dashboard_theme_filters(query))
            .order_by(StrategyModel.sort_order, StrategyModel.id)
        )).all()
        strategies = (await self.db.execute(self._dashboard_l1(query, period, quarter))).all()
        by_theme = defaultdict(list)
        states: dict[DashboardState, int] = {}
        owners = set()
        for row in strategies:
            by_theme[row.strategy_id].append(row)
            state = self._dashboard_state(row.tracking_id, row.risk_status)
            states[state] = states.get(state, 0) + 1
            if row.owner_id or row.owner_name:
                owners.add((row.owner_id, None if row.owner_id else row.owner_name))

        roots, theme_totals = [], []
        for theme in themes:
            children = by_theme[theme.id]
            if not children and (query.level1_owner or query.dept_name):
                continue
            if theme.leader_id or theme.leader_name:
                owners.add((theme.leader_id, None if theme.leader_id else theme.leader_name))
            theme_totals.append(StrategyDashboardTheme(
                id=theme.id, name=theme.name, total=len(children),
                reported=sum(row.tracking_id is not None for row in children),
                completed=sum(row.progress_grade in DASHBOARD_COMPLETE_GRADES for row in children),
            ))
            visible_count = sum(self._dashboard_matches(row, query.state) for row in children)
            if visible_count or query.state is None:
                roots.append(StrategyDashboardRow(
                    id=theme.id, level="theme", name=theme.name, owner_name=theme.leader_name,
                    child_count=visible_count,
                ))

        return StrategyDashboardOut(
            period=period, quarter=quarter,
            stats=StrategyStatsOutSchema(
                strategy_count=len(theme_totals), level1_count=len(strategies),
                level2_count=sum(row.child_count for row in strategies), owner_count=len(owners),
            ),
            states=states,
            unassigned=sum(not (row.owner_id or row.owner_name) for row in strategies),
            themes=theme_totals,
            trend=await self._dashboard_trend(period, [row.id for row in strategies]),
            roots=roots,
            options=await self._dashboard_options(periods) if query.include_options else None,
        )

    async def dashboard_children(
        self, query: StrategyDashboardQuery, level: DashboardNodeLevel, id: int
    ) -> list[StrategyDashboardRow]:
        if level == "l2" or query.level == "strategy_only" or (level == "l1" and query.level != "full"):
            return []
        period, quarter, _ = await self._dashboard_period(query)
        stmt = self._dashboard_l1(query, period, quarter, include_summary=level == "theme")
        if level == "theme":
            rows = (await self.db.execute(stmt.where(StrategyL1Model.strategy_id == id))).all()
            return [
                StrategyDashboardRow(
                    id=row.id, level="l1", name=row.name, owner_name=row.owner_name,
                    dept_name=row.dept_name, child_count=row.child_count,
                    state=self._dashboard_state(row.tracking_id, row.risk_status),
                    progress_percent=row.progress_percent,
                    summary=row.quarterly_actual,
                )
                for row in rows if self._dashboard_matches(row, query.state)
            ]

        parent = (await self.db.execute(stmt.where(StrategyL1Model.id == id))).one_or_none()
        if parent is None or not self._dashboard_matches(parent, query.state):
            return []
        rows = (await self.db.execute(
            select(StrategyL2Model.id, StrategyL2Model.name, StrategyL2Model.dept_name)
            .where(StrategyL2Model.level1_id == id, *self._active_l2_filters(query))
            .order_by(StrategyL2Model.sort_order, StrategyL2Model.id)
        )).all()
        dept_map = await self._l2_dept_map([row.id for row in rows])
        return [
            StrategyDashboardRow(
                id=row.id, level="l2", name=row.name,
                dept_name="、".join(
                    ref.dept_name for ref in dept_map.get(row.id, []) if ref.relation == DEPT_RELATION_HOST
                ) or row.dept_name,
            )
            for row in rows
        ]

    async def dashboard_detail(
        self, query: StrategyDashboardQuery, level: DashboardNodeLevel, id: int
    ) -> StrategyDashboardDetail:
        if level == "theme":
            theme = await self._get_strategy_or_404(id)
            return StrategyDashboardDetail(
                id=id, level=level, name=theme.name, owner_name=theme.leader_name, summary=theme.overview,
            )
        period, quarter, _ = await self._dashboard_period(query)
        target_name = f"{quarter}_target" if quarter != "year" else "annual_target"
        if level == "l2":
            row = await self._get_l2_or_404(id)
            dept_refs = (await self._l2_dept_map([id])).get(id, [])
            host_names = [dept.dept_name for dept in dept_refs if dept.relation == DEPT_RELATION_HOST]
            return StrategyDashboardDetail(
                id=id, level=level, name=row.name, annual_target=row.annual_target,
                quarterly_target=getattr(row, target_name), dept_name="、".join(host_names) or row.dept_name,
                measurement_dimension=row.measurement_dimension,
            )

        row = await self._get_l1_or_404(id)
        tracking = await self.db.scalar(select(StrategyL1TrackingModel).where(
            StrategyL1TrackingModel.strategy_l1_id == id,
            StrategyL1TrackingModel.period == period,
            StrategyL1TrackingModel.quarter == quarter,
            StrategyL1TrackingModel.is_deleted.is_(False),
        ))
        return StrategyDashboardDetail(
            id=id, level=level, name=row.name, owner_name=row.owner_name, annual_target=row.annual_target,
            state=self._dashboard_state(tracking.id, tracking.risk_status) if tracking else "not_reported",
            progress_percent=tracking.progress_percent if tracking else None,
            progress_grade=tracking.progress_grade if tracking else None,
            dept_name=tracking.dept_name if tracking else None,
            quarterly_target=(tracking.quarterly_target if tracking else None) or getattr(row, target_name),
            quarterly_actual=tracking.quarterly_actual if tracking else None,
            risk_description=tracking.risk_description if tracking else None,
            milestone_note=tracking.milestone_note if tracking else None,
        )

    async def _dashboard_period(self, query: StrategyDashboardQuery) -> tuple[str | None, TrackedQuarter, list[str]]:
        if query.period and query.quarter and not query.include_options:
            return query.period, query.quarter, []
        tracking = StrategyL1TrackingModel
        stmt = select(tracking.period, tracking.quarter).where(tracking.is_deleted.is_(False)).distinct()
        if query.period and not query.include_options:
            stmt = stmt.where(tracking.period == query.period)
        rows = (await self.db.execute(stmt.order_by(tracking.period.desc()))).all()
        periods = list(dict.fromkeys(row.period for row in rows))
        period = query.period or next(iter(periods), None)
        quarters = {row.quarter for row in rows if row.period == period}
        quarter = query.quarter or next(
            (item for item in reversed(DASHBOARD_QUARTERS) if item in quarters),
            "year" if "year" in quarters else "q1",
        )
        return period, quarter, periods

    @staticmethod
    def _dashboard_theme_filters(query: StrategyDashboardQuery):
        filters = [StrategyModel.is_deleted.is_(False), StrategyModel.status == "active"]
        if query.strategy_owner:
            filters.append(StrategyModel.leader_name.ilike(f"%{query.strategy_owner.strip()}%"))
        return filters

    @staticmethod
    def _active_l2_filters(query: StrategyTreeQueryParam):
        filters = [StrategyL2Model.is_deleted.is_(False), StrategyL2Model.status == "active"]
        if query.dept_name:
            keyword = f"%{query.dept_name.strip()}%"
            mapped_ids = (
                select(StrategyL2DeptModel.strategy_l2_id)
                .join(DeptModel, DeptModel.id == StrategyL2DeptModel.dept_id)
                .where(StrategyL2DeptModel.is_deleted.is_(False), DeptModel.name.ilike(keyword))
            )
            filters.append(or_(StrategyL2Model.dept_name.ilike(keyword), StrategyL2Model.id.in_(mapped_ids)))
        return filters

    def _dashboard_l1(self, query: StrategyDashboardQuery, period: str | None, quarter: str, *, include_summary=False):
        l1, tracking = StrategyL1Model, StrategyL1TrackingModel
        counts = (
            select(StrategyL2Model.level1_id, func.count().label("size"))
            .where(*self._active_l2_filters(query))
            .group_by(StrategyL2Model.level1_id)
            .subquery()
        )
        stmt = (
            select(
                l1.id, l1.strategy_id, l1.name, l1.owner_id, l1.owner_name,
                tracking.id.label("tracking_id"), tracking.risk_status, tracking.progress_percent,
                tracking.progress_grade, tracking.dept_name,
                func.coalesce(counts.c.size, 0).label("child_count"),
            )
            .join(StrategyModel, StrategyModel.id == l1.strategy_id)
            .outerjoin(counts, counts.c.level1_id == l1.id)
            .outerjoin(tracking, and_(
                tracking.strategy_l1_id == l1.id, tracking.period == period,
                tracking.quarter == quarter, tracking.is_deleted.is_(False),
            ))
            .where(l1.is_deleted.is_(False), l1.status == "active", *self._dashboard_theme_filters(query))
            .order_by(l1.sort_order, l1.id)
        )
        if query.level1_owner:
            stmt = stmt.where(l1.owner_name.ilike(f"%{query.level1_owner.strip()}%"))
        if query.dept_name:
            stmt = stmt.where(counts.c.size.is_not(None))
        if include_summary:
            stmt = stmt.add_columns(func.substr(tracking.quarterly_actual, 1, 240).label("quarterly_actual"))
        return stmt

    @staticmethod
    def _dashboard_state(tracking_id: int | None, risk_status: str | None) -> DashboardState:
        if tracking_id is None:
            return "not_reported"
        return cast(DashboardState, normalize_risk_status(risk_status))

    def _dashboard_matches(self, row, state: str | None) -> bool:
        if state is None:
            return True
        if state == "no_owner":
            return not (row.owner_id or row.owner_name)
        actual = self._dashboard_state(row.tracking_id, row.risk_status)
        return actual in DASHBOARD_RISK_STATES if state == "at_risk" else actual == state

    async def _dashboard_trend(self, period: str | None, l1_ids: list[int]) -> list[StrategyDashboardTrend]:
        tracking = StrategyL1TrackingModel
        points = {quarter: StrategyDashboardTrend(quarter=quarter) for quarter in DASHBOARD_QUARTERS}
        if period and l1_ids:
            rows = (await self.db.execute(
                select(
                    tracking.quarter, func.count(),
                    func.count().filter(tracking.progress_grade.in_(DASHBOARD_COMPLETE_GRADES)),
                )
                .where(
                    tracking.is_deleted.is_(False), tracking.period == period,
                    tracking.quarter.in_(DASHBOARD_QUARTERS), tracking.strategy_l1_id.in_(l1_ids),
                )
                .group_by(tracking.quarter)
            )).all()
            for quarter, reported, completed in rows:
                points[quarter].reported = reported
                points[quarter].completed = completed
        return list(points.values())

    async def _dashboard_options(self, periods: list[str]) -> StrategyDashboardOptions:
        def names(model, column):
            return select(column).where(
                model.is_deleted.is_(False), model.status == "active", column.is_not(None), column != "",
            )

        leaders = await self.db.scalars(names(StrategyModel, StrategyModel.leader_name).distinct().order_by(StrategyModel.leader_name))
        owners = await self.db.scalars(names(StrategyL1Model, StrategyL1Model.owner_name).distinct().order_by(StrategyL1Model.owner_name))
        dept_names = names(StrategyL2Model, StrategyL2Model.dept_name).union(
            select(DeptModel.name)
            .join(StrategyL2DeptModel, StrategyL2DeptModel.dept_id == DeptModel.id)
            .join(StrategyL2Model, StrategyL2Model.id == StrategyL2DeptModel.strategy_l2_id)
            .where(StrategyL2DeptModel.is_deleted.is_(False), *self._active_l2_filters(StrategyDashboardQuery()))
        )
        depts = await self.db.scalars(dept_names.order_by(dept_names.selected_columns[0]))
        return StrategyDashboardOptions(periods=periods, strategy_owners=list(leaders), level1_owners=list(owners), depts=list(depts))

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
        own_l1: list[StrategyL1Model],
        latest_tracking: dict[int, StrategyL1TrackingModel],
        l2_by_l1: dict[int, list[StrategyL2Model]] | None = None,
        dept_map: dict[int, list[StrategyDeptRefSchema]] | None = None,
    ) -> StrategyOutSchema:
        """组装战略节点：进度取下属一级策略平均，风险取最高严重度（妙搭同口径）。"""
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
            self._build_l1_node(item, (l2_by_l1 or {}).get(item.id, []), latest_tracking.get(item.id), dept_map)
            for item in own_l1
        ]
        return node

    def _build_l1_node(
        self,
        row: StrategyL1Model,
        l2_rows: list[StrategyL2Model],
        latest: StrategyL1TrackingModel | None,
        dept_map: dict[int, list[StrategyDeptRefSchema]] | None = None,
    ) -> StrategyL1OutSchema:
        node = self._l1_out(row)
        if latest is not None:
            node.latest_tracking = TrackingBriefOutSchema(
                period=latest.period,
                quarter=latest.quarter,
                progress_grade=latest.progress_grade,
                progress_percent=latest.progress_percent,
                risk_status=normalize_risk_status(latest.risk_status),
            )
        children: list[StrategyL2OutSchema] = []
        for item in l2_rows:
            child = StrategyL2OutSchema.model_validate(item)
            child.depts = (dept_map or {}).get(item.id, [])
            children.append(child)
        node.children = children
        return node

    async def _l2_dept_map(self, l2_ids: list[int]) -> dict[int, list[StrategyDeptRefSchema]]:
        """批量取二级策略 → 承接部门，避免树接口按节点逐条查询。"""
        if not l2_ids:
            return {}
        rows = (
            await self.db.execute(
                select(StrategyL2DeptModel.strategy_l2_id, StrategyL2DeptModel.dept_id, DeptModel.name, StrategyL2DeptModel.relation)
                .join(DeptModel, DeptModel.id == StrategyL2DeptModel.dept_id)
                .where(
                    StrategyL2DeptModel.is_deleted.is_(False),
                    StrategyL2DeptModel.strategy_l2_id.in_(l2_ids),
                )
                .order_by(StrategyL2DeptModel.strategy_l2_id, StrategyL2DeptModel.relation, DeptModel.id)
            )
        ).all()
        result: dict[int, list[StrategyDeptRefSchema]] = {}
        for l2_id, dept_id, dept_name, relation in rows:
            result.setdefault(l2_id, []).append(
                StrategyDeptRefSchema(dept_id=dept_id, dept_name=dept_name, relation=relation)
            )
        return result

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
        """季度跟踪分页列表：所有 active 一级策略都出现，未填报行用季度目标兜底。

        分页与数据范围过滤全部下推到 SQL，避免先全量装载再在内存切片。
        """
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        user_id = self.auth.user.id

        join_conditions = (
            StrategyL1TrackingModel.strategy_l1_id == StrategyL1Model.id,
            StrategyL1TrackingModel.period == search.period,
            StrategyL1TrackingModel.quarter == search.quarter,
            StrategyL1TrackingModel.is_deleted.is_(False),
        )
        conditions = [
            StrategyL1Model.is_deleted.is_(False),
            StrategyL1Model.status == "active",
            StrategyModel.is_deleted.is_(False),
        ]
        if search.dept_id is not None:
            conditions.append(StrategyL1TrackingModel.dept_id == search.dept_id)
        if scope is not None:
            # 与旧口径一致：本人负责的一级策略，或跟踪记录落在授权部门内才可见
            conditions.append(
                or_(StrategyL1Model.owner_id == user_id, StrategyL1TrackingModel.dept_id.in_(scope))
            )

        base_stmt = (
            select(StrategyL1Model.id)
            .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
            .outerjoin(StrategyL1TrackingModel, and_(*join_conditions))
            .where(*conditions)
        )
        total = int(await self.db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0)
        offset = (page_no - 1) * page_size
        if total == 0:
            return PageResultSchema[StrategyTrackingOutSchema](
                page_no=page_no, page_size=page_size, total=0, has_next=False, items=[]
            )

        rows = (
            await self.db.execute(
                select(StrategyL1Model, StrategyModel.name, StrategyL1TrackingModel)
                .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
                .outerjoin(StrategyL1TrackingModel, and_(*join_conditions))
                .where(*conditions)
                .order_by(StrategyL1Model.sort_order.asc(), StrategyL1Model.id.asc())
                .offset(offset)
                .limit(page_size)
            )
        ).all()

        items: list[StrategyTrackingOutSchema] = []
        for l1, strategy_name, tracking in rows:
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

        return PageResultSchema[StrategyTrackingOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=items,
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

        # 一次性取出所有待写记录的现有行（含软删行：唯一约束不区分软删，命中后恢复而不是再插一条），
        # 避免逐行查询造成 N+1。
        existing_rows = (
            await self.db.scalars(
                select(StrategyL1TrackingModel).where(
                    StrategyL1TrackingModel.strategy_l1_id.in_(l1_ids),
                    StrategyL1TrackingModel.period.in_({item.period for item in data.items}),
                    StrategyL1TrackingModel.quarter.in_({item.quarter for item in data.items}),
                )
            )
        ).all()
        tracking_map = {
            (row.strategy_l1_id, row.period, row.quarter): row for row in existing_rows
        }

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

            tracking = tracking_map.get((item.strategy_l1_id, item.period, item.quarter))
            if tracking is None:
                tracking = StrategyL1TrackingModel(
                    strategy_l1_id=item.strategy_l1_id,
                    period=item.period,
                    quarter=item.quarter,
                    created_id=user_id,
                    updated_id=user_id,
                )
                self.db.add(tracking)
                tracking_map[(item.strategy_l1_id, item.period, item.quarter)] = tracking
            elif tracking.is_deleted:
                tracking.is_deleted = False
                tracking.deleted_time = None
                tracking.deleted_id = None
            self._apply_tracking_fields(tracking, item, dept_names.get(item.dept_id), user_id)
            saved += 1

        await self.db.flush()
        return saved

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
                select(DeptModel.id, DeptModel.name)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(
                    DeptModel.id.in_(dept_ids),
                    DeptModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).all()
        return {row.id: row.name for row in rows}

    # ==================== 战略三表维护（战略管理角色） ====================

    async def dept_options(self) -> list[StrategyDeptOptionSchema]:
        """承接部门下拉：一级考核部门（`D-*` 且启用）。"""
        rows = (
            await self.db.execute(
                select(DeptModel.id, DeptModel.name)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(
                    DeptModel.is_deleted.is_(False),  # noqa: E712
                    DeptModel.status == 0,
                )
                .order_by(DeptModel.id)
            )
        ).all()
        return [StrategyDeptOptionSchema(value=dept_id, label=name) for dept_id, name in rows]

    async def contract_options(self, dept_id: int) -> list[StrategyContractOptionSchema]:
        """合约模块的稳定引用契约：返回该部门可承接的二级策略（`uuid` + `version`）。

        新数据按承接部门表（`contract` 关系）匹配；旧数据 `dept_id`/`dept_name` 仍兜底，
        保证迁移数据在补录前不丢承接关系。
        """
        dept = await self._get_dept_or_404(dept_id)
        scope = await resolve_scope_dept_ids(self.auth, self.db)
        if scope is not None and dept.id not in scope:
            raise CustomException(msg="无权查看该部门的战略承接", code=RET.FORBIDDEN.code)

        mapped_ids = select(StrategyL2DeptModel.strategy_l2_id).where(
            StrategyL2DeptModel.is_deleted.is_(False),
            StrategyL2DeptModel.relation == DEPT_RELATION_CONTRACT,
            StrategyL2DeptModel.dept_id == dept.id,
        )
        rows = (
            await self.db.execute(
                select(StrategyL2Model, StrategyL1Model.name)
                .join(StrategyL1Model, StrategyL1Model.id == StrategyL2Model.level1_id)
                .where(
                    StrategyL2Model.is_deleted.is_(False),
                    StrategyL2Model.status == "active",
                    or_(
                        StrategyL2Model.id.in_(mapped_ids),
                        StrategyL2Model.dept_id == dept.id,
                        StrategyL2Model.dept_name == dept.name,
                    ),
                )
                .order_by(StrategyL2Model.sort_order.asc(), StrategyL2Model.id.asc())
            )
        ).all()
        dept_map = await self._l2_dept_map([row.id for row, _ in rows])
        return [
            StrategyContractOptionSchema(
                id=row.id,
                uuid=row.uuid,
                name=row.name,
                level1_id=row.level1_id,
                level1_name=level1_name or "",
                annual_target=row.annual_target,
                measurement_dimension=row.measurement_dimension,
                version=row.version,
                dept_names=[
                    ref.dept_name
                    for ref in dept_map.get(row.id, [])
                    if ref.relation == DEPT_RELATION_CONTRACT
                ],
            )
            for row, level1_name in rows
        ]

    async def create_strategy(self, data: StrategyCreateSchema) -> StrategyOutSchema:
        leader_name = await self._user_name_or_404(data.leader_id)
        row = StrategyModel(
            name=data.name,
            theme=data.theme,
            overview=data.overview,
            leader_id=data.leader_id,
            leader_name=leader_name,
            sort_order=data.sort_order,
            status=data.status,
            created_id=self.auth.user.id,
            updated_id=self.auth.user.id,
        )
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        return StrategyOutSchema.model_validate(row)

    async def update_strategy(self, id: int, data: StrategyUpdateSchema) -> StrategyOutSchema:
        row = await self._get_strategy_or_404(id)
        payload = data.model_dump(exclude_unset=True)
        if "leader_id" in payload:
            row.leader_name = await self._user_name_or_404(payload["leader_id"])
        for field in ("name", "theme", "overview", "leader_id", "sort_order", "status"):
            if field in payload:
                setattr(row, field, payload[field])
        row.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(row)
        return StrategyOutSchema.model_validate(row)

    async def delete_strategy(self, id: int) -> None:
        row = await self._get_strategy_or_404(id)
        children = await self.db.scalar(
            select(func.count(StrategyL1Model.id)).where(
                StrategyL1Model.strategy_id == row.id,
                StrategyL1Model.is_deleted.is_(False),
            )
        )
        if children:
            raise CustomException(msg="该战略下仍有一级策略，请先删除下级", code=RET.CONFLICT.code)
        self._soft_delete(row)
        await self.db.flush()

    async def create_l1(self, data: StrategyL1CreateSchema) -> StrategyL1OutSchema:
        await self._get_strategy_or_404(data.strategy_id)
        owner_name = await self._user_name_or_404(data.owner_id)
        leader_name = await self._user_name_or_404(data.leader_id)
        row = StrategyL1Model(
            **data.model_dump(exclude={"owner_id", "leader_id"}),
            owner_id=data.owner_id,
            owner_name=owner_name,
            leader_id=data.leader_id,
            leader_name=leader_name,
            created_id=self.auth.user.id,
            updated_id=self.auth.user.id,
        )
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        return self._l1_out(row)

    async def update_l1(self, id: int, data: StrategyL1UpdateSchema) -> StrategyL1OutSchema:
        row = await self._get_l1_or_404(id)
        payload = data.model_dump(exclude_unset=True)
        if "strategy_id" in payload:
            await self._get_strategy_or_404(payload["strategy_id"])
        if "owner_id" in payload:
            row.owner_name = await self._user_name_or_404(payload["owner_id"])
        if "leader_id" in payload:
            row.leader_name = await self._user_name_or_404(payload["leader_id"])
        for field in (
            "strategy_id",
            "name",
            "annual_target",
            "q1_target",
            "q2_target",
            "q3_target",
            "q4_target",
            "q1_progress_desc",
            "q2_progress_desc",
            "q3_progress_desc",
            "q4_progress_desc",
            "overall_progress",
            "risk_status",
            "owner_id",
            "leader_id",
            "sort_order",
            "status",
        ):
            if field in payload:
                setattr(row, field, payload[field])
        row.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(row)
        return self._l1_out(row)

    async def delete_l1(self, id: int) -> None:
        row = await self._get_l1_or_404(id)
        children = await self.db.scalar(
            select(func.count(StrategyL2Model.id)).where(
                StrategyL2Model.level1_id == row.id,
                StrategyL2Model.is_deleted.is_(False),
            )
        )
        if children:
            raise CustomException(msg="该一级策略下仍有二级策略，请先删除下级", code=RET.CONFLICT.code)
        self._soft_delete(row)
        await self.db.flush()

    async def create_l2(self, data: StrategyL2CreateSchema) -> StrategyL2OutSchema:
        await self._get_l1_or_404(data.level1_id)
        row = StrategyL2Model(
            **data.model_dump(exclude={"host_dept_ids", "contract_dept_ids"}),
            created_id=self.auth.user.id,
            updated_id=self.auth.user.id,
        )
        self.db.add(row)
        await self.db.flush()
        await self._sync_l2_depts(row, data.host_dept_ids, data.contract_dept_ids)
        await self.db.flush()
        await self.db.refresh(row)
        return await self._l2_out(row)

    async def update_l2(self, id: int, data: StrategyL2UpdateSchema) -> StrategyL2OutSchema:
        row = await self._get_l2_or_404(id)
        payload = data.model_dump(exclude_unset=True)
        if "level1_id" in payload:
            await self._get_l1_or_404(payload["level1_id"])
        for field in (
            "level1_id",
            "name",
            "annual_target",
            "q1_target",
            "q2_target",
            "q3_target",
            "q4_target",
            "measurement_dimension",
            "sort_order",
            "status",
        ):
            if field in payload:
                setattr(row, field, payload[field])
        if "host_dept_ids" in payload or "contract_dept_ids" in payload:
            current = await self._l2_dept_ids(row.id)
            host_ids = payload["host_dept_ids"] if "host_dept_ids" in payload else current[DEPT_RELATION_HOST]
            contract_ids = (
                payload["contract_dept_ids"] if "contract_dept_ids" in payload else current[DEPT_RELATION_CONTRACT]
            )
            await self._sync_l2_depts(row, host_ids, contract_ids)
        if payload:
            row.version += 1
        row.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(row)
        return await self._l2_out(row)

    async def delete_l2(self, id: int) -> None:
        row = await self._get_l2_or_404(id)
        self._soft_delete(row)
        await self.db.flush()

    def _soft_delete(self, row: Any) -> None:
        row.is_deleted = True
        row.deleted_time = datetime.now(UTC)
        row.deleted_id = self.auth.user.id

    @staticmethod
    def _l1_out(row: StrategyL1Model) -> StrategyL1OutSchema:
        out = StrategyL1OutSchema.model_validate(row)
        out.progress_grade = row.overall_progress or "not_started"
        out.progress_percent = progress_percent(row.overall_progress)
        out.risk_status = normalize_risk_status(row.risk_status)
        return out

    async def _l2_out(self, row: StrategyL2Model) -> StrategyL2OutSchema:
        out = StrategyL2OutSchema.model_validate(row)
        out.depts = (await self._l2_dept_map([row.id])).get(row.id, [])
        return out

    async def _l2_dept_ids(self, l2_id: int) -> dict[str, list[int]]:
        rows = (
            await self.db.execute(
                select(StrategyL2DeptModel.relation, StrategyL2DeptModel.dept_id).where(
                    StrategyL2DeptModel.strategy_l2_id == l2_id,
                    StrategyL2DeptModel.is_deleted.is_(False),
                )
            )
        ).all()
        result: dict[str, list[int]] = {DEPT_RELATION_HOST: [], DEPT_RELATION_CONTRACT: []}
        for relation, dept_id in rows:
            result.setdefault(relation, []).append(dept_id)
        return result

    async def _sync_l2_depts(
        self,
        row: StrategyL2Model,
        host_ids: list[int] | None,
        contract_ids: list[int] | None,
    ) -> None:
        """全量替换承接部门，并把「主承接部门」同步到 `dept_id`/`dept_name`（合约模块兼容列）。"""
        host = sorted({int(item) for item in (host_ids or [])})
        contract = sorted({int(item) for item in (contract_ids or [])})
        all_ids = sorted(set(host) | set(contract))
        name_map = await self._dept_name_map(set(all_ids)) if all_ids else {}
        missing = [dept_id for dept_id in all_ids if dept_id not in name_map]
        if missing:
            raise CustomException(msg=f"承接部门不存在：{missing}", code=RET.NOT_FOUND.code)

        await self.db.execute(delete(StrategyL2DeptModel).where(StrategyL2DeptModel.strategy_l2_id == row.id))
        for relation, ids in ((DEPT_RELATION_HOST, host), (DEPT_RELATION_CONTRACT, contract)):
            for dept_id in ids:
                self.db.add(StrategyL2DeptModel(strategy_l2_id=row.id, dept_id=dept_id, relation=relation))

        primary = (host or contract or [None])[0]
        row.dept_id = primary
        row.dept_name = name_map.get(primary) if primary else None

    async def _get_strategy_or_404(self, id: int) -> StrategyModel:
        row = await self.db.scalar(
            select(StrategyModel).where(StrategyModel.id == id, StrategyModel.is_deleted.is_(False))
        )
        if row is None:
            raise CustomException(msg="战略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_l1_or_404(self, id: int) -> StrategyL1Model:
        row = await self.db.scalar(
            select(StrategyL1Model).where(
                StrategyL1Model.id == id, StrategyL1Model.is_deleted.is_(False)
            )
        )
        if row is None:
            raise CustomException(msg="一级策略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_l2_or_404(self, id: int) -> StrategyL2Model:
        row = await self.db.scalar(
            select(StrategyL2Model).where(
                StrategyL2Model.id == id, StrategyL2Model.is_deleted.is_(False)
            )
        )
        if row is None:
            raise CustomException(msg="二级策略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_dept_or_404(self, id: int) -> DeptModel:
        row = await self.db.scalar(
            select(DeptModel).where(DeptModel.id == id, DeptModel.is_deleted.is_(False))
        )
        if row is None:
            raise CustomException(msg="部门不存在", code=RET.NOT_FOUND.code)
        return row

    async def _user_name_or_404(self, user_id: int | None) -> str | None:
        """校验人员存在并返回姓名快照；未传人员时返回 None。"""
        if user_id is None:
            return None
        user = await self.db.scalar(
            select(UserModel).where(UserModel.id == user_id, UserModel.is_deleted.is_(False))
        )
        if user is None:
            raise CustomException(msg="所选人员不存在", code=RET.NOT_FOUND.code)
        return user.name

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
