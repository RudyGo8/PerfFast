"""绩效业务 · 战略域模型。

迁移口径见 `docs/plans/perffast-migration-plan.md` §7.3（第 10-13 行）与 §7.4 #3：
- 四张表保留旧 `strategies` / `strategy_level1` / `strategy_level1_tracking` / `strategy_level2` 的全部业务列。
- 新表一律 int 主键 + `uuid` 列存旧 uuid 作迁移键；人员列 `*_id` 外键 + `*_name` 快照。
- `biz_strategy_l2.dept_id` 是 **nullable** 外键：旧库 112 行 100% 为空，`dept_name` 是脏文本
  （45 个取值、含换行附注、33 个匹配不上部门），只作展示快照、不参与查询。
- `biz_strategy_l1_tracking.period` 是文本（旧库为 `2026年度`），与 `biz_period.period_code`（`26H1`）
  格式冲突且对不上任何一行，故不建周期外键——按方案 Q1 原值保留。

`biz_strategy_support` 是方案 §6.4 G1 的补齐表：妙搭前端有「战略执行支撑度」页面与接口调用，
后端与数据库从未实现（29 张源表中无对应表）。这里按旧前端契约（部门 × 周期 × 7 项评分，
求和得分 ×3% 计入绩效）落一张新表。
"""

from decimal import Decimal

from app.core.base_model import JSONType, ModelMixin, UserMixin
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column


class StrategyModel(ModelMixin, UserMixin):
    """战略主题（旧 `strategies`，10 行）。

    层级：战略 → 一级策略（`biz_strategy_l1`）→ 二级策略（`biz_strategy_l2`）。
    主将（旧 `leader_*`）是战略责任人，不是部门负责人，故不挂 `sys_dept`。
    """

    __tablename__: str = "biz_strategy"
    __table_args__ = (
        CheckConstraint("year BETWEEN 1000 AND 9999", name="valid_year"),
        Index(
            "ix_strategy_year_active_order",
            "year",
            "is_deleted",
            "status",
            "sort_order",
            "id",
        ),
        Index(
            "uq_strategy_year_name_active",
            "year",
            "name",
            unique=True,
            postgresql_where=text("NOT is_deleted"),
            sqlite_where=text("NOT is_deleted"),
        ),
        Index(
            "uq_strategy_year_code_active",
            "year",
            "code",
            unique=True,
            postgresql_where=text("NOT is_deleted AND code IS NOT NULL"),
            sqlite_where=text("NOT is_deleted AND code IS NOT NULL"),
        ),
        {"comment": "战略主题表"},
    )

    year: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="战略年度，待核实的历史行可为空"
    )

    code: Mapped[str | None] = mapped_column(
        String(50),
        default=None,
        nullable=True,
        comment="战略编号（如 S-26-01，年度内唯一）",
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, comment="战略名称")
    theme: Mapped[str | None] = mapped_column(
        String(200), default=None, nullable=True, comment="战略主题"
    )
    overview: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="战略概述"
    )
    leader_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="战略主将ID（旧 leader_open_id 命中 sys_user 时回填）",
    )
    leader_name: Mapped[str | None] = mapped_column(
        String(100), default=None, nullable=True, comment="战略主将姓名快照"
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, index=True, comment="排序"
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
        index=True,
        comment="状态（active/inactive）",
    )


