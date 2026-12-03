"""P2.1 公共工作流协议 Schema。

分层：
- `WorkflowDefinitionDocument`：流程定义文档（JSONB），节点、连线、条件、变量与全局设置；
- 校验结果：`WorkflowValidationResultSchema`，错误阻止发布，警告代表「业务规则未明确」同样阻止发布；
- 定义管理 API 请求/响应：定义、版本、草稿保存、发布与启停。

协议只描述结构与安全的条件 DSL，不包含任何可执行代码。运行时解释器在 P2.2 实现。
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, computed_field, field_validator, model_validator

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr

from .workflow_constants import (
    DEFINITION_CODE_PATTERN,
    DEFINITION_SCHEMA_VERSION,
    FIELD_PATH_PATTERN,
    MAX_CONDITION_DEPTH,
    MAX_CONDITION_ITEMS,
    MAX_EDGES,
    MAX_NODES,
    NODE_KEY_PATTERN,
)


class WorkflowVariableSchema(BaseModel):
    """流程变量声明。条件节点只能引用已声明变量或实例上下文。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=64, pattern=NODE_KEY_PATTERN, description="变量名")
    type: Literal["string", "number", "integer", "boolean", "date", "datetime", "enum"] = Field(
        ..., description="变量类型"
    )
    required: bool = Field(default=False, description="启动实例时是否必填")
    default: Any = Field(default=None, description="默认值")
    enum_values: list[str] | None = Field(default=None, description="枚举值（type=enum 时必填）")


class WorkflowConditionSchema(BaseModel):
    """条件叶子：字段 + 运算符 + 值，禁止任意表达式。"""

    field: str = Field(..., min_length=1, max_length=200, description="字段路径（如 vars.amount / context.dept_id）")
    op: Literal["eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "exists", "empty"] = Field(
        ..., description="运算符"
    )
    value: Any = Field(default=None, description="比较值")

    @field_validator("field")
    @classmethod
    def validate_field(cls, value: str) -> str:
        if not re.fullmatch(FIELD_PATH_PATTERN, value):
            raise ValueError("条件字段只能是点分隔的标识符")
        return value

    @model_validator(mode="after")
    def validate_value(self) -> WorkflowConditionSchema:
        if self.op in {"exists", "empty"}:
            if self.value is not None:
                raise ValueError(f"运算符 {self.op} 不接受比较值")
            return self
        if self.value is None:
            raise ValueError(f"运算符 {self.op} 必须提供比较值")
        if self.op in {"in", "not_in"} and not isinstance(self.value, list):
            raise ValueError(f"运算符 {self.op} 的比较值必须是数组")
        return self


class WorkflowConditionGroupSchema(BaseModel):
    """条件组：all / any 嵌套，最多 5 层。"""

    logic: Literal["all", "any"] = Field(..., description="组合方式")
    conditions: list[WorkflowConditionSchema | WorkflowConditionGroupSchema] = Field(
        ..., min_length=1, max_length=MAX_CONDITION_ITEMS, description="子条件（叶子或条件组）"
    )

    @field_validator("conditions")
    @classmethod
    def validate_depth(cls, value: list[Any]) -> list[Any]:
        def depth(item: Any) -> int:
            if isinstance(item, WorkflowConditionGroupSchema):
                return 1 + max((depth(child) for child in item.conditions), default=0)
            return 0

        if any(depth(item) > MAX_CONDITION_DEPTH for item in value):
            raise ValueError(f"条件嵌套不能超过 {MAX_CONDITION_DEPTH} 层")
        return value


