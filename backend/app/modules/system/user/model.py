from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import JSONType, MappedBase, ModelMixin, UserMixin

if TYPE_CHECKING:
    from app.modules.system.dept.model import DeptModel
    from app.modules.system.position.model import PositionModel
    from app.modules.system.role.model import RoleModel


class UserRolesModel(MappedBase):
    """用户角色关联表

    定义用户与角色的多对多关系
    """

    __tablename__: str = "sys_user_roles"
    __table_args__: dict[str, str] = {"comment": "用户角色关联表"}

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="CASCADE", onupdate="CASCADE"),
        primary_key=True,
        comment="用户ID",
    )
    role_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_role.id", ondelete="CASCADE", onupdate="CASCADE"),
        primary_key=True,
        comment="角色ID",
    )


class UserPositionsModel(MappedBase):
    """用户岗位关联表

    定义用户与岗位的多对多关系
    """

    __tablename__: str = "sys_user_positions"
    __table_args__: dict[str, str] = {"comment": "用户岗位关联表"}

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="CASCADE", onupdate="CASCADE"),
        primary_key=True,
        comment="用户ID",
    )
    position_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_position.id", ondelete="CASCADE", onupdate="CASCADE"),
        primary_key=True,
        comment="岗位ID",
    )


class UserModel(ModelMixin, UserMixin):
    """用户模型
    """

    __tablename__: str = "sys_user"
    __table_args__ = (
        UniqueConstraint("feishu_tenant_key", "feishu_user_id", name="uq_sys_user_feishu_identity"),
        {"comment": "用户表"},
    )

    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="用户名/登录账号")
    password: Mapped[str] = mapped_column(String(255), nullable=False, comment="密码哈希")
    name: Mapped[str] = mapped_column(String(32), nullable=False, comment="昵称")
    employee_no: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, comment="人员工号（保留前导零）")
    feishu_open_id: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, comment="当前飞书应用 Open ID 缓存")
    feishu_tenant_key: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="飞书租户标识（tenant_key）")
    feishu_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="飞书租户级用户标识（user_id）")
    employment_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active", comment="在职状态（active:在职 resigned:离职）"
    )
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="最近一次主数据变更同步时间")
    mobile: Mapped[str | None] = mapped_column(String(11), nullable=True, index=True, comment="手机号")
    email: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True, comment="邮箱")
    gender: Mapped[str | None] = mapped_column(String(1), default="2", nullable=True, comment="性别(0:男 1:女 2:未知)")
    avatar: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="头像URL地址")
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="是否超管")
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="最后登录时间")
    gitee_login: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="Gitee登录")
    github_login: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="Github登录")
    wx_login: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="微信登录")
    qq_login: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="QQ登录")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="状态(0:启动 1:停用)")
    auth_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False, comment="账号会话版本")
    description: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="备注")

    dept_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"), nullable=True, index=True, comment="部门ID")
    dept: Mapped["DeptModel | None"] = relationship(back_populates="users", foreign_keys=[dept_id])
    roles: Mapped[list["RoleModel"]] = relationship(secondary="sys_user_roles", back_populates="users")
    positions: Mapped[list["PositionModel"]] = relationship(secondary="sys_user_positions", back_populates="users")
    created_by: Mapped["UserModel | None"] = relationship(
        "UserModel",
        primaryjoin="foreign(UserModel.created_id) == remote(UserModel.id)",
        uselist=False,
        viewonly=True,
    )
    updated_by: Mapped["UserModel | None"] = relationship(
        "UserModel",
        primaryjoin="foreign(UserModel.updated_id) == remote(UserModel.id)",
        uselist=False,
        viewonly=True,
    )
    deleted_by: Mapped["UserModel | None"] = relationship(
        "UserModel",
        primaryjoin="foreign(UserModel.deleted_id) == remote(UserModel.id)",
        uselist=False,
        viewonly=True,
    )


class UserSyncLogModel(ModelMixin):
    """人员主数据同步批次记录（只追加；失败/阻断同样留痕）。"""

    __tablename__: str = "sys_user_sync_log"
    __table_args__: dict[str, str] = {"comment": "人员主数据同步批次表"}

    task_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True, comment="任务编号")
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default="manual", comment="触发方式（manual/scheduler/cli）")
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="incremental", comment="同步模式（full/incremental/single/batch）")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running", index=True, comment="执行状态（running/success/failed/blocked）")
    dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否仅预演")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="开始时间")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="结束时间")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="执行耗时（毫秒）")
    scanned_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="扫描人数")
    created_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="新增人数")
    updated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="更新人数")
    unchanged_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="未变化人数")
    deactivated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="停用（离职）人数")
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="跳过人数")
    conflict_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="冲突人数")
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="失败人数")
    error: Mapped[str | None] = mapped_column(Text, nullable=True, comment="异常/阻断原因（不含敏感信息）")
    details: Mapped[dict | None] = mapped_column(JSONType, nullable=True, default=None, comment="跳过/冲突/复核明细")