class StrategyL1Model(ModelMixin, UserMixin):
    """一级策略（旧 `strategy_level1`，35 行）。

    `overall_progress` / `risk_status` 是旧库真实字段（当前 35 行全部 not_started/normal）；
    季度监控数据在 `biz_strategy_l1_tracking` 中按 period + quarter 单独记录。
    """

    __tablename__: str = "biz_strategy_l1"
    __table_args__ = (
        Index(
            "ix_strategy_l1_parent_order",
            "strategy_id",
            "is_deleted",
            "status",
            "sort_order",
            "id",
        ),
        Index(
            "uq_strategy_l1_parent_name_active",
            "strategy_id",
            "name",
            unique=True,
            postgresql_where=text("NOT is_deleted"),
            sqlite_where=text("NOT is_deleted"),
        ),
        Index(
            "uq_strategy_l1_parent_code_active",
            "strategy_id",
            "code",
            unique=True,
            postgresql_where=text("NOT is_deleted AND code IS NOT NULL"),
            sqlite_where=text("NOT is_deleted AND code IS NOT NULL"),
        ),
        {"comment": "一级策略表"},
    )

    strategy_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_strategy.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="所属战略ID",
    )
    code: Mapped[str | None] = mapped_column(
        String(50), default=None, nullable=True, comment="一级策略编号（如 L1-26-01）"
    )
    name: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="一级策略名称"
    )
    measurement_dimension: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="一级策略衡量维度"
    )
    annual_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="年度目标"
    )
    q1_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q1目标"
    )
    q2_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q2目标"
    )
    q3_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q3目标"
    )
    q4_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q4目标"
    )
    q1_progress_desc: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q1进展说明"
    )
    q2_progress_desc: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q2进展说明"
    )
    q3_progress_desc: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q3进展说明"
    )
    q4_progress_desc: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q4进展说明"
    )
    overall_progress: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="not_started",
        index=True,
        comment="整体进度档位",
    )
    risk_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="normal", index=True, comment="风险状态"
    )
    owner_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="策略负责人（主将）ID",
    )
    owner_name: Mapped[str | None] = mapped_column(
        String(100), default=None, nullable=True, comment="负责人姓名快照"
    )
    leader_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="分管领导ID",
    )
    leader_name: Mapped[str | None] = mapped_column(
        String(100), default=None, nullable=True, comment="分管领导姓名快照"
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, index=True, comment="排序"
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
        index=True,
        comment="状态（active/inactive）",
    )


class StrategyL2Model(ModelMixin, UserMixin):
    """二级策略（旧 `strategy_level2`，112 行）。

    `dept_id` 全空、`dept_name` 脏文本，二者都**不是**查询条件（方案 §7.4 #3）；
    树筛选按展示名称模糊匹配，`dept_id` 留给人工补录后逐步回填。

    承接关系以 `biz_strategy_l2_dept` 为准（承接部门 / 对应签订经营合约部门，均可多选）；
    `dept_id` / `dept_name` 只保留「主承接部门」快照，供合约模块现有查询继续可用。
    `version` 在策略内容或承接部门变更时 +1，合约模块按 `uuid + version` 冻结引用。
    """

    __tablename__: str = "biz_strategy_l2"
    __table_args__ = (
        Index(
            "ix_strategy_l2_parent_order",
            "level1_id",
            "is_deleted",
            "status",
            "sort_order",
            "id",
        ),
        Index(
            "uq_strategy_l2_parent_name_active",
            "level1_id",
            "name",
            unique=True,
            postgresql_where=text("NOT is_deleted"),
            sqlite_where=text("NOT is_deleted"),
        ),
        Index(
            "uq_strategy_l2_parent_code_active",
            "level1_id",
            "code",
            unique=True,
            postgresql_where=text("NOT is_deleted AND code IS NOT NULL"),
            sqlite_where=text("NOT is_deleted AND code IS NOT NULL"),
        ),
        {"comment": "二级策略表"},
    )

    index_id: Mapped[int | None] = mapped_column(
        ForeignKey("biz_index_library.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="正式战略指标库 ID（存量未核实的绑定为空）",
    )

    level1_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_strategy_l1.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="所属一级策略ID",
    )
    code: Mapped[str | None] = mapped_column(
        String(50), default=None, nullable=True, comment="二级策略编号（如 L2-26-01）"
    )
    name: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="二级策略名称"
    )
    annual_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="年度目标"
    )
    q1_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q1目标"
    )
    q2_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q2目标"
    )
    q3_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q3目标"
    )
    q4_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="Q4目标"
    )
    dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="承接部门ID（旧库 100% 为空，仅人工补录后回填）",
    )
    dept_name: Mapped[str | None] = mapped_column(
        String(200),
        default=None,
        nullable=True,
        comment="承接部门名称展示快照（脏文本，不参与查询）",
    )
    measurement_dimension: Mapped[str | None] = mapped_column(
        String(200), default=None, nullable=True, comment="衡量维度"
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, comment="策略版本（内容/承接部门变更 +1）"
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, index=True, comment="排序"
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
        index=True,
        comment="状态（active/inactive）",
    )


class StrategyL2DeptModel(ModelMixin):
    """二级策略承接部门（多值）。

    `relation` 区分两类部门（来源：XLSX·二级策略·H/I 列）：
    - `host`：承接部门；
    - `contract`：对应签订经营合约部门（决定二级策略同步到哪些部门的合约）。
    """

    __tablename__: str = "biz_strategy_l2_dept_map"
    __table_args__ = (
        UniqueConstraint(
            "strategy_l2_id", "dept_id", "relation", name="uq_biz_strategy_l2_dept_map"
        ),
        CheckConstraint("relation IN ('host', 'contract')", name="valid_relation"),
        Index(
            "ix_strategy_l2_dept_lookup",
            "dept_id",
            "relation",
            "is_deleted",
            "strategy_l2_id",
        ),
        {"comment": "二级策略承接部门表"},
    )

    strategy_l2_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_strategy_l2.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="二级策略ID",
    )
    dept_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="部门ID",
    )
    relation: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="host",
        index=True,
        comment="关系（host承接部门/contract签约部门）",
    )


