"""绩效业务 · 指标库与指标变更模型。

对应旧系统三张表：
- `index_library`            → `biz_index_library` + `biz_index_library_dept`（`depts` 顿号文本拆 M:N）
- `index_change_approvals`   → `biz_index_change`（`before_data` / `after_data` 继续用 JSONB）
- `pending_index_library`    → **不建表**（旧表 0 行，语义由 `biz_index_change` 的
  `is_pending_inclusion=True` + 状态机表达；收录审批通过后落指标库）

指标变更审批的新申请由公共工作流引擎驱动（`workflow_adapter`），旧的三轮字段
（总裁办运营 → 分管 EMT → COO）保留用于展示存量在途单据与历史兼容；引擎实例存在时
不再推进旧轮次字段，避免同一业务出现两套状态。
"""

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class IndexLibraryModel(ModelMixin, UserMixin):
    """指标库。

    `depts` 保留旧系统原文（顿号分隔），用于展示和审计；可精确解析的行同时写
    `biz_index_library_dept`。旧数据里 6 行是「… 等N个部门」截断文本，`depts_truncated=True`
    标记后不再硬猜部门，只保留原文。
    """

    __tablename__: str = "biz_index_library"
    __table_args__ = {"comment": "指标库表"}

    name: Mapped[str] = mapped_column(String(500), nullable=False, index=True, comment="指标名称")
    name_norm: Mapped[str | None] = mapped_column(String(500), default=None, nullable=True, index=True, comment="名称归一值（查重用）")
    code: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, index=True, unique=True, comment="指标编号（按类型自动生成）")
    index_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="指标类型（4 类标准类型）")
    attribute: Mapped[str | None] = mapped_column(String(20), default=None, nullable=True, index=True, comment="指标属性（底限型指标/权重指标/红黑榜，选填）")
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True, comment="指标分类")
    depts: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="推荐应用组织原文（顿号分隔，可能为截断文本）")
    depts_truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="推荐应用组织是否为「等N个部门」截断文本")
    source_dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="取数源（一级部门ID）",
    )
    definition: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="指标定义&计算公式")
    target_ref: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="目标参考")
    history: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="历史沿革")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True, comment="状态（0:启用 1:停用/废弃）")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="当前版本号（审批通过的内容变更 +1）")
    owner_dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="申请责任部门ID（区分取数源与推荐应用组织）",
    )
    owner_dept_name: Mapped[str | None] = mapped_column(String(200), default=None, nullable=True, comment="申请责任部门名称快照")
    source_change_id: Mapped[int | None] = mapped_column(
        Integer,
        default=None,
        nullable=True,
        unique=True,
        index=True,
        comment="来源审批单ID（按申请幂等落地）",
    )
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="生效时间")
    expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="失效时间")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True, comment="排序")
    creator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="创建人ID（旧数据 creator_open_id 全为空）",
    )
    creator_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="创建人姓名快照")


class IndexCodeSequenceModel(ModelMixin):
    """指标编号流水（前缀 → 已分配的最大流水号）。

    对齐 Frappe `tabSeries`：每个前缀一行，取号靠数据库行级原子自增，
    只增不减——申请驳回、指标废弃都不会回退，保证编号不复用。
    初始值由迁移按存量编号回填（见 `2026_12_07_index_master_data`）。
    """

    __tablename__: str = "biz_index_code_seq"
    __table_args__ = (
        UniqueConstraint("prefix", name="uq_biz_index_code_seq_prefix"),
        {"comment": "指标编号流水表"},
    )

    prefix: Mapped[str] = mapped_column(String(2), nullable=False, comment="编号前缀（S/F/B/T/X）")
    current_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="已分配的最大流水号")


class IndexLibraryDeptModel(ModelMixin):
    """指标适用范围（指标 × 考核部门 M:N）。

    只落能精确解析且能在 `sys_dept` 匹配到的部门；未匹配名称保留在
    `biz_index_library.depts` 原文里，不伪造部门主数据。
    """

    __tablename__: str = "biz_index_library_dept"
    __table_args__ = (
        UniqueConstraint("index_id", "dept_id", name="uq_biz_index_library_dept"),
        {"comment": "指标适用范围表"},
    )

    index_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_index_library.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="指标ID",
    )
    dept_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核部门ID",
    )


