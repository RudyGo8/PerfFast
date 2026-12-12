"""绩效业务 · 考核周期与排期模型。

旧系统把周期编码硬编码在 DTO 校验里（`IsIn(['26H1','26H2'])`），跨年度必须改代码。
新系统改为表驱动：`biz_period` 一行一个考核周期，业务表只引用 `period_id`。
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class PeriodModel(ModelMixin, UserMixin):
    """考核周期。

    周期编码沿用旧系统口径（如 `26H1`），不自作主张改成 `2026-H1`——
    `contracts`/`schedule`/`perf_summary` 的历史数据都是这个格式，改格式需要业务确认。
    """

    __tablename__: str = "biz_period"
    __table_args__ = ({"comment": "考核周期表"})

    period_code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True, comment="周期编码（如 26H1）")
    name: Mapped[str] = mapped_column(String(100), nullable=False, comment="周期名称（如 2026年上半年）")
    period_type: Mapped[str] = mapped_column(String(20), nullable=False, default="半年度", comment="周期类型（半年度/年度）")
    start_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="周期开始日期")
    end_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="周期结束日期")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True, comment="是否当前周期")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="状态（0:启用 1:停用）")


class ScheduleModel(ModelMixin, UserMixin):
    """考核排期任务（甘特式时间轴的一条）。

    旧表 `schedule` 的 `owner_open_id` 全为空，实际只按 `owner_role` 指派到角色。
    新表保留 `owner_id` 可选，允许后续指派到具体人。
    """

    __tablename__: str = "biz_schedule"
    __table_args__ = ({"comment": "考核排期任务表"})

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    phase: Mapped[str] = mapped_column(String(100), nullable=False, comment="阶段名称（如 一、目标制定）")
    task_name: Mapped[str] = mapped_column(String(500), nullable=False, comment="任务名称")
    start_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="开始日期")
    end_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="结束日期")
    work_days: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="工作日数")
    owner_role: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, index=True, comment="责任角色码")
    owner_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="责任用户ID（可选）",
    )
    owner_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="责任方名称快照")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_started", index=True, comment="任务状态")
    remark: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="备注")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True, comment="排序")

class PeriodStageModel(ModelMixin, UserMixin):
    """考核周期的 7 大阶段排期（阶段门禁开关 + 飞书催办规则）。

    每个周期固定 7 行（`STAGE_TEMPLATE`），周期新建或首次查看时补齐；阶段进度不落库，
    由合约 / 自评 / 校准 / 汇总等业务表实时统计，避免排期表与业务事实两份口径。
    """

    __tablename__: str = "biz_period_stage"
    __table_args__ = (
        UniqueConstraint("period_id", "stage_code", name="uq_biz_period_stage"),
        {"comment": "考核周期阶段排期表"},
    )

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    stage_code: Mapped[str] = mapped_column(String(30), nullable=False, comment="阶段码（goal_draft 等）")
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="阶段序号（1-7）")
    name: Mapped[str] = mapped_column(String(50), nullable=False, comment="阶段名称")
    module: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="关联业务模块")
    start_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="阶段开始日期")
    end_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="阶段截止日期")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_started", comment="阶段状态（not_started/active/closed）")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="阶段总开关")
    notify_roles: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="通知对象（展示文本）")
    auto_remind: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="是否开启超时自动催办")
    overdue_days: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="超时催办阈值（天）")
    remind_time: Mapped[str] = mapped_column(String(5), nullable=False, default="09:30", comment="每日定时推送时间")
    message_template: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="飞书消息卡片模板")
    launched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="一键发起时间（仅编制/签约/考核三个阶段）")


class StageNotifyLogModel(ModelMixin, UserMixin):
    """阶段通知与催办留痕（飞书外部推送按现有口径先落留痕，不实际外发）。"""

    __tablename__: str = "biz_stage_notify_log"
    __table_args__ = ({"comment": "考核阶段通知与催办留痕表"},)

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    stage_code: Mapped[str] = mapped_column(String(30), nullable=False, index=True, comment="阶段码")
    action_type: Mapped[str] = mapped_column(String(30), nullable=False, comment="动作类型（launch_*/manual_remind）")
    title: Mapped[str] = mapped_column(String(100), nullable=False, comment="动作标题")
    target: Mapped[str] = mapped_column(String(500), nullable=False, default="", comment="触达对象")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="留痕说明")
    operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="操作人ID",
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="操作人姓名快照")
