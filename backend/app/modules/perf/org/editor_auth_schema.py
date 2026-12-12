"""绩效业务 · 编辑者授权接口模型。

授权落库仍是「部门 × 辅助编辑者 × 模块 × 周期」一行；页面按「部门 × 辅助编辑者 × 周期」
聚合成一条授权展示（模块以标签列出），因此列表响应的 `ids` 是该授权下的全部行 ID。
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.validator import DateTimeStr

AuthModeStr = Literal["custom", "inherit"]
AuthStatusInt = Literal[0, 1, 2]


class EditorAuthCreateSchema(BaseModel):
    """新增授权：一个部门 × 多个辅助编辑者 × 多个模块，由服务层展开成行。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    dept_id: int = Field(..., ge=1, description="授权部门ID")
    user_ids: list[int] = Field(..., min_length=1, description="辅助编辑者用户ID列表")
    modules: list[str] = Field(..., min_length=1, description="可编辑模块编码列表")
    period_id: int | None = Field(default=None, ge=1, description="指定考核周期ID；空表示所有周期")
    mode: AuthModeStr = Field(default="inherit", description="授权方式")
    custom_perms: list[str] = Field(default_factory=list, description="自定义可编辑权限范围（指标类型）")


class EditorAuthUpdateSchema(BaseModel):
    """编辑授权：按部门 + 辅助编辑者 + 周期定位，整体替换模块集合、授权方式与状态。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    dept_id: int = Field(..., ge=1, description="授权部门ID")
    user_id: int = Field(..., ge=1, description="辅助编辑者用户ID")
    period_id: int | None = Field(default=None, ge=1, description="指定考核周期ID；空表示所有周期")
    modules: list[str] = Field(..., min_length=1, description="可编辑模块编码列表")
    mode: AuthModeStr = Field(default="inherit", description="授权方式")
    custom_perms: list[str] = Field(default_factory=list, description="自定义可编辑权限范围（指标类型）")
    status: AuthStatusInt = Field(default=0, description="授权状态（0 生效 / 1 停用）")


class EditorAuthStatusSchema(BaseModel):
    """批量切换授权状态（停用 / 重新启用 / 调岗失效）。"""

    model_config = ConfigDict(str_strip_whitespace=True)

    ids: list[int] = Field(..., min_length=1, description="授权记录ID列表")
    status: AuthStatusInt = Field(..., description="目标状态")
    reason: str | None = Field(default=None, max_length=500, description="操作说明（留痕）")


class EditorAuthGrantOutSchema(BaseModel):
    """列表中的一条授权（部门 × 辅助编辑者 × 周期）。"""

    ids: list[int] = Field(default_factory=list, description="该授权下的授权记录ID")
    dept_id: int = Field(description="授权部门ID")
    dept_name: str = Field(default="", description="部门名称")
    assessed_name: str | None = Field(default=None, description="被考核人（部门负责人）姓名")
    user_id: int = Field(description="辅助编辑者用户ID")
    user_name: str = Field(default="", description="辅助编辑者姓名")
    username: str = Field(default="", description="辅助编辑者账号/工号")
    period_id: int | None = Field(default=None, description="考核周期ID；空表示所有周期")
    period_name: str | None = Field(default=None, description="考核周期名称")
    modules: list[str] = Field(default_factory=list, description="授权模块编码")
    mode: str = Field(default="inherit", description="授权方式")
    custom_perms: list[str] = Field(default_factory=list, description="自定义可编辑权限范围")
    status: int = Field(default=0, description="授权状态")
    granted_by_name: str | None = Field(default=None, description="授权人")
    updated_time: DateTimeStr | None = Field(default=None, description="更新时间")


class EditorAuthStatsOutSchema(BaseModel):
    """授权统计（按当前身份可见范围，不随列表筛选变化）。"""

    active: int = Field(default=0, description="当前生效授权数")
    assistants: int = Field(default=0, description="已授权辅助编辑者人数")
    disabled: int = Field(default=0, description="手动停用记录数")
    revoked: int = Field(default=0, description="调岗/离职自动回收数")


class EditorAuthOptionsOutSchema(BaseModel):
    """授权弹窗的可选项：全部权限类型与授权人本人已有权限。"""

    perm_options: list[str] = Field(default_factory=list, description="全部可编辑权限类型")
    own_perms: list[str] = Field(default_factory=list, description="授权人本人已有权限（可转授范围）")


class EditorAuthHistoryOutSchema(BaseModel):
    """授权变更与失效留痕条目。"""

    id: int = Field(description="审计记录ID")
    operation_type: str = Field(default="", description="操作类型")
    operator_name: str = Field(default="", description="操作人")
    operated_at: DateTimeStr | None = Field(default=None, description="操作时间")
    summary: str | None = Field(default=None, description="变更摘要")


class EditorAuthPeriodOption(BaseModel):
    id: int
    name: str


class EditorAuthCreateResultSchema(BaseModel):
    """授权创建结果（幂等：已启用记录跳过）。"""

    created: int = Field(default=0, description="新增授权条数")
    activated: int = Field(default=0, description="重新启用的授权条数")
    skipped: int = Field(default=0, description="已启用而跳过的授权条数")


class EditorAuthCheckOutSchema(BaseModel):
    """调岗/离职校验结果。"""

    revoked: int = Field(default=0, description="本次自动失效的授权条数")
