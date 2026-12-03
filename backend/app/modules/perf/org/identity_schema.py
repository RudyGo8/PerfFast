"""绩效身份（页首身份切换器）的请求/响应模型。"""

from typing import Literal

from pydantic import BaseModel, Field

IdentityKind = Literal["dept", "role", "admin"]


class IdentityOutSchema(BaseModel):
    """一个可切换的身份：被考核人(按部门) / 职能角色 / 管理员。"""

    key: str = Field(description="身份唯一键（kind:role_code:dept_id）")
    kind: IdentityKind = Field(description="身份类型")
    role_code: str = Field(description="业务角色码")
    role_name: str = Field(default="", description="角色名称")
    dept_id: int | None = Field(default=None, description="部门ID（仅按部门切换的身份）")
    dept_name: str | None = Field(default=None, description="部门名称")
    label: str = Field(description="展示文案")


class IdentityListOutSchema(BaseModel):
    """身份列表与当前生效身份。"""

    items: list[IdentityOutSchema] = Field(default_factory=list)
    active: str | None = Field(default=None, description="当前生效身份键；None 表示未选择业务身份")
    default_key: str | None = Field(default=None, description="服务端默认身份（无业务身份时为管理员身份）")
    stale: bool = Field(default=False, description="会话中的身份已失效，需重新选择")


class IdentitySwitchSchema(BaseModel):
    """切换身份请求。"""

    key: str = Field(min_length=1, max_length=120, description="身份键，取值来自身份列表")
