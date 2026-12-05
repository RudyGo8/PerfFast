"""P8 组织绩效汇总 · 详情 / 校验 / 快照响应模型。

评价结果统一消费 P7 的 `contract-evaluation/v1`（`EvaluationDeptResultSchema`）：
P8 不直接读取评价表，只按契约字段做汇总、校验、详情展示与快照；
P7 内部结构变化不影响 P8，修改契约语义必须提升版本号。
"""

from decimal import Decimal

from pydantic import BaseModel, Field

from app.core.base_schema import BaseSchema, DateTimeStr
from app.core.validator import DateStr
from app.modules.perf.review.schema import EvaluationDeptResultSchema, SummaryItemSchema


class EvaluationContractTargetSchema(BaseModel):
    """合约指标行（P5 → P8 稳定关联）。"""

    id: int = Field(description="合约指标明细ID")
    seq: int = Field(default=0, description="行序号")
    index_name: str = Field(default="", description="指标名称")
    index_type: str = Field(default="", description="指标类型")
    weight: Decimal | None = Field(default=None, description="权重（%）")
    cap_score: Decimal | None = Field(default=None, description="赋分上限")
    source: str = Field(default="", description="来源（strategy/library/ai/manual）")
    index_library_uuid: str | None = Field(default=None, description="指标库条目UUID")
    strategy_name: str | None = Field(default=None, description="二级策略名称")


class EvaluationContractSchema(BaseModel):
    """合约关联（P5 → P8）。"""

    id: int = Field(description="合约ID")
    uuid: str = Field(default="", description="合约UUID")
    version_no: int = Field(default=0, description="当前冻结版本（0=未冻结）")
    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(default="", description="部门名称快照")
    owner_name: str = Field(default="", description="部门负责人")
    emt_name: str = Field(default="", description="分管EMT")
    party_a_name: str = Field(default="", description="签约甲方")
    approval_status: str = Field(default="", description="审批状态")
    sign_status: str = Field(default="", description="签约状态")
    signed_time: DateTimeStr | None = Field(default=None, description="双方签署完成时间")
    target_count: int = Field(default=0, description="指标行数")
    total_weight: Decimal = Field(default=Decimal("0"), description="指标权重合计（%）")


class PerformanceAnomalySchema(BaseModel):
    """结果校验异常项。"""

    code: str = Field(description="异常编码")
    severity: str = Field(description="级别（error/warning）")
    message: str = Field(description="可读说明")
    field: str | None = Field(default=None, description="关联字段/区域")


class SnapshotBriefSchema(BaseSchema):
    """快照版本摘要。"""

    period_id: int = Field(description="周期ID")
    period_code: str = Field(default="", description="周期编码")
    dept_id: int = Field(description="部门ID")
    version: int = Field(description="版本号")
    kind: str = Field(description="快照类型")
    status: str = Field(default="", description="快照时汇总状态")
    row_count: int = Field(default=1, description="该版本冻结的部门数")
    checksum: str = Field(default="", description="内容校验和")
    note: str | None = Field(default=None, description="冻结说明")
    operator_name: str = Field(default="", description="操作人")
    frozen_at: DateTimeStr | None = Field(default=None, description="冻结时点")


class SnapshotDetailSchema(SnapshotBriefSchema):
    """快照完整内容（归档后按版本回看）。"""

    summary: dict = Field(default_factory=dict, description="冻结的汇总行")
    evaluation: dict = Field(default_factory=dict, description="冻结的评价输入")
    anomalies: list[PerformanceAnomalySchema] = Field(default_factory=list, description="冻结时校验结果")


class PerformanceDetailSchema(BaseModel):
    """部门绩效详情：汇总结果 + 合约/评价稳定关联 + 校验 + 历史版本。"""

    summary: SummaryItemSchema = Field(description="汇总行")
    contract: EvaluationContractSchema | None = Field(default=None, description="合约关联")
    evaluation: EvaluationDeptResultSchema | None = Field(
        default=None, description="P7 评价结果（contract-evaluation/v1）"
    )
    contract_targets: list[EvaluationContractTargetSchema] = Field(default_factory=list, description="合约指标行")
    anomalies: list[PerformanceAnomalySchema] = Field(default_factory=list, description="校验异常")
    versions: list[SnapshotBriefSchema] = Field(default_factory=list, description="该部门历史冻结版本")
    rule_configured: bool = Field(default=False, description="周期计算规则是否已配置")
    restricted: bool = Field(default=False, description="是否因字段权限隐藏了评价明细")


class ValidationItemSchema(PerformanceAnomalySchema):
    """校验结果项（带部门定位）。"""

    dept_id: int | None = Field(default=None, description="部门ID")
    dept_name: str = Field(default="", description="部门名称")


class ValidationReportSchema(BaseModel):
    """周期结果校验报告。"""

    period_code: str = Field(description="周期编码")
    checked_count: int = Field(default=0, description="校验汇总行数")
    error_count: int = Field(default=0, description="错误数")
    warning_count: int = Field(default=0, description="警告数")
    items: list[ValidationItemSchema] = Field(default_factory=list, description="异常明细")


class PeriodOverviewSchema(BaseModel):
    """历史周期概览（一个周期一行）。"""

    period_id: int = Field(description="周期ID")
    period_code: str = Field(description="周期编码")
    period_name: str = Field(default="", description="周期名称")
    start_date: DateStr | None = Field(default=None, description="开始日期")
    end_date: DateStr | None = Field(default=None, description="结束日期")
    is_current: bool = Field(default=False, description="是否当前周期")
    total_count: int = Field(default=0, description="汇总部门数")
    evaluated_count: int = Field(default=0, description="已评价部门数")
    archived_count: int = Field(default=0, description="已归档部门数")
    pending_count: int = Field(default=0, description="未/待评价部门数")
    latest_version: int | None = Field(default=None, description="最近冻结版本")
    last_updated: DateTimeStr | None = Field(default=None, description="最近更新时间")
    rule_configured: bool = Field(default=False, description="规则是否已配置")


class PerformanceFreezeSchema(BaseModel):
    """人工冻结单个部门当前结果。"""

    note: str = Field(default="", max_length=2000, description="冻结说明")


class PerformanceConfirmResultSchema(BaseModel):
    """核定/归档结果。"""

    period_code: str = Field(description="周期编码")
    count: int = Field(default=0, description="处理条数")
    version: int | None = Field(default=None, description="生成的快照版本")


class PerformanceSnapshotListSchema(BaseModel):
    """整周期版本汇总。"""

    period_code: str = Field(description="周期编码")
    versions: list[SnapshotBriefSchema] = Field(default_factory=list, description="版本列表（新→旧）")
