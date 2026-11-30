"""绩效业务 · 业务审计模型。

与 `sys_operation_log` 的分工：后者是 **HTTP 请求日志**（方法/路径/IP/耗时），
无法表达"谁把哪条记录的哪个字段从 A 改成 B"，也承载不了管理员代行（模拟身份）。
看板 §6.4 G5 因此要求新建本表：before/after 存**行级快照 JSONB**，与请求体无关。

列取舍（以妙搭 `audit_logs` schema 为准，去掉零数据列）：
- `operator_open_id` → `operator_id`（FK `sys_user`）+ `operator_name` 快照；
  旧系统 open_id 已映射为 `sys_user.username`，不再新增 open_id 列。操作人未迁移时 `operator_id` 为空。
- `simulated_open_id / simulated_name` → `simulated_id` + `simulated_name`（代行身份留痕）。
- `ip_address / user_agent` 不建列：旧表 57 行全空，HTTP 层信息仍由 `sys_operation_log` 承担。
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin


class AuditLogModel(ModelMixin):
    """业务审计日志（只追加，不做逻辑删除）。"""

    __tablename__: str = "biz_audit_log"
    __table_args__ = (
        Index("ix_biz_audit_log_time_result", "operated_time", "result"),
        {"comment": "业务审计日志表"},
    )

    operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="操作人ID（旧 open_id 未迁移时为空）",
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="操作人姓名快照")
    operation_module: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="业务模块")
    operation_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="操作类型")
    target_type: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="操作对象类型")
    target_id: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="操作对象ID（旧数据为 UUID 字符串）")
    target_name: Mapped[str | None] = mapped_column(String(500), default=None, nullable=True, comment="操作对象名称快照")
    change_summary: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="变更摘要")
    before_data: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="变更前行级快照")
    after_data: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="变更后行级快照")
    result: Mapped[str] = mapped_column(String(20), nullable=False, default="success", comment="操作结果（success/failed）")
    error_message: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="失败原因")
    operated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
        comment="操作时间",
    )
    simulated_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="代行的模拟身份用户ID",
    )
    simulated_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="模拟身份姓名快照")
