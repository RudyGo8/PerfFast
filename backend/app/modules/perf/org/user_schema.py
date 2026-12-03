"""绩效业务 · 用户与角色接口模型。

对外统一使用角色编码与 `sys_user.id`；
旧系统的 `open_id` 已映射为 `sys_user.username`，不再单独暴露 open_id 字段。
"""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.validator import validate_required_code


class PerfUserQueryParam(BaseModel):
    """用户列表查询参数；部门范围由服务层 `resolve_scope_dept_ids` 统一限定。"""

    username: str | None = Field(default=None, description="用户名/飞书 open_id（模糊匹配）")
    name: str | None = Field(default=None, description="姓名（模糊匹配）")
    dept_id: int | None = Field(default=None, description="部门ID（精确匹配）")
    status: int | None = Field(default=None, ge=0, le=1, description="状态(0:启用 1:停用)")


class PerfRoleOutSchema(BaseModel):
    """业务角色响应（只读，不提供增删改）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="角色ID")
    code: str = Field(description="角色编码")
    name: str = Field(description="角色名称")
    duty_code: str | None = Field(default=None, description="绩效职责")
    status: int = Field(default=0, description="状态(0:启用 1:停用)")
    description: str | None = Field(default=None, description="备注")
    period_managed: bool = Field(
        default=False, description="是否周期责任角色（只能通过组织架构人员映射维护）"
    )


class UserRoleGrantSchema(BaseModel):
    """角色授予：`dept_ids` 为空表示全局授予，非空表示该角色只在所列部门内生效。"""

    role_code: str = Field(description="业务角色编码")
    dept_ids: list[int] = Field(default_factory=list, description="部门作用域ID列表；空表示全局授予")


class UserRoleGrantSaveSchema(UserRoleGrantSchema):
    """角色授予入参（PUT 全量替换的单个元素）。"""

    role_code: str = Field(description="业务角色编码")

    @field_validator("role_code")
    @classmethod
    def validate_role_code(cls, value: str) -> str:
        return validate_required_code(value)


class PerfUserOutSchema(BaseModel):
    """用户列表响应。"""

    id: int = Field(description="用户ID")
    name: str = Field(description="姓名")
    username: str = Field(description="用户名/飞书 open_id")
    dept_id: int | None = Field(default=None, description="部门ID")
    dept_name: str | None = Field(default=None, description="部门名称")
    status: int = Field(description="状态(0:启用 1:停用)")
    role_codes: list[str] = Field(default_factory=list, description="已授予的业务角色码")


class PeriodResponsibilitySchema(BaseModel):
    """当前周期责任授权（只读；由组织架构人员映射确认产生）。"""

    role_code: str = Field(description="责任角色编码")
    role_name: str = Field(description="责任角色名称")
    dept_id: int = Field(description="责任部门ID")
    dept_name: str = Field(description="责任部门名称")


class PerfUserDetailOutSchema(PerfUserOutSchema):
    """用户详情响应，附带可编辑的角色授予与只读的周期责任授权。"""

    role_grants: list[UserRoleGrantSchema] = Field(
        default_factory=list, description="非周期责任角色的授予明细（可编辑）"
    )
    period_responsibilities: list[PeriodResponsibilitySchema] = Field(
        default_factory=list, description="当前周期责任授权（只读，由组织架构维护）"
    )
