"""绩效业务 · 战略域服务编排。

数据来源是 P2 ETL 从妙搭迁入的真实四表；本层只做查询组装与写入校验，不造数据。

关键口径（与妙搭一致 / 已修正的缺陷）：
- 地图与仪表盘按季度监控事实展示一级策略进度，战略汇总仍使用既有平均值及最高风险规则。
- 二级策略保留目标与承接关系。
- 树筛选按展示名称（主将姓名 / 承接部门名）匹配，修复妙搭「前端传姓名、后端比 open_id/UUID」（G2）。
- 季度监控列表保留妙搭语义：所有 active 一级策略都出现在列表里，未填报的记录用季度目标兜底；
  读范围复用 P1，编辑权限仅授予战略维护身份。
"""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Literal, cast

from openpyxl import Workbook
from sqlalchemy import Select, and_, func, or_, select, true, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import (
    AUDIT_MODULE_STRATEGY,
    AUDIT_TYPE_EXPORT,
    INDEX_TYPE_STRATEGY,
    LEGACY_TRACKING_RISK_ALIAS,
    MODULE_CONTRACT,
    MODULE_QUARTERLY_TRACKING,
    PROGRESS_GRADE_PERCENT,
    RISK_SEVERITY_ORDER,
    ROLE_PRESIDENT_OFFICE_OPS,
    ROLE_STRATEGY_ADMIN,
    TRACKING_RISK_DISPLAY,
    TRACKING_RISK_STATUSES,
)
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.index.library_service import usable_index_conditions
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import (
    editor_dept_ids,
    get_user_role_codes,
    resolve_scope_dept_ids,
)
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
    DashboardLight,
    ImportAction,
    ImportSheet,
    StrategyCloneResultOut,
    StrategyCloneSchema,
    StrategyContractOptionSchema,
    StrategyCreateSchema,
    StrategyDashboardL1,
    StrategyDashboardL2,
    StrategyDashboardOptions,
    StrategyDashboardOut,
    StrategyDashboardQuery,
    StrategyDashboardSnapshot,
    StrategyDashboardStrategy,
    StrategyDashboardSummary,
    StrategyDashboardTrack,
    StrategyDeptOptionSchema,
    StrategyDeptRefSchema,
    StrategyImportCheckOut,
    StrategyImportCounts,
    StrategyImportL1Item,
    StrategyImportL2Item,
    StrategyImportResultOut,
    StrategyImportRowResult,
    StrategyImportSchema,
    StrategyImportStrategyItem,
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
    StrategySyncItem,
    StrategySyncPeriodOption,
    StrategySyncPreviewOut,
    StrategySyncResultOut,
    StrategySyncSchema,
    StrategyTrackingFieldChangeSchema,
    StrategyTrackingHistorySchema,
    StrategyTrackingOutSchema,
    StrategyTrackingQueryParam,
    StrategyTrackingSaveSchema,
    StrategyTrackingSnapshotSchema,
    StrategyTrackingStatsOut,
    StrategyTreeQueryParam,
    StrategyUpdateSchema,
    StrategyUserOptionSchema,
    SyncAction,
    TrackedQuarter,
    TrackingBriefOutSchema,
    strategy_period_year,
)
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

DASHBOARD_QUARTERS: tuple[TrackedQuarter, ...] = ("q1", "q2", "q3", "q4")
# 季度时间基准：Q1 25 / Q2 50 / Q3 75 / Q4 100（全年 100）；仅用于汇总灯态与导出
DASHBOARD_BENCHMARKS: dict[str, int] = {
    "q1": 25,
    "q2": 50,
    "q3": 75,
    "q4": 100,
    "year": 100,
}
# 汇总灯态的默认滞后阈值（百分点），不暴露给页面配置
SUMMARY_YELLOW_LAG, SUMMARY_RED_LAG = 5, 15
UNREPORTED = "unreported"
# 仪表盘/导出展示口径（P4.1 V2 原型仍沿用旧 7 态进度名称与 6 态风险名称）。
DASHBOARD_GRADE_LABELS = {
    "not_started": "未开始",
    "planning": "规划中",
    "mid_execution": "执行中",
    "steady_progress": "稳步推进",
    "final_stage": "收尾阶段",
    "completed": "已完成",
    "exceeded": "超额完成",
}
DASHBOARD_RISK_LABELS = {
    "normal": "正常",
    "attention": "关注",
    "warning": "预警",
    "risk": "风险",
    "severe": "严重",
    "closed": "已关闭",
    "unreported": "未填报",
}
# 5 态风险筛选兼容存量 6 态库值：筛选某态时同时命中可归并到它的旧值。
TRACKING_RISK_DB_VALUES = {
    "ahead": ("ahead",),
    "normal": ("normal", "closed"),
    "risk": ("risk", "attention", "warning"),
    "severe_delay": ("severe_delay", "severe"),
    "paused": ("paused",),
}


def progress_percent(grade: str | None) -> int:
    """进度档位 → 百分比；未知档位按 0 处理（妙搭 `getProgressPercent`）。"""
    if not grade:
        return 0
    return int(PROGRESS_GRADE_PERCENT.get(grade, 0))


def progress_grade_from_percent(percent: float) -> str:
    """进度百分比 → 7 态进度评价（P4.3 1215 文档区间标准）。"""
    if percent > 100:
        return "exceeded"
    if percent >= 100:
        return "completed"
    if percent > 75:
        return "final_stage"
    if percent > 50:
        return "steady_progress"
    if percent > 25:
        return "mid_execution"
    if percent > 0:
        return "planning"
    return "not_started"


def normalize_tracking_risk(risk: str | None) -> str:
    """季度监控 5 态风险归一：旧 6 态存量值映射到 5 态，非法值回落正常。"""
    if not risk:
        return "normal"
    normalized = LEGACY_TRACKING_RISK_ALIAS.get(risk, risk)
    return normalized if normalized in TRACKING_RISK_STATUSES else "normal"


def normalize_risk_status(risk: str | None) -> str:
    """仪表盘/地图展示用 6 态风险：5 态映射为 6 态；旧 6 态值原样保留。"""
    if not risk:
        return "normal"
    normalized = TRACKING_RISK_DISPLAY.get(risk, risk)
    return normalized if normalized in RISK_SEVERITY_ORDER else "normal"


def summary_light(
    percent: int | None, benchmark: int
) -> tuple[DashboardLight, int | None]:
    if percent is None:
        return UNREPORTED, None
    lag = percent - benchmark
    if lag <= -SUMMARY_RED_LAG:
        return "red", lag
    if lag <= -SUMMARY_YELLOW_LAG:
        return "yellow", lag
    return "green", lag


# 战略主数据（战略主题 / 一级策略 / 二级策略）维护角色。
STRATEGY_MASTER_DATA_ROLES = frozenset({ROLE_PRESIDENT_OFFICE_OPS, ROLE_STRATEGY_ADMIN})
# 季度进度填报角色。PDF 要求由「一级策略承接人或其指定填写人」填报，但一级策略的
# 指定填写人字段尚未入库（Excel 一列填 35/35，为多人员文本），无法按人授权；
# 在字段与授权规则确认前维持「主数据维护角色可填报」，不放宽到承接人/编辑者。
STRATEGY_TRACKING_FILL_ROLES = STRATEGY_MASTER_DATA_ROLES
# 年度生命周期操作（一键导入 / 复制上年 / 同步经营合约）只对系统管理员与战略管理角色开放，
# 总裁办运营在本页只读（1211 文档角色矩阵）。
STRATEGY_YEAR_ROLES = frozenset({ROLE_STRATEGY_ADMIN})
TRACKING_VALUES = tuple(StrategyTrackingSnapshotSchema.model_fields)
UNIQUE_STRATEGY_NAMES = frozenset(
    {
        "uq_strategy_year_name_active",
        "uq_strategy_l1_parent_name_active",
        "uq_strategy_l2_parent_name_active",
    }
)
UNIQUE_STRATEGY_CODES = frozenset(
    {
        "uq_strategy_year_code_active",
        "uq_strategy_l1_parent_code_active",
        "uq_strategy_l2_parent_code_active",
    }
)
# 合约目标行的年度目标值列长（`biz_contract_target.annual_target`），超长无法写入
CONTRACT_TARGET_MAX = 200
# 二级策略可编辑字段（手工维护与导入共用）
L2_EDITABLE_FIELDS = (
    "level1_id",
    "index_id",
    "code",
    "name",
    "annual_target",
    "q1_target",
    "q2_target",
    "q3_target",
    "q4_target",
    "measurement_dimension",
    "sort_order",
    "status",
)


def rows_by_code(rows: list[Any]) -> tuple[dict[str, Any], set[str]]:
    """按编号定位已有行；同年度内编号挂在不同上级下重复时记为歧义（无法唯一定位）。"""
    mapping: dict[str, Any] = {}
    ambiguous: set[str] = set()
    for row in rows:
        if row.code in mapping:
            ambiguous.add(row.code)
        mapping[row.code] = row
    return mapping, ambiguous


