"""绩效业务 · 考核周期与排期模型。

旧系统把周期编码硬编码在 DTO 校验里（`IsIn(['26H1','26H2'])`），跨年度必须改代码。
新系统改为表驱动：`biz_period` 一行一个考核周期，业务表只引用 `period_id`。
"""

from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Text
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
