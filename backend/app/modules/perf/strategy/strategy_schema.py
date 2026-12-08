"""绩效业务 · 战略域 Schema。

字段命名与旧库列一一对应（`q1_target` 等），保留旧前端的所有可编辑项；
新增 `latest_tracking` / `editable` / `recorded` 三个**派生**字段，均由服务层按真实数据计算。
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.base_schema import BaseSchema, PaginationQueryParam
from app.core.validator import DateTimeStr
from app.modules.perf.constants import (
    SUPPORT_BONUS_MAX,
    SUPPORT_PERFORMANCE_RATE,
    SUPPORT_SCORE_LIMITS,
    TRACKING_QUARTER_ALIAS,
    TRACKING_QUARTERS,
)

if TYPE_CHECKING:
    from app.modules.perf.strategy.model import StrategySupportModel

TrackedQuarter = Literal["q1", "q2", "q3", "q4", "year"]
ProgressGrade = Literal["not_started", "planning", "mid_execution", "steady_progress", "final_stage", "completed", "exceeded"]
RiskStatus = Literal["normal", "attention", "warning", "risk", "severe", "closed"]
StrategyStatus = Literal["active", "inactive"]
DeptRelation = Literal["host", "contract"]

DEPT_RELATION_HOST = "host"
DEPT_RELATION_CONTRACT = "contract"
DEPT_RELATIONS: tuple[str, ...] = (DEPT_RELATION_HOST, DEPT_RELATION_CONTRACT)


def normalize_quarter(value: str) -> str:
    """季度归一：旧前端传 `Q1` / `full_year`，统一转旧库口径 `q1` / `year`。"""
    raw = (value or "").strip().lower()
    raw = TRACKING_QUARTER_ALIAS.get(raw, raw)
    if raw not in TRACKING_QUARTERS:
        raise ValueError(f"季度取值无效：{value!r}，仅支持 q1/q2/q3/q4/year")
    return raw



def strategy_period_year(value: str | None) -> int | None:
    match = re.fullmatch(r"([1-9][0-9]{3})(?:年(?:度)?)?", (value or "").strip())
    return int(match[1]) if match else None


def normalize_strategy_period(value: str) -> str:
    year = strategy_period_year(value)
    return f"{year}年度" if year else value.strip()


class StrategyDeptRefSchema(BaseModel):
    """二级策略承接部门引用。"""

    dept_id: int = Field(..., description="部门ID")
    dept_name: str = Field(..., description="部门名称")
    relation: DeptRelation = Field(..., description="关系（host承接部门/contract签约部门）")


class StrategyDeptOptionSchema(BaseModel):
    """承接部门下拉选项（一级考核部门）。"""

    value: int = Field(..., description="部门ID")
    label: str = Field(..., description="部门名称")


class StrategyUserOptionSchema(BaseModel):
    """人员下拉选项（战略主将 / 负责人 / 分管领导）。"""

    value: int = Field(..., description="用户ID")
    label: str = Field(..., description="用户姓名")
    dept_name: str | None = Field(default=None, description="所属部门名称")


class StrategyIndexRefSchema(BaseModel):
    """二级策略绑定的 P3 正式指标引用（与合约引用契约共用字段）。"""

    id: int
    uuid: str
    version: int
    code: str | None = None
    name: str
    usable: bool


class StrategyL2OutSchema(BaseSchema):
    """二级策略（承接层）。进度与风险字段在旧库中不存在，响应里也不伪造。"""

    index_id: int | None = Field(default=None, ge=1, description="正式战略指标库 ID")
    index: StrategyIndexRefSchema | None = Field(default=None, description="已绑定的正式指标（含可用状态）")
    level1_id: int = Field(..., description="所属一级策略ID")
    name: str = Field(..., description="二级策略名称")
    annual_target: str | None = Field(default=None, description="年度目标")
    q1_target: str | None = Field(default=None, description="Q1目标")
    q2_target: str | None = Field(default=None, description="Q2目标")
    q3_target: str | None = Field(default=None, description="Q3目标")
    q4_target: str | None = Field(default=None, description="Q4目标")
    dept_id: int | None = Field(default=None, description="主承接部门ID（旧库全空，由承接部门表回填）")
    dept_name: str | None = Field(default=None, description="主承接部门名称快照")
    depts: list[StrategyDeptRefSchema] = Field(default_factory=list, description="承接部门（多值）")
    measurement_dimension: str | None = Field(default=None, description="衡量维度")
    version: int = Field(default=1, description="策略版本（内容/承接部门变更 +1）")
    sort_order: int = Field(default=0, description="排序")
    status: str = Field(default="active", description="状态")


class TrackingBriefOutSchema(BaseModel):
    """一级策略最近一条季度跟踪（真实数据，供仪表盘/地图展示执行情况）。"""

    period: str = Field(..., description="考核周期")
    quarter: str = Field(..., description="季度")
    progress_grade: str = Field(..., description="进度档位")
    progress_percent: int = Field(..., description="进度百分比")
    risk_status: str = Field(..., description="风险状态")
    quarterly_target: str | None = Field(default=None, description="本期季度目标（跟踪表覆盖值）")
    quarterly_actual: str | None = Field(default=None, description="本期季度达成")


class StrategyL1OutSchema(BaseSchema):
    """一级策略节点。`progress_*` 来自旧库 `overall_progress`，`latest_tracking` 来自跟踪表。"""

    strategy_id: int = Field(..., description="所属战略ID")
    name: str = Field(..., description="一级策略名称")
    measurement_dimension: str | None = Field(default=None, max_length=5000, description="一级策略衡量维度")
    annual_target: str | None = Field(default=None, description="年度目标")
    q1_target: str | None = Field(default=None, description="Q1目标")
    q2_target: str | None = Field(default=None, description="Q2目标")
    q3_target: str | None = Field(default=None, description="Q3目标")
    q4_target: str | None = Field(default=None, description="Q4目标")
    q1_progress_desc: str | None = Field(default=None, description="Q1进展说明")
    q2_progress_desc: str | None = Field(default=None, description="Q2进展说明")
    q3_progress_desc: str | None = Field(default=None, description="Q3进展说明")
    q4_progress_desc: str | None = Field(default=None, description="Q4进展说明")
    overall_progress: str = Field(default="not_started", description="整体进度档位")
    progress_grade: str = Field(default="not_started", description="进度档位（= overall_progress）")
    progress_percent: int = Field(default=0, description="进度百分比（档位映射）")
    risk_status: str = Field(default="normal", description="风险状态")
    owner_id: int | None = Field(default=None, description="负责人ID")
    owner_name: str | None = Field(default=None, description="负责人姓名快照")
    leader_id: int | None = Field(default=None, description="分管领导ID")
    leader_name: str | None = Field(default=None, description="分管领导姓名快照")
    sort_order: int = Field(default=0, description="排序")
    status: str = Field(default="active", description="状态")
    reported: bool | None = Field(default=None, description="本期是否有季度跟踪记录（仅树接口返回）")
    latest_tracking: TrackingBriefOutSchema | None = Field(default=None, description="最近一条季度跟踪")
    child_count: int = Field(default=0, ge=0, description="下属二级策略数（按当前筛选口径；分层懒加载时无需展开即可统计）")
    children: list[StrategyL2OutSchema] = Field(default_factory=list, description="二级策略")


class StrategyOutSchema(BaseSchema):
    """战略主题节点（第三级为一级策略的 children）。"""

    year: int | None = Field(default=None, ge=1000, le=9999, description="战略年度")
    name: str = Field(..., description="战略名称")
    theme: str | None = Field(default=None, description="战略主题")
    overview: str | None = Field(default=None, description="战略概述")
    leader_id: int | None = Field(default=None, description="战略主将ID")
    leader_name: str | None = Field(default=None, description="战略主将姓名快照")
    sort_order: int = Field(default=0, description="排序")
    status: str = Field(default="active", description="状态")
    progress_grade: str = Field(default="not_started", description="战略进度档位（下属一级策略平均）")
    progress_percent: int = Field(default=0, description="战略进度百分比（下属一级策略平均）")
    risk_status: str = Field(default="normal", description="战略风险（下属一级策略最高风险）")
    children: list[StrategyL1OutSchema] = Field(default_factory=list, description="一级策略")


class StrategyContractOptionSchema(BaseModel):
    """合约模块引用的稳定二级策略契约（`uuid` 为稳定 ID，`version` 随内容变更递增）。"""

    year: int | None = Field(default=None, description="战略年度")
    index: StrategyIndexRefSchema | None = Field(default=None, description="已绑定的 P3 指标")
    id: int = Field(..., description="二级策略ID（数据库自增，仅本系统内使用）")
    uuid: str = Field(..., description="二级策略稳定UUID（跨模块引用使用）")
    name: str = Field(..., description="二级策略名称")
    level1_id: int = Field(..., description="一级策略ID")
    level1_name: str = Field(default="", description="一级策略名称")
    annual_target: str | None = Field(default=None, description="年度目标值（同步后只读）")
    measurement_dimension: str | None = Field(default=None, description="衡量维度")
    version: int = Field(default=1, description="策略版本")
    dept_names: list[str] = Field(default_factory=list, description="对应签订经营合约部门名称")


class StrategyStatsOutSchema(BaseModel):
    """战略地图统计卡片（与旧 `/api/strategy-map/stats` 口径一致）。"""

    strategy_count: int = Field(default=0, description="战略主题数")
    level1_count: int = Field(default=0, description="一级策略数")
    level2_count: int = Field(default=0, description="二级策略数")
    owner_count: int = Field(default=0, description="主将人数（战略主将 + 一级策略主将去重）")


class StrategyCreateSchema(BaseModel):
    """新建战略主题（战略管理角色维护入口）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    year: int | None = Field(default=None, ge=1000, le=9999, description="战略年度")
    name: str = Field(..., min_length=1, max_length=200, description="战略名称")
    theme: str | None = Field(default=None, max_length=200, description="战略主题")
    overview: str | None = Field(default=None, max_length=5000, description="战略概述")
    leader_id: int | None = Field(default=None, ge=1, description="战略主将ID")
    sort_order: int = Field(default=0, ge=0, description="排序")
    status: StrategyStatus = Field(default="active", description="状态")


