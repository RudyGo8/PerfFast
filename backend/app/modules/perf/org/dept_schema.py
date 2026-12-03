from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.base_schema import BaseSchema, UserBySchema
from app.core.validator import validate_required_code

if TYPE_CHECKING:
    from app.modules.perf.org.model import DeptProfileModel
    from app.modules.system.dept.model import DeptModel


class DeptBaseSchema(BaseModel):
    """绩效部门公共字段模型（输入与输出共用）

    树结构与状态复用 `sys_dept`，业务属性落 `biz_dept_profile`。
    负责人/甲方/BP 属于周期责任关系，只能通过组织架构人员映射确认写入，这里不再接收。
    """

    name: str = Field(..., min_length=1, max_length=64, description="部门名称")
    order: int = Field(default=1, ge=0, description="显示顺序")
    code: str = Field(..., min_length=2, max_length=64, description="部门编码")
    parent_id: int | None = Field(default=None, ge=1, description="父部门ID")
    status: int = Field(default=0, ge=0, le=1, description="状态(0:启动 1:停用)")
    description: str | None = Field(default=None, max_length=255, description="备注")
    dept_type: str = Field(default="", max_length=50, description="部门类型")
    system_name: str | None = Field(default=None, max_length=50, description="所属体系")
    feishu_dept_id: int | None = Field(default=None, ge=1, description="对应的飞书部门ID")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str):
        """校验部门名称：去掉首尾空白后不能为空"""
        if not value or not value.strip():
            raise ValueError("部门名称不能为空")
        return value.strip()


class DeptCreateSchema(DeptBaseSchema):
    """部门创建模型"""

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str):
        """校验部门编码：字母开头，2-64 位，仅含字母/数字/下划线"""
        return validate_required_code(value)


class DeptUpdateSchema(DeptCreateSchema):
    """部门更新模型"""


class DeptOutSchema(DeptBaseSchema, BaseSchema, UserBySchema):
    """部门响应模型"""

    model_config = ConfigDict(from_attributes=True)

    # 输出不复用创建模型的编码校验：历史数据编码可能不符合新规则，不能因回显失败
    parent_name: str | None = Field(default=None, max_length=64, description="父部门名称")
    # 责任人快照只读：由组织架构人员映射确认时同步，页面不再提供单独编辑入口
    head_id: int | None = Field(default=None, description="部门负责人ID")
    head_name: str = Field(default="", max_length=100, description="部门负责人姓名快照")
    party_a_id: int | None = Field(default=None, description="签约甲方ID")
    party_a_name: str = Field(default="", max_length=100, description="签约甲方姓名快照")
    bp_id: int | None = Field(default=None, description="人力BP ID")
    bp_name: str | None = Field(default=None, max_length=100, description="人力BP姓名快照")

    @classmethod
    def from_models(
        cls,
        dept: DeptModel,
        profile: DeptProfileModel | None = None,
        parent_name: str | None = None,
    ) -> DeptOutSchema:
        """由 `sys_dept` 行与 `biz_dept_profile` 行组装响应对象。

        参数:
        - dept (DeptModel): 部门行。
        - profile (DeptProfileModel | None): 业务属性行（历史部门可能尚未建画像）。
        - parent_name (str | None): 父部门名称。

        返回:
        - DeptOutSchema: 组装后的响应对象。
        """
        out = cls.model_validate(dept)
        out.parent_name = parent_name
        if profile is not None:
            out.dept_type = profile.dept_type
            out.system_name = profile.system_name
            out.head_id = profile.head_id
            out.head_name = profile.head_name
            out.party_a_id = profile.party_a_id
            out.party_a_name = profile.party_a_name
            out.bp_id = profile.bp_id
            out.bp_name = profile.bp_name
            out.feishu_dept_id = profile.feishu_dept_id
        return out


class DeptTreeOutSchema(DeptOutSchema):
    """部门树形响应模型"""

    children: list[DeptTreeOutSchema] | None = Field(default=None, description="子部门列表")


class DeptQueryParam(BaseModel):
    """部门管理查询参数"""

    name: str | None = Field(None, max_length=64, description="部门名称（模糊匹配）")
    status: int | None = Field(None, ge=0, le=1, description="状态(0:启动 1:停用)")
    dept_type: str | None = Field(None, max_length=50, description="部门类型")
    system_name: str | None = Field(None, max_length=50, description="所属体系")
    parent_id: int | None = Field(None, ge=1, description="父部门ID")