class WorkflowHandlerRuleSchema(BaseModel):
    """动态处理人规则：只允许结构化的人员解析方式，不执行表达式。

    `SUBMITTER`=发起人；`BIZ_CREATOR`=业务对象创建人（指标创建人）；
    `BUSINESS_OWNER`=业务责任人；`PREVIOUS_ASSIGNEE`=上一节点实际处理人。
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    mode: Literal[
        "USER",
        "ROLE",
        "DEPT_ROLE",
        "PERIOD_ROLE",
        "RELATION",
        "SUBMITTER",
        "BIZ_CREATOR",
        "BUSINESS_OWNER",
        "PREVIOUS_ASSIGNEE",
    ] = Field(..., description="处理人解析方式")
    user_ids: list[int] = Field(default_factory=list, description="USER 模式的用户ID")
    role_codes: list[str] = Field(default_factory=list, description="ROLE / DEPT_ROLE / PERIOD_ROLE 的角色码")
    relation: str | None = Field(default=None, max_length=50, description="RELATION 模式的关系码")


class WorkflowNodeSchema(BaseModel):
    """流程节点定义。`key` 在同一流程内唯一，运行节点通过它回指定义。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    key: str = Field(..., min_length=1, max_length=64, pattern=NODE_KEY_PATTERN, description="节点唯一键")
    type: Literal[
        "START",
        "END",
        "FILL",
        "CONFIRM",
        "APPROVAL",
        "SIGN",
        "CONDITION",
        "PARALLEL",
        "JOIN",
        "CC",
        "SERVICE",
    ] = Field(..., description="节点类型")
    name: str = Field(..., min_length=1, max_length=100, description="节点名称")
    description: str | None = Field(default=None, max_length=500, description="节点说明")
    handler: WorkflowHandlerRuleSchema | None = Field(default=None, description="动态处理人规则")
    approve_mode: Literal["SINGLE", "ANY", "ALL"] | None = Field(
        default=None, description="SINGLE=单人；ANY=或签；ALL=会签"
    )
    reject_to: str | None = Field(
        default=None, max_length=64, description="驳回目标节点 key，或 previous/start/submitter"
    )
    skip_duplicate: bool = Field(default=False, description="同一处理人重复审批是否跳过")
    operations: list[str] = Field(default_factory=list, description="节点操作白名单")
    fields: list[str] = Field(default_factory=list, description="节点可编辑的业务字段白名单")
    config: dict[str, Any] = Field(default_factory=dict, description="节点类型专属配置")

    @field_validator("fields")
    @classmethod
    def validate_fields(cls, value: list[str]) -> list[str]:
        for field in value:
            if not re.fullmatch(FIELD_PATH_PATTERN, field):
                raise ValueError(f"非法字段路径：{field}")
        return value


class WorkflowEdgeSchema(BaseModel):
    """流程连线。条件边只允许从 CONDITION 节点发出；每个条件节点必须有且仅有一条默认边。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    key: str = Field(..., min_length=1, max_length=64, pattern=NODE_KEY_PATTERN, description="连线唯一键")
    source: str = Field(..., min_length=1, max_length=64, description="起点节点 key")
    target: str = Field(..., min_length=1, max_length=64, description="终点节点 key")
    condition: WorkflowConditionGroupSchema | WorkflowConditionSchema | None = Field(
        default=None, description="条件（仅 CONDITION 节点出边使用）"
    )
    is_default: bool = Field(default=False, description="条件分支的默认边")
    label: str | None = Field(default=None, max_length=100, description="连线名称")
    priority: int = Field(default=0, ge=0, le=9999, description="分支匹配顺序（越小越先匹配；default 边必须最后）")


class WorkflowDefinitionSettingsSchema(BaseModel):
    """流程级设置。"""

    resubmit_policy: Literal["allow", "deny"] = Field(default="allow", description="驳回后是否允许重提")
    max_rounds: int | None = Field(default=None, ge=1, le=100, description="最大执行轮次，留空不限")


class WorkflowDefinitionDocument(BaseModel):
    """流程定义文档（JSONB）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    schema_version: str = Field(default=DEFINITION_SCHEMA_VERSION, max_length=20, description="协议版本")
    variables: list[WorkflowVariableSchema] = Field(default_factory=list, description="业务变量声明")
    nodes: list[WorkflowNodeSchema] = Field(default_factory=list, max_length=MAX_NODES, description="节点")
    edges: list[WorkflowEdgeSchema] = Field(default_factory=list, max_length=MAX_EDGES, description="连线")
    settings: WorkflowDefinitionSettingsSchema = Field(default_factory=WorkflowDefinitionSettingsSchema, description="流程设置")


class WorkflowValidationIssueSchema(BaseModel):
    """单条校验问题。"""

    code: str = Field(..., description="问题码（供前端/测试断言）")
    message: str = Field(..., description="问题描述")
    node_key: str | None = Field(default=None, description="关联节点")
    edge_key: str | None = Field(default=None, description="关联连线")


class WorkflowValidationResultSchema(BaseModel):
    """定义校验结果：errors 与 warnings 都非空时不可发布。"""

    errors: list[WorkflowValidationIssueSchema] = Field(default_factory=list, description="阻断错误")
    warnings: list[WorkflowValidationIssueSchema] = Field(default_factory=list, description="业务规则未明确")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def publishable(self) -> bool:
        return not self.errors and not self.warnings

    @computed_field  # type: ignore[prop-decorator]
    @property
    def issues(self) -> list[WorkflowValidationIssueSchema]:
        return [*self.errors, *self.warnings]


# ==================== 定义管理 API ====================


class WorkflowDefinitionCreateSchema(BaseModel):
    """新建流程定义（可同时带一份初始草稿）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    code: str = Field(..., min_length=2, max_length=64, pattern=DEFINITION_CODE_PATTERN, description="流程编码")
    name: str = Field(..., min_length=1, max_length=100, description="流程名称")
    biz_type: str = Field(..., min_length=1, max_length=50, description="业务类型（contract/index_change/review...）")
    description: str | None = Field(default=None, max_length=500, description="说明")
    definition_json: WorkflowDefinitionDocument | None = Field(default=None, description="初始草稿文档")


class WorkflowDefinitionUpdateSchema(BaseModel):
    """修改定义元数据；编码与业务类型创建后不可变。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=100, description="流程名称")
    description: str | None = Field(default=None, max_length=500, description="说明")


