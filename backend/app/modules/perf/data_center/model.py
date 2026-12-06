"""绩效业务 · 数据中心模型。

数据中心只沉淀「数据源元数据、聚合快照、质量问题、扫描批次」，不复制业务表：
- 业务真值仍在 `biz_index_library*`、`biz_contract*`、`biz_perf_summary*`、`biz_feishu_dept`；
- 快照 `metrics` 只存计数/分布/覆盖率等聚合值，`checksum` 校验内容未改写；
- 质量问题与扫描批次用于运营处理，不写入 `biz_audit_log`，避免和业务审计混用。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class DataSourceModel(ModelMixin, UserMixin):
    """数据源元数据（内置域 + 外部飞书源）。"""

    __tablename__: str = "biz_data_source"
    __table_args__ = (
        # 主来源唯一性由 Service 在同一事务内先清后设；不用部分唯一索引，
        # 因为 MySQL 不支持 partial index，会把 index 退化成「每域只能有一行」。
        Index("ix_biz_data_source_domain_enabled", "domain", "enabled", "is_deleted"),
        {"comment": "数据中心数据源表"},
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="数据源名称")
    domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="所属数据域")
    provider: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="数据源类型")
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否系统内置")
    source_url: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="来源链接或定位备注")
    base_token: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="飞书多维表格 Base Token")
    table_id: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="飞书数据表 ID")
    view_id: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="飞书数据视图 ID")
    field_mapping: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="业务字段与飞书字段 ID 映射")
    config_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="扩展配置（不含凭据）")
    sync_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600, comment="计划同步间隔（秒）")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="是否启用")
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否该域主来源")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="坐标/字段映射修订号")
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="最近同步尝试时间")
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="最近成功同步时间")
    last_error: Mapped[str | None] = mapped_column(String(255), default=None, nullable=True, comment="最近错误说明（不含凭据）")
    note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="说明")


class DataSnapshotModel(ModelMixin, UserMixin):
    """数据域同步/快照批次（只追加，不覆盖历史）。"""

    __tablename__: str = "biz_data_snapshot"
    __table_args__ = (
        Index("ix_biz_data_snapshot_domain_time", "domain", "captured_at"),
        Index("ix_biz_data_snapshot_status_time", "status", "captured_at"),
        {"comment": "数据中心聚合快照表"},
    )

    domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="数据域")
    source_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_data_source.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="数据源ID（内置域可为空）",
    )
    batch_no: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True, comment="批次号")
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default="sync", comment="触发方式")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="completed", index=True, comment="批次状态")
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True, comment="快照时点")
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="主记录数")
    checksum: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="指标 JSON 的 SHA-256")
    metrics: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="聚合指标")
    diff_json: Mapped[list | None] = mapped_column(JSONType, default=None, nullable=True, comment="与上一快照的数值差异")
    max_business_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="域内最大业务时间")
    error: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="失败/部分成功原因")
    operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="操作人ID",
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="操作人姓名快照")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="执行耗时（毫秒）")


class DataQualityIssueModel(ModelMixin, UserMixin):
    """数据质量问题（按 域 + 规则 + 对象 唯一）。"""

    __tablename__: str = "biz_data_quality_issue"
    __table_args__ = (
        UniqueConstraint(
            "domain",
            "rule_code",
            "target_type",
            "target_id",
            name="uq_biz_data_quality_issue_target",
        ),
        Index("ix_biz_data_quality_issue_domain_status", "domain", "status"),
        Index("ix_biz_data_quality_issue_severity_status", "severity", "status"),
        {"comment": "数据中心质量问题表"},
    )

    domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="数据域")
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="质量规则码")
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="medium", index=True, comment="严重度")
    target_type: Mapped[str] = mapped_column(String(32), nullable=False, default="", comment="问题对象类型")
    target_id: Mapped[str] = mapped_column(String(128), nullable=False, default="", comment="问题对象ID")
    target_name: Mapped[str | None] = mapped_column(String(500), default=None, nullable=True, comment="问题对象名称快照")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="可核对的命中说明")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open", index=True, comment="处理状态")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="首次发现时间")
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True, comment="最近发现时间")
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="处理时间")
    resolved_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="处理人ID",
    )
    resolved_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="处理人姓名快照")
    resolution_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="处理备注/自动关闭原因")


class DataQualityScanModel(ModelMixin, UserMixin):
    """质量扫描批次（用于展示最近扫描与统计，不存问题明细）。"""

    __tablename__: str = "biz_data_quality_scan"
    __table_args__ = (
        {"comment": "数据中心质量扫描批次表"},
    )

    domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="扫描域；all 表示全量")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="completed", comment="扫描状态")
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True, comment="扫描时点")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="耗时（毫秒）")
    issue_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="本次命中数")
    new_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="新增问题数")
    resolved_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="自动关闭问题数")
    operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="操作人ID",
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="操作人姓名快照")
    error: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="失败原因")