class StrategyUpdateSchema(BaseModel):
    """修改战略主题（未提交字段保持不变）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    year: int | None = Field(default=None, ge=1000, le=9999, description="战略年度")
    name: str | None = Field(default=None, min_length=1, max_length=200, description="战略名称")
    theme: str | None = Field(default=None, max_length=200, description="战略主题")
    overview: str | None = Field(default=None, max_length=5000, description="战略概述")
    leader_id: int | None = Field(default=None, ge=1, description="战略主将ID")
    sort_order: int | None = Field(default=None, ge=0, description="排序")
    status: StrategyStatus | None = Field(default=None, description="状态")


class StrategyL1CreateSchema(BaseModel):
    """新建一级策略。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    strategy_id: int = Field(..., ge=1, description="所属战略ID")
    name: str = Field(..., min_length=1, max_length=500, description="一级策略名称")
    measurement_dimension: str | None = Field(default=None, max_length=5000, description="一级策略衡量维度")
    annual_target: str | None = Field(default=None, max_length=5000, description="年度目标")
    q1_target: str | None = Field(default=None, max_length=5000, description="Q1目标")
    q2_target: str | None = Field(default=None, max_length=5000, description="Q2目标")
    q3_target: str | None = Field(default=None, max_length=5000, description="Q3目标")
    q4_target: str | None = Field(default=None, max_length=5000, description="Q4目标")
    q1_progress_desc: str | None = Field(default=None, max_length=5000, description="Q1进展说明")
    q2_progress_desc: str | None = Field(default=None, max_length=5000, description="Q2进展说明")
    q3_progress_desc: str | None = Field(default=None, max_length=5000, description="Q3进展说明")
    q4_progress_desc: str | None = Field(default=None, max_length=5000, description="Q4进展说明")
    overall_progress: ProgressGrade = Field(default="not_started", description="整体进度档位")
    risk_status: RiskStatus = Field(default="normal", description="风险状态")
    owner_id: int | None = Field(default=None, ge=1, description="负责人ID")
    leader_id: int | None = Field(default=None, ge=1, description="分管领导ID")
    sort_order: int = Field(default=0, ge=0, description="排序")
    status: StrategyStatus = Field(default="active", description="状态")


