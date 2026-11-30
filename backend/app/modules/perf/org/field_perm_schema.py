"""绩效业务 · 字段权限接口模型。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.perf.constants import ALL_ROLES, TARGET_TYPE_ROLE


class FieldPermissionObjectFieldSchema(BaseModel):
    """对象下的单个字段元数据。"""

    field_code: str = Field(description="字段编码")
    field_name: str = Field(description="字段中文名")
    group: str = Field(description="字段分组")


class FieldPermissionObjectSchema(BaseModel):
    """业务对象元数据（只读，不落库）。"""

    object_code: str = Field(description="业务对象编码")
    object_name: str = Field(description="业务对象中文名")
    fields: list[FieldPermissionObjectFieldSchema] = Field(default_factory=list, description="字段列表")


class FieldPermissionItemSchema(BaseModel):
    """单条字段权限配置。"""

    field_code: str = Field(..., min_length=1, max_length=100, description="字段编码")
    target_type: Literal["role", "user"] = Field(description="授权对象类型（role/user）")
    target_value: str = Field(..., min_length=1, max_length=100, description="角色码或用户ID（字符串化）")
    permission_level: Literal["hidden", "read", "edit"] = Field(description="权限级别（hidden/read/edit）")

    @model_validator(mode="after")
    def validate_target_value(self):
        """角色级必须是 8 个业务角色码；人员级必须是正整数用户ID。"""
        if self.target_type == TARGET_TYPE_ROLE:
            if self.target_value not in ALL_ROLES:
                raise ValueError(f"角色编码必须是业务角色之一: {', '.join(ALL_ROLES)}")
        elif not self.target_value.isdigit() or int(self.target_value) <= 0:
            raise ValueError("人员级授权的 target_value 必须为正整数用户ID")
        return self


class FieldPermissionSaveSchema(BaseModel):
    """按对象全量覆盖的保存入参。"""

    object_code: str = Field(..., min_length=1, max_length=50, description="业务对象编码")
    items: list[FieldPermissionItemSchema] = Field(default_factory=list, description="该对象的完整配置集合")

    @model_validator(mode="after")
    def validate_unique_items(self):
        """同一对象的 (field_code, target_type, target_value) 不允许重复，避免撞唯一键。"""
        keys = [(item.field_code, item.target_type, item.target_value) for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("存在重复的字段权限配置（field_code + target_type + target_value）")
        return self


class FieldPermissionOutSchema(BaseModel):
    """字段权限配置响应。"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="配置ID")
    object_code: str = Field(description="业务对象编码")
    field_code: str = Field(description="字段编码")
    target_type: str = Field(description="授权对象类型（role/user）")
    target_value: str = Field(description="角色码或用户ID")
    permission_level: str = Field(description="权限级别（hidden/read/edit）")


class FieldPermissionInitOutSchema(BaseModel):
    """默认基线生成结果。"""

    inserted: int = Field(default=0, description="本次新增的配置条数（已存在的跳过）")
