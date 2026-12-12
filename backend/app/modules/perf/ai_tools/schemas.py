"""绩效业务工具的输入/输出契约。

输入 Schema 直接作为 LangChain 工具参数约束；输出 Schema 只做结构声明，
运行时返回 dict，由证据册与前端按同一契约消费。
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PerfToolScope(BaseModel):
    dept_id: int | None = None
    period_id: int | None = None
    period_code: str | None = None
    identity: dict = Field(default_factory=dict)


class PerfToolProvenance(BaseModel):
    domain: str
    source_system: str
    source_table: str
    snapshot_at: str
    batch_id: str


class PerfToolFact(BaseModel):
    metric: str
    subject: str
    value: str
    unit: str = ""
    period: str = ""
    required_domains: list[str] = Field(default_factory=list)
    path: str = ""


class PerfToolResult(BaseModel):
    """统一返回：status/scope/data/provenance/facts/warnings/error。"""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "error"]
    scope: dict = Field(default_factory=dict)
    data: dict = Field(default_factory=dict)
    provenance: list[PerfToolProvenance] = Field(default_factory=list)
    facts: list[PerfToolFact] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
    error_type: str | None = None
    # 服务端确定性答复正文：仅用于「结果本身就是可信文本」的只读工具（导航、待办摘要）。
    answer: str | None = None


class WorkbenchBriefInput(BaseModel):
    """当前工作台按登录身份和系统周期读取，不接受客户端传入的统计值。"""

    model_config = ConfigDict(extra="forbid")


class _Limit(BaseModel):
    limit: int = Field(default=10, ge=1, le=20, description="返回条数上限")


class PeriodQueryInput(_Limit):
    period_code: str | None = Field(default=None, max_length=20, description="周期编码（模糊匹配）")
    current_only: bool | None = Field(default=None, description="仅当前周期")


class OrgQueryInput(BaseModel):
    keyword: str | None = Field(default=None, max_length=64, description="部门名称关键字")
    status: int | None = Field(default=None, ge=0, le=1, description="状态（0启用 1停用）")


class UserQueryInput(_Limit):
    keyword: str | None = Field(default=None, max_length=100, description="姓名或用户名关键字")
    dept_id: int | None = Field(default=None, ge=1, description="部门ID；缺省用页面/身份部门")
    status: int | None = Field(default=None, ge=0, le=1, description="状态（0启用 1停用）")


class IndexQueryInput(_Limit):
    keyword: str | None = Field(default=None, max_length=100, description="指标名称/编号/定义关键字")
    index_type: str | None = Field(default=None, max_length=50, description="指标类型")
    category: str | None = Field(default=None, max_length=100, description="指标分类")
    dept_id: int | None = Field(default=None, ge=1, description="推荐应用部门ID")
    status: int | None = Field(default=None, ge=0, le=1, description="状态（0启用 1停用）")


class IndexDetailInput(BaseModel):
    index_id: int = Field(ge=1, description="指标ID")


class ContractQueryInput(_Limit):
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID；缺省用页面上下文")
    period_code: str | None = Field(default=None, max_length=20, description="考核周期编码")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID")
    keyword: str | None = Field(default=None, max_length=100, description="部门/签署人关键字")
    approval_status: str | None = Field(default=None, max_length=100, description="审批状态（逗号分隔）")
    sign_status: str | None = Field(default=None, max_length=100, description="签约状态（逗号分隔）")


class ContractDetailInput(BaseModel):
    contract_id: int = Field(ge=1, description="经营合约ID")


class StrategyQueryInput(BaseModel):
    year: int | None = Field(default=None, ge=1000, le=9999, description="战略年度")
    period: str | None = Field(default=None, max_length=50, description="战略周期（如 2026年度）")
    quarter: Literal["q1", "q2", "q3", "q4", "year"] | None = Field(default=None, description="跟踪季度")


class ReviewQueryInput(BaseModel):
    period_code: str | None = Field(default=None, max_length=20, description="考核周期编码；缺省用页面上下文")
    dept_id: int | None = Field(default=None, ge=1, description="考核部门ID；缺省用页面/身份部门")


class SummaryQueryInput(_Limit):
    period_code: str | None = Field(default=None, max_length=20, description="考核周期编码；缺省用页面上下文")
    dept_type: str | None = Field(default=None, max_length=50, description="组织类型")
    keyword: str | None = Field(default=None, max_length=100, description="部门/负责人关键字")
    status: str | None = Field(default=None, max_length=200, description="状态（逗号分隔）")


class InboxQueryInput(_Limit):
    kind: Literal["todo", "done", "initiated", "cc"] = Field(default="todo", description="分类：待办/已办/发起/抄送")
    keyword: str | None = Field(default=None, max_length=200, description="业务标题关键字")
    flow_type: str | None = Field(default=None, max_length=50, description="流程类型")
    period_id: int | None = Field(default=None, ge=1, description="考核周期ID；缺省用页面上下文")


class PerfToolInput(BaseModel):
    """占位：工具输入均为上面的具体 Schema。"""

    payload: dict[str, Any] = Field(default_factory=dict)