class StrategyL1TrackingModel(ModelMixin, UserMixin):
    """一级策略季度监控（旧 `strategy_level1_tracking`，25 行）。

    唯一键 `(strategy_l1_id, period, quarter)` 与旧索引 `idx_sl1_tracking_unique` 一致；
    `period` 保留旧文本（如 `2026年度`），不与 `biz_period` 建外键（见模块 docstring）。
    """

    __tablename__: str = "biz_strategy_l1_tracking"
    __table_args__ = (
        UniqueConstraint(
            "strategy_l1_id", "period", "quarter", name="uq_biz_strategy_l1_tracking"
        ),
        CheckConstraint(
            "quarter IN ('q1', 'q2', 'q3', 'q4', 'year')", name="valid_quarter"
        ),
        CheckConstraint("progress_percent BETWEEN 0 AND 200", name="valid_percent"),
        CheckConstraint("revision >= 1", name="positive_revision"),
        Index(
            "ix_strategy_tracking_period_quarter",
            "period",
            "quarter",
            "is_deleted",
            "strategy_l1_id",
        ),
        {"comment": "一级策略季度监控表"},
    )

    strategy_l1_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_strategy_l1.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="一级策略ID",
    )
    period: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="考核周期（旧文本，如 2026年度）",
    )
    quarter: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True, comment="季度（q1/q2/q3/q4/year）"
    )
    revision: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    quarterly_target: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="季度目标"
    )
    quarterly_actual: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="季度达成情况"
    )
    progress_grade: Mapped[str] = mapped_column(
        String(30), nullable=False, default="not_started", comment="进度档位"
    )
    progress_percent: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="进度百分比（0-200，旧库存在 25/40/50 等非档位值）",
    )
    risk_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="normal", comment="风险状态"
    )
    risk_description: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="风险描述与应对"
    )
    milestone_note: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="里程碑说明"
    )
    dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="承接部门ID（旧库全空）",
    )
    dept_name: Mapped[str | None] = mapped_column(
        String(200), default=None, nullable=True, comment="承接部门名称快照"
    )


class StrategyTrackingRevisionModel(ModelMixin, UserMixin):
    """已被替换的季度监控版本，当前版本保留在跟踪主表。"""

    __tablename__ = "biz_strategy_tracking_revision"
    __table_args__ = (
        UniqueConstraint(
            "tracking_id", "revision", name="uq_strategy_tracking_revision"
        ),
        {"comment": "战略季度监控历史版本"},
    )

    tracking_id: Mapped[int] = mapped_column(
        ForeignKey("biz_strategy_l1_tracking.id", ondelete="CASCADE"),
        nullable=False,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONType, nullable=False)


class StrategySupportModel(ModelMixin, UserMixin):
    """战略执行支撑度（G1 补齐，源库无对应表）。

    一个部门在一个周期一行，7 项评分求和后 ×3% 计入绩效；总额由服务层实时计算，
    不落库，避免派生值与明细漂移。
    """

    __tablename__: str = "biz_strategy_support"
    __table_args__ = (
        UniqueConstraint("dept_id", "period", name="uq_biz_strategy_support"),
        {"comment": "战略执行支撑度表"},
    )

    dept_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="部门ID",
    )
    dept_name: Mapped[str] = mapped_column(
        String(200), nullable=False, default="", comment="部门名称快照"
    )
    period: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True, comment="考核周期"
    )
    delivery_quality: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=0, comment="交付物质量（0-30）"
    )
    delivery_timeliness: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=0, comment="交付及时度（0-30）"
    )
    collaboration_smoothness: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=0, comment="协作流畅度（0-20）"
    )
    business_contract_cooperation: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=0, comment="经营合约配合度（0-20）"
    )
    project_score_bonus: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=0, comment="项目得分加分"
    )
    strategy_alignment_bonus: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=0, comment="战略策略承接数量加分"
    )
    non_self_strategy_bonus: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=0, comment="承接非自身战略数量加分"
    )
