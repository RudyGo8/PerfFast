"""数据中心 · 请求与响应 Schema。"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr


class DataSourceOutSchema(BaseSchema):
    """数据源列表/详情响应。"""

    name: str = Field(..., description="数据源名称")
    domain: str = Field(..., description="所属数据域")
    provider: str = Field(..., description="数据源类型")
    is_builtin: bool = Field(default=False, description="是否系统内置")
    source_url: str = Field(default="", description="来源链接/备注")
    base_token: str | None = Field(default=None, description="飞书 Base Token")
    table_id: str | None = Field(default=None, description="飞书数据表 ID")
    view_id: str | None = Field(default=None, description="飞书数据视图 ID")
    field_mapping: dict[str, Any] = Field(default_factory=dict, description="业务字段到飞书字段 ID 的映射")
    config_json: dict[str, Any] = Field(default_factory=dict, description="扩展配置")
    sync_interval_seconds: int = Field(default=3600, description="计划同步间隔（秒）")
    enabled: bool = Field(default=True, description="是否启用")
    is_primary: bool = Field(default=False, description="是否该域主来源")
    revision: int = Field(default=1, description="配置修订号")
    last_attempt_at: DateTimeStr | None = Field(default=None, description="最近尝试时间")
    last_success_at: DateTimeStr | None = Field(default=None, description="最近成功时间")
    last_error: str | None = Field(default=None, description="最近错误")
    note: str | None = Field(default=None, description="说明")


class DataSourceQueryParam(BaseModel):
    """数据源查询条件。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    domain: str | None = Field(default=None, max_length=64, description="数据域")
    provider: str | None = Field(default=None, max_length=32, description="数据源类型")
    enabled: bool | None = Field(default=None, description="是否启用")
    keyword: str | None = Field(default=None, max_length=128, description="名称/链接关键词")


class DataSourceCreateSchema(BaseModel):
    """新增外部数据源。内置源不允许通过接口创建。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=128, description="数据源名称")
    domain: str = Field(..., min_length=1, max_length=64, description="所属数据域")
    provider: str = Field(default="feishu_bitable", max_length=32, description="数据源类型")
    source_url: str = Field(default="", max_length=2000, description="来源链接/备注")
    base_token: str | None = Field(default=None, max_length=128, description="飞书 Base Token")
    table_id: str | None = Field(default=None, max_length=128, description="飞书数据表 ID")
    view_id: str | None = Field(default=None, max_length=128, description="飞书数据视图 ID")
    field_mapping: dict[str, str] = Field(default_factory=dict, description="业务字段到飞书字段 ID 的映射")
    config_json: dict[str, Any] = Field(default_factory=dict, description="扩展配置")
    sync_interval_seconds: int = Field(default=3600, ge=300, le=86400, description="计划同步间隔（秒）")
    enabled: bool = Field(default=True, description="是否启用")
    is_primary: bool = Field(default=False, description="是否该域主来源")
    note: str | None = Field(default=None, max_length=2000, description="说明")


class DataSourceUpdateSchema(BaseModel):
    """修改数据源；内置源只允许改说明/周期/启停。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=128, description="数据源名称")
    domain: str | None = Field(default=None, min_length=1, max_length=64, description="所属数据域")
    provider: str | None = Field(default=None, max_length=32, description="数据源类型")
    source_url: str | None = Field(default=None, max_length=2000, description="来源链接/备注")
    base_token: str | None = Field(default=None, max_length=128, description="飞书 Base Token")
    table_id: str | None = Field(default=None, max_length=128, description="飞书数据表 ID")
    view_id: str | None = Field(default=None, max_length=128, description="飞书数据视图 ID")
    field_mapping: dict[str, str] | None = Field(default=None, description="业务字段到飞书字段 ID 的映射")
    config_json: dict[str, Any] | None = Field(default=None, description="扩展配置")
    sync_interval_seconds: int | None = Field(default=None, ge=300, le=86400, description="计划同步间隔（秒）")
    enabled: bool | None = Field(default=None, description="是否启用")
    is_primary: bool | None = Field(default=None, description="是否该域主来源")
    note: str | None = Field(default=None, max_length=2000, description="说明")


class DataSourceValidationOutSchema(BaseModel):
    """数据源校验结果。"""

    valid: bool = Field(description="是否通过")
    record_count: int = Field(default=0, ge=0, description="实际读取/统计到的记录数")
    message: str = Field(default="", description="校验说明")


class SnapshotOutSchema(BaseSchema):
    """快照列表/详情响应。"""

    domain: str = Field(description="数据域")
    source_id: int | None = Field(default=None, description="数据源ID")
    batch_no: str = Field(description="批次号")
    trigger: str = Field(description="触发方式")
    status: str = Field(description="批次状态")
    captured_at: DateTimeStr = Field(description="快照时点")
    record_count: int = Field(default=0, description="主记录数")
    checksum: str = Field(default="", description="指标校验和")
    metrics: dict[str, Any] = Field(default_factory=dict, description="聚合指标")
    diff_json: list[dict[str, Any]] | None = Field(default=None, description="与上一快照的数值差异")
    max_business_at: DateTimeStr | None = Field(default=None, description="最大业务时间")
    error: str | None = Field(default=None, description="失败/部分成功原因")
    operator_id: int | None = Field(default=None, description="操作人ID")
    operator_name: str = Field(default="", description="操作人姓名")
    duration_ms: int = Field(default=0, description="执行耗时（毫秒）")