class WorkflowDefinitionQueryParam(BaseModel):
    """定义列表查询条件。"""

    code: str | None = Field(default=None, max_length=64, description="流程编码（模糊匹配）")
    name: str | None = Field(default=None, max_length=100, description="流程名称（模糊匹配）")
    biz_type: str | None = Field(default=None, max_length=50, description="业务类型")
    status: str | None = Field(default=None, description="定义状态（draft/enabled/disabled）")


class WorkflowVersionCreateSchema(BaseModel):
    """从已发布版本复制一个新草稿；首次无已发布版本时创建空文档。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    remark: str | None = Field(default=None, max_length=500, description="版本说明")


class WorkflowNodePositionSchema(BaseModel):
    x: FiniteFloat
    y: FiniteFloat


WorkflowVersionLayout = Annotated[
    dict[Annotated[str, Field(pattern=NODE_KEY_PATTERN)], WorkflowNodePositionSchema],
    Field(max_length=MAX_NODES),
]


class WorkflowVersionDraftSchema(BaseModel):
    """保存草稿文档。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    definition_json: WorkflowDefinitionDocument = Field(..., description="流程定义文档")
    layout_json: WorkflowVersionLayout | None = Field(default=None, description="设计器节点坐标")
    remark: str | None = Field(default=None, max_length=500, description="版本说明")


class WorkflowVersionOutSchema(BaseSchema):
    """版本详情（含文档）。"""

    definition_id: int = Field(..., description="定义ID")
    version_no: int = Field(..., description="版本号")
    status: str = Field(..., description="版本状态（draft/published/archived）")
    version_slot: str | None = Field(default=None, description="唯一槽位（draft/published；archived 为空）")
    schema_version: str = Field(..., description="协议版本")
    definition_json: WorkflowDefinitionDocument = Field(..., description="流程定义文档")
    layout_json: WorkflowVersionLayout | None = Field(default=None, description="设计器节点坐标")
    checksum: str | None = Field(default=None, description="发布时文档摘要")
    remark: str | None = Field(default=None, description="版本说明")
    validation_result: WorkflowValidationResultSchema | None = Field(default=None, description="最近一次校验结果")
    published_at: DateTimeStr | None = Field(default=None, description="发布时间")
    published_id: int | None = Field(default=None, description="发布人ID")
    published_name: str | None = Field(default=None, description="发布人姓名快照")


class WorkflowVersionSummarySchema(BaseSchema):
    """版本摘要（不含文档）。"""

    definition_id: int = Field(..., description="定义ID")
    version_no: int = Field(..., description="版本号")
    status: str = Field(..., description="版本状态（draft/published/archived）")
    version_slot: str | None = Field(default=None, description="唯一槽位（draft/published；archived 为空）")
    schema_version: str = Field(..., description="协议版本")
    checksum: str | None = Field(default=None, description="发布时文档摘要")
    remark: str | None = Field(default=None, description="版本说明")
    published_at: DateTimeStr | None = Field(default=None, description="发布时间")
    published_id: int | None = Field(default=None, description="发布人ID")
    published_name: str | None = Field(default=None, description="发布人姓名快照")


class WorkflowDefinitionOutSchema(BaseSchema):
    """定义摘要。"""

    code: str = Field(..., description="流程编码")
    name: str = Field(..., description="流程名称")
    biz_type: str = Field(..., description="业务类型")
    description: str | None = Field(default=None, description="说明")
    status: str = Field(..., description="定义状态（draft/enabled/disabled）")
    latest_version_no: int | None = Field(default=None, description="最新版本号")
    published_version_no: int | None = Field(default=None, description="当前已发布版本号")


class WorkflowDefinitionDetailSchema(WorkflowDefinitionOutSchema):
    """定义详情（含版本历史）。"""

    versions: list[WorkflowVersionSummarySchema] = Field(default_factory=list, description="版本历史")


__all__ = [
    "WorkflowConditionGroupSchema",
    "WorkflowConditionSchema",
    "WorkflowDefinitionCreateSchema",
    "WorkflowDefinitionDetailSchema",
    "WorkflowDefinitionDocument",
    "WorkflowDefinitionOutSchema",
    "WorkflowDefinitionQueryParam",
    "WorkflowDefinitionSettingsSchema",
    "WorkflowDefinitionUpdateSchema",
    "WorkflowEdgeSchema",
    "WorkflowHandlerRuleSchema",
    "WorkflowNodeSchema",
    "WorkflowValidationIssueSchema",
    "WorkflowValidationResultSchema",
    "WorkflowVariableSchema",
    "WorkflowVersionCreateSchema",
    "WorkflowVersionDraftSchema",
    "WorkflowVersionOutSchema",
    "WorkflowVersionSummarySchema",
]
