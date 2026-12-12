"""绩效业务 · 组织与权限域模型。

边界约定：
- 账号身份仍由 `sys_user` / `sys_dept` / `sys_role` 承载，本模块只做**业务扩展**，不改系统表语义。
- 旧系统的 `open_id` 映射到 `sys_user.username`（唯一），不再新增列。
- 旧 `org_departments` 的业务属性拆到 `biz_dept_profile`，`sys_dept` 保持轻量。
- 旧 `user_roles` 的 `(user, role, dept)` 三元组拆为 `sys_user_roles`（去重）+ `biz_user_role_dept`（带部门）。
"""

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Computed, ForeignKey, Integer, String, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin

if TYPE_CHECKING:
    pass


class DeptProfileModel(ModelMixin, UserMixin):
    """考核部门业务属性（与 sys_dept 一对一）。

    旧表 `org_departments` 的 19 列中，树结构与状态留在 `sys_dept`，
    `dept_type` / `system_name` / 负责人 / 甲方 / BP 等业务属性落在这里。
    人员列统一存 `sys_user.id` 外键 + 姓名快照（快照仅用于展示与历史留痕）。
    """

    __tablename__: str = "biz_dept_profile"
    __table_args__ = ({"comment": "考核部门业务属性表"})

    dept_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="考核部门ID",
    )
    dept_type: Mapped[str] = mapped_column(String(50), nullable=False, default="", index=True, comment="部门类型（PBC 分档分组依据）")
    system_name: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="所属体系")
    head_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="部门负责人ID",
    )
    head_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="部门负责人姓名快照")
    party_a_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="甲方ID",
    )
    party_a_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="甲方姓名快照")
    bp_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="BP ID",
    )
    bp_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="BP 姓名快照")
    legacy_no: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="旧系统部门编号（原 employee_id，有重复值）")
    feishu_dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_feishu_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="对应的飞书部门ID（名称匹配率 23/32，其余为空）",
    )


class FeishuDeptModel(ModelMixin, UserMixin):
    """飞书通讯录部门镜像（只读，全公司树）。

    与 `sys_dept` 刻意分离：`sys_dept` 只放参与考核的部门，避免 280 个节点污染所有部门下拉。
    负责人以 open_id 字符串保存，不建外键——飞书成员未必都已迁移为系统用户。
    """

    __tablename__: str = "biz_feishu_dept"
    __table_args__ = ({"comment": "飞书部门镜像表"})

    open_department_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True, comment="飞书部门 open_department_id")
    department_id: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="飞书部门 department_id")
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True, comment="部门名称")
    parent_open_department_id: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, index=True, comment="父部门 open_department_id"
    )
    leader_open_id: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="部门负责人 open_id")
    leader_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="部门负责人姓名")
    member_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="成员数")
    member_count_synced: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
        comment="成员数是否由同步入参提供（false 表示未同步，不按 0 人展示）",
    )
    dept_path: Mapped[list | None] = mapped_column(JSONType, default=None, nullable=True, comment="部门路径（open_id 数组）")
    dept_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="部门层级")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", comment="状态（active/inactive）")
    sync_batch: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, index=True, comment="同步批次号")


class UserRoleDeptModel(ModelMixin, UserMixin):
    """角色授予的部门作用域。

    旧 `user_roles` 是 `(open_id, role_code, dept_id)` 三元组，FastStack 的 `sys_user_roles`
    只有 `(user_id, role_id)`，无法表达"同一角色授予到哪些部门"。
    本表只承载带部门的授予；不带部门的全局授予只写 `sys_user_roles`。
    """

    __tablename__: str = "biz_user_role_dept"
    __table_args__ = (
        UniqueConstraint("user_id", "role_id", "dept_id", name="uq_biz_user_role_dept"),
        {"comment": "角色部门作用域表"},
    )

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sys_user.id", ondelete="CASCADE", onupdate="CASCADE"), nullable=False, index=True, comment="用户ID"
    )
    role_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sys_role.id", ondelete="CASCADE", onupdate="CASCADE"), nullable=False, index=True, comment="角色ID"
    )
    dept_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"), nullable=False, index=True, comment="部门ID"
    )


class FieldPermissionModel(ModelMixin, UserMixin):
    """字段级权限配置。

    旧表 `field_permissions` 的 `target_value` 直接存 `role_code` 或 `open_id`。
    新表按 `target_type` 区分：`role` 存 `sys_role.code`，`user` 存 `sys_user.id`（字符串化）。
    """

    __tablename__: str = "biz_field_permission"
    __table_args__ = (
        UniqueConstraint("object_code", "field_code", "target_type", "target_value", name="uq_biz_field_permission"),
        {"comment": "字段级权限表"},
    )

    object_code: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="业务对象编码")
    field_code: Mapped[str] = mapped_column(String(100), nullable=False, comment="字段编码")
    target_type: Mapped[str] = mapped_column(String(20), nullable=False, default="role", comment="授权对象类型（role/user）")
    target_value: Mapped[str] = mapped_column(String(100), nullable=False, index=True, comment="授权对象值（角色码或用户ID）")
    permission_level: Mapped[str] = mapped_column(String(20), nullable=False, default="edit", comment="权限级别（hidden/read/edit）")


class EditorAuthModel(ModelMixin, UserMixin):
    """编制人授权（部门 × 编辑人 × 模块 × 考核周期）。

    旧表用 `text[]` 存 open_id 与模块码，无法建外键且查询需全表扫描，这里规范化为行。
    模块码统一走字典，旧数据中的 `target_setting` 归一到 `contract`。
    """

    __tablename__: str = "biz_editor_auth"
    __table_args__ = (
        UniqueConstraint("dept_id", "user_id", "module", "period_scope_id", name="uq_biz_editor_auth"),
        {"comment": "编制人授权表"},
    )

    dept_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"), nullable=False, index=True, comment="授权部门ID"
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sys_user.id", ondelete="CASCADE", onupdate="CASCADE"), nullable=False, index=True, comment="被授权编辑人ID"
    )
    module: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="可编辑模块编码")
    period_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("biz_period.id", ondelete="RESTRICT"), index=True, comment="考核周期ID，空表示所有周期"
    )
    period_scope_id: Mapped[int] = mapped_column(
        Integer, Computed("coalesce(period_id, 0)", persisted=True), nullable=False, comment="编制授权周期唯一键"
    )
    granted_by_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="授权操作人ID",
    )
    mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default="inherit", comment="授权方式（custom 自定义权限 / inherit 同被考核人编辑权限）"
    )
    custom_perms: Mapped[list | None] = mapped_column(
        JSONType, default=list, nullable=True, comment="自定义可编辑权限范围（指标类型，inherit 时为空）"
    )
    status: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="状态（0:生效 1:手动停用 2:调岗/离职自动失效）"
    )