class StrategyL1UpdateSchema(BaseModel):
    """修改一级策略（未提交字段保持不变）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    strategy_id: int | None = Field(default=None, ge=1, description="所属战略ID")
    name: str | None = Field(default=None, min_length=1, max_length=500, description="一级策略名称")
    measurement_dimension: str | None = Field(default=None, max_length=5000, description="一级策略衡量维度")
    annual_target: str | None = Field(default=None, max_length=5000, description="年度目标")
    q1_target: str | None = Field(default=None, max_length=5000, description="Q1目标")
    q2_target: str | None = Field(default=None, max_length=5000, description="Q2目标")
    q3_target: str | None = Field(default=None, max_length=5000, description="Q3目标")
    q4_target: str | None = Field(default=None, max_length=5000, description="Q4目标")
    q1_progress_desc: str | None = Field(default=None, max_length=5000, description="Q1进展说明")
    q2_progress_desc: str | None = Field(default=None, max_length=5000, description="Q2进展说明")
    q3_progress_desc: str | None = Field(default=None, max_length=5000, description="Q3进展说明")
    q4_progress_desc: str | None = Field(default=None, max_length=5000, description="Q4进展说明")
    overall_progress: ProgressGrade | None = Field(default=None, description="整体进度档位")
    risk_status: RiskStatus | None = Field(default=None, description="风险状态")
    owner_id: int | None = Field(default=None, ge=1, description="负责人ID")
    leader_id: int | None = Field(default=None, ge=1, description="分管领导ID")
    sort_order: int | None = Field(default=None, ge=0, description="排序")
    status: StrategyStatus | None = Field(default=None, description="状态")


class StrategyL2CreateSchema(BaseModel):
    """新建二级策略（含承接部门，二者均可多选）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    index_id: int | None = Field(default=None, ge=1, description="正式战略指标库 ID")
    level1_id: int = Field(..., ge=1, description="所属一级策略ID")
    name: str = Field(..., min_length=1, max_length=500, description="二级策略名称")
    annual_target: str | None = Field(default=None, max_length=5000, description="年度目标")
    q1_target: str | None = Field(default=None, max_length=5000, description="Q1目标")
    q2_target: str | None = Field(default=None, max_length=5000, description="Q2目标")
    q3_target: str | None = Field(default=None, max_length=5000, description="Q3目标")
    q4_target: str | None = Field(default=None, max_length=5000, description="Q4目标")
    measurement_dimension: str | None = Field(default=None, max_length=200, description="衡量维度")
    host_dept_ids: list[int] = Field(default_factory=list, description="承接部门ID")
    contract_dept_ids: list[int] = Field(default_factory=list, description="对应签订经营合约部门ID")
    sort_order: int = Field(default=0, ge=0, description="排序")
    status: StrategyStatus = Field(default="active", description="状态")