def contract_strategy_rows(dept_id: int, dept_name: str, year: int | None = None):
    """合约选项、同步与引用校验共享承接规则。

    优先匹配「对应签订经营合约部门（contract）」；未配置任何合约部门时退回
    「承接部门（host）」——历史数据/手工维护只选了承接部门，仍应能同步至合约。
    旧展示字段仅在完全没有结构化关系时兜底。
    """
    mapping = StrategyL2DeptModel
    live_mapping = select(mapping.id).where(
        mapping.strategy_l2_id == StrategyL2Model.id,
        mapping.is_deleted.is_(False),
    )
    contract_live = live_mapping.where(mapping.relation == DEPT_RELATION_CONTRACT)
    contract_match = contract_live.where(mapping.dept_id == dept_id)
    host_match = live_mapping.where(
        mapping.dept_id == dept_id, mapping.relation == DEPT_RELATION_HOST
    )
    stmt = (
        select(StrategyL2Model, StrategyL1Model.name)
        .join(StrategyL1Model, StrategyL1Model.id == StrategyL2Model.level1_id)
        .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
        .where(
            StrategyL2Model.is_deleted.is_(False),
            StrategyL2Model.status == "active",
            StrategyL1Model.is_deleted.is_(False),
            StrategyL1Model.status == "active",
            StrategyModel.is_deleted.is_(False),
            StrategyModel.status == "active",
            or_(
                contract_match.exists(),
                and_(
                    ~contract_live.exists(),
                    or_(
                        host_match.exists(),
                        and_(
                            ~live_mapping.exists(),
                            or_(
                                StrategyL2Model.dept_id == dept_id,
                                and_(
                                    StrategyL2Model.dept_id.is_(None),
                                    StrategyL2Model.dept_name == dept_name,
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        )
        .order_by(StrategyL2Model.sort_order, StrategyL2Model.id)
    )
    if year is not None:
        stmt = stmt.where(or_(StrategyModel.year == year, StrategyModel.year.is_(None)))
    return stmt


@dataclass
class _ImportPlan:
    """导入校验后的写入计划：已有行按编号定位，新行在写入阶段创建。"""

    results: list[StrategyImportRowResult]
    strategies: dict[str, StrategyModel]
    level1: dict[str, StrategyL1Model]
    strategy_items: list[
        tuple[StrategyImportStrategyItem, StrategyModel | None, int | None, str | None]
    ]
    level1_items: list[
        tuple[StrategyImportL1Item, StrategyL1Model | None, str, int | None, str | None]
    ]
    level2_items: list[
        tuple[StrategyImportL2Item, StrategyL2Model | None, str, int | None, list[int]]
    ]


@dataclass
class _SyncPlan:
    """同步计划：预览结果 + 每个部门待写入的 {二级策略ID: 目标值}。"""

    period: PeriodModel
    preview: StrategySyncPreviewOut
    values: dict[int, dict[str, str | None]]


class StrategyService:
    """战略域服务：三级树、统计、季度监控、战略支撑度。"""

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
        """编辑者被授权填报季度监控的部门（P6.1 纳入统一编制授权，不另建授权表）。"""
        return await editor_dept_ids(self.auth, self.db, MODULE_QUARTERLY_TRACKING)

    async def _can_fill_tracking(self) -> bool:
        """季度进度填报权：主数据维护角色，或持有 `quarterly_tracking` 授权的编辑者。"""
        if await self._has_role(STRATEGY_TRACKING_FILL_ROLES):
            return True
        return bool(await self._tracking_editor_depts())

    async def _require_maintainer(self) -> None:
        if not await self._can_maintain():
            raise CustomException(
                msg="当前身份仅可查看战略数据", code=RET.FORBIDDEN.code
            )

    async def _require_strategy_manager(self) -> None:
        """年度生命周期操作（导入 / 克隆 / 同步）：仅系统管理员与战略管理角色。"""
        if not await self._has_role(STRATEGY_YEAR_ROLES):
            raise CustomException(
                msg="仅系统管理员与战略管理角色可执行该操作", code=RET.FORBIDDEN.code
            )

    async def _require_tracking_writer(self) -> None:
        if not await self._can_fill_tracking():
            raise CustomException(
                msg="当前身份不可填报季度进度", code=RET.FORBIDDEN.code
            )

    async def _flush_strategy(self) -> None:
        try:
            await self.db.flush()
        except IntegrityError as exc:
            origin = getattr(exc.orig, "__cause__", None)
            constraint = getattr(origin, "constraint_name", None)
            if constraint in UNIQUE_STRATEGY_NAMES:
                raise CustomException(
                    msg="同一年度或上级下已存在同名策略", code=RET.CONFLICT.code
                ) from exc
            if constraint in UNIQUE_STRATEGY_CODES:
                raise CustomException(
                    msg="同一年度或上级下已存在相同编号的策略", code=RET.CONFLICT.code
                ) from exc
            raise

    @staticmethod
    def _active_year(model, year: int | None):
        """选定年度时严格按战略年度隔离；未指定年度才返回全部。"""
        return () if year is None else (model.year == year,)

    async def _current_year(self) -> int:
        """当前考核周期所在年度；没有当前周期时取自然年。"""
        start_date = await self.db.scalar(
            select(PeriodModel.start_date)
            .where(
                PeriodModel.is_current.is_(True),
                PeriodModel.is_deleted.is_(False),
                PeriodModel.status == 0,
            )
            .order_by(PeriodModel.id)
            .limit(1)
        )
        return start_date.year if start_date else datetime.now(UTC).year

    async def _assert_year_writable(self, year: int | None) -> None:
        """历史归档年度（早于当前考核年度）全表只读。"""
        if year is not None and year < await self._current_year():
            raise CustomException(
                msg="历史归档年度只读，不可维护", code=RET.CONFLICT.code
            )

    async def _l1_year(self, l1_id: int) -> int | None:
        return await self.db.scalar(
            select(StrategyModel.year)
            .join(StrategyL1Model, StrategyL1Model.strategy_id == StrategyModel.id)
            .where(StrategyL1Model.id == l1_id)
        )

    async def _next_code(self, prefix: str, year: int | None) -> str | None:
        """年度内顺延编号（S-26-01 / L1-26-01 / L2-26-01）；年度未知的存量行不生成。"""
        if year is None:
            return None
        if prefix == "S":
            stmt = select(StrategyModel.code).where(
                StrategyModel.year == year,
                StrategyModel.is_deleted.is_(False),
            )
        elif prefix == "L1":
            stmt = (
                select(StrategyL1Model.code)
                .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
                .where(
                    StrategyModel.year == year, StrategyL1Model.is_deleted.is_(False)
                )
            )
        else:
            stmt = (
                select(StrategyL2Model.code)
                .join(StrategyL1Model, StrategyL1Model.id == StrategyL2Model.level1_id)
                .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
                .where(
                    StrategyModel.year == year, StrategyL2Model.is_deleted.is_(False)
                )
            )
        pattern = re.compile(rf"^{prefix}-\d{{2,4}}-(\d+)$")
        codes = (await self.db.scalars(stmt)).all()
        seq = (
            max(
                (
                    int(match.group(1))
                    for code in codes
                    if (match := pattern.fullmatch(code or ""))
                ),
                default=0,
            )
            + 1
        )
        return f"{prefix}-{year % 100:02d}-{seq:02d}"

    # ==================== 战略树 / 统计 ====================

    async def tree(self, query: StrategyTreeQueryParam) -> list[StrategyOutSchema]:
        """战略三级树。`level` 控制展开层级，筛选参数一律按展示名称匹配。

        战略主题与一级策略是公司级主数据（旧系统同口径，不做部门隔离）；只有季度监控
        的编辑范围按「负责人 / 承接部门」收口，见 `tracking_page` / `tracking_save`。
        """
        strategy_stmt = select(StrategyModel).where(
            StrategyModel.is_deleted.is_(False),
            *self._status_filter(StrategyModel, query.include_inactive),
        )
        period, quarter, _ = await self._dashboard_period(
            StrategyDashboardQuery(**query.model_dump(), include_options=False)
        )
        strategy_stmt = strategy_stmt.where(
            *self._active_year(StrategyModel, strategy_period_year(period))
        )
        if query.strategy_owner:
            strategy_stmt = strategy_stmt.where(
                StrategyModel.leader_name.ilike(f"%{query.strategy_owner.strip()}%")
            )
        strategies = (
            await self.db.scalars(
                strategy_stmt.order_by(
                    StrategyModel.sort_order.asc(), StrategyModel.id.asc()
                )
            )
        ).all()
        if not strategies:
            return []

        l1_stmt = select(StrategyL1Model).where(
            StrategyL1Model.is_deleted.is_(False),
            *self._status_filter(StrategyL1Model, query.include_inactive),
            StrategyL1Model.strategy_id.in_([row.id for row in strategies]),
        )
        if query.level1_owner:
            l1_stmt = l1_stmt.where(
                StrategyL1Model.owner_name.ilike(f"%{query.level1_owner.strip()}%")
            )
        l1_rows = (
            await self.db.scalars(
                l1_stmt.order_by(
                    StrategyL1Model.sort_order.asc(), StrategyL1Model.id.asc()
                )
            )
        ).all()

        latest_tracking = await self._tracking_map(
            [row.id for row in l1_rows], period, quarter
        )

        l1_by_strategy: dict[int, list[StrategyL1Model]] = defaultdict(list)
        for row in l1_rows:
            l1_by_strategy[row.strategy_id].append(row)

        if query.level == "strategy_only":
            nodes = [
                self._build_strategy_node(
                    row, l1_by_strategy.get(row.id, []), latest_tracking
                )
                for row in strategies
            ]
            for node in nodes:
                node.children = []
            return nodes

        if query.level != "full":
            # 两层懒加载首屏：只带一级策略与下属数量，二级策略由 l2_children 按需加载
            child_counts = await self._l2_child_counts(
                [row.id for row in l1_rows], query
            )
            if query.dept_name:
                # 部门筛选后只保留有承接二级策略的一级策略与战略（与 full 层级同口径）
                l1_rows = [row for row in l1_rows if child_counts.get(row.id, 0)]
                visible_strategy_ids = {row.strategy_id for row in l1_rows}
                strategies = [
                    row for row in strategies if row.id in visible_strategy_ids
                ]
                l1_by_strategy = defaultdict(list)
                for row in l1_rows:
                    l1_by_strategy[row.strategy_id].append(row)
            return [
                self._build_strategy_node(
                    row,
                    l1_by_strategy.get(row.id, []),
                    latest_tracking,
                    child_counts=child_counts,
                )
                for row in strategies
            ]

        l2_rows: list[StrategyL2Model] = []
        if l1_rows:
            l2_stmt = select(StrategyL2Model).where(
                StrategyL2Model.level1_id.in_([row.id for row in l1_rows]),
                *self._active_l2_filters(query),
            )
            l2_rows = (
                await self.db.scalars(
                    l2_stmt.order_by(
                        StrategyL2Model.sort_order.asc(), StrategyL2Model.id.asc()
                    )
                )
            ).all()

        if query.dept_name:
            # 部门筛选后只保留有承接二级策略的一级策略与战略（妙搭同口径）
            visible_l1_ids = {row.level1_id for row in l2_rows}
            visible_strategy_ids = {
                row.strategy_id for row in l1_rows if row.id in visible_l1_ids
            }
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
        sync_map = await self._l2_sync_map(l2_rows)

        return [
            self._build_strategy_node(
                row,
                l1_by_strategy.get(row.id, []),
                latest_tracking,
                l2_by_l1=l2_by_l1,
                dept_map=dept_map,
                index_map=index_map,
                sync_map=sync_map,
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
            StrategyTreeQueryParam(
                **{**query.model_dump(), "period": period, "quarter": quarter}
            )
        )
        return StrategyMapOut(
            period=period,
            quarter=quarter,
            options=await self._dashboard_options(periods),
            tree=tree,
        )

    async def dashboard(self, query: StrategyDashboardQuery) -> StrategyDashboardOut:
        """P4.1 1215 V2 仪表盘：返回筛选范围内的战略/一级/二级明细，页面据此聚合统计卡与双环图。"""
        period, quarter, periods = await self._dashboard_period_v2(query)
        scope = await self._dashboard_scope(period, quarter, query.dept_name)
        options = (
            await self._dashboard_options(periods) if query.include_options else None
        )
        if options is not None:
            options.depts = await self._dashboard_orgs(period)
        return StrategyDashboardOut(
            period=period,
            quarter=quarter,
            summary=self._dashboard_summary(scope["level1"], scope["level2"], quarter),
            strategies=scope["strategies"],
            level1=scope["level1"],
            level2=scope["level2"],
            options=options,
        )

    async def dashboard_export(
        self, query: StrategyDashboardQuery
    ) -> tuple[bytes, str]:
        """导出战略执行简报：接口层按 `module_perf:strategy:export` 鉴权，导出写业务审计。"""
        period, quarter, _periods = await self._dashboard_period_v2(query)
        scope = await self._dashboard_scope(period, quarter, query.dept_name)
        content = await asyncio.to_thread(
            self._brief_workbook, period, quarter, query.dept_name, scope
        )
        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id if self.auth.user else None,
            operator_name=(self.auth.user.name or "") if self.auth.user else "",
            operation_module=AUDIT_MODULE_STRATEGY,
            operation_type=AUDIT_TYPE_EXPORT,
            target_type="strategy_dashboard",
            target_id=period,
            target_name="战略执行简报",
            change_summary=f"导出 {period or '—'} {quarter} 战略执行简报",
        )
        filename = f"战略执行简报-{period or '全部'}-{quarter.upper()}.xlsx"
        return content, filename

    async def _dashboard_period_v2(
        self, query: StrategyDashboardQuery
    ) -> tuple[str | None, TrackedQuarter, list[str]]:
        """仪表盘周期解析：默认最近年度；`year`（省略同义）表示全年度模式。"""
        periods = await self.tracking_periods()
        period = query.period or next(iter(periods), None)
        return period, query.quarter or "year", periods

    async def _dashboard_scope(
        self,
        period: str | None,
        quarter: TrackedQuarter,
        org: str | None,
    ) -> dict[str, list[Any]]:
        """按年度、统计周期与二级策略承接组织组装仪表盘明细。"""
        year = strategy_period_year(period)
        strategies = list(
            (
                await self.db.scalars(
                    select(StrategyModel)
                    .where(
                        StrategyModel.is_deleted.is_(False),
                        StrategyModel.status == "active",
                        *self._active_year(StrategyModel, year),
                    )
                    .order_by(StrategyModel.sort_order, StrategyModel.id)
                )
            ).all()
        )
        empty: dict[str, list[Any]] = {"strategies": [], "level1": [], "level2": []}
        if not strategies:
            return empty
        l1_rows = list(
            (
                await self.db.scalars(
                    select(StrategyL1Model)
                    .where(
                        StrategyL1Model.strategy_id.in_([row.id for row in strategies]),
                        StrategyL1Model.is_deleted.is_(False),
                        StrategyL1Model.status == "active",
                    )
                    .order_by(StrategyL1Model.sort_order, StrategyL1Model.id)
                )
            ).all()
        )
        if not l1_rows:
            return {
                "strategies": [self._dashboard_strategy(row) for row in strategies],
                "level1": [],
                "level2": [],
            }
        l2_rows = list(
            (
                await self.db.scalars(
                    select(StrategyL2Model)
                    .where(
                        StrategyL2Model.level1_id.in_([row.id for row in l1_rows]),
                        StrategyL2Model.is_deleted.is_(False),
                        StrategyL2Model.status == "active",
                    )
                    .order_by(StrategyL2Model.sort_order, StrategyL2Model.id)
                )
            ).all()
        )

        host_map = await self._l2_host_orgs([row.id for row in l2_rows])
        org_of = {
            row.id: (
                "、".join(host_map[row.id])
                if host_map.get(row.id)
                else (row.dept_name or None)
            )
            for row in l2_rows
        }
        if org:
            l2_rows = [row for row in l2_rows if org_of.get(row.id) == org]
            visible_l1_ids = {row.level1_id for row in l2_rows}
            l1_rows = [row for row in l1_rows if row.id in visible_l1_ids]
            visible_strategy_ids = {row.strategy_id for row in l1_rows}
            strategies = [row for row in strategies if row.id in visible_strategy_ids]
            if not l1_rows:
                return empty

        tracking_rows = list(
            (
                await self.db.scalars(
                    select(StrategyL1TrackingModel).where(
                        StrategyL1TrackingModel.strategy_l1_id.in_(
                            [row.id for row in l1_rows]
                        ),
                        StrategyL1TrackingModel.period == period,
                        StrategyL1TrackingModel.quarter.in_(DASHBOARD_QUARTERS),
                        StrategyL1TrackingModel.is_deleted.is_(False),
                    )
                )
            ).all()
        )
        tracking_by_l1: dict[int, dict[str, StrategyL1TrackingModel]] = defaultdict(
            dict
        )
        for row in tracking_rows:
            tracking_by_l1[row.strategy_l1_id][row.quarter] = row

        sync_map = await self._l2_sync_map(l2_rows)
        strategy_names = {row.id: row.name for row in strategies}
        level1: list[StrategyDashboardL1] = []
        for l1 in l1_rows:
            records = tracking_by_l1.get(l1.id, {})
            quarters: list[StrategyDashboardTrack] = []
            for item in DASHBOARD_QUARTERS:
                record = records.get(item)
                quarters.append(self._dashboard_track(l1, item, record))
            snapshot = self._dashboard_snapshot(quarters, quarter)
            level1.append(
                StrategyDashboardL1(
                    id=l1.id,
                    code=l1.code,
                    name=l1.name,
                    strategy_id=l1.strategy_id,
                    strategy_name=strategy_names.get(l1.strategy_id, ""),
                    chief=l1.owner_name,
                    annual_target=l1.annual_target,
                    q1_target=l1.q1_target,
                    q2_target=l1.q2_target,
                    q3_target=l1.q3_target,
                    q4_target=l1.q4_target,
                    snapshot=snapshot,
                    quarters=quarters,
                )
            )

        level2 = []
        for l2 in l2_rows:
            synced = sync_map.get(l2.id, [])
            level2.append(
                StrategyDashboardL2(
                    id=l2.id,
                    level1_id=l2.level1_id,
                    name=l2.name,
                    org=org_of.get(l2.id),
                    target=l2.annual_target,
                    contracted=bool(synced),
                    period=" & ".join(synced) if synced else None,
                )
            )
        return {
            "strategies": [self._dashboard_strategy(row) for row in strategies],
            "level1": level1,
            "level2": level2,
        }

    @staticmethod
    def _dashboard_strategy(row: StrategyModel) -> StrategyDashboardStrategy:
        return StrategyDashboardStrategy(
            id=row.id, code=row.code, name=row.name, chief=row.leader_name
        )

    @staticmethod
    def _dashboard_track(
        l1: StrategyL1Model,
        quarter: TrackedQuarter,
        record: StrategyL1TrackingModel | None,
    ) -> StrategyDashboardTrack:
        target = (
            record.quarterly_target
            if record is not None and record.quarterly_target
            else getattr(l1, f"{quarter}_target")
        )
        if record is None:
            return StrategyDashboardTrack(
                quarter=quarter,
                recorded=False,
                quarterly_target=target,
                risk=UNREPORTED,
            )
        return StrategyDashboardTrack(
            quarter=quarter,
            recorded=True,
            quarterly_target=target,
            percent=record.progress_percent,
            grade=record.progress_grade,
            risk=normalize_risk_status(record.risk_status),
            actual=record.quarterly_actual,
            risk_note=record.risk_description,
        )

    @staticmethod
    def _dashboard_snapshot(
        quarters: list[StrategyDashboardTrack], quarter: TrackedQuarter
    ) -> StrategyDashboardSnapshot:
        """全年度取 Q4→Q1 最新已填报季度；单季度严格取该季度快照。"""
        if quarter == "year":
            chosen = next((item for item in reversed(quarters) if item.recorded), None)
            if chosen is None:
                return StrategyDashboardSnapshot(risk=UNREPORTED)
        else:
            chosen = next(item for item in quarters if item.quarter == quarter)
        if not chosen.recorded:
            return StrategyDashboardSnapshot(
                quarter=chosen.quarter, recorded=False, risk=UNREPORTED
            )
        return StrategyDashboardSnapshot(
            quarter=chosen.quarter,
            recorded=True,
            percent=chosen.percent,
            grade=chosen.grade,
            risk=chosen.risk,
            actual=chosen.actual,
            risk_note=chosen.risk_note,
        )

    async def _l2_host_orgs(self, l2_ids: list[int]) -> dict[int, list[str]]:
        """二级策略 → 承接组织名称（relation=host，多部门保持原顺序）。"""
        if not l2_ids:
            return {}
        rows = (
            await self.db.execute(
                select(StrategyL2DeptModel.strategy_l2_id, DeptModel.name)
                .join(DeptModel, DeptModel.id == StrategyL2DeptModel.dept_id)
                .where(
                    StrategyL2DeptModel.is_deleted.is_(False),
                    StrategyL2DeptModel.relation == DEPT_RELATION_HOST,
                    StrategyL2DeptModel.strategy_l2_id.in_(l2_ids),
                    DeptModel.is_deleted.is_(False),
                )
                .order_by(StrategyL2DeptModel.strategy_l2_id, DeptModel.id)
            )
        ).all()
        result: dict[int, list[str]] = defaultdict(list)
        for l2_id, name in rows:
            if name:
                result[l2_id].append(name)
        return result

    async def _dashboard_orgs(self, period: str | None) -> list[str]:
        """仪表盘「二级策略承接组织」筛选项：所选年度启用二级策略的承接组织。"""
        year = strategy_period_year(period)
        rows = (
            await self.db.execute(
                select(StrategyL2Model.id, StrategyL2Model.dept_name)
                .join(StrategyL1Model, StrategyL1Model.id == StrategyL2Model.level1_id)
                .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
                .where(
                    StrategyL2Model.is_deleted.is_(False),
                    StrategyL2Model.status == "active",
                    StrategyL1Model.is_deleted.is_(False),
                    StrategyL1Model.status == "active",
                    StrategyModel.is_deleted.is_(False),
                    StrategyModel.status == "active",
                    *self._active_year(StrategyModel, year),
                )
            )
        ).all()
        if not rows:
            return []
        host_map = await self._l2_host_orgs([row.id for row in rows])
        orgs = {
            (
                "、".join(host_map[row.id])
                if host_map.get(row.id)
                else (row.dept_name or "")
            )
            for row in rows
        }
        return sorted(org for org in orgs if org)

    @staticmethod
    def _dashboard_summary(
        level1: list[StrategyDashboardL1],
        level2: list[StrategyDashboardL2],
        quarter: TrackedQuarter,
    ) -> StrategyDashboardSummary:
        """保留给分析类接口的汇总口径（V2 页面由前端按明细实时计算）。"""
        benchmark = DASHBOARD_BENCHMARKS.get(quarter, 100)
        reported = [item for item in level1 if item.snapshot.recorded]
        lights = [
            summary_light(
                item.snapshot.percent if item.snapshot.recorded else None, benchmark
            )[0]
            for item in level1
        ]
        return StrategyDashboardSummary(
            total=len(level1),
            reported=len(reported),
            unreported=len(level1) - len(reported),
            avg_progress=(
                round(
                    sum(item.snapshot.percent or 0 for item in reported) / len(reported)
                )
                if reported
                else 0
            ),
            green=sum(light == "green" for light in lights),
            yellow=sum(light == "yellow" for light in lights),
            red=sum(light == "red" for light in lights),
            contract_total=len(level2),
            contract_linked=sum(item.contracted for item in level2),
        )

    @staticmethod
    def _brief_workbook(
        period: str | None,
        quarter: TrackedQuarter,
        org: str | None,
        scope: dict[str, list[Any]],
    ) -> bytes:
        """构建战略执行简报（核心指标 / 一级策略监控清单 / 二级策略承接清单）。"""
        strategies, level1, level2 = (
            scope["strategies"],
            scope["level1"],
            scope["level2"],
        )
        contracted = sum(1 for item in level2 if item.contracted)
        rate = f"{round(contracted / len(level2) * 100)}%" if level2 else "0%"
        workbook = Workbook()
        kpi = workbook.active
        kpi.title = "核心指标"
        for row in (
            ("年度", period or ""),
            ("统计周期", "全年度" if quarter == "year" else quarter.upper()),
            ("二级策略承接组织", org or "全部承接组织"),
            ("公司战略数量", len(strategies)),
            ("一级策略数量", len(level1)),
            ("二级策略数量", len(level2)),
            ("二级策略合约承接率", rate),
            ("已落合约", contracted),
            ("待同步", len(level2) - contracted),
        ):
            kpi.append(list(row))
        monitor = workbook.create_sheet("一级策略监控清单")
        monitor.append(
            [
                "一级策略",
                "所属公司战略",
                "主将",
                "进度评价",
                "完成进度%",
                "风险状态评价",
                "最新季度达成情况",
                "来源季度",
            ]
        )
        l1_names = {item.id: item.name for item in level1}
        for item in level1:
            snap = item.snapshot
            monitor.append(
                [
                    item.name,
                    item.strategy_name,
                    item.chief or "",
                    (
                        DASHBOARD_GRADE_LABELS.get(snap.grade or "unreported", "未填报")
                        if snap.recorded
                        else "未填报"
                    ),
                    snap.percent if snap.recorded else "",
                    DASHBOARD_RISK_LABELS.get(snap.risk, "未填报"),
                    snap.actual or "",
                    snap.quarter or "",
                ]
            )
        contract = workbook.create_sheet("二级策略承接清单")
        contract.append(
            ["二级策略", "所属一级策略", "承接组织", "年度目标", "经营合约承接状态"]
        )
        for item in level2:
            contract.append(
                [
                    item.name,
                    l1_names.get(item.level1_id, ""),
                    item.org or "",
                    item.target or "",
                    f"已落合约 ({item.period})" if item.contracted else "待同步",
                ]
            )
        buffer = BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    async def _dashboard_period(
        self, query: StrategyDashboardQuery
    ) -> tuple[str | None, TrackedQuarter, list[str]]:
        if query.period and query.quarter and not query.include_options:
            return query.period, query.quarter, []
        tracking = StrategyL1TrackingModel
        stmt = (
            select(tracking.period, tracking.quarter)
            .where(tracking.is_deleted.is_(False))
            .distinct()
        )
        if query.period and not query.include_options:
            stmt = stmt.where(tracking.period == query.period)
        rows = (await self.db.execute(stmt.order_by(tracking.period.desc()))).all()
        periods = sorted(
            {row.period for row in rows} | await self._strategy_periods(), reverse=True
        )
        period = query.period or next(iter(periods), None)
        quarters = {row.quarter for row in rows if row.period == period}
        quarter = query.quarter or next(
            (item for item in reversed(DASHBOARD_QUARTERS) if item in quarters),
            "year" if "year" in quarters else "q1",
        )
        return period, quarter, periods

    @staticmethod
    def _status_filter(model, include_inactive: bool):
        """启用过滤：维护入口可带出已停用记录以便重新启用。"""
        return () if include_inactive else (model.status == "active",)

    @staticmethod
    def _active_l2_filters(query: StrategyTreeQueryParam):
        filters = [
            StrategyL2Model.is_deleted.is_(False),
            *StrategyService._status_filter(StrategyL2Model, query.include_inactive),
        ]
        if query.dept_name:
            keyword = f"%{query.dept_name.strip()}%"
            mapped_ids = (
                select(StrategyL2DeptModel.strategy_l2_id)
                .join(DeptModel, DeptModel.id == StrategyL2DeptModel.dept_id)
                .where(
                    StrategyL2DeptModel.is_deleted.is_(False),
                    DeptModel.name.ilike(keyword),
                )
            )
            filters.append(
                or_(
                    StrategyL2Model.dept_name.ilike(keyword),
                    StrategyL2Model.id.in_(mapped_ids),
                )
            )
        return filters

    async def _dashboard_options(self, periods: list[str]) -> StrategyDashboardOptions:
        def names(model, column):
            return select(column).where(
                model.is_deleted.is_(False),
                model.status == "active",
                column.is_not(None),
                column != "",
            )

        leaders = await self.db.scalars(
            names(StrategyModel, StrategyModel.leader_name)
            .distinct()
            .order_by(StrategyModel.leader_name)
        )
        owners = await self.db.scalars(
            names(StrategyL1Model, StrategyL1Model.owner_name)
            .distinct()
            .order_by(StrategyL1Model.owner_name)
        )
        dept_names = names(StrategyL2Model, StrategyL2Model.dept_name).union(
            select(DeptModel.name)
            .join(StrategyL2DeptModel, StrategyL2DeptModel.dept_id == DeptModel.id)
            .join(
                StrategyL2Model,
                StrategyL2Model.id == StrategyL2DeptModel.strategy_l2_id,
            )
            .where(
                StrategyL2DeptModel.is_deleted.is_(False),
                *self._active_l2_filters(StrategyDashboardQuery()),
            )
        )
        depts = await self.db.scalars(
            dept_names.order_by(dept_names.selected_columns[0])
        )
        return StrategyDashboardOptions(
            periods=periods,
            current_period=periods[0] if periods else None,
            current_year=await self._current_year(),
            strategy_owners=list(leaders),
            level1_owners=list(owners),
            depts=list(depts),
        )

    async def stats(self, year: int | None = None) -> StrategyStatsOutSchema:
        strategy_rows = (
            await self.db.execute(
                select(
                    StrategyModel.id, StrategyModel.leader_id, StrategyModel.leader_name
                ).where(
                    StrategyModel.is_deleted.is_(False),
                    StrategyModel.status == "active",
                    *self._active_year(StrategyModel, year),
                )
            )
        ).all()
        if not strategy_rows:
            return StrategyStatsOutSchema()
        strategy_ids = [row.id for row in strategy_rows]
        l1_rows = (
            await self.db.execute(
                select(
                    StrategyL1Model.id,
                    StrategyL1Model.owner_id,
                    StrategyL1Model.owner_name,
                ).where(
                    StrategyL1Model.strategy_id.in_(strategy_ids),
                    StrategyL1Model.is_deleted.is_(False),
                    StrategyL1Model.status == "active",
                )
            )
        ).all()
        l1_ids = [row.id for row in l1_rows]
        level2_count = 0
        if l1_ids:
            level2_count = int(
                await self.db.scalar(
                    select(func.count())
                    .select_from(StrategyL2Model)
                    .where(
                        StrategyL2Model.level1_id.in_(l1_ids),
                        StrategyL2Model.is_deleted.is_(False),
                        StrategyL2Model.status == "active",
                    )
                )
                or 0
            )
        owners = {
            (row.leader_id, None if row.leader_id else row.leader_name)
            for row in strategy_rows
            if row.leader_id or row.leader_name
        } | {
            (row.owner_id, None if row.owner_id else row.owner_name)
            for row in l1_rows
            if row.owner_id or row.owner_name
        }
        return StrategyStatsOutSchema(
            strategy_count=len(strategy_rows),
            level1_count=len(l1_rows),
            level2_count=level2_count,
            owner_count=len(owners),
        )

    async def _tracking_map(
        self,
        l1_ids: list[int],
        period: str | None,
        quarter: str,
    ) -> dict[int, StrategyL1TrackingModel]:
        if not l1_ids or not period:
            return {}
        rows = await self.db.scalars(
            select(StrategyL1TrackingModel).where(
                StrategyL1TrackingModel.strategy_l1_id.in_(l1_ids),
                StrategyL1TrackingModel.period == period,
                StrategyL1TrackingModel.quarter == quarter,
                StrategyL1TrackingModel.is_deleted.is_(False),
            )
        )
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
        sync_map: dict[int, list[str]] | None = None,
    ) -> StrategyOutSchema:
        """组装战略节点：进度取下属一级策略平均，风险取最高严重度（妙搭同口径）。"""
        percents = [
            (
                latest_tracking[item.id].progress_percent
                if item.id in latest_tracking
                else 0
            )
            for item in own_l1
        ]
        average = sum(percents) / len(percents) if percents else 0
        risk = "normal"
        highest = RISK_SEVERITY_ORDER[risk]
        for item in own_l1:
            candidate = normalize_risk_status(
                latest_tracking[item.id].risk_status
                if item.id in latest_tracking
                else None
            )
            score = RISK_SEVERITY_ORDER.get(candidate, 1)
            if score > highest:
                risk, highest = candidate, score

        node = StrategyOutSchema.model_validate(row)
        node.progress_percent = int(
            average + 0.5
        )  # Math.round 半入，避免 Python 银行家舍入
        node.progress_grade = progress_grade_from_percent(average)
        node.risk_status = risk
        node.children = [
            self._build_l1_node(
                item,
                (l2_by_l1 or {}).get(item.id, []),
                latest_tracking.get(item.id),
                dept_map,
                index_map,
                child_count=(child_counts or {}).get(item.id, 0),
                sync_map=sync_map,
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
        sync_map: dict[int, list[str]] | None = None,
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
        node.children = self._l2_nodes(
            l2_rows, dept_map or {}, index_map or {}, sync_map
        )
        return node

    @staticmethod
    def _l2_nodes(
        rows: list[StrategyL2Model],
        dept_map: dict[int, list[StrategyDeptRefSchema]],
        index_map: dict[int, StrategyIndexRefSchema],
        sync_map: dict[int, list[str]] | None = None,
    ) -> list[StrategyL2OutSchema]:
        """二级策略行 → 响应节点（补承接部门、已绑定指标与 P5 同步状态）；树接口与按需加载接口共用。"""
        nodes: list[StrategyL2OutSchema] = []
        for item in rows:
            child = StrategyL2OutSchema.model_validate(item)
            child.depts = dept_map.get(item.id, [])
            child.index = index_map.get(item.id)
            child.synced_periods = (sync_map or {}).get(item.id, [])
            nodes.append(child)
        return nodes

    async def _l2_sync_map(self, rows: list[StrategyL2Model]) -> dict[int, list[str]]:
        """二级策略 → 已同步的经营合约周期编码。

        以合约目标行为唯一事实来源（`source='strategy'` 且锚定 `strategy_level2_id`），
        不另存同步标记，避免与 P5 编制结果漂移。
        """
        if not rows:
            return {}
        from app.modules.perf.contract.contract_service import SOURCE_STRATEGY

        keys = {str(row.id) for row in rows} | {row.uuid for row in rows}
        synced = (
            await self.db.execute(
                select(ContractTargetModel.strategy_level2_id, PeriodModel.period_code)
                .join(
                    ContractModel, ContractModel.id == ContractTargetModel.contract_id
                )
                .join(PeriodModel, PeriodModel.id == ContractModel.period_id)
                .where(
                    ContractTargetModel.source == SOURCE_STRATEGY,
                    ContractTargetModel.is_deleted.is_(False),
                    ContractTargetModel.strategy_level2_id.in_(keys),
                    ContractModel.is_deleted.is_(False),
                )
                .distinct()
            )
        ).all()
        by_key: dict[str, set[str]] = defaultdict(set)
        for key, period_code in synced:
            by_key[key].add(period_code)
        return {
            row.id: sorted(by_key.get(str(row.id), set()) | by_key.get(row.uuid, set()))
            for row in rows
        }

    async def _l2_child_counts(
        self, l1_ids: list[int], query: StrategyTreeQueryParam
    ) -> dict[int, int]:
        """一级策略 → 下属二级策略数；筛选口径与 full 层级完全一致。"""
        if not l1_ids:
            return {}
        rows = (
            await self.db.execute(
                select(StrategyL2Model.level1_id, func.count())
                .where(
                    StrategyL2Model.level1_id.in_(l1_ids),
                    *self._active_l2_filters(query),
                )
                .group_by(StrategyL2Model.level1_id)
            )
        ).all()
        return {level1_id: int(count) for level1_id, count in rows}

    async def l2_children(
        self,
        l1_ids: list[int],
        *,
        include_inactive: bool = False,
        dept_name: str | None = None,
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
                        StrategyTreeQueryParam(
                            include_inactive=include_inactive, dept_name=dept_name
                        )
                    ),
                )
                .order_by(
                    StrategyL2Model.level1_id,
                    StrategyL2Model.sort_order.asc(),
                    StrategyL2Model.id.asc(),
                )
            )
        ).all()
        ids = [row.id for row in rows]
        nodes = self._l2_nodes(
            rows,
            await self._l2_dept_map(ids),
            await self._l2_index_map(ids),
            await self._l2_sync_map(rows),
        )
        result: dict[int, list[StrategyL2OutSchema]] = {l1_id: [] for l1_id in l1_ids}
        for node in nodes:
            result[node.level1_id].append(node)
        return result

    async def filter_options(self) -> StrategyDashboardOptions:
        """策略管理页筛选项：只查周期与人员/部门选项，不跑仪表盘的统计与明细。"""
        return await self._dashboard_options(await self.tracking_periods())

    async def _l2_dept_map(
        self, l2_ids: list[int]
    ) -> dict[int, list[StrategyDeptRefSchema]]:
        """批量取二级策略 → 承接部门，避免树接口按节点逐条查询。"""
        if not l2_ids:
            return {}
        rows = (
            await self.db.execute(
                select(
                    StrategyL2DeptModel.strategy_l2_id,
                    StrategyL2DeptModel.dept_id,
                    DeptModel.name,
                    StrategyL2DeptModel.relation,
                )
                .join(DeptModel, DeptModel.id == StrategyL2DeptModel.dept_id)
                .where(
                    StrategyL2DeptModel.is_deleted.is_(False),
                    StrategyL2DeptModel.strategy_l2_id.in_(l2_ids),
                )
                .order_by(
                    StrategyL2DeptModel.strategy_l2_id,
                    StrategyL2DeptModel.relation,
                    DeptModel.id,
                )
            )
        ).all()
        result: dict[int, list[StrategyDeptRefSchema]] = {}
        for l2_id, dept_id, dept_name, relation in rows:
            result.setdefault(l2_id, []).append(
                StrategyDeptRefSchema(
                    dept_id=dept_id, dept_name=dept_name, relation=relation
                )
            )
        return result

    async def _l2_index_map(
        self, l2_ids: list[int]
    ) -> dict[int, StrategyIndexRefSchema]:
        """批量取二级策略已绑定的正式指标；失效指标保留引用并标记 `usable=False`。"""
        if not l2_ids:
            return {}
        rows = (
            await self.db.execute(
                select(
                    StrategyL2Model.id,
                    IndexLibraryModel.id,
                    IndexLibraryModel.uuid,
                    IndexLibraryModel.version,
                    IndexLibraryModel.code,
                    IndexLibraryModel.name,
                    and_(*usable_index_conditions(datetime.now(UTC))).label("usable"),
                )
                .outerjoin(
                    IndexLibraryModel, IndexLibraryModel.id == StrategyL2Model.index_id
                )
                .where(StrategyL2Model.id.in_(l2_ids))
            )
        ).all()
        return {
            l2_id: StrategyIndexRefSchema(
                id=index_id,
                uuid=uuid,
                version=version,
                code=code,
                name=name,
                usable=bool(usable),
            )
            for l2_id, index_id, uuid, version, code, name, usable in rows
            if index_id is not None
        }

    # ==================== 季度监控 ====================

    async def tracking_periods(self) -> list[str]:
        periods = await self.db.scalars(
            select(StrategyL1TrackingModel.period)
            .where(
                StrategyL1TrackingModel.is_deleted.is_(False),
            )
            .distinct()
        )
        return sorted(set(periods) | await self._strategy_periods(), reverse=True)

    async def _strategy_periods(self) -> set[str]:
        years = await self.db.scalars(
            select(StrategyModel.year)
            .where(
                StrategyModel.is_deleted.is_(False),
                StrategyModel.status == "active",
                StrategyModel.year.is_not(None),
            )
            .distinct()
        )
        return {f"{year}年度" for year in years}

    async def _latest_quarter(self, period: str | None) -> TrackedQuarter:
        """与 `_dashboard_period` 相同的季度回落规则：最近有填报的季度优先，其次全年，最后 Q1。"""
        stmt = select(StrategyL1TrackingModel.quarter).where(
            StrategyL1TrackingModel.is_deleted.is_(False)
        )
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
        rows = (
            await self.db.execute(
                select(UserModel.id, UserModel.name).where(UserModel.id.in_(ids)),
            )
        ).all()
        return dict(rows)

    @staticmethod
    def _host_dept_matches(dept_ids: list[int] | set[int]):
        return (
            select(StrategyL2DeptModel.id)
            .join(
                StrategyL2Model,
                StrategyL2Model.id == StrategyL2DeptModel.strategy_l2_id,
            )
            .where(
                StrategyL2Model.level1_id == StrategyL1Model.id,
                StrategyL2Model.status == "active",
                StrategyL2Model.is_deleted.is_(False),
                StrategyL2DeptModel.dept_id.in_(dept_ids),
                StrategyL2DeptModel.relation == DEPT_RELATION_HOST,
                StrategyL2DeptModel.is_deleted.is_(False),
            )
            .exists()
        )

    async def tracking_page(
        self,
        page_no: int,
        page_size: int,
        search: StrategyTrackingQueryParam,
    ) -> PageResultSchema[StrategyTrackingOutSchema]:
        """季度监控分页列表：所有 active 一级策略都出现，未填报行用季度目标兜底。

        分页与数据范围过滤全部下推到 SQL，避免先全量装载再在内存切片。
        季度省略时按仪表盘同一口径回落到本周期最近填报季度，保证三个页面打开时看到同一份数据。
        """
        maintainer, editor_depts, quarter, join_conditions, conditions = (
            await self._tracking_scope(search)
        )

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
                func.count()
                .filter(StrategyL2Model.index_id.is_not(None))
                .label("index_bound_count"),
            )
            .where(
                StrategyL2Model.level1_id == StrategyL1Model.id,
                StrategyL2Model.is_deleted.is_(False),
                StrategyL2Model.status == "active",
            )
            .lateral()
        )
        # 列表 + 总数 + 更新人姓名 + 指标关联统计一次往返取回：窗口函数算总数；
        # 只有翻到空页（页码越界）才补一次计数，total 语义与单独计数一致。
        rows = (
            await self.db.execute(
                select(
                    StrategyL1Model,
                    StrategyModel.name,
                    StrategyL1TrackingModel,
                    UserModel.name,
                    index_stats.c.level2_count,
                    index_stats.c.index_bound_count,
                    func.count().over().label("total"),
                )
                .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
                .outerjoin(StrategyL1TrackingModel, and_(*join_conditions))
                .outerjoin(
                    UserModel,
                    UserModel.id
                    == func.coalesce(
                        StrategyL1TrackingModel.updated_id,
                        StrategyL1TrackingModel.created_id,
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
            total = int(
                await self.db.scalar(
                    select(func.count()).select_from(base_stmt.subquery())
                )
                or 0
            )
        if total == 0:
            return PageResultSchema[StrategyTrackingOutSchema](
                page_no=page_no, page_size=page_size, total=0, has_next=False, items=[]
            )

        items: list[StrategyTrackingOutSchema] = []
        for (
            l1,
            strategy_name,
            tracking,
            updated_by_name,
            level2_count,
            index_bound_count,
            _total,
        ) in rows:
            default_target = (
                getattr(l1, f"{quarter}_target")
                if quarter in ("q1", "q2", "q3", "q4")
                else l1.annual_target
            )
            level2_count, index_bound_count = int(level2_count or 0), int(
                index_bound_count or 0
            )
            # 编辑者按部门授权，只能编辑本部门已建立的跟踪行；一级策略级（dept_id 为空）行
            # 影响多个承接部门，编辑者不能改（避免 A 部门改到 B 部门的结果）。
            row_editable = maintainer or bool(
                tracking is not None
                and tracking.dept_id is not None
                and tracking.dept_id in editor_depts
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
                    quarterly_target=(
                        tracking.quarterly_target
                        if tracking and tracking.quarterly_target
                        else default_target
                    ),
                    quarterly_actual=tracking.quarterly_actual if tracking else None,
                    progress_grade=(
                        tracking.progress_grade if tracking else "not_started"
                    ),
                    progress_percent=tracking.progress_percent if tracking else 0,
                    risk_status=(
                        normalize_tracking_risk(tracking.risk_status)
                        if tracking
                        else "normal"
                    ),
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

    async def _tracking_scope(self, search: StrategyTrackingQueryParam):
        """列表与统计卡共用的数据范围与筛选条件，保证两处口径完全一致。"""
        maintainer = await self._has_role(STRATEGY_TRACKING_FILL_ROLES)
        editor_depts = set() if maintainer else await self._tracking_editor_depts()
        scope = (
            None
            if maintainer
            else await resolve_scope_dept_ids(
                self.auth, self.db, MODULE_QUARTERLY_TRACKING
            )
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
            StrategyModel.is_deleted.is_(False),
            StrategyModel.status == "active",
            *self._active_year(StrategyModel, strategy_period_year(search.period)),
        ]
        if search.dept_id is not None:
            conditions.append(
                or_(
                    StrategyL1TrackingModel.dept_id == search.dept_id,
                    and_(
                        StrategyL1TrackingModel.dept_id.is_(None),
                        self._host_dept_matches([search.dept_id]),
                    ),
                )
            )
        if search.l1_id:
            conditions.append(StrategyL1Model.id == search.l1_id)
        if search.owner_name:
            conditions.append(
                StrategyL1Model.owner_name.ilike(f"%{search.owner_name.strip()}%")
            )
        if search.risk_status:
            if search.risk_status in ("not_reported", UNREPORTED):
                conditions.append(StrategyL1TrackingModel.id.is_(None))
            else:
                conditions.append(
                    StrategyL1TrackingModel.risk_status.in_(
                        TRACKING_RISK_DB_VALUES.get(
                            search.risk_status, (search.risk_status,)
                        )
                    )
                )
        if search.progress_grade:
            if search.progress_grade in ("not_reported", UNREPORTED):
                conditions.append(StrategyL1TrackingModel.id.is_(None))
            else:
                conditions.append(
                    StrategyL1TrackingModel.progress_grade == search.progress_grade
                )
        if search.keyword:
            keyword = f"%{search.keyword.strip()}%"
            conditions.append(
                or_(
                    StrategyL1Model.name.ilike(keyword),
                    StrategyModel.name.ilike(keyword),
                    StrategyL1Model.owner_name.ilike(keyword),
                    StrategyL1TrackingModel.quarterly_actual.ilike(keyword),
                )
            )
        if scope is not None:
            conditions.append(
                or_(
                    StrategyL1Model.owner_id == user_id,
                    StrategyL1TrackingModel.dept_id.in_(scope),
                    and_(
                        StrategyL1TrackingModel.dept_id.is_(None),
                        self._host_dept_matches(scope),
                    ),
                )
            )
        return maintainer, editor_depts, quarter, join_conditions, conditions

    async def tracking_stats(
        self, search: StrategyTrackingQueryParam
    ) -> StrategyTrackingStatsOut:
        """季度监控 4 张统计卡：全量口径，不受分页影响。"""
        _maintainer, _editor_depts, _quarter, join_conditions, conditions = (
            await self._tracking_scope(search)
        )
        total_stmt = (
            select(
                func.count().label("total"),
                func.count()
                .filter(StrategyL1TrackingModel.id.is_not(None))
                .label("recorded"),
            )
            .select_from(StrategyL1Model)
            .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
            .outerjoin(StrategyL1TrackingModel, and_(*join_conditions))
            .where(*conditions)
        )
        total, recorded = (await self.db.execute(total_stmt)).one()
        risk_rows = (
            await self.db.execute(
                select(StrategyL1TrackingModel.risk_status, func.count())
                .select_from(StrategyL1Model)
                .join(StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id)
                .join(StrategyL1TrackingModel, and_(*join_conditions))
                .where(*conditions)
                .group_by(StrategyL1TrackingModel.risk_status)
            )
        ).all()
        counts = dict.fromkeys(TRACKING_RISK_STATUSES, 0)
        for status, count in risk_rows:
            normalized = normalize_tracking_risk(status)
            if normalized in counts:
                counts[normalized] += int(count)
        return StrategyTrackingStatsOut(
            total=int(total or 0),
            recorded=int(recorded or 0),
            pending=max(0, int(total or 0) - int(recorded or 0)),
            **counts,
        )

    async def tracking_save(self, data: StrategyTrackingSaveSchema) -> int:
        """在同一事务内锁定一级策略、校验整批并只为实际变更保留历史。"""
        await self._require_tracking_writer()
        maintainer = await self._has_role(STRATEGY_TRACKING_FILL_ROLES)
        editor_depts = set() if maintainer else await self._tracking_editor_depts()
        user_id = self.auth.user.id
        l1_ids = {item.strategy_l1_id for item in data.items}
        keys = {(item.strategy_l1_id, item.period, item.quarter) for item in data.items}
        parents = dict(
            (
                await self.db.execute(
                    select(StrategyL1Model.id, StrategyModel.year)
                    .join(
                        StrategyModel, StrategyModel.id == StrategyL1Model.strategy_id
                    )
                    .where(
                        StrategyL1Model.id.in_(l1_ids),
                        StrategyL1Model.is_deleted.is_(False),
                        StrategyL1Model.status == "active",
                        StrategyModel.is_deleted.is_(False),
                        StrategyModel.status == "active",
                    )
                    .order_by(StrategyL1Model.id)
                    .with_for_update(of=StrategyL1Model)
                )
            ).all()
        )
        if set(parents) != l1_ids:
            raise CustomException(
                msg="一级策略或所属战略不存在或未启用", code=RET.NOT_FOUND.code
            )

        rows = await self.db.scalars(
            select(StrategyL1TrackingModel).where(
                tuple_(
                    StrategyL1TrackingModel.strategy_l1_id,
                    StrategyL1TrackingModel.period,
                    StrategyL1TrackingModel.quarter,
                ).in_(sorted(keys)),
            )
        )
        records = {(row.strategy_l1_id, row.period, row.quarter): row for row in rows}
        dept_names = await self._dept_name_map(
            {item.dept_id for item in data.items if item.dept_id is not None}
        )
        assignments = (
            set(
                (
                    await self.db.execute(
                        select(StrategyL2Model.level1_id, StrategyL2DeptModel.dept_id)
                        .join(
                            StrategyL2DeptModel,
                            StrategyL2DeptModel.strategy_l2_id == StrategyL2Model.id,
                        )
                        .where(
                            StrategyL2Model.level1_id.in_(l1_ids),
                            StrategyL2Model.is_deleted.is_(False),
                            StrategyL2Model.status == "active",
                            StrategyL2DeptModel.is_deleted.is_(False),
                            StrategyL2DeptModel.relation == DEPT_RELATION_HOST,
                            StrategyL2DeptModel.dept_id.in_(dept_names),
                        )
                    )
                ).tuples()
            )
            if dept_names
            else set()
        )
        for item in data.items:
            key = (item.strategy_l1_id, item.period, item.quarter)
            row = records.get(key)
            year = strategy_period_year(item.period)
            if year is None and row is None:
                raise CustomException(
                    msg="新增季度监控须使用四位战略年度", code=RET.PARAMERR.code
                )
            if (
                parents[item.strategy_l1_id]
                and year != parents[item.strategy_l1_id]
                and (year or row is None)
            ):
                raise CustomException(
                    msg="跟踪年度与所属战略年度不一致", code=RET.PARAMERR.code
                )
            if item.dept_id is not None and item.dept_id not in dept_names:
                raise CustomException(
                    msg="承接部门不存在或未启用", code=RET.NOT_FOUND.code
                )
            if not maintainer:
                # 编辑者必须显式携带授权部门；不允许用空 dept_id 把部门行改成一级策略级行
                # （否则一次保存就能把本部门结果扩散成全员可见）。
                if item.dept_id is None or item.dept_id not in editor_depts:
                    raise CustomException(
                        msg="无权填报该部门的季度监控", code=RET.FORBIDDEN.code
                    )
                # 已有行属于其他部门（或一级策略级行）时不允许借 UPSERT 改写归属：
                # 授权部门恰好也承接同一策略时，否则 A 部门编辑者能把 B 部门的结果改成自己的。
                if row is not None and row.dept_id != item.dept_id:
                    raise CustomException(
                        msg="无权修改其他部门已填报的季度监控", code=RET.FORBIDDEN.code
                    )
            if (
                item.dept_id is not None
                and (row is None or item.dept_id != row.dept_id)
                and (item.strategy_l1_id, item.dept_id) not in assignments
            ):
                raise CustomException(
                    msg="所选部门未承接该一级策略的下级策略", code=RET.PARAMERR.code
                )
            revision = row.revision if row else 0
            if (
                item.expected_revision is not None
                and item.expected_revision != revision
            ):
                raise CustomException(
                    msg="跟踪版本已变化，请刷新后重试", code=RET.CONFLICT.code
                )

        for item in data.items:
            key = (item.strategy_l1_id, item.period, item.quarter)
            row = records.get(key)
            values = item.model_dump(include=set(TRACKING_VALUES), exclude_unset=True)
            values.pop("dept_name", None)
            if "dept_id" in values:
                values["dept_name"] = dept_names.get(item.dept_id)
            if row is None:
                self.db.add(
                    StrategyL1TrackingModel(
                        strategy_l1_id=key[0],
                        period=key[1],
                        quarter=key[2],
                        created_id=user_id,
                        updated_id=user_id,
                        **values,
                    )
                )
                continue
            before = StrategyTrackingSnapshotSchema.model_validate(
                row, from_attributes=True
            ).model_dump()
            if not row.is_deleted and all(
                before[name] == value for name, value in values.items()
            ):
                continue
            self.db.add(
                StrategyTrackingRevisionModel(
                    tracking_id=row.id,
                    revision=row.revision,
                    snapshot=before,
                    created_id=row.updated_id or row.created_id,
                    created_time=row.updated_time,
                )
            )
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
        row = await self.db.scalar(
            select(StrategyL1TrackingModel).where(
                StrategyL1TrackingModel.id == id,
                StrategyL1TrackingModel.is_deleted.is_(False),
            )
        )
        if row is None:
            raise CustomException(msg="跟踪记录不存在", code=RET.NOT_FOUND.code)
        historical_scope = None
        if not await self._has_role(STRATEGY_TRACKING_FILL_ROLES):
            scope = await resolve_scope_dept_ids(
                self.auth, self.db, MODULE_QUARTERLY_TRACKING
            )
            l1 = await self._get_l1_or_404(row.strategy_l1_id)
            if scope is not None and l1.owner_id != self.auth.user.id:
                inherited_scope = row.dept_id is None and await self.db.scalar(
                    select(self._host_dept_matches(scope))
                    .select_from(StrategyL1Model)
                    .where(
                        StrategyL1Model.id == row.strategy_l1_id,
                    )
                )
                if row.dept_id not in scope and not inherited_scope:
                    raise CustomException(
                        msg="无权查看该跟踪记录", code=RET.FORBIDDEN.code
                    )
                historical_scope = {*scope, None} if inherited_scope else set(scope)
        versions = await self.db.scalars(
            select(StrategyTrackingRevisionModel)
            .where(
                StrategyTrackingRevisionModel.tracking_id == id,
                StrategyTrackingRevisionModel.is_deleted.is_(False),
            )
            .order_by(StrategyTrackingRevisionModel.revision.desc())
        )
        entries = [
            (
                row.revision,
                StrategyTrackingSnapshotSchema.model_validate(
                    row, from_attributes=True
                ),
                row.updated_time,
                row.updated_id or row.created_id,
            ),
            *(
                (
                    version.revision,
                    StrategyTrackingSnapshotSchema.model_validate(version.snapshot),
                    version.created_time,
                    version.created_id,
                )
                for version in versions
                if historical_scope is None
                or version.snapshot.get("dept_id") in historical_scope
            ),
        ]
        user_names = await self._user_name_map(
            {updated_by for *_rest, updated_by in entries}
        )
        return [
            StrategyTrackingHistorySchema(
                revision=revision,
                snapshot=snapshot,
                changes=(
                    self._tracking_changes(entries[index + 1][1], snapshot)
                    if index + 1 < len(entries)
                    else []
                ),
                updated_at=updated_at,
                updated_by=updated_by,
                updated_by_name=user_names.get(updated_by) if updated_by else None,
            )
            for index, (revision, snapshot, updated_at, updated_by) in enumerate(
                entries
            )
        ]

    @staticmethod
    def _tracking_changes(
        before: StrategyTrackingSnapshotSchema,
        after: StrategyTrackingSnapshotSchema,
    ) -> list[StrategyTrackingFieldChangeSchema]:
        """相邻版本字段差异；部门名称仅是 ID 的快照，部门未变时不单独计数。"""
        changes: list[StrategyTrackingFieldChangeSchema] = []
        for field in TRACKING_VALUES:
            old, new = getattr(before, field), getattr(after, field)
            if field == "dept_name" and before.dept_id == after.dept_id:
                continue
            if old != new:
                changes.append(
                    StrategyTrackingFieldChangeSchema(
                        field=field, before=old, after=new
                    )
                )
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
                    DeptModel.status == 0,
                    DeptModel.parent_id.is_(None),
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
        return [
            StrategyDeptOptionSchema(value=dept_id, label=name)
            for dept_id, name in rows
        ]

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
        self,
        dept_id: int,
        year: int | None = None,
        period_id: int | None = None,
    ) -> list[StrategyContractOptionSchema]:
        """按部门与年度返回稳定策略 UUID、版本及其 P3 正式指标引用。"""
        dept = await self._get_dept_or_404(dept_id)
        scope = await resolve_scope_dept_ids(
            self.auth, self.db, module=MODULE_CONTRACT, period_id=period_id
        )
        if (
            scope is not None
            and dept.id not in scope
            and not await self._can_maintain()
        ):
            raise CustomException(
                msg="无权查看该部门的战略承接", code=RET.FORBIDDEN.code
            )
        if period_id is not None:
            period = await self.db.get(PeriodModel, period_id)
            if period is None or period.is_deleted or period.status != 0:
                raise CustomException(
                    msg="考核周期不存在或未启用", code=RET.NOT_FOUND.code
                )
            period_year = period.start_date.year if period.start_date else None
            if year is not None and period_year is not None and year != period_year:
                raise CustomException(
                    msg="战略年度与考核周期不一致", code=RET.PARAMERR.code
                )
            year = year or period_year
        stmt = (
            contract_strategy_rows(dept.id, dept.name, year)
            .outerjoin(
                IndexLibraryModel,
                IndexLibraryModel.id == StrategyL2Model.index_id,
            )
            .add_columns(
                StrategyModel.year,
                IndexLibraryModel,
                and_(*usable_index_conditions(datetime.now(UTC))).label("usable"),
            )
        )
        rows = (await self.db.execute(stmt)).all()
        dept_map = await self._l2_dept_map([row.id for row, *_ in rows])

        def contract_dept_names(l2_id: int) -> list[str]:
            refs = dept_map.get(l2_id, [])
            contract = [
                ref.dept_name for ref in refs if ref.relation == DEPT_RELATION_CONTRACT
            ]
            return contract or [
                ref.dept_name for ref in refs if ref.relation == DEPT_RELATION_HOST
            ]

        return [
            StrategyContractOptionSchema(
                id=row.id,
                uuid=row.uuid,
                name=row.name,
                year=strategy_year,
                level1_id=row.level1_id,
                level1_name=level1_name or "",
                annual_target=row.annual_target,
                measurement_dimension=row.measurement_dimension,
                version=row.version,
                index=(
                    StrategyIndexRefSchema(
                        id=index.id,
                        uuid=index.uuid,
                        code=index.code,
                        name=index.name,
                        version=index.version,
                        usable=bool(usable),
                    )
                    if index is not None
                    else None
                ),
                dept_names=contract_dept_names(row.id),
            )
            for row, level1_name, strategy_year, index, usable in rows
        ]

    async def _validate_strategy_index(self, index_id: int | None) -> None:
        if index_id is None:
            return
        index = await self.db.scalar(
            select(IndexLibraryModel.id)
            .where(
                IndexLibraryModel.id == index_id,
                IndexLibraryModel.index_type == INDEX_TYPE_STRATEGY,
                *usable_index_conditions(datetime.now(UTC)),
            )
            .with_for_update()
        )
        if index is None:
            raise CustomException(
                msg="请选择已生效的正式战略指标", code=RET.PARAMERR.code
            )

    @staticmethod
    def _reject_null_patch(payload: dict, *required: str) -> None:
        if any(name in payload and payload[name] is None for name in required):
            raise CustomException(
                msg="策略名称、状态、排序和所属层级不可置空", code=RET.PARAMERR.code
            )

    async def create_strategy(self, data: StrategyCreateSchema) -> StrategyOutSchema:
        await self._require_maintainer()
        leader_name = await self._user_name_or_404(data.leader_id)
        year = data.year if data.year is not None else await self._current_year()
        await self._assert_year_writable(year)
        row = StrategyModel(
            code=data.code or await self._next_code("S", year),
            name=data.name,
            year=year,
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

    async def update_strategy(
        self, id: int, data: StrategyUpdateSchema
    ) -> StrategyOutSchema:
        await self._require_maintainer()
        row = await self._get_strategy_or_404(id, lock=True)
        await self._assert_year_writable(row.year)
        payload = data.model_dump(exclude_unset=True)
        self._reject_null_patch(
            payload,
            "name",
            "status",
            "sort_order",
            "year",
            "strategy_id",
            "level1_id",
            "host_dept_ids",
            "contract_dept_ids",
        )
        if "year" in payload and payload["year"] != row.year:
            if row.year is not None:
                raise CustomException(
                    msg="已归档的战略年度不可更改", code=RET.CONFLICT.code
                )
            await self._assert_year_writable(payload["year"])
            row.year = payload["year"]
        if "leader_id" in payload:
            row.leader_name = await self._user_name_or_404(payload["leader_id"])
        for field in (
            "code",
            "name",
            "theme",
            "overview",
            "leader_id",
            "sort_order",
            "status",
        ):
            if field in payload:
                setattr(row, field, payload[field])
        row.updated_id = self.auth.user.id
        await self._flush_strategy()
        await self.db.refresh(row)
        return StrategyOutSchema.model_validate(row)

    async def delete_strategy(self, id: int) -> None:
        await self._require_maintainer()
        row = await self._get_strategy_or_404(id, lock=True)
        await self._assert_year_writable(row.year)
        children = await self.db.scalar(
            select(func.count(StrategyL1Model.id)).where(
                StrategyL1Model.strategy_id == row.id,
                StrategyL1Model.is_deleted.is_(False),
            )
        )
        if children:
            raise CustomException(
                msg="该战略下仍有一级策略，请先删除下级", code=RET.CONFLICT.code
            )
        self._soft_delete(row)
        await self._flush_strategy()

    async def create_l1(self, data: StrategyL1CreateSchema) -> StrategyL1OutSchema:
        await self._require_maintainer()
        strategy = await self._get_strategy_or_404(data.strategy_id, lock=True)
        await self._assert_year_writable(strategy.year)
        owner_name = await self._user_name_or_404(data.owner_id)
        leader_name = await self._user_name_or_404(data.leader_id)
        row = StrategyL1Model(
            **data.model_dump(exclude={"code", "owner_id", "leader_id"}),
            code=data.code or await self._next_code("L1", strategy.year),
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

    async def update_l1(
        self, id: int, data: StrategyL1UpdateSchema
    ) -> StrategyL1OutSchema:
        await self._require_maintainer()
        row = await self._get_l1_or_404(id, lock=True)
        await self._assert_year_writable(await self._l1_year(row.id))
        payload = data.model_dump(exclude_unset=True)
        self._reject_null_patch(
            payload,
            "name",
            "status",
            "sort_order",
            "year",
            "strategy_id",
            "level1_id",
            "host_dept_ids",
            "contract_dept_ids",
        )
        if "strategy_id" in payload and payload["strategy_id"] != row.strategy_id:
            target = await self._get_strategy_or_404(payload["strategy_id"], lock=True)
            source = await self._get_strategy_or_404(row.strategy_id)
            if target.year != source.year:
                raise CustomException(
                    msg="一级策略不可跨年度转移", code=RET.CONFLICT.code
                )
        if "owner_id" in payload:
            row.owner_name = await self._user_name_or_404(payload["owner_id"])
        if "leader_id" in payload:
            row.leader_name = await self._user_name_or_404(payload["leader_id"])
        for field in (
            "strategy_id",
            "code",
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
        await self._assert_year_writable(await self._l1_year(row.id))
        children = await self.db.scalar(
            select(func.count(StrategyL2Model.id)).where(
                StrategyL2Model.level1_id == row.id,
                StrategyL2Model.is_deleted.is_(False),
            )
        )
        if children:
            raise CustomException(
                msg="该一级策略下仍有二级策略，请先删除下级", code=RET.CONFLICT.code
            )
        self._soft_delete(row)
        await self._flush_strategy()

    async def create_l2(self, data: StrategyL2CreateSchema) -> StrategyL2OutSchema:
        await self._require_maintainer()
        await self._get_l1_or_404(data.level1_id, lock=True)
        year = await self._l1_year(data.level1_id)
        await self._assert_year_writable(year)
        await self._validate_strategy_index(data.index_id)
        row = StrategyL2Model(
            **data.model_dump(exclude={"code", "host_dept_ids", "contract_dept_ids"}),
            code=data.code or await self._next_code("L2", year),
            created_id=self.auth.user.id,
            updated_id=self.auth.user.id,
        )
        self.db.add(row)
        await self._flush_strategy()
        await self._sync_l2_depts(row, data.host_dept_ids, data.contract_dept_ids)
        await self._flush_strategy()
        await self.db.refresh(row)
        return await self._l2_out(row)

    async def update_l2(
        self, id: int, data: StrategyL2UpdateSchema
    ) -> StrategyL2OutSchema:
        await self._require_maintainer()
        row = await self._get_l2_or_404(id, lock=True)
        await self._assert_year_writable(await self._l1_year(row.level1_id))
        payload = data.model_dump(exclude_unset=True)
        self._reject_null_patch(
            payload,
            "name",
            "status",
            "sort_order",
            "year",
            "strategy_id",
            "level1_id",
            "host_dept_ids",
            "contract_dept_ids",
        )
        if "level1_id" in payload and payload["level1_id"] != row.level1_id:
            target = await self._get_l1_or_404(payload["level1_id"], lock=True)
            source = await self._get_l1_or_404(row.level1_id)
            if target.strategy_id != source.strategy_id:
                years = set(
                    await self.db.scalars(
                        select(StrategyModel.year).where(
                            StrategyModel.id.in_(
                                [target.strategy_id, source.strategy_id]
                            ),
                        )
                    )
                )
                if len(years) > 1:
                    raise CustomException(
                        msg="二级策略不可跨年度转移", code=RET.CONFLICT.code
                    )
        if "index_id" in payload and payload["index_id"] != row.index_id:
            await self._validate_strategy_index(payload["index_id"])
        changed = await self._apply_l2(
            row,
            {field: payload[field] for field in L2_EDITABLE_FIELDS if field in payload},
            payload.get("host_dept_ids"),
            payload.get("contract_dept_ids"),
        )
        if changed:
            row.updated_id = self.auth.user.id
        await self._flush_strategy()
        await self.db.refresh(row)
        return await self._l2_out(row)

    async def delete_l2(self, id: int) -> None:
        await self._require_maintainer()
        row = await self._get_l2_or_404(id, lock=True)
        await self._assert_year_writable(await self._l1_year(row.level1_id))
        if (await self._l2_sync_map([row])).get(row.id):
            raise CustomException(
                msg="该二级策略已同步至经营合约，不可删除", code=RET.CONFLICT.code
            )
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
        out.synced_periods = (await self._l2_sync_map([row])).get(row.id, [])
        return out

    async def _apply_l2(
        self,
        row: StrategyL2Model,
        values: dict[str, Any],
        host_ids: list[int] | None,
        contract_ids: list[int] | None,
    ) -> bool:
        """写入二级策略字段与承接部门（提交哪一侧就全量替换哪一侧）；返回是否有变更。

        有变更时策略版本 +1，合约模块按 `uuid + version` 识别引用内容变化。
        """
        changed = False
        for name, value in values.items():
            if getattr(row, name) != value:
                setattr(row, name, value)
                changed = True
        if host_ids is not None or contract_ids is not None:
            current = await self._l2_dept_ids(row.id)
            host = host_ids if host_ids is not None else current[DEPT_RELATION_HOST]
            contract = (
                contract_ids
                if contract_ids is not None
                else current[DEPT_RELATION_CONTRACT]
            )
            if set(host) != set(current[DEPT_RELATION_HOST]) or set(contract) != set(
                current[DEPT_RELATION_CONTRACT]
            ):
                await self._sync_l2_depts(row, host, contract)
                changed = True
        if changed:
            row.version += 1
        return changed

    async def _l2_dept_ids(self, l2_id: int) -> dict[str, list[int]]:
        rows = (
            await self.db.execute(
                select(StrategyL2DeptModel.relation, StrategyL2DeptModel.dept_id).where(
                    StrategyL2DeptModel.strategy_l2_id == l2_id,
                    StrategyL2DeptModel.is_deleted.is_(False),
                )
            )
        ).all()
        result: dict[str, list[int]] = {
            DEPT_RELATION_HOST: [],
            DEPT_RELATION_CONTRACT: [],
        }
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
            raise CustomException(
                msg=f"承接部门不存在：{missing}", code=RET.NOT_FOUND.code
            )

        mappings = await self.db.scalars(
            select(StrategyL2DeptModel).where(
                StrategyL2DeptModel.strategy_l2_id == row.id,
            )
        )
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
            self.db.add(
                StrategyL2DeptModel(
                    strategy_l2_id=row.id, dept_id=dept_id, relation=relation
                )
            )

        primary = (host or contract or [None])[0]
        row.dept_id = primary
        row.dept_name = name_map.get(primary) if primary else None

    async def _get_strategy_or_404(
        self, id: int, *, lock: bool = False
    ) -> StrategyModel:
        stmt = select(StrategyModel).where(
            StrategyModel.id == id, StrategyModel.is_deleted.is_(False)
        )
        row = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            raise CustomException(msg="战略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_l1_or_404(self, id: int, *, lock: bool = False) -> StrategyL1Model:
        stmt = select(StrategyL1Model).where(
            StrategyL1Model.id == id, StrategyL1Model.is_deleted.is_(False)
        )
        row = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            raise CustomException(msg="一级策略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_l2_or_404(self, id: int, *, lock: bool = False) -> StrategyL2Model:
        stmt = select(StrategyL2Model).where(
            StrategyL2Model.id == id, StrategyL2Model.is_deleted.is_(False)
        )
        row = await self.db.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            raise CustomException(msg="二级策略不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_dept_or_404(self, id: int) -> DeptModel:
        row = await self.db.scalar(
            select(DeptModel).where(
                DeptModel.id == id,
                DeptModel.is_deleted.is_(False),
                DeptModel.status == 0,
            )
        )
        if row is None:
            raise CustomException(msg="部门不存在", code=RET.NOT_FOUND.code)
        return row

    async def _user_name_or_404(self, user_id: int | None) -> str | None:
        """校验人员存在并返回姓名快照；未传人员时返回 None。"""
        if user_id is None:
            return None
        user = await self.db.scalar(
            select(UserModel).where(
                UserModel.id == user_id,
                UserModel.is_deleted.is_(False),
                UserModel.status == 0,
            )
        )
        if user is None:
            raise CustomException(msg="所选人员不存在", code=RET.NOT_FOUND.code)
        return user.name

    # ==================== 年度生命周期：一键导入 / 复制上年 / 同步经营合约 ====================

    async def import_check(self, data: StrategyImportSchema) -> StrategyImportCheckOut:
        """导入前校验预览：逐行给出新增 / 更新 / 异常，不写库。"""
        await self._require_strategy_manager()
        await self._assert_year_writable(data.year)
        plan = await self._import_plan(data)
        return StrategyImportCheckOut(
            year=data.year,
            valid=not any(row.action == "error" for row in plan.results),
            rows=plan.results,
        )

    async def import_strategy(
        self, data: StrategyImportSchema
    ) -> StrategyImportResultOut:
        """三表联动导入：按编号新增或更新，同一事务内写入三张主表。"""
        await self._require_strategy_manager()
        await self._assert_year_writable(data.year)
        plan = await self._import_plan(data)
        errors = [row.message for row in plan.results if row.action == "error"]
        if errors:
            suffix = f" 等 {len(errors)} 处异常" if len(errors) > 5 else ""
            raise CustomException(
                msg="；".join(errors[:5]) + suffix, code=RET.PARAMERR.code
            )

        user_id = self.auth.user.id
        created, updated = StrategyImportCounts(), StrategyImportCounts()
        for item, row, leader_id, leader_name in plan.strategy_items:
            if row is None:
                row = StrategyModel(
                    code=item.code,
                    name=item.name,
                    year=data.year,
                    overview=item.overview,
                    leader_id=leader_id,
                    leader_name=leader_name,
                    created_id=user_id,
                    updated_id=user_id,
                )
                self.db.add(row)
                created.strategy += 1
            else:
                row.name, row.overview = item.name, item.overview
                row.leader_id, row.leader_name = leader_id, leader_name
                row.updated_id = user_id
                updated.strategy += 1
            plan.strategies[item.code] = row
        await self._flush_strategy()

        for item, row, strategy_code, owner_id, owner_name in plan.level1_items:
            values = {
                "strategy_id": plan.strategies[strategy_code].id,
                "name": item.name,
                "annual_target": item.annual_target,
                "q1_target": item.q1_target,
                "q2_target": item.q2_target,
                "q3_target": item.q3_target,
                "q4_target": item.q4_target,
                "owner_id": owner_id,
                "owner_name": owner_name,
            }
            if row is None:
                row = StrategyL1Model(
                    code=item.code, created_id=user_id, updated_id=user_id, **values
                )
                self.db.add(row)
                created.level1 += 1
            else:
                for name, value in values.items():
                    setattr(row, name, value)
                row.updated_id = user_id
                updated.level1 += 1
            plan.level1[item.code] = row
        await self._flush_strategy()

        new_l2: list[tuple[StrategyL2Model, list[int]]] = []
        for item, row, level1_code, index_id, dept_ids in plan.level2_items:
            values = {
                "level1_id": plan.level1[level1_code].id,
                "index_id": index_id,
                "name": item.name,
                "annual_target": item.annual_target,
                "q1_target": item.q1_target,
                "q2_target": item.q2_target,
                "q3_target": item.q3_target,
                "q4_target": item.q4_target,
            }
            if row is None:
                row = StrategyL2Model(
                    code=item.code, created_id=user_id, updated_id=user_id, **values
                )
                self.db.add(row)
                created.level2 += 1
                new_l2.append((row, dept_ids))
            else:
                if await self._apply_l2(row, values, dept_ids, dept_ids):
                    row.updated_id = user_id
                updated.level2 += 1
        await self._flush_strategy()
        for row, dept_ids in new_l2:
            await self._sync_l2_depts(row, dept_ids, dept_ids)
        await self._flush_strategy()
        return StrategyImportResultOut(year=data.year, created=created, updated=updated)

    async def _import_plan(self, data: StrategyImportSchema) -> _ImportPlan:
        """校验导入数据并解析人员 / 部门 / 指标引用；异常只记录到逐行结果里，不抛错。"""
        year = data.year
        results: list[StrategyImportRowResult] = []

        def record(
            sheet: ImportSheet,
            item: Any,
            action: ImportAction,
            message: str | None = None,
        ) -> None:
            results.append(
                StrategyImportRowResult(
                    sheet=sheet,
                    row=item.row,
                    code=item.code,
                    name=item.name,
                    action=action,
                    message=message,
                )
            )

        strategies = {
            row.code: row
            for row in (
                await self.db.scalars(
                    select(StrategyModel).where(
                        StrategyModel.year == year,
                        StrategyModel.is_deleted.is_(False),
                        StrategyModel.code.is_not(None),
                    )
                )
            ).all()
        }
        level1, ambiguous_l1 = rows_by_code(
            list(
                (
                    await self.db.scalars(
                        select(StrategyL1Model)
                        .join(
                            StrategyModel,
                            StrategyModel.id == StrategyL1Model.strategy_id,
                        )
                        .where(
                            StrategyModel.year == year,
                            StrategyL1Model.is_deleted.is_(False),
                            StrategyL1Model.code.is_not(None),
                        )
                    )
                ).all()
            )
        )
        level2, ambiguous_l2 = rows_by_code(
            list(
                (
                    await self.db.scalars(
                        select(StrategyL2Model)
                        .join(
                            StrategyL1Model,
                            StrategyL1Model.id == StrategyL2Model.level1_id,
                        )
                        .join(
                            StrategyModel,
                            StrategyModel.id == StrategyL1Model.strategy_id,
                        )
                        .where(
                            StrategyModel.year == year,
                            StrategyL2Model.is_deleted.is_(False),
                            StrategyL2Model.code.is_not(None),
                        )
                    )
                ).all()
            )
        )

        person_names = {
            item.leader_name for item in data.strategies if item.leader_name
        } | {item.owner_name for item in data.level1 if item.owner_name}
        users: dict[str, list[int]] = defaultdict(list)
        if person_names:
            for user_id, name in (
                await self.db.execute(
                    select(UserModel.id, UserModel.name).where(
                        UserModel.name.in_(person_names),
                        UserModel.is_deleted.is_(False),
                        UserModel.status == 0,
                    )
                )
            ).all():
                users[name].append(user_id)
        dept_names = {name for item in data.level2 for name in item.dept_names}
        depts: dict[str, int] = {}
        if dept_names:
            depts = dict(
                (
                    await self.db.execute(
                        select(DeptModel.name, DeptModel.id)
                        .join(
                            DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id
                        )
                        .where(
                            DeptModel.name.in_(dept_names),
                            DeptModel.is_deleted.is_(False),
                            DeptModel.status == 0,
                        )
                    )
                ).all()
            )
        indicator_codes = {
            item.indicator_code for item in data.level2 if item.indicator_code
        }
        indexes: dict[str, int] = {}
        if indicator_codes:
            indexes = dict(
                (
                    await self.db.execute(
                        select(IndexLibraryModel.code, IndexLibraryModel.id).where(
                            IndexLibraryModel.code.in_(indicator_codes),
                            IndexLibraryModel.index_type == INDEX_TYPE_STRATEGY,
                            *usable_index_conditions(datetime.now(UTC)),
                        )
                    )
                ).all()
            )

        def person(name: str | None) -> tuple[int | None, str | None, str | None]:
            """姓名 → (用户ID, 姓名, 错误原因)。"""
            if not name:
                return None, None, None
            ids = users.get(name, [])
            if not ids:
                return None, None, f"人员「{name}」不存在或已停用"
            if len(ids) > 1:
                return None, None, f"人员「{name}」存在多名同名用户，无法唯一定位"
            return ids[0], name, None

        seen: dict[ImportSheet, set[str]] = {
            "strategy": set(),
            "level1": set(),
            "level2": set(),
        }
        file_codes = {
            "strategy": {item.code for item in data.strategies if item.code},
            "level1": {item.code for item in data.level1 if item.code},
            "level2": {item.code for item in data.level2 if item.code},
        }
        strategy_items: list[
            tuple[
                StrategyImportStrategyItem, StrategyModel | None, int | None, str | None
            ]
        ] = []
        level1_items: list[
            tuple[
                StrategyImportL1Item,
                StrategyL1Model | None,
                str,
                int | None,
                str | None,
            ]
        ] = []
        level2_items: list[
            tuple[
                StrategyImportL2Item, StrategyL2Model | None, str, int | None, list[int]
            ]
        ] = []

        for item in data.strategies:
            leader_id, leader_name, error = person(item.leader_name)
            if not item.code:
                error = error or "战略编号不能为空"
            elif not item.name:
                error = error or "公司战略名称不能为空"
            elif item.year is not None and item.year != year:
                error = error or f"年度须为 {year}"
            elif item.code in seen["strategy"]:
                error = error or "战略编号在导入文件中重复"
            if error:
                record("strategy", item, "error", error)
                continue
            seen["strategy"].add(item.code)
            existing = strategies.get(item.code)
            record("strategy", item, "update" if existing else "create")
            strategy_items.append((item, existing, leader_id, leader_name))

        for item in data.level1:
            owner_id, owner_name, error = person(item.owner_name)
            if not item.code:
                error = error or "一级策略编号不能为空"
            elif not item.name:
                error = error or "一级策略名称不能为空"
            elif item.code in seen["level1"]:
                error = error or "一级策略编号在导入文件中重复"
            elif item.code in ambiguous_l1:
                error = error or "一级策略编号在现有数据中重复，无法定位"
            elif not item.strategy_code:
                error = error or "所属战略编号不能为空"
            elif (
                item.strategy_code not in strategies
                and item.strategy_code not in file_codes["strategy"]
            ):
                error = error or f"所属战略编号「{item.strategy_code}」不存在"
            if error:
                record("level1", item, "error", error)
                continue
            seen["level1"].add(item.code)
            existing = level1.get(item.code)
            record("level1", item, "update" if existing else "create")
            level1_items.append(
                (item, existing, item.strategy_code, owner_id, owner_name)
            )

        for item in data.level2:
            error = None
            if not item.code:
                error = "二级策略编号不能为空"
            elif not item.name:
                error = "二级策略名称不能为空"
            elif item.code in seen["level2"]:
                error = "二级策略编号在导入文件中重复"
            elif item.code in ambiguous_l2:
                error = "二级策略编号在现有数据中重复，无法定位"
            elif not item.level1_code:
                error = "上级一级策略编号不能为空"
            elif (
                item.level1_code not in level1
                and item.level1_code not in file_codes["level1"]
            ):
                error = f"上级一级策略编号「{item.level1_code}」不存在"
            elif not item.dept_names:
                error = "承接部门不能为空"
            else:
                missing = [name for name in item.dept_names if name not in depts]
                if missing:
                    error = f"承接部门不存在或未启用：{'、'.join(missing)}"
            index_id = None
            if not error and item.indicator_code:
                index_id = indexes.get(item.indicator_code)
                if index_id is None:
                    error = f"指标编号「{item.indicator_code}」不在已生效的战略指标库中"
            if error:
                record("level2", item, "error", error)
                continue
            seen["level2"].add(item.code)
            existing = level2.get(item.code)
            record("level2", item, "update" if existing else "create")
            level2_items.append(
                (
                    item,
                    existing,
                    item.level1_code,
                    index_id,
                    [depts[name] for name in dict.fromkeys(item.dept_names)],
                )
            )

        return _ImportPlan(
            results=results,
            strategies=strategies,
            level1=level1,
            strategy_items=strategy_items,
            level1_items=level1_items,
            level2_items=level2_items,
        )

    async def clone_year(self, data: StrategyCloneSchema) -> StrategyCloneResultOut:
        """把源年度的三层战略树（含年度与 Q1–Q4 目标）克隆到空的新年度，并重新生成编号。

        新年度的二级策略没有合约目标行，P5 同步状态与季度监控进度自然回到初始。
        """
        await self._require_strategy_manager()
        await self._assert_year_writable(data.target_year)
        if data.source_year == data.target_year:
            raise CustomException(
                msg="源年度与目标年度不能相同", code=RET.PARAMERR.code
            )
        if await self.db.scalar(
            select(func.count(StrategyModel.id)).where(
                StrategyModel.year == data.target_year,
                StrategyModel.is_deleted.is_(False),
            )
        ):
            raise CustomException(
                msg="目标年度已存在战略数据，无法重复初始化", code=RET.CONFLICT.code
            )
        source = await self.tree(
            StrategyTreeQueryParam(year=data.source_year, level="full")
        )
        if not source:
            raise CustomException(msg="源年度没有可克隆的战略", code=RET.NOT_FOUND.code)

        user_id = self.auth.user.id
        suffix = f"{data.target_year % 100:02d}"
        l1_nodes: list[tuple[StrategyModel, Any]] = []
        l2_nodes: list[tuple[StrategyL1Model, Any]] = []
        for seq, node in enumerate(source, start=1):
            strategy = StrategyModel(
                year=data.target_year,
                code=f"S-{suffix}-{seq:02d}",
                name=node.name,
                theme=node.theme,
                overview=node.overview,
                leader_id=node.leader_id,
                leader_name=node.leader_name,
                sort_order=node.sort_order,
                status=node.status,
                created_id=user_id,
                updated_id=user_id,
            )
            self.db.add(strategy)
            l1_nodes.extend((strategy, child) for child in node.children)
        await self._flush_strategy()

        for seq, (strategy, node) in enumerate(l1_nodes, start=1):
            row = StrategyL1Model(
                strategy_id=strategy.id,
                code=f"L1-{suffix}-{seq:02d}",
                name=node.name,
                measurement_dimension=node.measurement_dimension,
                annual_target=node.annual_target,
                q1_target=node.q1_target,
                q2_target=node.q2_target,
                q3_target=node.q3_target,
                q4_target=node.q4_target,
                owner_id=node.owner_id,
                owner_name=node.owner_name,
                leader_id=node.leader_id,
                leader_name=node.leader_name,
                sort_order=node.sort_order,
                status=node.status,
                created_id=user_id,
                updated_id=user_id,
            )
            self.db.add(row)
            l2_nodes.extend((row, child) for child in node.children)
        await self._flush_strategy()

        new_l2: list[tuple[StrategyL2Model, list[int], list[int]]] = []
        for seq, (l1, node) in enumerate(l2_nodes, start=1):
            row = StrategyL2Model(
                level1_id=l1.id,
                code=f"L2-{suffix}-{seq:02d}",
                index_id=node.index_id,
                name=node.name,
                annual_target=node.annual_target,
                q1_target=node.q1_target,
                q2_target=node.q2_target,
                q3_target=node.q3_target,
                q4_target=node.q4_target,
                measurement_dimension=node.measurement_dimension,
                sort_order=node.sort_order,
                status=node.status,
                created_id=user_id,
                updated_id=user_id,
            )
            self.db.add(row)
            new_l2.append(
                (
                    row,
                    [
                        ref.dept_id
                        for ref in node.depts
                        if ref.relation == DEPT_RELATION_HOST
                    ],
                    [
                        ref.dept_id
                        for ref in node.depts
                        if ref.relation == DEPT_RELATION_CONTRACT
                    ],
                )
            )
        await self._flush_strategy()
        for row, host_ids, contract_ids in new_l2:
            await self._sync_l2_depts(row, host_ids, contract_ids)
        await self._flush_strategy()
        return StrategyCloneResultOut(
            source_year=data.source_year,
            target_year=data.target_year,
            strategies=len(source),
            level1=len(l1_nodes),
            level2=len(l2_nodes),
        )

    async def sync_periods(self, year: int) -> list[StrategySyncPeriodOption]:
        """年度内可用于同步的半年度合约周期（26H1 / 26H2）。"""
        await self._require_strategy_manager()
        periods = await self.db.scalars(
            select(PeriodModel)
            .where(
                PeriodModel.is_deleted.is_(False),
                PeriodModel.status == 0,
            )
            .order_by(PeriodModel.start_date, PeriodModel.id)
        )
        options = []
        for period in periods:
            half, period_year = self._half_year(period)
            if half is not None and period_year == year:
                options.append(
                    StrategySyncPeriodOption(
                        period_code=period.period_code, name=period.name, half=half
                    )
                )
        return options

    async def sync_preview(self, year: int, period_code: str) -> StrategySyncPreviewOut:
        """同步前预览：待同步条数、覆盖部门、新增 / 覆盖数与逐条明细。"""
        await self._require_strategy_manager()
        await self._assert_year_writable(year)
        return (await self._sync_plan(year, period_code)).preview

    async def sync_contracts(self, data: StrategySyncSchema) -> StrategySyncResultOut:
        """把二级策略目标幂等写入各部门经营合约：H1 取 Q2 目标，H2 取年度目标。"""
        await self._require_strategy_manager()
        await self._assert_year_writable(data.year)
        plan = await self._sync_plan(data.year, data.period_code)
        if plan.preview.blocked:
            raise CustomException(
                msg=f"存在 {plan.preview.blocked} 条二级策略的目标值为空或超长，请修正后再同步",
                code=RET.PARAMERR.code,
            )

        from app.modules.perf.contract.contract_service import (
            SOURCE_STRATEGY,
            ContractService,
        )

        contracts = ContractService(self.auth, self.db)
        for dept_id, values in plan.values.items():
            contract = await contracts._find_contract(
                dept_id=dept_id, period_id=plan.period.id, for_update=True
            )
            if contract is None:
                contract = await contracts._create_contract(
                    dept=await self._get_dept_or_404(dept_id), period=plan.period
                )
            # 复用合约侧的战略承接补齐逻辑：缺失行按同一字段口径新建；已有行只更新目标值，
            # 不删旧建新，因此 item_uuid 与 strategy_level2_id 永久稳定。
            for row in await contracts._ensure_strategy_targets(contract):
                if row.source == SOURCE_STRATEGY and row.strategy_level2_id in values:
                    row.annual_target = values[row.strategy_level2_id]
        await self.db.flush()
        return StrategySyncResultOut(
            year=data.year,
            period_code=plan.preview.period_code,
            half=plan.preview.half,
            created=plan.preview.created,
            updated=plan.preview.updated,
            skipped=plan.preview.skipped,
        )

    async def _sync_period(
        self, year: int, period_code: str
    ) -> tuple[PeriodModel, Literal["H1", "H2"]]:
        """定位目标合约周期并校验它与战略年度一致；只支持半年度周期（H1 / H2）。"""
        period = await self.db.scalar(
            select(PeriodModel).where(
                PeriodModel.period_code == period_code.strip(),
                PeriodModel.is_deleted.is_(False),
                PeriodModel.status == 0,
            )
        )
        if period is None:
            raise CustomException(msg="考核周期不存在或未启用", code=RET.NOT_FOUND.code)
        half, period_year = self._half_year(period)
        if half is None or period_year != year:
            raise CustomException(
                msg="请选择与战略年度一致的半年度合约周期", code=RET.PARAMERR.code
            )
        return period, half

    @staticmethod
    def _half_year(
        period: PeriodModel,
    ) -> tuple[Literal["H1", "H2"] | None, int | None]:
        """周期 → (H1 / H2, 所属年度)；非半年度周期返回 (None, None)。"""
        code = period.period_code.upper()
        if not code.endswith(("H1", "H2")):
            return None, None
        year = (
            period.start_date.year
            if period.start_date
            else (2000 + int(code[:2]) if code[:2].isdigit() else None)
        )
        return cast("Literal['H1', 'H2']", code[-2:]), year

    async def _sync_plan(self, year: int, period_code: str) -> _SyncPlan:
        """按部门承接关系生成同步计划；幂等键 = (年度, 合约周期, 部门, 二级策略)。"""
        period, half = await self._sync_period(year, period_code)
        from app.modules.perf.contract.contract_service import (
            EDITABLE_STATUSES,
            SOURCE_STRATEGY,
        )

        items: list[StrategySyncItem] = []
        values: dict[int, dict[str, str | None]] = {}
        for dept in await self.dept_options():
            rows = (
                await self.db.execute(
                    contract_strategy_rows(dept.value, dept.label, year)
                )
            ).all()
            if not rows:
                continue
            contract = await self.db.scalar(
                select(ContractModel).where(
                    ContractModel.dept_id == dept.value,
                    ContractModel.period_id == period.id,
                    ContractModel.is_deleted.is_(False),
                )
            )
            locked = contract is not None and (
                contract.approval_status not in EDITABLE_STATUSES
                or contract.archived_at is not None
            )
            existing: set[str] = set()
            if contract is not None and not locked:
                existing = set(
                    await self.db.scalars(
                        select(ContractTargetModel.strategy_level2_id).where(
                            ContractTargetModel.contract_id == contract.id,
                            ContractTargetModel.source == SOURCE_STRATEGY,
                            ContractTargetModel.is_deleted.is_(False),
                        )
                    )
                )
            index_map = await self._l2_index_map([row.id for row, _ in rows])
            for row, _level1_name in rows:
                target = row.q2_target if half == "H1" else row.annual_target
                action: SyncAction = "create"
                message = None
                if locked:
                    action, message = "skip", "合约已提交审批或已归档，不覆盖目标"
                elif half == "H1" and not (target or "").strip():
                    action, message = "blocked", "Q2目标为空"
                elif len(target or "") > CONTRACT_TARGET_MAX:
                    action, message = (
                        "blocked",
                        f"目标值超过 {CONTRACT_TARGET_MAX} 字，无法写入合约",
                    )
                elif str(row.id) in existing or row.uuid in existing:
                    action = "update"
                index = index_map.get(row.id)
                items.append(
                    StrategySyncItem(
                        strategy_l2_id=row.id,
                        code=row.code,
                        indicator_code=index.code if index else None,
                        name=row.name,
                        dept_id=dept.value,
                        dept_name=dept.label,
                        target_value=target,
                        action=action,
                        message=message,
                    )
                )
                if action in ("create", "update"):
                    # 数字 ID 与稳定 UUID 都可作为合约目标行的锚点（历史行按 UUID 写入）
                    values.setdefault(dept.value, {}).update(
                        {str(row.id): target, row.uuid: target}
                    )

        pending = [item for item in items if item.action != "skip"]
        rule: Literal["q2_target", "annual_target"] = (
            "q2_target" if half == "H1" else "annual_target"
        )
        preview = StrategySyncPreviewOut(
            year=year,
            period_code=period.period_code,
            half=half,
            rule=rule,
            total=len(pending),
            dept_count=len({item.dept_id for item in pending}),
            created=sum(item.action == "create" for item in items),
            updated=sum(item.action == "update" for item in items),
            skipped=sum(item.action == "skip" for item in items),
            blocked=sum(item.action == "blocked" for item in items),
            items=items,
        )
        return _SyncPlan(period=period, preview=preview, values=values)

    # ==================== 战略支撑度（G1） ====================

    async def support_page(
        self,
        page_no: int,
        page_size: int,
        search: StrategySupportQueryParam,
    ) -> PageResultSchema[StrategySupportOutSchema]:
        """战略支撑度分页列表（全公司可见，录入/修改由路由权限控制）。"""
        stmt: Select = select(StrategySupportModel).where(
            StrategySupportModel.is_deleted.is_(False)
        )
        if search.period:
            stmt = stmt.where(StrategySupportModel.period == search.period)
        if search.dept_id is not None:
            stmt = stmt.where(StrategySupportModel.dept_id == search.dept_id)
        if search.dept_name:
            stmt = stmt.where(
                StrategySupportModel.dept_name.ilike(f"%{search.dept_name.strip()}%")
            )

        total = int(
            await self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        )
        rows = (
            await self.db.scalars(
                stmt.order_by(
                    StrategySupportModel.period.desc(),
                    StrategySupportModel.dept_id.asc(),
                )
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

    async def support_save(
        self, data: StrategySupportSaveSchema
    ) -> StrategySupportOutSchema:
        """按 `dept_id + period` UPSERT 支撑度；求和与绩效加分由响应实时计算。"""
        dept = await self.db.scalar(
            select(DeptModel).where(
                DeptModel.id == data.dept_id, DeptModel.is_deleted.is_(False)
            )
        )
        if dept is None:
            raise CustomException(msg="所选部门不存在", code=RET.NOT_FOUND.code)

        stmt = select(StrategySupportModel).where(
            StrategySupportModel.dept_id == data.dept_id,
            StrategySupportModel.period == data.period,
        )
        row = (await self.db.scalars(stmt)).first()
        if row is None:
            row = StrategySupportModel(
                dept_id=data.dept_id, period=data.period, created_id=self.auth.user.id
            )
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
            setattr(
                row, field, Decimal(str(getattr(data, field))).quantize(Decimal("0.01"))
            )
        row.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(row)
        return StrategySupportOutSchema.from_model(row)


__all__ = ["StrategyService"]
