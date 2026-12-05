"""P8 组织绩效汇总 · 结果快照模型。

参考成熟实现的快照口径（只借鉴结构，不引入依赖）：
- Frappe `Version`：每次保存独立存一条 JSON 快照，`data` 为压缩后的完整文档；
- OpenMetadata `entityHistory`：版本按新→旧排列，`previousVersion` + `changeDescription` 可追溯；
- Apache Superset `Slice.query_context`：报表定义与结果上下文分开保存，结果可重放。

本表只追加、不修改：每次 COO 核定 / CEO 核定 / 归档 / 人工冻结都会把当时可见的
汇总行 + 评价输入 + 规则 + 校验结果整体固化为一个版本。归档后上游评价、合约、规则
如何变化都不回写快照，页面按 `version` 读取冻结内容。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class PerfSummarySnapshotModel(ModelMixin, UserMixin):
    """绩效汇总结果快照（一行 = 一个部门在一个版本中的冻结结果）。"""

    __tablename__: str = "biz_perf_summary_snapshot"
    __table_args__ = (
        # 同一周期同一部门同一版本只能有一条；一次批量核定给所有部门写同一个版本号
        UniqueConstraint("period_id", "dept_id", "version", name="uq_biz_perf_summary_snapshot_version"),
        # 历史版本列表：按周期 + 版本倒序
        Index("ix_biz_perf_summary_snapshot_period_version", "period_id", "version"),
        # 部门详情：按部门 + 周期取历史版本
        Index("ix_biz_perf_summary_snapshot_dept", "dept_id", "period_id", "version"),
        # 与 `ModelMixin.__table_args__` 的通用索引保持一致：子类覆盖 `__table_args__` 后
        # 基类属性不再生效，缺这两条会让 autogenerate 每次都尝试 DROP 迁移已建好的索引。
        Index("ix_biz_perf_summary_snapshot_status_deleted", "status", "is_deleted"),
        Index("ix_biz_perf_summary_snapshot_created_deleted", "created_time", "is_deleted"),
        {"comment": "绩效汇总结果快照表"},
    )

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    dept_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核部门ID",
    )
    summary_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_perf_summary.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="汇总行ID（汇总被清理后仍保留快照）",
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, comment="版本号（周期内从 1 递增）")
    kind: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="快照类型（manual/coo_reviewed/ceo_reviewed/archived）",
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, comment="快照时汇总状态")
    snapshot: Mapped[dict] = mapped_column(JSONType, nullable=False, comment="完整冻结内容（汇总行+评价输入+规则+校验）")
    checksum: Mapped[str] = mapped_column(String(64), nullable=False, comment="规范化 JSON 的 SHA-256，校验快照完整性")
    note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="冻结说明")
    operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="操作人ID",
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="操作人姓名快照")

    # 与快照内容一致的时间点；`created_time` 为落库时间，二者仅在校验追溯时使用
    frozen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="冻结时点")