class StrategyL2UpdateSchema(BaseModel):
    """修改二级策略（未提交字段保持不变；提交承接部门时全量替换）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    index_id: int | None = Field(default=None, ge=1, description="正式战略指标库 ID")
    level1_id: int | None = Field(default=None, ge=1, description="所属一级策略ID")
    name: str | None = Field(default=None, min_length=1, max_length=500, description="二级策略名称")
    annual_target: str | None = Field(default=None, max_length=5000, description="年度目标")
    q1_target: str | None = Field(default=None, max_length=5000, description="Q1目标")
    q2_target: str | None = Field(default=None, max_length=5000, description="Q2目标")
    q3_target: str | None = Field(default=None, max_length=5000, description="Q3目标")
    q4_target: str | None = Field(default=None, max_length=5000, description="Q4目标")
    measurement_dimension: str | None = Field(default=None, max_length=200, description="衡量维度")
    host_dept_ids: list[int] | None = Field(default=None, description="承接部门ID（全量替换）")
    contract_dept_ids: list[int] | None = Field(default=None, description="对应签订经营合约部门ID（全量替换）")
    sort_order: int | None = Field(default=None, ge=0, description="排序")
    status: StrategyStatus | None = Field(default=None, description="状态")


class StrategyTreeQueryParam(BaseModel):
    """战略树查询条件。

    与妙搭的错位契约（G2）不同：旧前端传的是 `ownerName` / `deptName` 展示名，
    后端却按 `leader_open_id` / `dept_id` 比较，导致筛选恒为空。这里直接按展示名匹配，
    L2 部门用模糊匹配兼容脏文本（如「PPMO\\n其中Q3…」）。
    """

    year: int | None = Field(default=None, ge=1000, le=9999, description="战略年度")
    period: str | None = Field(default=None, max_length=50)
    quarter: TrackedQuarter | None = None

    @model_validator(mode="after")
    def normalize_period(self):
        if self.period:
            self.period = normalize_strategy_period(self.period)
            if self.year and strategy_period_year(self.period) != self.year:
                raise ValueError("战略年度和跟踪周期不一致")
        elif self.year:
            self.period = f"{self.year}年度"
        return self

    level: Literal["strategy_only", "strategy_level1", "full"] = Field(default="full", description="展开层级")
    strategy_owner: str | None = Field(default=None, max_length=100, description="战略主将姓名")
    level1_owner: str | None = Field(default=None, max_length=100, description="一级策略主将姓名")
    dept_name: str | None = Field(default=None, max_length=200, description="二级策略承接部门名称（模糊匹配）")
    include_inactive: bool = Field(default=False, description="包含已停用的战略与策略（维护页用于重新启用）")


DashboardState = Literal["normal", "attention", "warning", "risk", "severe", "closed", "not_reported"]
DashboardNodeLevel = Literal["theme", "l1", "l2"]


class StrategyDashboardQuery(StrategyTreeQueryParam):
    state: DashboardState | Literal["at_risk", "no_owner"] | None = None
    include_options: bool = False


class StrategyDashboardRow(BaseModel):
    id: int
    level: DashboardNodeLevel
    name: str
    owner_name: str | None = None
    dept_name: str | None = None
    child_count: int = 0
    progress_percent: int | None = None
    state: DashboardState | None = None
    summary: str | None = None


class StrategyDashboardTheme(BaseModel):
    id: int
    name: str
    total: int
    reported: int
    completed: int


class StrategyDashboardTrend(BaseModel):
    quarter: TrackedQuarter
    reported: int = 0
    completed: int = 0


class StrategyDashboardOptions(BaseModel):
    periods: list[str]
    strategy_owners: list[str]
    level1_owners: list[str]
    depts: list[str]


class StrategyDashboardOut(BaseModel):
    period: str | None
    quarter: TrackedQuarter
    stats: StrategyStatsOutSchema
    states: dict[DashboardState, int]
    unassigned: int
    themes: list[StrategyDashboardTheme]
    trend: list[StrategyDashboardTrend]
    roots: list[StrategyDashboardRow]
    options: StrategyDashboardOptions | None = None


class StrategyMapOut(BaseModel):
    """战略地图首屏：筛选选项、默认周期与完整战略树一次返回，避免地图页串行两次请求。"""

    period: str | None
    quarter: TrackedQuarter
    options: StrategyDashboardOptions
    tree: list[StrategyOutSchema]


class StrategyDashboardDetail(StrategyDashboardRow):
    annual_target: str | None = None
    quarterly_target: str | None = None
    quarterly_actual: str | None = None
    risk_description: str | None = None
    milestone_note: str | None = None
    measurement_dimension: str | None = None
    progress_grade: str | None = None


class StrategyTrackingOutSchema(BaseSchema):
    """季度跟踪列表的一行：`recorded=false` 表示该策略本季尚未填报。"""

    strategy_l1_id: int = Field(..., description="一级策略ID")
    strategy_l1_name: str = Field(..., description="一级策略名称")
    strategy_name: str | None = Field(default=None, description="所属战略名称")
    strategy_target: str | None = Field(default=None, description="一级策略年度目标")
    owner_name: str | None = Field(default=None, description="负责人姓名")
    dept_id: int | None = Field(default=None, description="承接部门ID")
    dept_name: str | None = Field(default=None, description="承接部门名称")
    period: str = Field(..., description="考核周期")
    quarter: str = Field(..., description="季度")
    quarterly_target: str | None = Field(default=None, description="季度目标（未填报时回落到 L1 季度目标）")
    quarterly_actual: str | None = Field(default=None, description="季度达成情况")
    progress_grade: str = Field(default="not_started", description="进度档位")
    progress_percent: int = Field(default=0, description="进度百分比")
    risk_status: str = Field(default="normal", description="风险状态")
    risk_description: str | None = Field(default=None, description="风险描述与应对")
    milestone_note: str | None = Field(default=None, description="里程碑说明")
    revision: int | None = Field(default=None, description="当前跟踪版本")
    recorded: bool = Field(default=False, description="本季是否已有跟踪记录")
    editable: bool = Field(default=False, description="当前用户是否可编辑该行")
    updated_by_name: str | None = Field(default=None, description="最近更新人姓名")
    level2_count: int = Field(default=0, description="下属启用二级策略数")
    index_bound_count: int = Field(default=0, description="已关联正式战略指标的二级策略数")


class StrategyTrackingQueryParam(BaseModel):
    """季度跟踪查询条件。`quarter` 省略时按仪表盘口径回落到本周期最近的已填报季度。"""

    period: str = Field(..., min_length=1, max_length=50, description="考核周期")
    quarter: str | None = Field(default=None, max_length=20, description="季度（q1/q2/q3/q4/year）")
    dept_id: int | None = Field(default=None, ge=1, description="承接部门ID")

    @field_validator("period")
    @classmethod
    def validate_period(cls, value: str) -> str:
        value = normalize_strategy_period(value)
        if not value:
            raise ValueError("跟踪周期不能为空")
        return value

    @field_validator("quarter")
    @classmethod
    def validate_quarter(cls, value: str | None) -> str | None:
        return normalize_quarter(value) if value else None


class StrategyTrackingListQuery(StrategyTrackingQueryParam, PaginationQueryParam):
    """单一查询模型，使筛选项和分页参数共享 HTTP/OpenAPI 契约。"""


class StrategyTrackingSaveItemSchema(BaseModel):
    """单条季度跟踪（按 `strategy_l1_id + period + quarter` UPSERT）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    expected_revision: int | None = Field(default=None, ge=0, description="版本校验，0 表示尚无记录")
    strategy_l1_id: int = Field(..., ge=1, description="一级策略ID")
    period: str = Field(..., min_length=1, max_length=50, description="考核周期")
    quarter: str = Field(..., max_length=20, description="季度")
    quarterly_target: str | None = Field(default=None, max_length=5000, description="季度目标")
    quarterly_actual: str | None = Field(default=None, max_length=5000, description="季度达成情况")
    progress_grade: ProgressGrade = Field(default="not_started", description="进度档位")
    progress_percent: int = Field(default=0, ge=0, le=200, description="进度百分比")
    risk_status: RiskStatus = Field(default="normal", description="风险状态")
    risk_description: str | None = Field(default=None, max_length=5000, description="风险描述与应对")
    milestone_note: str | None = Field(default=None, max_length=5000, description="里程碑说明")
    dept_id: int | None = Field(default=None, ge=1, description="承接部门ID")
    dept_name: str | None = Field(default=None, max_length=200, description="承接部门名称快照")

    @field_validator("period")
    @classmethod
    def validate_period(cls, value: str) -> str:
        value = normalize_strategy_period(value)
        if not value:
            raise ValueError("跟踪周期不能为空")
        return value

    @field_validator("quarter")
    @classmethod
    def validate_quarter(cls, value: str) -> str:
        return normalize_quarter(value)


