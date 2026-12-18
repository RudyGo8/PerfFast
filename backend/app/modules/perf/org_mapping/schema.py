from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

STRICT_PERIOD_CODE = "26H2"
STRICT_DEPARTMENT_COUNT = 31

RoleCode = Literal["hrbp", "dept_head", "emt", "contract_party_a"]
CellText = Annotated[str, Field(max_length=255)]
IdentityKey = Annotated[str, Field(max_length=64)]
MAX_ROWS = 1000


class MappingRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("type")
    @classmethod
    def normalize_type(cls, value: str) -> str:
        return {"非经营体-有战略指标": "有战略指标-非经营体", "非经营体-无战略指标": "无战略指标-非经营体"}.get(value.strip(), value.strip())

    type: CellText
    system: CellText
    department: CellText
    bp: CellText
    dept_head: CellText
    dept_head_employee_no: CellText
    emt: CellText
    contract_party_a: CellText
    user_ids: dict[RoleCode, Annotated[int, Field(gt=0)]] = Field(default_factory=dict)
    identities: dict[RoleCode, IdentityKey] = Field(default_factory=dict)


class MappingRequest(BaseModel):
    rows: list[MappingRow] = Field(max_length=MAX_ROWS)


class MappingConfirmation(MappingRequest):
    preview_token: str = Field(pattern=r"^[a-f0-9]{64}$")


class GrantView(BaseModel):
    dept_id: int
    department: str
    user_id: int
    user_name: str
    role_code: RoleCode
    role_id: int = Field(description="承担职责的实际角色 ID")


class MappingIssue(BaseModel):
    row: int
    field: str
    code: str
    message: str


class MappingResult(BaseModel):
    rows: list[MappingRow]
    grants: list[GrantView]
    # 该周期是否已有确认过的人员映射。已确认但责任字段全空时 grants 为空，
    # 不能据此判断"未确认"，否则范围解析会回落到全局授予，形成跨周期越权。
    confirmed: bool = False
    # 当前账号能否编辑该周期映射；前端据此禁用导入/编辑/确认入口。
    can_write: bool = False


class MappingPreview(MappingResult):
    added: list[GrantView]
    removed: list[GrantView]
    issues: list[MappingIssue]
    preview_token: str
    can_confirm: bool


class PeriodOption(BaseModel):
    status: int = 0
    id: int
    period_code: str
    name: str
    is_current: bool = False


class MappingUserOption(BaseModel):
    """映射责任人下拉选项（启用、未删除且非超级管理员，与匹配口径一致）。"""

    id: int
    name: str
    employee_no: str | None = None
