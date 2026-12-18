import re
from typing import Annotated, Literal
from unicodedata import normalize
from urllib.parse import urlparse

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.config.setting import settings
from app.core.base_schema import BaseQueryParam, BaseSchema, CommonSchema, CoreUserSchema, UserByQueryParam, UserBySchema
from app.core.validator import DateTimeStr, email_validator, mobile_validator, password_validator
from app.modules.system.menu.schema import MenuTreeOutSchema
from app.modules.system.role.schema import RoleOutSchema

PASSWORD_FIELD_DESC = (
    f"密码（{settings.PASSWORD_MIN_LENGTH}-{settings.PASSWORD_MAX_LENGTH} 位，"
    "需包含字母、数字、符号中的至少两类）"
)


def _normalize_employee_number(value: object) -> object:
    if isinstance(value, str):
        return normalize("NFKC", value).strip() or None
    return value


EmployeeNumber = Annotated[str | None, BeforeValidator(_normalize_employee_number)]


class CurrentUserUpdateSchema(BaseModel):
    """基础用户信息"""

    name: str | None = Field(default=None, max_length=32, description="名称")
    mobile: str | None = Field(default=None, max_length=11, description="手机号")
    email: EmailStr | None = Field(default=None, description="邮箱")
    gender: str | None = Field(default=None, max_length=1, description="性别(0:男 1:女 2:未知)")
    avatar: str | None = Field(default=None, max_length=255, description="头像")
    description: str | None = Field(default=None, max_length=500, description="描述")

    @field_validator("mobile")
    @classmethod
    def validate_mobile(cls, value: str | None):
        """校验手机号格式"""
        return mobile_validator(value)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None):
        """校验邮箱格式"""
        if not value:
            return value
        return email_validator(value)

    @field_validator("gender")
    @classmethod
    def validate_gender(cls, value: str | None):
        """校验性别：仅支持 0(男)、1(女)、2(未知)"""
        if value and value not in {"0", "1", "2"}:
            raise ValueError("性别仅支持 0(男)、1(女)、2(未知)")
        return value

    @field_validator("avatar")
    @classmethod
    def validate_avatar(cls, value: str | None):
        """校验头像地址为合法的 HTTP/HTTPS URL"""
        if not value:
            return value
        parsed = urlparse(str(value))
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return value
        raise ValueError("头像地址需为有效的 HTTP/HTTPS URL")

    @model_validator(mode="after")
    def check_model(self):
        """校验基础用户信息长度约束"""
        if self.name and len(self.name) > 32:
            raise ValueError("名称长度不能超过 32 个字符")
        return self


class UserForgetPasswordSchema(BaseModel):
    """忘记密码申请。仅接受用户名，不得携带新密码（改密走管理员 reset_password）。"""

    model_config = ConfigDict(extra="ignore")

    username: str = Field(..., min_length=3, max_length=64, description="用户名")

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str):
        """校验账号：字母开头，3-64 位"""
        v = value.strip()
        if not v:
            raise ValueError("账号不能为空")

        if not re.match(r"^[A-Za-z][A-Za-z0-9_.-]{2,63}$", v):
            raise ValueError("账号需以字母开头，3-64 位，仅允许字母、数字、_ . -")
        return v


class UserChangePasswordSchema(BaseModel):
    """修改密码"""

    old_password: str = Field(..., description="旧密码")
    new_password: str = Field(..., description=PASSWORD_FIELD_DESC)

    @field_validator("old_password")
    @classmethod
    def validate_old_password(cls, value: str):
        """校验旧密码：只校验长度，避免历史弱口令用户无法主动换掉弱口令"""
        return password_validator(value, check_strength=False)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str):
        """校验新密码：长度与复杂度"""
        return password_validator(value, label="新密码")


class ResetPasswordSchema(BaseModel):
    """重置密码"""

    id: int = Field(default=0, description="主键ID（已弃用，由路径参数传入）")
    password: str = Field(..., description=PASSWORD_FIELD_DESC)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str):
        """校验新密码：长度与复杂度"""
        return password_validator(value, label="新密码")