class IndexLibraryVersionModel(ModelMixin):
    """指标版本快照（正式指标首次生效 V1，之后每次审批落地追加一行）。

    对齐 OpenMetadata/Frappe 的版本模型：快照是不可变的历史镜像，含完整指标字段、
    部门关联、取数源与操作人；`before_snapshot` + `diff` 保留相对上一版本的变更，
    `change_reason` 记录业务原因。合约按稳定 `uuid` + `version` 冻结引用。
    """

    __tablename__: str = "biz_index_library_version"
    __table_args__ = (
        UniqueConstraint("index_id", "version", name="uq_biz_index_library_version"),
        UniqueConstraint("change_id", name="uq_biz_index_library_version_change_id"),
        {"comment": "指标库版本表"},
    )

    index_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_index_library.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="指标ID",
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, comment="版本号")
    change_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_index_change.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="来源审批单ID",
    )
    change_type: Mapped[str] = mapped_column(String(20), nullable=False, default="create", comment="变更类型（create/update/delete）")
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, comment="版本快照（含名称/类型/属性/推荐应用组织/取数源等）")
    before_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None, nullable=True, comment="上一版本快照（V1 为空）")
    diff: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None, nullable=True, comment="变更差异（新增/修改/删除字段）")
    change_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="变更原因")
    operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="落地操作人ID（审批通过人）",
    )
    operator_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="落地操作人姓名快照")
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="版本生效时间")


class IndexChangeModel(ModelMixin, UserMixin):
    """指标变更审批单（新增 / 修改 / 删除 / 待确认指标收录）。

    状态机：
    - `pending`：待确认指标库候选，尚未提交审批（仅 `is_pending_inclusion=True`）
    - `pending_ops` / `pending_emt` / `pending_coo`：三轮审批中
    - `approved` / `rejected`：终态

    `is_pending_inclusion=True` 的行即旧 `pending_index_library` 的语义载体：
    候选期 `pending`，提交后转审批态，通过后写 `index_id` 并落指标库。
    """

    __tablename__: str = "biz_index_change"
    __table_args__ = (
        UniqueConstraint("applicant_id", "request_id", name="uq_biz_index_change_applicant_request"),
        # P2.5 待办中心：按「状态 + 当前轮次」取待审批变更单
        Index("ix_biz_index_change_todo", "status", "current_round"),
        {"comment": "指标变更审批表"},
    )

    change_no: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True, comment="申请编号（提交时按全局流水分配）")
    name_norm: Mapped[str | None] = mapped_column(String(500), default=None, nullable=True, index=True, comment="指标名称归一值（查重用）")
    request_id: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="客户端幂等键（同一申请人重复提交返回原申请）")
    change_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True, comment="变更类型（create/update/delete）")
    index_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_index_library.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="指标ID（新增申请与候选为空）",
    )
    index_name: Mapped[str | None] = mapped_column(String(500), default=None, nullable=True, index=True, comment="指标名称快照")
    before_data: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="变更前数据（JSONB）")
    after_data: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="变更后数据（JSONB）")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending", index=True, comment="审批状态")
    base_version: Mapped[int | None] = mapped_column(
        Integer,
        default=None,
        nullable=True,
        comment="申请基准版本（更新/废弃时记录指标当前版本）",
    )
    period_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="考核周期ID（发起时当前周期，用于数据范围）",
    )
    responsible_dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="申请责任部门ID（审批责任部门，不等于取数源/推荐应用组织）",
    )
    responsible_dept_name: Mapped[str | None] = mapped_column(String(200), default=None, nullable=True, comment="申请责任部门名称快照")
    index_creator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="指标创建人ID（候选收录保留原始创建人，区别于申请人）",
    )
    index_creator_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="指标创建人姓名快照")
    applicant_identity: Mapped[dict[str, Any] | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="发起时实际生效身份快照（身份类型/职责/部门/周期）"
    )
    request_fingerprint: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="请求内容指纹（同一幂等键不可用于不同内容）"
    )
    duplicate_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="同名指标是否已明确确认继续新增")
    duplicate_matches: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, default=None, nullable=True, comment="确认继续新增时的同名指标快照")
    current_round: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="当前审批轮次")
    total_rounds: Mapped[int] = mapped_column(Integer, nullable=False, default=3, comment="总审批轮次（变更 3 轮 / 收录 1 轮）")
    submit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="提交次数（驳回后重新提交递增）")
    approval_history: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, default=list, nullable=True, comment="完整操作/审批历史（每次提交、通过、驳回）")
    is_pending_inclusion: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True, comment="是否待确认指标收录（替代旧 pending_index_library 表）")

    ops_approver_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="总裁办运营审批人ID",
    )
    ops_approver_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="总裁办运营审批人姓名快照")
    ops_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="总裁办运营审批时间")
    ops_reject_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="总裁办运营驳回原因")

    emt_approver_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="EMT审批人ID",
    )
    emt_approver_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="EMT审批人姓名快照")
    emt_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="EMT审批时间")
    emt_reject_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="EMT驳回原因")

    coo_approver_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="COO审批人ID",
    )
    coo_approver_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="COO审批人姓名快照")
    coo_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="COO审批时间")
    coo_reject_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="COO驳回原因")

    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="申请提交时间")
    applicant_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="申请人ID",
    )
    applicant_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="申请人姓名快照")
    applicant_dept_name: Mapped[str | None] = mapped_column(String(200), default=None, nullable=True, comment="申请人部门快照")
    applicant_role_names: Mapped[list[str] | None] = mapped_column(JSONType, default=list, nullable=True, comment="申请人发起时的业务角色快照")
