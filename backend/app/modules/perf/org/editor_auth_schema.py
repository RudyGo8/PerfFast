"""绩效业务 · 编制授权接口模型。"""

from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class EditorAuthCreateSchema(BaseModel):
    """编制授权入参：一个部门 × 多个编辑人 × 多个模块，由服务层展开成行。"""

    dept_id: int = Field(..., ge=1, description="授权部门ID")
    user_ids: list[int] = Field(..., min_length=1, description="被授权编辑人ID列表")
    modules: list[str] = Field(..., min_length=1, description="可编辑模块编码列表")
    period_id: int | None = Field(default=None, ge=1, description="指定考核周期ID；空表示所有周期")


class EditorAuthDeleteSchema(BaseModel):
    """撤销授权入参：按记录ID列表，或按部门、用户、模块和周期。"""

    ids: list[int] = Field(default_factory=list, description="批量撤销的授权记录ID")
    id: int | None = Field(default=None, ge=1, description="授权记录ID")
    dept_id: int | None = Field(default=None, ge=1, description="授权部门ID")
    user_id: int | None = Field(default=None, ge=1, description="被授权编辑人ID")
    module: str | None = Field(default=None, description="可编辑模块编码")
    period_id: int | None = Field(default=None, ge=1, description="指定考核周期ID；空表示所有周期")

    @model_validator(mode="after")
    def validate_locator(self):
        """授权按记录ID定位，旧客户端可继续使用原有字段。"""
        if self.ids and (self.id is not None or any(value < 1 for value in self.ids)):
            raise ValueError("批量撤销须使用有效的授权记录 ID 列表")
        if not self.ids and self.id is None and not (self.dept_id and self.user_id and self.module):
            raise ValueError("需提供 id，或同时提供 dept_id、user_id、module")
        return self


class EditorAuthUserSchema(BaseModel):
    """被授权编辑人。"""

    id: int = Field(description="用户ID")
    name: str = Field(description="姓名")
    username: str = Field(description="用户名/飞书 open_id")


class EditorAuthDeptOutSchema(BaseModel):
    """按部门聚合的授权响应。"""

    dept_id: int = Field(description="部门ID")
    dept_name: str = Field(description="部门名称")
    modules: dict[str, list[EditorAuthUserSchema]] = Field(default_factory=dict, description="模块码 → 被授权编辑人列表")


class EditorAuthRowOutSchema(BaseModel):
    """编制授权管理列表中的一条记录。"""

    id: int
    dept_id: int
    dept_name: str
    user_id: int
    user_name: str
    module: str
    period_id: int | None
    period_name: str | None
    status: int
    granted_by_name: str | None
    created_time: datetime


class EditorAuthPeriodOption(BaseModel):
    id: int
    name: str


class EditorAuthCreateResultSchema(BaseModel):
    """授权创建结果（幂等：已启用记录跳过）。"""

    created: int = Field(default=0, description="新增授权条数")
    activated: int = Field(default=0, description="重新启用的授权条数")
    skipped: int = Field(default=0, description="已启用而跳过的授权条数")
