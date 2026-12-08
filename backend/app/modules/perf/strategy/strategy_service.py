"""绩效业务 · 战略域服务编排。

数据来源是 P2 ETL 从妙搭迁入的真实四表；本层只做查询组装与写入校验，不造数据。

关键口径（与妙搭一致 / 已修正的缺陷）：
- 地图与仪表盘按季度跟踪事实展示一级策略进度，战略汇总仍使用既有平均值及最高风险规则。
- 二级策略保留目标与承接关系。
- 树筛选按展示名称（主将姓名 / 承接部门名）匹配，修复妙搭「前端传姓名、后端比 open_id/UUID」（G2）。
- 季度跟踪列表保留妙搭语义：所有 active 一级策略都出现在列表里，未填报的记录用季度目标兜底；
  读范围复用 P1，编辑权限仅授予战略维护身份。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import Select, and_, func, or_, select, true, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    INDEX_TYPE_STRATEGY,
    MODULE_CONTRACT,
    MODULE_QUARTERLY_TRACKING,
    PROGRESS_GRADE_PERCENT,
    RISK_SEVERITY_ORDER,
    RISK_STATUS_ALIAS,
    ROLE_PRESIDENT_OFFICE_OPS,
    ROLE_STRATEGY_ADMIN,
)
from app.modules.perf.index.library_service import usable_index_conditions
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import editor_dept_ids, get_user_role_codes, resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import (
    StrategyL1Model,
    StrategyL1TrackingModel,
    StrategyL2DeptModel,
    StrategyL2Model,
    StrategyModel,
    StrategySupportModel,
    StrategyTrackingRevisionModel,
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
    StrategyIndexRefSchema,
    StrategyL1CreateSchema,
    StrategyL1OutSchema,
    StrategyL1UpdateSchema,
    StrategyL2CreateSchema,
    StrategyL2OutSchema,
    StrategyL2UpdateSchema,
    StrategyMapOut,
    StrategyOutSchema,
    StrategyStatsOutSchema,
    StrategySupportOutSchema,
    StrategySupportQueryParam,
    StrategySupportSaveSchema,
    StrategyTrackingFieldChangeSchema,
    StrategyTrackingHistorySchema,
    StrategyTrackingOutSchema,
    StrategyTrackingQueryParam,
    StrategyTrackingSaveSchema,
    StrategyTrackingSnapshotSchema,
    StrategyTreeQueryParam,
    StrategyUpdateSchema,
    StrategyUserOptionSchema,
    TrackedQuarter,
    TrackingBriefOutSchema,
    strategy_period_year,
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



# 战略主数据（战略主题 / 一级策略 / 二级策略）维护角色。
STRATEGY_MASTER_DATA_ROLES = frozenset({ROLE_PRESIDENT_OFFICE_OPS, ROLE_STRATEGY_ADMIN})
# 季度进度填报角色。PDF 要求由「一级策略承接人或其指定填写人」填报，但一级策略的
# 指定填写人字段尚未入库（Excel 一列填 35/35，为多人员文本），无法按人授权；
# 在字段与授权规则确认前维持「主数据维护角色可填报」，不放宽到承接人/编辑者。
STRATEGY_TRACKING_FILL_ROLES = STRATEGY_MASTER_DATA_ROLES
TRACKING_VALUES = tuple(StrategyTrackingSnapshotSchema.model_fields)
UNIQUE_STRATEGY_NAMES = frozenset({
    "uq_strategy_year_name_active", "uq_strategy_l1_parent_name_active", "uq_strategy_l2_parent_name_active",
})


def contract_strategy_rows(dept_id: int, dept_name: str, year: int | None = None):
    """合约选项及引用校验共享承接规则；旧展示字段仅在无结构化关系时兜底。"""
    mapping = StrategyL2DeptModel
    live_mapping = select(mapping.id).where(
        mapping.strategy_l2_id == StrategyL2Model.id, mapping.is_deleted.is_(False),
    )
    contract_match = live_mapping.where(mapping.dept_id == dept_id, mapping.relation == DEPT_RELATION_CONTRACT)
    stmt = (
        select(StrategyL2Model, StrategyL1Model.name)
        .join(StrategyL1Model, StrategyL1Model.id == StrategyL2Model.level1_id)
        .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
        .where(
            StrategyL2Model.is_deleted.is_(False), StrategyL2Model.status == "active",
            StrategyL1Model.is_deleted.is_(False), StrategyL1Model.status == "active",
            StrategyModel.is_deleted.is_(False), StrategyModel.status == "active",
            or_(
                contract_match.exists(),
                and_(
                    ~live_mapping.exists(),
                    or_(
                        StrategyL2Model.dept_id == dept_id,
                        and_(StrategyL2Model.dept_id.is_(None), StrategyL2Model.dept_name == dept_name),
                    ),
                ),
            ),
        )
        .order_by(StrategyL2Model.sort_order, StrategyL2Model.id)
    )
    if year is not None:
        stmt = stmt.where(or_(StrategyModel.year == year, StrategyModel.year.is_(None)))
    return stmt


class StrategyService:
    """战略域服务：三级树、统计、季度跟踪、战略支撑度。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def _has_role(self, roles: frozenset[str]) -> bool:
        return has_admin_privilege(self.auth) or bool(
            (await get_user_role_codes(self.auth, self.db)) & roles
        )

    async def _can_maintain(self) -> bool:
        """战略主数据维护权（新增/修改/删除战略三表）。"""
        return await self._has_role(STRATEGY_MASTER_DATA_ROLES)

    async def _tracking_editor_depts(self) -> set[int]:
        """编辑者被授权填报季度跟踪的部门（P6.1 纳入统一编制授权，不另建授权表）。"""
        return await editor_dept_ids(self.auth, self.db, MODULE_QUARTERLY_TRACKING)

    async def _can_fill_tracking(self) -> bool:
        """季度进度填报权：主数据维护角色，或持有 `quarterly_tracking` 授权的编辑者。"""
        if await self._has_role(STRATEGY_TRACKING_FILL_ROLES):
            return True
        return bool(await self._tracking_editor_depts())

    async def _require_maintainer(self) -> None:
        if not await self._can_maintain():
            raise CustomException(msg="当前身份仅可查看战略数据", code=RET.FORBIDDEN.code)

    async def _require_tracking_writer(self) -> None:
        if not await self._can_fill_tracking():
            raise CustomException(msg="当前身份不可填报季度进度", code=RET.FORBIDDEN.code)

    async def _flush_strategy(self) -> None:
        try:
            await self.db.flush()
        except IntegrityError as exc:
            origin = getattr(exc.orig, "__cause__", None)
            if getattr(origin, "constraint_name", None) in UNIQUE_STRATEGY_NAMES:
                raise CustomException(msg="同一年度或上级下已存在同名策略", code=RET.CONFLICT.code) from exc
            raise

    @staticmethod
    def _active_year(model, year: int | None):
        """选定年度时严格按战略年度隔离；未指定年度才返回全部。"""
        return () if year is None else (model.year == year,)

    # ==================== 战略树 / 统计 ====================

    async def tree(self, query: StrategyTreeQueryParam) -> list[StrategyOutSchema]:
        """战略三级树。`level` 控制展开层级，筛选参数一律按展示名称匹配。

        战略主题与一级策略是公司级主数据（旧系统同口径，不做部门隔离）；只有季度跟踪
        的编辑范围按「负责人 / 承接部门」收口，见 `tracking_page` / `tracking_save`。
        """
        strategy_stmt = select(StrategyModel).where(
            StrategyModel.is_deleted.is_(False),
            *self._status_filter(StrategyModel, query.include_inactive),
        )
        period, quarter, _ = await self._dashboard_period(
            StrategyDashboardQuery(**query.model_dump(), include_options=False)
        )
        strategy_stmt = strategy_stmt.where(*self._active_year(StrategyModel, strategy_period_year(period)))
        if query.strategy_owner:
            strategy_stmt = strategy_stmt.where(StrategyModel.leader_name.ilike(f"%{query.strategy_owner.strip()}%"))
        strategies = (await self.db.scalars(strategy_stmt.order_by(StrategyModel.sort_order.asc(), StrategyModel.id.asc()))).all()
        if not strategies:
            return []

        l1_stmt = select(StrategyL1Model).where(
            StrategyL1Model.is_deleted.is_(False),
            *self._status_filter(StrategyL1Model, query.include_inactive),
            StrategyL1Model.strategy_id.in_([row.id for row in strategies]),
        )
        if query.level1_owner:
            l1_stmt = l1_stmt.where(StrategyL1Model.owner_name.ilike(f"%{query.level1_owner.strip()}%"))
        l1_rows = (await self.db.scalars(l1_stmt.order_by(StrategyL1Model.sort_order.asc(), StrategyL1Model.id.asc()))).all()

        latest_tracking = await self._tracking_map([row.id for row in l1_rows], period, quarter)

        l1_by_strategy: dict[int, list[StrategyL1Model]] = defaultdict(list)
        for row in l1_rows:
            l1_by_strategy[row.strategy_id].append(row)

        if query.level == "strategy_only":
            nodes = [
                self._build_strategy_node(row, l1_by_strategy.get(row.id, []), latest_tracking)
                for row in strategies
            ]
            for node in nodes:
                node.children = []
            return nodes

        if query.level != "full":
            # 两层懒加载首屏：只带一级策略与下属数量，二级策略由 l2_children 按需加载
            child_counts = await self._l2_child_counts([row.id for row in l1_rows], query)
            if query.dept_name:
                # 部门筛选后只保留有承接二级策略的一级策略与战略（与 full 层级同口径）
                l1_rows = [row for row in l1_rows if child_counts.get(row.id, 0)]
                visible_strategy_ids = {row.strategy_id for row in l1_rows}
                strategies = [row for row in strategies if row.id in visible_strategy_ids]
                l1_by_strategy = defaultdict(list)
                for row in l1_rows:
                    l1_by_strategy[row.strategy_id].append(row)
            return [
                self._build_strategy_node(
                    row, l1_by_strategy.get(row.id, []), latest_tracking, child_counts=child_counts
                )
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
        index_map = await self._l2_index_map([row.id for row in l2_rows])

        return [
            self._build_strategy_node(
                row,
                l1_by_strategy.get(row.id, []),
                latest_tracking,
                l2_by_l1=l2_by_l1,
                dept_map=dept_map,
                index_map=index_map,
            )
            for row in strategies
        ]

    async def map(self, query: StrategyTreeQueryParam) -> StrategyMapOut:
        """战略地图首屏：同一次请求内解析周期并返回完整树与筛选选项。

        地图页原先先取仪表盘（仅为了拿到默认周期与选项）再串行取树，两次 HTTP
        往返都是首屏阻塞点；这里复用同一套服务逻辑，一次往返完成。
        """
        # 置空 quarter 是为了让 `_dashboard_period` 始终计算选项所需的周期列表，
        # 显式传入的 quarter 在解析后覆盖默认值。
        period_query = StrategyDashboardQuery(
            **{**query.model_dump(), "quarter": None, "include_options": False}
        )
        period, quarter, periods = await self._dashboard_period(period_query)
        if query.quarter:
            quarter = query.quarter
        tree = await self.tree(
            StrategyTreeQueryParam(**{**query.model_dump(), "period": period, "quarter": quarter})
        )
        return StrategyMapOut(
            period=period,
            quarter=quarter,
            options=await self._dashboard_options(periods),
            tree=tree,
        )

    async def dashboard(self, query: StrategyDashboardQuery) -> StrategyDashboardOut:
        """总览只查询计数所需字段与根节点，执行状态筛选只作用于明细树。"""
        period, quarter, periods = await self._dashboard_period(query)
        themes = (await self.db.execute(
            select(StrategyModel.id, StrategyModel.name, StrategyModel.leader_id, StrategyModel.leader_name)
            .where(*self._dashboard_theme_filters(query, period))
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
        periods = sorted({row.period for row in rows} | await self._strategy_periods(), reverse=True)
        period = query.period or next(iter(periods), None)
        quarters = {row.quarter for row in rows if row.period == period}
        quarter = query.quarter or next(
            (item for item in reversed(DASHBOARD_QUARTERS) if item in quarters),
            "year" if "year" in quarters else "q1",
        )
        return period, quarter, periods

    @staticmethod
    def _dashboard_theme_filters(query: StrategyDashboardQuery, period: str | None):
        filters = [StrategyModel.is_deleted.is_(False), StrategyModel.status == "active"]
        if year := strategy_period_year(period):
            filters.extend(StrategyService._active_year(StrategyModel, year))
        if query.strategy_owner:
            filters.append(StrategyModel.leader_name.ilike(f"%{query.strategy_owner.strip()}%"))
        return filters

    @staticmethod
    def _status_filter(model, include_inactive: bool):
        """启用过滤：维护入口可带出已停用记录以便重新启用。"""
        return () if include_inactive else (model.status == "active",)

    @staticmethod
    def _active_l2_filters(query: StrategyTreeQueryParam):
        filters = [StrategyL2Model.is_deleted.is_(False), *StrategyService._status_filter(StrategyL2Model, query.include_inactive)]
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
            .where(l1.is_deleted.is_(False), l1.status == "active", *self._dashboard_theme_filters(query, period))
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

    async def stats(self, year: int | None = None) -> StrategyStatsOutSchema:
        return (await self.dashboard(StrategyDashboardQuery(year=year, include_options=False))).stats

    async def _tracking_map(
        self, l1_ids: list[int], period: str | None, quarter: str,
    ) -> dict[int, StrategyL1TrackingModel]:
        if not l1_ids or not period:
            return {}
        rows = await self.db.scalars(select(StrategyL1TrackingModel).where(
            StrategyL1TrackingModel.strategy_l1_id.in_(l1_ids),
            StrategyL1TrackingModel.period == period,
            StrategyL1TrackingModel.quarter == quarter,
            StrategyL1TrackingModel.is_deleted.is_(False),
        ))
        return {row.strategy_l1_id: row for row in rows}

    def _build_strategy_node(
        self,
        row: StrategyModel,
        own_l1: list[StrategyL1Model],
        latest_tracking: dict[int, StrategyL1TrackingModel],
        l2_by_l1: dict[int, list[StrategyL2Model]] | None = None,
        dept_map: dict[int, list[StrategyDeptRefSchema]] | None = None,
        index_map: dict[int, StrategyIndexRefSchema] | None = None,
        child_counts: dict[int, int] | None = None,
    ) -> StrategyOutSchema:
        """组装战略节点：进度取下属一级策略平均，风险取最高严重度（妙搭同口径）。"""
        percents = [latest_tracking[item.id].progress_percent if item.id in latest_tracking else 0 for item in own_l1]
        average = sum(percents) / len(percents) if percents else 0
        risk = "normal"
        highest = RISK_SEVERITY_ORDER[risk]
        for item in own_l1:
            candidate = normalize_risk_status(latest_tracking[item.id].risk_status if item.id in latest_tracking else None)
            score = RISK_SEVERITY_ORDER.get(candidate, 1)
            if score > highest:
                risk, highest = candidate, score

        node = StrategyOutSchema.model_validate(row)
        node.progress_percent = int(average + 0.5)  # Math.round 半入，避免 Python 银行家舍入
        node.progress_grade = progress_grade_from_percent(average)
        node.risk_status = risk
        node.children = [
            self._build_l1_node(
                item, (l2_by_l1 or {}).get(item.id, []), latest_tracking.get(item.id), dept_map, index_map,
                child_count=(child_counts or {}).get(item.id, 0),
            )
            for item in own_l1
        ]
        return node

    def _build_l1_node(
        self,
        row: StrategyL1Model,
        l2_rows: list[StrategyL2Model],
        latest: StrategyL1TrackingModel | None,
        dept_map: dict[int, list[StrategyDeptRefSchema]] | None = None,
        index_map: dict[int, StrategyIndexRefSchema] | None = None,
        child_count: int = 0,
    ) -> StrategyL1OutSchema:
        node = self._l1_out(row)
        node.reported = latest is not None
        node.progress_grade = latest.progress_grade if latest else "not_started"
        node.progress_percent = latest.progress_percent if latest else 0
        node.risk_status = normalize_risk_status(latest.risk_status if latest else None)
        if latest is not None:
            node.latest_tracking = TrackingBriefOutSchema(
                period=latest.period,
                quarter=latest.quarter,
                progress_grade=latest.progress_grade,
                progress_percent=latest.progress_percent,
                risk_status=normalize_risk_status(latest.risk_status),
                quarterly_target=latest.quarterly_target,
                quarterly_actual=latest.quarterly_actual,
            )
        node.child_count = child_count or len(l2_rows)
        node.children = self._l2_nodes(l2_rows, dept_map or {}, index_map or {})
        return node

    @staticmethod
    def _l2_nodes(
        rows: list[StrategyL2Model],
        dept_map: dict[int, list[StrategyDeptRefSchema]],
        index_map: dict[int, StrategyIndexRefSchema],
    ) -> list[StrategyL2OutSchema]:
        """二级策略行 → 响应节点（补承接部门与已绑定指标）；树接口与按需加载接口共用。"""
        nodes: list[StrategyL2OutSchema] = []
        for item in rows:
            child = StrategyL2OutSchema.model_validate(item)
            child.depts = dept_map.get(item.id, [])
            child.index = index_map.get(item.id)
            nodes.append(child)
        return nodes

    async def _l2_child_counts(self, l1_ids: list[int], query: StrategyTreeQueryParam) -> dict[int, int]:
        """一级策略 → 下属二级策略数；筛选口径与 full 层级完全一致。"""
        if not l1_ids:
            return {}
        rows = (
            await self.db.execute(
                select(StrategyL2Model.level1_id, func.count())
                .where(StrategyL2Model.level1_id.in_(l1_ids), *self._active_l2_filters(query))
                .group_by(StrategyL2Model.level1_id)
            )
        ).all()
        return {level1_id: int(count) for level1_id, count in rows}

    async def l2_children(
        self, l1_ids: list[int], *, include_inactive: bool = False, dept_name: str | None = None
    ) -> dict[int, list[StrategyL2OutSchema]]:
        """按需查询若干一级策略下的二级策略（含承接部门与指标），按一级策略 ID 分组。

        树表格展开与指标关联弹窗调用，避免为看一个节点加载整棵树；同时展开多个节点时
        合并成一次查询。筛选口径与 `tree(level="full")` 中对应节点一致（`include_inactive` / `dept_name`）。
        """
        rows = (
            await self.db.scalars(
                select(StrategyL2Model)
                .where(
                    StrategyL2Model.level1_id.in_(l1_ids),
                    *self._active_l2_filters(
                        StrategyTreeQueryParam(include_inactive=include_inactive, dept_name=dept_name)
                    ),
                )
                .order_by(
                    StrategyL2Model.level1_id, StrategyL2Model.sort_order.asc(), StrategyL2Model.id.asc()
                )
            )
        ).all()
        ids = [row.id for row in rows]
        nodes = self._l2_nodes(rows, await self._l2_dept_map(ids), await self._l2_index_map(ids))
        result: dict[int, list[StrategyL2OutSchema]] = {l1_id: [] for l1_id in l1_ids}
        for node in nodes:
            result[node.level1_id].append(node)
        return result

    async def filter_options(self) -> StrategyDashboardOptions:
        """策略管理页筛选项：只查周期与人员/部门选项，不跑仪表盘的统计与明细。"""
        return await self._dashboard_options(await self.tracking_periods())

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

    async def _l2_index_map(self, l2_ids: list[int]) -> dict[int, StrategyIndexRefSchema]:
        """批量取二级策略已绑定的正式指标；失效指标保留引用并标记 `usable=False`。"""
        if not l2_ids:
            return {}
        rows = (
            await self.db.execute(
                select(
                    StrategyL2Model.id,
                    IndexLibraryModel.id, IndexLibraryModel.uuid, IndexLibraryModel.version,
                    IndexLibraryModel.code, IndexLibraryModel.name,
                    and_(*usable_index_conditions(datetime.now(UTC))).label("usable"),
                )
                .outerjoin(IndexLibraryModel, IndexLibraryModel.id == StrategyL2Model.index_id)
                .where(StrategyL2Model.id.in_(l2_ids))
            )
        ).all()
        return {
            l2_id: StrategyIndexRefSchema(
                id=index_id, uuid=uuid, version=version, code=code, name=name, usable=bool(usable),
            )
            for l2_id, index_id, uuid, version, code, name, usable in rows
            if index_id is not None
        }

    # ==================== 季度跟踪 ====================

    async def tracking_periods(self) -> list[str]:
        periods = await self.db.scalars(select(StrategyL1TrackingModel.period).where(
            StrategyL1TrackingModel.is_deleted.is_(False),
        ).distinct())
        return sorted(set(periods) | await self._strategy_periods(), reverse=True)

    async def _strategy_periods(self) -> set[str]:
        years = await self.db.scalars(select(StrategyModel.year).where(
            StrategyModel.is_deleted.is_(False), StrategyModel.status == "active", StrategyModel.year.is_not(None),
        ).distinct())
        return {f"{year}年度" for year in years}

    async def _latest_quarter(self, period: str | None) -> TrackedQuarter:
        """与 `_dashboard_period` 相同的季度回落规则：最近有填报的季度优先，其次全年，最后 Q1。"""
        stmt = select(StrategyL1TrackingModel.quarter).where(StrategyL1TrackingModel.is_deleted.is_(False))
        if period:
            stmt = stmt.where(StrategyL1TrackingModel.period == period)
        quarters = set(await self.db.scalars(stmt.distinct()))
        for quarter in reversed(DASHBOARD_QUARTERS):
            if quarter in quarters:
                return quarter
        return "year" if "year" in quarters else "q1"

    async def _user_name_map(self, user_ids: set[int | None]) -> dict[int, str]:
        ids = {user_id for user_id in user_ids if user_id}
        if not ids:
            return {}
        rows = (await self.db.execute(
            select(UserModel.id, UserModel.name).where(UserModel.id.in_(ids)),
        )).all()
        return dict(rows)

    @staticmethod
    def _host_dept_matches(dept_ids: list[int] | set[int]):
        return (
            select(StrategyL2DeptModel.id)
            .join(StrategyL2Model, StrategyL2Model.id == StrategyL2DeptModel.strategy_l2_id)
            .where(
                StrategyL2Model.level1_id == StrategyL1Model.id,
                StrategyL2Model.status == "active", StrategyL2Model.is_deleted.is_(False),
                StrategyL2DeptModel.dept_id.in_(dept_ids), StrategyL2DeptModel.relation == DEPT_RELATION_HOST,
                StrategyL2DeptModel.is_deleted.is_(False),
            ).exists()
        )

    async def tracking_page(
        self,
        page_no: int,
        page_size: int,
        search: StrategyTrackingQueryParam,
    ) -> PageResultSchema[StrategyTrackingOutSchema]:
        """季度跟踪分页列表：所有 active 一级策略都出现，未填报行用季度目标兜底。

        分页与数据范围过滤全部下推到 SQL，避免先全量装载再在内存切片。
        季度省略时按仪表盘同一口径回落到本周期最近填报季度，保证三个页面打开时看到同一份数据。
        """
        maintainer = await self._has_role(STRATEGY_TRACKING_FILL_ROLES)
        editor_depts = set() if maintainer else await self._tracking_editor_depts()
        scope = None if maintainer else await resolve_scope_dept_ids(
            self.auth, self.db, MODULE_QUARTERLY_TRACKING
        )
        user_id = self.auth.user.id
        quarter = search.quarter or await self._latest_quarter(search.period)

        join_conditions = (
            StrategyL1TrackingModel.strategy_l1_id == StrategyL1Model.id,
            StrategyL1TrackingModel.period == search.period,
            StrategyL1TrackingModel.quarter == quarter,
            StrategyL1TrackingModel.is_deleted.is_(False),
        )
        conditions = [
            StrategyL1Model.is_deleted.is_(False),
            StrategyL1Model.status == "active",
            StrategyModel.is_deleted.is_(False), StrategyModel.status == "active",
            *self._active_year(StrategyModel, strategy_period_year(search.period)),
        ]
        if search.dept_id is not None:
            conditions.append(or_(
                StrategyL1TrackingModel.dept_id == search.dept_id,
                and_(StrategyL1TrackingModel.dept_id.is_(None), self._host_dept_matches([search.dept_id])),
            ))
        if scope is not None:
            conditions.append(or_(
                StrategyL1Model.owner_id == user_id,
                StrategyL1TrackingModel.dept_id.in_(scope),
                and_(StrategyL1TrackingModel.dept_id.is_(None), self._host_dept_matches(scope)),
            ))

        base_stmt = (
            select(StrategyL1Model.id)
            .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
            .outerjoin(StrategyL1TrackingModel, and_(*join_conditions))
            .where(*conditions)
        )
        offset = (page_no - 1) * page_size
        # 下属二级策略数 / 已绑指标数：按行关联子查询，随列表一次取回
        index_stats = (
            select(
                func.count().label("level2_count"),
                func.count().filter(StrategyL2Model.index_id.is_not(None)).label("index_bound_count"),
            )
            .where(
                StrategyL2Model.level1_id == StrategyL1Model.id,
                StrategyL2Model.is_deleted.is_(False), StrategyL2Model.status == "active",
            )
            .lateral()
        )
        # 列表 + 总数 + 更新人姓名 + 指标关联统计一次往返取回：窗口函数算总数；
        # 只有翻到空页（页码越界）才补一次计数，total 语义与单独计数一致。
        rows = (
            await self.db.execute(
                select(
                    StrategyL1Model, StrategyModel.name, StrategyL1TrackingModel, UserModel.name,
                    index_stats.c.level2_count, index_stats.c.index_bound_count,
                    func.count().over().label("total"),
                )
                .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
                .outerjoin(StrategyL1TrackingModel, and_(*join_conditions))
                .outerjoin(
                    UserModel,
                    UserModel.id == func.coalesce(
                        StrategyL1TrackingModel.updated_id, StrategyL1TrackingModel.created_id
                    ),
                )
                .outerjoin(index_stats, true())
                .where(*conditions)
                .order_by(StrategyL1Model.sort_order.asc(), StrategyL1Model.id.asc())
                .offset(offset)
                .limit(page_size)
            )
        ).all()
        total = int(rows[0].total) if rows else 0
        if not rows and page_no > 1:
            total = int(await self.db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0)
        if total == 0:
            return PageResultSchema[StrategyTrackingOutSchema](
                page_no=page_no, page_size=page_size, total=0, has_next=False, items=[]
            )

        items: list[StrategyTrackingOutSchema] = []
        for l1, strategy_name, tracking, updated_by_name, level2_count, index_bound_count, _total in rows:
            default_target = (
                getattr(l1, f"{quarter}_target") if quarter in ("q1", "q2", "q3", "q4") else l1.annual_target
            )
            level2_count, index_bound_count = int(level2_count or 0), int(index_bound_count or 0)
            # 编辑者按部门授权，只能编辑本部门已建立的跟踪行；一级策略级（dept_id 为空）行
            # 影响多个承接部门，编辑者不能改（避免 A 部门改到 B 部门的结果）。
            row_editable = maintainer or bool(
                tracking is not None and tracking.dept_id is not None and tracking.dept_id in editor_depts
            )
            items.append(
                StrategyTrackingOutSchema(
                    id=tracking.id if tracking else None,
                    uuid=tracking.uuid if tracking else None,
                    created_time=tracking.created_time if tracking else None,
                    updated_time=tracking.updated_time if tracking else None,
                    updated_by_name=updated_by_name,
                    strategy_l1_id=l1.id,
                    strategy_l1_name=l1.name,
                    strategy_name=strategy_name,
                    strategy_target=l1.annual_target,
                    owner_name=l1.owner_name,
                    dept_id=tracking.dept_id if tracking else None,
                    dept_name=tracking.dept_name if tracking else None,
                    period=search.period,
                    quarter=quarter,
                    quarterly_target=tracking.quarterly_target if tracking and tracking.quarterly_target else default_target,
                    quarterly_actual=tracking.quarterly_actual if tracking else None,
                    progress_grade=tracking.progress_grade if tracking else "not_started",
                    progress_percent=tracking.progress_percent if tracking else 0,
                    risk_status=normalize_risk_status(tracking.risk_status) if tracking else "normal",
                    risk_description=tracking.risk_description if tracking else None,
                    milestone_note=tracking.milestone_note if tracking else None,
                    revision=tracking.revision if tracking else 0,
                    recorded=tracking is not None,
                    editable=row_editable,
                    level2_count=level2_count,
                    index_bound_count=index_bound_count,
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
        """在同一事务内锁定一级策略、校验整批并只为实际变更保留历史。"""
        await self._require_tracking_writer()
        maintainer = await self._has_role(STRATEGY_TRACKING_FILL_ROLES)
        editor_depts = set() if maintainer else await self._tracking_editor_depts()
        user_id = self.auth.user.id
        l1_ids = {item.strategy_l1_id for item in data.items}
        keys = {(item.strategy_l1_id, item.period, item.quarter) for item in data.items}
        parents = dict((await self.db.execute(
            select(StrategyL1Model.id, StrategyModel.year)
            .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
            .where(
                StrategyL1Model.id.in_(l1_ids), StrategyL1Model.is_deleted.is_(False),
                StrategyL1Model.status == "active", StrategyModel.is_deleted.is_(False),
                StrategyModel.status == "active",
            ).order_by(StrategyL1Model.id).with_for_update(of=StrategyL1Model)
        )).all())
        if set(parents) != l1_ids:
            raise CustomException(msg="一级策略或所属战略不存在或未启用", code=RET.NOT_FOUND.code)

        rows = await self.db.scalars(select(StrategyL1TrackingModel).where(
            tuple_(StrategyL1TrackingModel.strategy_l1_id, StrategyL1TrackingModel.period,
                   StrategyL1TrackingModel.quarter).in_(sorted(keys)),
        ))
        records = {(row.strategy_l1_id, row.period, row.quarter): row for row in rows}
        dept_names = await self._dept_name_map({item.dept_id for item in data.items if item.dept_id is not None})
        assignments = set((await self.db.execute(
            select(StrategyL2Model.level1_id, StrategyL2DeptModel.dept_id)
            .join(StrategyL2DeptModel, StrategyL2DeptModel.strategy_l2_id == StrategyL2Model.id)
            .where(
                StrategyL2Model.level1_id.in_(l1_ids), StrategyL2Model.is_deleted.is_(False),
                StrategyL2Model.status == "active", StrategyL2DeptModel.is_deleted.is_(False),
                StrategyL2DeptModel.relation == DEPT_RELATION_HOST,
                StrategyL2DeptModel.dept_id.in_(dept_names),
            )
        )).tuples()) if dept_names else set()
        for item in data.items:
            key = (item.strategy_l1_id, item.period, item.quarter)
            row = records.get(key)
            year = strategy_period_year(item.period)
            if year is None and row is None:
                raise CustomException(msg="新增季度跟踪须使用四位战略年度", code=RET.PARAMERR.code)
            if parents[item.strategy_l1_id] and year != parents[item.strategy_l1_id] and (year or row is None):
                raise CustomException(msg="跟踪年度与所属战略年度不一致", code=RET.PARAMERR.code)
            if item.dept_id is not None and item.dept_id not in dept_names:
                raise CustomException(msg="承接部门不存在或未启用", code=RET.NOT_FOUND.code)
            if not maintainer:
                # 编辑者必须显式携带授权部门；不允许用空 dept_id 把部门行改成一级策略级行
                # （否则一次保存就能把本部门结果扩散成全员可见）。
                if item.dept_id is None or item.dept_id not in editor_depts:
                    raise CustomException(msg="无权填报该部门的季度跟踪", code=RET.FORBIDDEN.code)
                # 已有行属于其他部门（或一级策略级行）时不允许借 UPSERT 改写归属：
                # 授权部门恰好也承接同一策略时，否则 A 部门编辑者能把 B 部门的结果改成自己的。
                if row is not None and row.dept_id != item.dept_id:
                    raise CustomException(msg="无权修改其他部门已填报的季度跟踪", code=RET.FORBIDDEN.code)
            if (
                item.dept_id is not None
                and (row is None or item.dept_id != row.dept_id)
                and (item.strategy_l1_id, item.dept_id) not in assignments
            ):
                raise CustomException(msg="所选部门未承接该一级策略的下级策略", code=RET.PARAMERR.code)
            revision = row.revision if row else 0
            if item.expected_revision is not None and item.expected_revision != revision:
                raise CustomException(msg="跟踪版本已变化，请刷新后重试", code=RET.CONFLICT.code)

        for item in data.items:
            key = (item.strategy_l1_id, item.period, item.quarter)
            row = records.get(key)
            values = item.model_dump(include=set(TRACKING_VALUES), exclude_unset=True)
            values.pop("dept_name", None)
            if "dept_id" in values:
                values["dept_name"] = dept_names.get(item.dept_id)
            if row is None:
                self.db.add(StrategyL1TrackingModel(
                    strategy_l1_id=key[0], period=key[1], quarter=key[2],
                    created_id=user_id, updated_id=user_id, **values,
                ))
                continue
            before = StrategyTrackingSnapshotSchema.model_validate(row, from_attributes=True).model_dump()
            if not row.is_deleted and all(before[name] == value for name, value in values.items()):
                continue
            self.db.add(StrategyTrackingRevisionModel(
                tracking_id=row.id, revision=row.revision, snapshot=before,
                created_id=row.updated_id or row.created_id, created_time=row.updated_time,
            ))
            row.revision += 1
            row.is_deleted = False
            row.deleted_time = None
            row.deleted_id = None
            for name, value in values.items():
                setattr(row, name, value)
            row.updated_id = user_id

        await self.db.flush()
        return len(data.items)

    async def tracking_history(self, id: int) -> list[StrategyTrackingHistorySchema]:
        row = await self.db.scalar(select(StrategyL1TrackingModel).where(
            StrategyL1TrackingModel.id == id, StrategyL1TrackingModel.is_deleted.is_(False),
        ))
        if row is None:
            raise CustomException(msg="跟踪记录不存在", code=RET.NOT_FOUND.code)
        historical_scope = None
        if not await self._has_role(STRATEGY_TRACKING_FILL_ROLES):
            scope = await resolve_scope_dept_ids(self.auth, self.db, MODULE_QUARTERLY_TRACKING)
            l1 = await self._get_l1_or_404(row.strategy_l1_id)
            if scope is not None and l1.owner_id != self.auth.user.id:
                inherited_scope = row.dept_id is None and await self.db.scalar(
                    select(self._host_dept_matches(scope)).select_from(StrategyL1Model).where(
                        StrategyL1Model.id == row.strategy_l1_id,
                    )
                )
                if row.dept_id not in scope and not inherited_scope:
                    raise CustomException(msg="无权查看该跟踪记录", code=RET.FORBIDDEN.code)
                historical_scope = {*scope, None} if inherited_scope else set(scope)
        versions = await self.db.scalars(select(StrategyTrackingRevisionModel).where(
            StrategyTrackingRevisionModel.tracking_id == id, StrategyTrackingRevisionModel.is_deleted.is_(False),
        ).order_by(StrategyTrackingRevisionModel.revision.desc()))
        entries = [
            (row.revision, StrategyTrackingSnapshotSchema.model_validate(row, from_attributes=True),
             row.updated_time, row.updated_id or row.created_id),
            *((version.revision, StrategyTrackingSnapshotSchema.model_validate(version.snapshot),
               version.created_time, version.created_id)
              for version in versions if historical_scope is None or version.snapshot.get("dept_id") in historical_scope),
        ]
        user_names = await self._user_name_map({updated_by for *_rest, updated_by in entries})
        return [
            StrategyTrackingHistorySchema(
                revision=revision,
                snapshot=snapshot,
                changes=self._tracking_changes(entries[index + 1][1], snapshot) if index + 1 < len(entries) else [],
                updated_at=updated_at,
                updated_by=updated_by,
                updated_by_name=user_names.get(updated_by) if updated_by else None,
            )
            for index, (revision, snapshot, updated_at, updated_by) in enumerate(entries)
        ]

    @staticmethod
    def _tracking_changes(
        before: StrategyTrackingSnapshotSchema, after: StrategyTrackingSnapshotSchema,
    ) -> list[StrategyTrackingFieldChangeSchema]:
        """相邻版本字段差异；部门名称仅是 ID 的快照，部门未变时不单独计数。"""
        changes: list[StrategyTrackingFieldChangeSchema] = []
        for field in TRACKING_VALUES:
            old, new = getattr(before, field), getattr(after, field)
            if field == "dept_name" and before.dept_id == after.dept_id:
                continue
            if old != new:
                changes.append(StrategyTrackingFieldChangeSchema(field=field, before=old, after=new))
        return changes

    async def _dept_name_map(self, dept_ids: set[int]) -> dict[int, str]:
        if not dept_ids:
            return {}
        rows = (
            await self.db.execute(
                select(DeptModel.id, DeptModel.name)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(
                    DeptModel.id.in_(dept_ids),
                    DeptModel.status == 0, DeptModel.parent_id.is_(None),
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

    async def user_options(self) -> list[StrategyUserOptionSchema]:
        """人员下拉：启用用户，与写入时的人员校验（`_user_name_or_404`）同一口径。"""
        await self._require_maintainer()
        rows = (
            await self.db.execute(
                select(UserModel.id, UserModel.name, DeptModel.name)
                .outerjoin(DeptModel, DeptModel.id == UserModel.dept_id)
                .where(UserModel.is_deleted.is_(False), UserModel.status == 0)
                .order_by(UserModel.id)
            )
        ).all()
        return [
            StrategyUserOptionSchema(value=user_id, label=name, dept_name=dept_name)
            for user_id, name, dept_name in rows
        ]

    async def contract_options(
        self, dept_id: int, year: int | None = None, period_id: int | None = None,
    ) -> list[StrategyContractOptionSchema]:
        """按部门与年度返回稳定策略 UUID、版本及其 P3 正式指标引用。"""
        dept = await self._get_dept_or_404(dept_id)
        scope = await resolve_scope_dept_ids(self.auth, self.db, module=MODULE_CONTRACT, period_id=period_id)
        if scope is not None and dept.id not in scope and not await self._can_maintain():
            raise CustomException(msg="无权查看该部门的战略承接", code=RET.FORBIDDEN.code)
        if period_id is not None:
            period = await self.db.get(PeriodModel, period_id)
            if period is None or period.is_deleted or period.status != 0:
                raise CustomException(msg="考核周期不存在或未启用", code=RET.NOT_FOUND.code)
            period_year = period.start_date.year if period.start_date else None
            if year is not None and period_year is not None and year != period_year:
                raise CustomException(msg="战略年度与考核周期不一致", code=RET.PARAMERR.code)
            year = year or period_year
        stmt = contract_strategy_rows(dept.id, dept.name, year).outerjoin(
            IndexLibraryModel, IndexLibraryModel.id == StrategyL2Model.index_id,
        ).add_columns(
            StrategyModel.year, IndexLibraryModel, and_(*usable_index_conditions(datetime.now(UTC))).label("usable"),
        )
        rows = (await self.db.execute(stmt)).all()
        dept_map = await self._l2_dept_map([row.id for row, *_ in rows])
        return [
            StrategyContractOptionSchema(
                id=row.id, uuid=row.uuid, name=row.name, year=strategy_year,
                level1_id=row.level1_id, level1_name=level1_name or "",
                annual_target=row.annual_target, measurement_dimension=row.measurement_dimension,
                version=row.version,
                index=StrategyIndexRefSchema(
                    id=index.id, uuid=index.uuid, code=index.code, name=index.name,
                    version=index.version, usable=bool(usable),
                ) if index is not None else None,
                dept_names=[
                    ref.dept_name for ref in dept_map.get(row.id, []) if ref.relation == DEPT_RELATION_CONTRACT
                ],
            )
            for row, level1_name, strategy_year, index, usable in rows
        ]

    async def _validate_strategy_index(self, index_id: int | None) -> None:
        if index_id is None:
            return
        index = await self.db.scalar(select(IndexLibraryModel.id).where(
            IndexLibraryModel.id == index_id, IndexLibraryModel.index_type == INDEX_TYPE_STRATEGY,
            *usable_index_conditions(datetime.now(UTC)),
        ).with_for_update())
        if index is None:
            raise CustomException(msg="请选择已生效的正式战略指标", code=RET.PARAMERR.code)

    @staticmethod
    def _reject_null_patch(payload: dict, *required: str) -> None:
        if any(name in payload and payload[name] is None for name in required):
            raise CustomException(msg="策略名称、状态、排序和所属层级不可置空", code=RET.PARAMERR.code)

    async def create_strategy(self, data: StrategyCreateSchema) -> StrategyOutSchema:
        await self._require_maintainer()
        leader_name = await self._user_name_or_404(data.leader_id)
        year = data.year
        if year is None:
            start_date = await self.db.scalar(select(PeriodModel.start_date).where(
                PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False), PeriodModel.status == 0,
            ).order_by(PeriodModel.id).limit(1))
            year = start_date.year if start_date else datetime.now(UTC).year
        row = StrategyModel(
            name=data.name, year=year,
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
        await self._flush_strategy()
        await self.db.refresh(row)
        return StrategyOutSchema.model_validate(row)

    async def update_strategy(self, id: int, data: StrategyUpdateSchema) -> StrategyOutSchema:
        await self._require_maintainer()
        row = await self._get_strategy_or_404(id, lock=True)
        payload = data.model_dump(exclude_unset=True)
        self._reject_null_patch(payload, "name", "status", "sort_order", "year", "strategy_id", "level1_id", "host_dept_ids", "contract_dept_ids")
        if "year" in payload and payload["year"] != row.year:
            if row.year is not None:
                raise CustomException(msg="已归档的战略年度不可更改", code=RET.CONFLICT.code)
            row.year = payload["year"]
        if "leader_id" in payload:
            row.leader_name = await self._user_name_or_404(payload["leader_id"])
        for field in ("name", "theme", "overview", "leader_id", "sort_order", "status"):
            if field in payload:
                setattr(row, field, payload[field])
        row.updated_id = self.auth.user.id
        await self._flush_strategy()
        await self.db.refresh(row)
        return StrategyOutSchema.model_validate(row)

    async def delete_strategy(self, id: int) -> None:
        await self._require_maintainer()
        row = await self._get_strategy_or_404(id, lock=True)
        children = await self.db.scalar(
            select(func.count(StrategyL1Model.id)).where(
                StrategyL1Model.strategy_id == row.id,
                StrategyL1Model.is_deleted.is_(False),
            )
        )
        if children:
            raise CustomException(msg="该战略下仍有一级策略，请先删除下级", code=RET.CONFLICT.code)
        self._soft_delete(row)
        await self._flush_strategy()

    async def create_l1(self, data: StrategyL1CreateSchema) -> StrategyL1OutSchema:
        await self._require_maintainer()
        await self._get_strategy_or_404(data.strategy_id, lock=True)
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
        await self._flush_strategy()
        await self.db.refresh(row)
        return self._l1_out(row)

    async def update_l1(self, id: int, data: StrategyL1UpdateSchema) -> StrategyL1OutSchema:
        await self._require_maintainer()
        row = await self._get_l1_or_404(id, lock=True)
        payload = data.model_dump(exclude_unset=True)
        self._reject_null_patch(payload, "name", "status", "sort_order", "year", "strategy_id", "level1_id", "host_dept_ids", "contract_dept_ids")
        if "strategy_id" in payload and payload["strategy_id"] != row.strategy_id:
            target = await self._get_strategy_or_404(payload["strategy_id"], lock=True)
            source = await self._get_strategy_or_404(row.strategy_id)
            if target.year != source.year:
                raise CustomException(msg="一级策略不可跨年度转移", code=RET.CONFLICT.code)
        if "owner_id" in payload:
            row.owner_name = await self._user_name_or_404(payload["owner_id"])
        if "leader_id" in payload:
            row.leader_name = await self._user_name_or_404(payload["leader_id"])
        for field in (
            "strategy_id",
            "name",
            "measurement_dimension",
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
        await self._flush_strategy()
        await self.db.refresh(row)
        return self._l1_out(row)

    async def delete_l1(self, id: int) -> None:
        await self._require_maintainer()
        row = await self._get_l1_or_404(id, lock=True)
        children = await self.db.scalar(
            select(func.count(StrategyL2Model.id)).where(
                StrategyL2Model.level1_id == row.id,
                StrategyL2Model.is_deleted.is_(False),
            )
        )
        if children:
            raise CustomException(msg="该一级策略下仍有二级策略，请先删除下级", code=RET.CONFLICT.code)
        self._soft_delete(row)
        await self._flush_strategy()

    async def create_l2(self, data: StrategyL2CreateSchema) -> StrategyL2OutSchema:
        await self._require_maintainer()
        await self._get_l1_or_404(data.level1_id, lock=True)
        await self._validate_strategy_index(data.index_id)
        row = StrategyL2Model(
            **data.model_dump(exclude={"host_dept_ids", "contract_dept_ids"}),
            created_id=self.auth.user.id,
            updated_id=self.auth.user.id,
        )
        self.db.add(row)
        await self._flush_strategy()
        await self._sync_l2_depts(row, data.host_dept_ids, data.contract_dept_ids)
        await self._flush_strategy()
        await self.db.refresh(row)
        return await self._l2_out(row)

    async def update_l2(self, id: int, data: StrategyL2UpdateSchema) -> StrategyL2OutSchema:
        await self._require_maintainer()
        row = await self._get_l2_or_404(id, lock=True)
        payload = data.model_dump(exclude_unset=True)
        self._reject_null_patch(payload, "name", "status", "sort_order", "year", "strategy_id", "level1_id", "host_dept_ids", "contract_dept_ids")
        if "level1_id" in payload and payload["level1_id"] != row.level1_id:
            target = await self._get_l1_or_404(payload["level1_id"], lock=True)
            source = await self._get_l1_or_404(row.level1_id)
            if target.strategy_id != source.strategy_id:
                years = set(await self.db.scalars(select(StrategyModel.year).where(
                    StrategyModel.id.in_([target.strategy_id, source.strategy_id]),
                )))
                if len(years) > 1:
                    raise CustomException(msg="二级策略不可跨年度转移", code=RET.CONFLICT.code)
        if "index_id" in payload and payload["index_id"] != row.index_id:
            await self._validate_strategy_index(payload["index_id"])
        changed = False
        for field in (
            "level1_id",
            "index_id",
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
            if field in payload and getattr(row, field) != payload[field]:
                setattr(row, field, payload[field])
                changed = True
        if "host_dept_ids" in payload or "contract_dept_ids" in payload:
            current = await self._l2_dept_ids(row.id)
            host_ids = payload["host_dept_ids"] if "host_dept_ids" in payload else current[DEPT_RELATION_HOST]
            contract_ids = (
                payload["contract_dept_ids"] if "contract_dept_ids" in payload else current[DEPT_RELATION_CONTRACT]
            )
            if (
                set(host_ids) != set(current[DEPT_RELATION_HOST])
                or set(contract_ids) != set(current[DEPT_RELATION_CONTRACT])
            ):
                await self._sync_l2_depts(row, host_ids, contract_ids)
                changed = True
        if changed:
            row.version += 1
            row.updated_id = self.auth.user.id
        await self._flush_strategy()
        await self.db.refresh(row)
        return await self._l2_out(row)

    async def delete_l2(self, id: int) -> None:
        await self._require_maintainer()
        row = await self._get_l2_or_404(id, lock=True)
        self._soft_delete(row)
        await self._flush_strategy()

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
        out.index = (await self._l2_index_map([row.id])).get(row.id)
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

        mappings = await self.db.scalars(select(StrategyL2DeptModel).where(
            StrategyL2DeptModel.strategy_l2_id == row.id,
        ))
        existing = {(item.relation, item.dept_id): item for item in mappings}
        desired = {(DEPT_RELATION_HOST, dept_id) for dept_id in host} | {
            (DEPT_RELATION_CONTRACT, dept_id) for dept_id in contract
        }
        for key, mapping in existing.items():
            if key not in desired and not mapping.is_deleted:
                mapping.is_deleted = True
                mapping.deleted_time = datetime.now(UTC)
            elif key in desired and mapping.is_deleted:
                mapping.is_deleted = False
                mapping.deleted_time = None
        for relation, dept_id in sorted(desired - existing.keys()):
            self.db.add(StrategyL2DeptModel(strategy_l2_id=row.id, dept_id=dept_id, relation=relation))

        primary = (host or contract or [None])[0]
        row.dept_id = primary
        row.dept_name = name_map.get(primary) if primary else None

    async def _get_strategy_or_404(self, id: int, *, lock: bool = False) -> StrategyModel:
        stmt = select(StrategyModel).where(StrategyModel.id == id, StrategyModel.is_deleted.is_(False))
        row = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            raise CustomException(msg="战略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_l1_or_404(self, id: int, *, lock: bool = False) -> StrategyL1Model:
        stmt = select(StrategyL1Model).where(StrategyL1Model.id == id, StrategyL1Model.is_deleted.is_(False))
        row = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            raise CustomException(msg="一级策略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_l2_or_404(self, id: int, *, lock: bool = False) -> StrategyL2Model:
        stmt = select(StrategyL2Model).where(StrategyL2Model.id == id, StrategyL2Model.is_deleted.is_(False))
        row = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            raise CustomException(msg="二级策略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_dept_or_404(self, id: int) -> DeptModel:
        row = await self.db.scalar(
            select(DeptModel).where(DeptModel.id == id, DeptModel.is_deleted.is_(False), DeptModel.status == 0)
        )
        if row is None:
            raise CustomException(msg="部门不存在", code=RET.NOT_FOUND.code)
        return row

    async def _user_name_or_404(self, user_id: int | None) -> str | None:
        """校验人员存在并返回姓名快照；未传人员时返回 None。"""
        if user_id is None:
            return None
        user = await self.db.scalar(
            select(UserModel).where(UserModel.id == user_id, UserModel.is_deleted.is_(False), UserModel.status == 0)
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