class StrategyTrackingSaveSchema(BaseModel):
    """批量保存季度跟踪（旧接口为整表提交，这里保留批量语义）。"""

    items: list[StrategyTrackingSaveItemSchema] = Field(..., min_length=1, max_length=200, description="跟踪记录列表")

    @model_validator(mode="after")
    def validate_unique_keys(self):
        """同一策略 + 周期 + 季度只能出现一次，避免批量 UPSERT 自相覆盖。"""
        keys = [(item.strategy_l1_id, item.period, item.quarter) for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("同一一级策略的周期/季度跟踪记录重复")
        return self


class StrategyTrackingSnapshotSchema(BaseModel):
    quarterly_target: str | None = None
    quarterly_actual: str | None = None
    progress_grade: str
    progress_percent: int
    risk_status: str
    risk_description: str | None = None
    milestone_note: str | None = None
    dept_id: int | None = None
    dept_name: str | None = None


class StrategyTrackingFieldChangeSchema(BaseModel):
    """相邻两个跟踪版本之间的字段差异（对齐 OpenMetadata ChangeDescription 的三类字段）。"""

    field: str = Field(..., description="字段名")
    before: Any = Field(default=None, description="上一版本值")
    after: Any = Field(default=None, description="当前版本值")


class StrategyTrackingHistorySchema(BaseModel):
    revision: int
    snapshot: StrategyTrackingSnapshotSchema
    changes: list[StrategyTrackingFieldChangeSchema] = Field(
        default_factory=list, description="相对上一版本的字段差异；首个版本为空"
    )
    updated_at: DateTimeStr
    updated_by: int | None = None
    updated_by_name: str | None = None



class StrategySupportOutSchema(BaseSchema):
    """战略支撑度记录（含派生的求和得分与绩效加分）。"""

    dept_id: int = Field(..., description="部门ID")
    dept_name: str = Field(default="", description="部门名称快照")
    period: str = Field(..., description="考核周期")
    delivery_quality: float = Field(default=0, description="交付物质量（0-30）")
    delivery_timeliness: float = Field(default=0, description="交付及时度（0-30）")
    collaboration_smoothness: float = Field(default=0, description="协作流畅度（0-20）")
    business_contract_cooperation: float = Field(default=0, description="经营合约配合度（0-20）")
    project_score_bonus: float = Field(default=0, description="项目得分加分")
    strategy_alignment_bonus: float = Field(default=0, description="战略策略承接数量加分")
    non_self_strategy_bonus: float = Field(default=0, description="承接非自身战略数量加分")
    total_score: float = Field(default=0, description="求和得分")
    performance_bonus: float = Field(default=0, description="计入绩效（求和 ×3%）")

    @classmethod
    def from_model(cls, row: StrategySupportModel) -> StrategySupportOutSchema:
        """由 ORM 行组装响应；求和与加分按旧前端公式 `total * 0.03` 实时计算。"""
        fields = (
            row.delivery_quality,
            row.delivery_timeliness,
            row.collaboration_smoothness,
            row.business_contract_cooperation,
            row.project_score_bonus,
            row.strategy_alignment_bonus,
            row.non_self_strategy_bonus,
        )
        total = sum((Decimal(value or 0) for value in fields), Decimal("0"))
        bonus = (total * Decimal(str(SUPPORT_PERFORMANCE_RATE))).quantize(Decimal("0.01"))
        out = cls.model_validate(row)
        out.total_score = float(total)
        out.performance_bonus = float(bonus)
        return out


class StrategySupportSaveSchema(BaseModel):
    """录入/修改战略支撑度（按 `dept_id + period` UPSERT）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    dept_id: int = Field(..., ge=1, description="部门ID")
    period: str = Field(..., min_length=1, max_length=50, description="考核周期")
    delivery_quality: float = Field(default=0, ge=0, le=SUPPORT_SCORE_LIMITS["delivery_quality"], description="交付物质量（0-30）")
    delivery_timeliness: float = Field(default=0, ge=0, le=SUPPORT_SCORE_LIMITS["delivery_timeliness"], description="交付及时度（0-30）")
    collaboration_smoothness: float = Field(
        default=0, ge=0, le=SUPPORT_SCORE_LIMITS["collaboration_smoothness"], description="协作流畅度（0-20）"
    )
    business_contract_cooperation: float = Field(
        default=0, ge=0, le=SUPPORT_SCORE_LIMITS["business_contract_cooperation"], description="经营合约配合度（0-20）"
    )
    project_score_bonus: float = Field(default=0, ge=0, le=SUPPORT_BONUS_MAX, description="项目得分加分")
    strategy_alignment_bonus: float = Field(default=0, ge=0, le=SUPPORT_BONUS_MAX, description="战略策略承接数量加分")
    non_self_strategy_bonus: float = Field(default=0, ge=0, le=SUPPORT_BONUS_MAX, description="承接非自身战略数量加分")


class StrategySupportQueryParam(BaseModel):
    """战略支撑度查询条件。"""

    period: str | None = Field(default=None, max_length=50, description="考核周期")
    dept_id: int | None = Field(default=None, ge=1, description="部门ID")
    dept_name: str | None = Field(default=None, max_length=200, description="部门名称（模糊匹配）")


class StrategyTrackingSaveResultSchema(BaseModel):
    """批量保存结果。"""

    saved_count: int = Field(..., description="写入条数")


__all__ = [
    "DEPT_RELATION_CONTRACT",
    "DEPT_RELATION_HOST",
    "DEPT_RELATIONS",
    "ProgressGrade",
    "RiskStatus",
    "StrategyContractOptionSchema",
    "StrategyCreateSchema",
    "StrategyDeptOptionSchema",
    "StrategyDeptRefSchema",
    "StrategyL1CreateSchema",
    "StrategyL1OutSchema",
    "StrategyL1UpdateSchema",
    "StrategyL2CreateSchema",
    "StrategyL2OutSchema",
    "StrategyL2UpdateSchema",
    "StrategyOutSchema",
    "StrategyStatsOutSchema",
    "StrategySupportOutSchema",
    "StrategySupportQueryParam",
    "StrategySupportSaveSchema",
    "StrategyTrackingOutSchema",
    "StrategyTrackingQueryParam",
    "StrategyTrackingFieldChangeSchema",
    "StrategyTrackingSaveItemSchema",
    "StrategyTrackingSaveResultSchema",
    "StrategyTrackingSaveSchema",
    "StrategyTreeQueryParam",
    "StrategyUserOptionSchema",
    "TrackingBriefOutSchema",
    "normalize_quarter",
]