class UserCreateSchema(CurrentUserUpdateSchema):
    """新增用户
    """

    username: str | None = Field(default=None, min_length=1, max_length=64, description="用户名")
    employee_no: EmployeeNumber = Field(default=None, max_length=64, description="工号")
    password: str | None = Field(
        default=None, description=f"密码（{settings.PASSWORD_MIN_LENGTH}-{settings.PASSWORD_MAX_LENGTH} 位）"
    )
    status: int = Field(default=0, ge=0, le=1, description="状态(0:启动 1:停用)")
    description: str | None = Field(default=None, max_length=255, description="备注")
    is_superuser: bool | None = Field(default=False, description="是否超管")
    dept_id: int | None = Field(default=None, description="部门ID")
    role_ids: list[int] | None = Field(default=[], description="角色ID列表")
    position_ids: list[int] | None = Field(default=[], description="岗位ID列表")
    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str | None):
        """接受数字工号，保留前导零；其他账号仍需以字母开头。"""
        if not value:
            return value
        v = value.strip()

        if not re.fullmatch(r"[0-9]{1,64}|[A-Za-z][A-Za-z0-9_.-]{2,63}", v):
            raise ValueError("账号可为 1–64 位纯数字，或以字母开头的 3–64 位字母、数字、_ . -")
        return v

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str | None):
        """校验管理员设置的初始密码长度。"""
        return password_validator(value, check_strength=False)


class UserRegisterSchema(BaseModel):
    """用户注册"""

    username: str = Field(..., min_length=3, max_length=64, description="用户名")
    password: str = Field(..., description=PASSWORD_FIELD_DESC)
    email: EmailStr | None = Field(default=None, description="邮箱")
    name: str | None = Field(default=None, max_length=32, description="名称")

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str):
        """校验账号：字母开头，3-64 位"""
        v = value.strip()
        if not v:
            raise ValueError("账号不能为空")

        if not re.match(r"^[A-Za-z][A-Za-z0-9_.-]{2,63}$", v):
            raise ValueError("账号需以字母开头，3-64 位，仅允许字母、数字、_ . -")
        return v

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str):
        """校验密码：长度与复杂度"""
        return password_validator(value)


class UserUpdateSchema(CurrentUserUpdateSchema):
    """更新"""

    model_config = ConfigDict(from_attributes=True)

    username: str | None = Field(default=None, max_length=64, description="用户名")
    employee_no: EmployeeNumber = Field(default=None, max_length=64, description="工号")
    password: str | None = Field(default=None, description=PASSWORD_FIELD_DESC)
    status: int | None = Field(default=None, ge=0, le=1, description="状态(0:启动 1:停用)")
    description: str | None = Field(default=None, max_length=255, description="备注")
    dept_id: int | None = Field(default=None, description="部门ID")
    role_ids: list[int] | None = Field(default=None, description="系统角色ID列表；省略时保持，空数组时清空")
    position_ids: list[int] | None = Field(default=None, description="岗位ID列表")

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str | None):
        """校验密码：长度与复杂度（未填写表示不改密码）"""
        return password_validator(value)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str | None):
        """校验账号：字母开头，3-64 位"""
        if not value:
            return value
        v = value.strip()

        if not re.match(r"^[A-Za-z][A-Za-z0-9_.-]{2,63}$", v):
            raise ValueError("账号需以字母开头，3-64 位，仅允许字母、数字、_ . -")
        return v


class UserRoleBriefSchema(BaseModel):
    """用户持有的业务角色（只读展示）。"""

    code: str = Field(description="角色编码")
    name: str = Field(description="角色名称")


class PermissionSourceSchema(BaseModel):
    """生效菜单或部门及其授权角色。"""

    id: int
    name: str
    roles: list[str] = Field(default_factory=list)


class UserDeptBriefSchema(BaseModel):
    """用户当前周期的责任部门（只读展示）。"""

    id: int = Field(description="部门ID")
    name: str = Field(description="部门名称")
    roles: list[str] = Field(default_factory=list, description="该部门下承担的责任角色名称")


class PermissionPreviewSchema(BaseModel):
    """已保存账号授权。菜单按 ID、操作按权限码去重，来源为授予角色名称。"""

    enabled: bool
    admin: bool = False
    menus: list[PermissionSourceSchema] = Field(default_factory=list)
    actions: dict[str, list[str]] = Field(default_factory=dict)
    departments: list[UserDeptBriefSchema] = Field(default_factory=list)
    unrestricted_by: list[str] = Field(default_factory=list)
    contract_unrestricted_by: list[str] = Field(default_factory=list)
    period_id: int | None = None
    mapped: bool = False
    responsibilities: list[UserDeptBriefSchema] = Field(default_factory=list)


