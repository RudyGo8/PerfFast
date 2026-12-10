"""个人与部门档案接口契约。"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ProfileScope = Literal["personal", "dept"]
ProfileStatus = Literal["active", "expired", "archived"]


class ProfileContent(BaseModel):
    """档案结构化字段；个人与部门共用，未填写的字段留空。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    duty: str = Field(default="", max_length=4000, description="岗位职责 / 部门职责")
    goals: str = Field(default="", max_length=4000, description="工作目标 / 关键业务目标")
    focus: str = Field(default="", max_length=2000, description="业务关注方向")
    experience: str = Field(default="", max_length=4000, description="历史工作经验")
    processes: str = Field(default="", max_length=4000, description="核心业务流程（部门）")
    strategy: str = Field(default="", max_length=2000, description="战略承接")

    def is_empty(self) -> bool:
        return not any(getattr(self, field).strip() for field in self.model_fields)


class ProfileCreateSchema(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    scope_type: ProfileScope = Field(..., description="作用域：personal 个人 / dept 部门")
    dept_id: int | None = Field(default=None, ge=1, description="部门档案的部门ID")
    owner_id: int | None = Field(default=None, ge=1, description="个人档案所属用户，缺省为当前用户")
    title: str = Field(default="", max_length=200, description="档案标题")
    summary: str = Field(default="", max_length=2000, description="摘要")
    content: ProfileContent = Field(default_factory=ProfileContent, description="结构化字段")
    effective_date: date | None = Field(default=None, description="生效日期")
    expires_at: datetime | None = Field(default=None, description="失效时间")
    required_permissions: list[str] = Field(default_factory=list, max_length=8, description="访问所需权限")
    document_ids: list[str] = Field(default_factory=list, max_length=50, description="附件知识库文档ID")

    @field_validator("required_permissions")
    @classmethod
    def validate_permissions(cls, value: list[str]) -> list[str]:
        for item in value:
            parts = item.split(":")
            if len(parts) != 3 or not all(parts):
                raise ValueError("权限标识必须是三段式 模块:资源:操作")
        return list(dict.fromkeys(value))


class ProfileUpdateSchema(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=2000)
    content: ProfileContent | None = Field(default=None)
    status: ProfileStatus | None = Field(default=None)
    effective_date: date | None = Field(default=None)
    expires_at: datetime | None = Field(default=None)
    required_permissions: list[str] | None = Field(default=None, max_length=8)
    document_ids: list[str] | None = Field(default=None, max_length=50)


class ProfileOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    profile_id: str
    scope_type: str
    owner_id: int
    dept_id: int | None = None
    title: str
    summary: str = ""
    content: dict = Field(default_factory=dict)
    status: str
    version: int = 1
    is_current: bool = True
    effective_date: date | None = None
    expires_at: datetime | None = None
    required_permissions: list[str] = Field(default_factory=list)
    document_ids: list[str] = Field(default_factory=list)
    created_by: int = 0
    created_time: datetime | None = None
    updated_time: datetime | None = None


class ProfileQueryParam(BaseModel):
    scope_type: str | None = Field(default=None, description="作用域过滤")
    status: str | None = Field(default=None, description="状态过滤")
    keyword: str = Field(default="", max_length=100, description="标题/摘要关键词")


class ProfileAttachSchema(BaseModel):
    document_id: str = Field(min_length=8, max_length=64, description="知识库文档ID")