class SnapshotQueryParam(BaseModel):
    """快照查询条件。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    domain: str | None = Field(default=None, max_length=64, description="数据域")
    status: str | None = Field(default=None, max_length=16, description="批次状态")
    trigger: str | None = Field(default=None, max_length=16, description="触发方式")
    keyword: str | None = Field(default=None, max_length=64, description="批次号关键词")
    start_time: datetime | None = Field(default=None, description="快照时点起")
    end_time: datetime | None = Field(default=None, description="快照时点止")


class SnapshotCreateSchema(BaseModel):
    """手工生成快照（仅内置域）。"""

    domain: str = Field(..., min_length=1, max_length=64, description="数据域")


class SyncRequestSchema(BaseModel):
    """发起数据域同步。"""

    domain: str = Field(..., min_length=1, max_length=64, description="数据域")


class DomainStatusOutSchema(BaseModel):
    """单个数据域的同步状态。"""

    domain: str = Field(description="数据域")
    provider: str = Field(description="数据源类型")
    sync_mode: str = Field(description="同步方式（aggregate/status）")
    route: str = Field(description="业务页路由")
    source_id: int | None = Field(default=None, description="数据源ID")
    source_name: str | None = Field(default=None, description="数据源名称")
    enabled: bool = Field(default=True, description="数据源是否启用")
    last_snapshot_at: DateTimeStr | None = Field(default=None, description="最新快照时点")
    last_success_at: DateTimeStr | None = Field(default=None, description="最近成功同步时间")
    last_error: str | None = Field(default=None, description="最近错误")
    latest_batch: str | None = Field(default=None, description="最新批次号")
    record_count: int | None = Field(default=None, description="最新批次记录数；未同步为 null")
    freshness: str = Field(description="新鲜度（fresh/stale/never/failed）")
    open_issues: int = Field(default=0, description="未闭环质量问题数")
    stale_after_hours: int = Field(description="新鲜度阈值（小时）")


class DataCenterSummaryOutSchema(BaseModel):
    """数据中心总览。"""

    domain_total: int = Field(default=0, description="数据域总数")
    fresh_count: int = Field(default=0, description="新鲜域数")
    stale_count: int = Field(default=0, description="过期/失败/从未同步域数")
    open_issue_count: int = Field(default=0, description="未闭环质量问题数")
    last_sync_at: DateTimeStr | None = Field(default=None, description="最近一次成功快照时点")


class DataCenterStatusOutSchema(BaseModel):
    """数据中心状态响应。"""

    summary: DataCenterSummaryOutSchema = Field(description="总览")
    domains: list[DomainStatusOutSchema] = Field(default_factory=list, description="数据域状态")


class QualityIssueOutSchema(BaseSchema):
    """质量问题列表/详情响应。"""

    domain: str = Field(description="数据域")
    rule_code: str = Field(description="规则码")
    severity: str = Field(description="严重度")
    target_type: str = Field(description="对象类型")
    target_id: str = Field(description="对象ID")
    target_name: str | None = Field(default=None, description="对象名称")
    detail: str = Field(default="", description="命中说明")
    status: str = Field(description="处理状态")
    first_seen_at: DateTimeStr = Field(description="首次发现时间")
    last_seen_at: DateTimeStr = Field(description="最近发现时间")
    resolved_at: DateTimeStr | None = Field(default=None, description="处理时间")
    resolved_id: int | None = Field(default=None, description="处理人ID")
    resolved_name: str | None = Field(default=None, description="处理人姓名")
    resolution_note: str | None = Field(default=None, description="处理备注")


class QualityIssueQueryParam(BaseModel):
    """质量问题查询条件。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    domain: str | None = Field(default=None, max_length=64, description="数据域")
    rule_code: str | None = Field(default=None, max_length=64, description="规则码")
    severity: str | None = Field(default=None, max_length=8, description="严重度")
    status: str | None = Field(default=None, max_length=16, description="处理状态")
    keyword: str | None = Field(default=None, max_length=200, description="对象/说明关键词")


class QualityScanSchema(BaseModel):
    """质量扫描请求。"""

    domain: str | None = Field(default=None, max_length=64, description="扫描域；为空表示全量")


class QualityScanOutSchema(BaseModel):
    """质量扫描结果。"""

    scan_id: int = Field(description="扫描批次ID")
    domain: str = Field(description="扫描域")
    issue_count: int = Field(default=0, description="命中问题数")
    new_count: int = Field(default=0, description="新增问题数")
    resolved_count: int = Field(default=0, description="自动关闭问题数")
    duration_ms: int = Field(default=0, description="耗时（毫秒）")


class QualityHandleSchema(BaseModel):
    """质量问题处理备注。"""

    note: str = Field(default="", max_length=2000, description="处理备注")


class QualitySummaryOutSchema(BaseModel):
    """质量总览。"""

    open_count: int = Field(default=0, description="未闭环数")
    high_count: int = Field(default=0, description="高严重度未闭环数")
    medium_count: int = Field(default=0, description="中严重度未闭环数")
    low_count: int = Field(default=0, description="低严重度未闭环数")
    resolved_count: int = Field(default=0, description="已解决数")
    ignored_count: int = Field(default=0, description="已忽略数")
    by_domain: dict[str, int] = Field(default_factory=dict, description="各域未闭环数")
    last_scan_at: DateTimeStr | None = Field(default=None, description="最近扫描时间")
    last_scan_domain: str | None = Field(default=None, description="最近扫描域")