class UserOutSchema(CoreUserSchema, BaseSchema, UserBySchema):
    """用户管理列表/详情响应（精简版，不含大字段嵌套）"""

    model_config = ConfigDict(arbitrary_types_allowed=True, from_attributes=True)

    id: int = Field(default=0, description="主键ID")
    username: str | None = Field(default=None, max_length=64, description="用户名")
    employee_no: EmployeeNumber = Field(default=None, max_length=64, description="工号")
    name: str | None = Field(default=None, max_length=32, description="名称")
    mobile: str | None = Field(default=None, max_length=11, description="手机号")
    email: EmailStr | None = Field(default=None, description="邮箱")
    gender: str | None = Field(default=None, max_length=1, description="性别(0:男 1:女 2:未知)")
    avatar: str | None = Field(default=None, max_length=255, description="头像")
    status: int | None = Field(default=0, ge=0, le=1, description="状态(0:启动 1:停用)")
    description: str | None = Field(default=None, max_length=255, description="备注")
    dept_id: int | None = Field(default=None, description="部门ID")
    role_ids: list[int] | None = Field(default=[], description="角色ID列表")
    system_role_ids: list[int] = Field(default_factory=list, description="系统角色ID列表")
    system_roles: list[UserRoleBriefSchema] = Field(default_factory=list, description="系统角色（含管理员）")
    position_ids: list[int] | None = Field(default=[], description="岗位ID列表")
    dept_name: str | None = Field(default=None, description="所属部门名称；空表示未设置")
    is_superuser: bool = Field(default=False, description="是否超管")
    last_login: DateTimeStr | None = Field(default=None, description="最后登录时间")
    business_roles: list[UserRoleBriefSchema] = Field(default_factory=list, description="有效业务角色")
    responsible_depts: list[UserDeptBriefSchema] = Field(default_factory=list, description="当前周期责任部门")


class CurrentUserOutSchema(UserOutSchema):
    """当前用户信息响应（含完整菜单/角色/岗位等嵌套数据）"""

    dept: CommonSchema | None = Field(default=None, description="部门")
    positions: list[CommonSchema] | None = Field(default=[], description="岗位")
    roles: list[RoleOutSchema] | None = Field(default=[], description="角色")
    menus: list[MenuTreeOutSchema] | None = Field(default=[], description="菜单")
    is_admin: bool = Field(default=False, description="管理员账号资格（is_superuser 或 SUPER_ADMIN 角色）")
    admin_privilege: bool = Field(
        default=False, description="管理员全权是否生效（账号有资格且当前为管理员身份）"
    )
    gitee_login: str | None = Field(default=None, max_length=32, description="Gitee登录")
    github_login: str | None = Field(default=None, max_length=32, description="Github登录")
    wx_login: str | None = Field(default=None, max_length=32, description="微信登录")
    qq_login: str | None = Field(default=None, max_length=32, description="QQ登录")


class UserQueryParam(BaseQueryParam, UserByQueryParam):
    """用户管理查询参数（继承标准 Mixin）

    支持：
    - 时间范围（BaseQueryParam）
    - 创建人/更新人筛选（UserByQueryParam）
    - 业务字段：用户名、名称、手机号、邮箱、部门、状态
    """

    roster_scope: Literal["current", "all"] | None = Field(
        default=None,
        description="名册范围：current=当前考核周期责任人员及系统账号（默认），all=全部保留账号",
    )
    keyword: str | None = Field(None, description="关键词（姓名/账号/工号模糊匹配）")
    username: str | None = Field(None, description="用户名", json_schema_extra={"q": "like"})
    name: str | None = Field(None, description="名称", json_schema_extra={"q": "like"})
    employee_no: str | None = Field(None, description="工号", json_schema_extra={"q": "like"})
    role_id: int | None = Field(None, description="角色ID（按已绑定角色筛选）")
    responsible_dept_id: int | None = Field(
        None, description="当前周期责任部门ID（与所属部门 dept_id 分开，不混用）"
    )
    mobile: str | None = Field(None, description="手机号", pattern=r"^1[3-9]\d{9}$", json_schema_extra={"q": "eq"})
    email: str | None = Field(
        None,
        description="邮箱",
        pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$",
        json_schema_extra={"q": "eq"},
    )
    dept_id: int | None = Field(None, description="所属部门ID（sys_user.dept_id）", json_schema_extra={"q": "eq"})
    status: int | None = Field(None, description="是否可用", json_schema_extra={"q": "eq"})
