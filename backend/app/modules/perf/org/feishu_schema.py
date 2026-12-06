from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr


class FeishuDeptOutSchema(BaseSchema):
    """飞书部门镜像响应模型"""

    model_config = ConfigDict(from_attributes=True)

    open_department_id: str = Field(..., max_length=64, description="飞书部门 open_department_id")
    department_id: str | None = Field(default=None, max_length=64, description="飞书部门 department_id")
    name: str = Field(..., max_length=200, description="部门名称")
    parent_open_department_id: str | None = Field(default=None, max_length=64, description="父部门 open_department_id")
    leader_open_id: str | None = Field(default=None, max_length=64, description="部门负责人 open_id")
    leader_name: str | None = Field(default=None, max_length=100, description="部门负责人姓名")
    member_count: int = Field(default=0, ge=0, description="成员数")
    member_count_synced: bool = Field(default=False, description="成员数是否由同步入参提供")
    dept_path: list[str] | None = Field(default=None, description="部门路径（open_id 数组）")
    dept_level: int = Field(default=0, ge=0, description="部门层级")
    status: str = Field(default="active", max_length=20, description="状态（active/inactive）")
    sync_batch: str | None = Field(default=None, max_length=64, description="同步批次号")


class FeishuDeptTreeOutSchema(FeishuDeptOutSchema):
    """飞书部门树形响应模型"""

    parent_id: int | None = Field(default=None, description="父部门ID（由 parent_open_department_id 解析）")
    children: list[FeishuDeptTreeOutSchema] | None = Field(default=None, description="子部门列表")


class FeishuDeptSyncItemSchema(BaseModel):
    """飞书部门同步入参（一条部门记录）"""

    open_department_id: str = Field(..., min_length=1, max_length=64, description="飞书部门 open_department_id")
    department_id: str | None = Field(default=None, max_length=64, description="飞书部门 department_id")
    name: str = Field(..., min_length=1, max_length=200, description="部门名称")
    parent_open_department_id: str | None = Field(default=None, max_length=64, description="父部门 open_department_id")
    leader_open_id: str | None = Field(default=None, max_length=64, description="部门负责人 open_id")
    leader_name: str | None = Field(default=None, max_length=100, description="部门负责人姓名")
    member_count: int | None = Field(default=None, ge=0, description="成员数；不提供表示未同步")
    dept_path: list[str] | None = Field(default=None, description="部门路径（open_id 数组）")
    dept_level: int = Field(default=0, ge=0, description="部门层级")
    status: Literal["active", "inactive"] = Field(default="active", description="状态")

    @field_validator("name", "open_department_id")
    @classmethod
    def validate_required_text(cls, value: str):
        """去首尾空白后不能为空"""
        if not value or not value.strip():
            raise ValueError("飞书部门标识与名称不能为空")
        return value.strip()

    @model_validator(mode="after")
    def validate_parent(self):
        """父部门不能指向自身，否则无法组装成树"""
        if self.parent_open_department_id and self.parent_open_department_id == self.open_department_id:
            raise ValueError("父部门不能是部门自身")
        return self


class FeishuSyncResultSchema(BaseModel):
    """飞书部门同步结果"""

    sync_batch: str = Field(..., description="同步批次号")
    total: int = Field(default=0, ge=0, description="本次提交的部门数")
    created: int = Field(default=0, ge=0, description="新增部门数")
    updated: int = Field(default=0, ge=0, description="更新部门数")


class FeishuSyncStatusSchema(BaseModel):
    """飞书部门最近同步批次"""

    sync_batch: str | None = Field(default=None, description="最近同步批次号")
    last_sync_time: DateTimeStr | None = Field(default=None, description="最近同步时间")
    dept_count: int = Field(default=0, ge=0, description="该批次的部门数")
    member_synced_count: int = Field(default=0, ge=0, description="该批次已同步成员数的部门数")
    member_missing_count: int = Field(default=0, ge=0, description="该批次未同步成员数的部门数")
