"""绩效业务 · 经营合约模型。

旧系统把目标存在 `contracts.targets_detail` JSONB 里，关系表 `targets` 已断链
（两行 `contract_id` 全部指向不存在的合约，见迁移方案 §7.4 #1）。新系统拆三张表：

- `biz_contract`：合约主体与状态机（审批 7 态 + 签约 4 态，两套状态相互独立）；
- `biz_contract_target`：目标行，由 JSONB 解析重建，来源 `source` 决定前端锁定矩阵；
- `biz_contract_approval`：审批/签约流水（提交、重提、4 级审批、双签）。

合约与目标用 `ModelMixin.uuid` 承担迁移键：迁移脚本把旧 `contracts.id` / `targets_detail[].id`
原样写入，重复执行按 uuid 幂等 upsert；业务接口对外只用 int 主键。
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class ContractModel(ModelMixin, UserMixin):
    """经营合约（一个部门 × 一个考核周期一份）。"""

    __tablename__: str = "biz_contract"
    __table_args__ = (
        UniqueConstraint("dept_id", "period_id", name="uq_biz_contract_dept_period"),
        # P2.5 待办中心：审批/签约待办按「状态 + 周期/部门/签约人」过滤
        Index("ix_biz_contract_todo", "approval_status", "period_id", "dept_id"),
        Index("ix_biz_contract_sign_todo", "sign_status", "party_b_id", "party_a_id"),
        {"comment": "经营合约表"},
    )

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    dept_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核部门ID",
    )
    dept_name: Mapped[str] = mapped_column(
        String(200), nullable=False, default="", comment="部门名称快照"
    )
    dept_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="", comment="部门类型快照（PBC 分档依据）"
    )
    owner_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="部门负责人姓名快照（乙方）"
    )

    approval_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="draft", index=True, comment="审批状态"
    )
    sign_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unsigned", index=True, comment="签约状态"
    )
    submit_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="提交轮次（驳回重提 +1）"
    )
    reject_reason: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="最近一次驳回原因"
    )

    emt_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="分管EMT（甲方）ID",
    )
    emt_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="分管EMT姓名快照"
    )
    party_a_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="甲方ID",
    )
    party_a_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="甲方姓名快照"
    )
    party_b_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="乙方（部门负责人）ID",
    )
    party_b_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="乙方姓名快照"
    )

    submitted_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="最近一次提交时间"
    )
    party_b_signed_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="乙方签署时间"
    )
    party_a_signed_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="甲方签署时间"
    )
    signed_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="双方签署完成时间"
    )


class ContractTargetModel(ModelMixin, UserMixin):
    """合约目标行（旧 `targets_detail` JSONB 的一行）。"""

    __tablename__: str = "biz_contract_target"
    __table_args__ = (
        UniqueConstraint("contract_id", "seq", name="uq_biz_contract_target_seq"),
        {"comment": "经营合约目标表"},
    )

    contract_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_contract.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="合约ID",
    )
    seq: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="行序号"
    )
    # 来源决定前端「4 来源 × 7 字段」锁定矩阵，取值：strategy / library / ai / manual
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="manual", index=True, comment="目标来源"
    )
    strategy_name: Mapped[str | None] = mapped_column(
        String(200),
        default=None,
        nullable=True,
        comment="二级策略名称（全部来源可编辑）",
    )
    index_name: Mapped[str | None] = mapped_column(
        String(500), default=None, nullable=True, comment="指标名称"
    )
    index_type: Mapped[str | None] = mapped_column(
        String(50), default=None, nullable=True, comment="指标类型"
    )
    measure_dimension: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="衡量维度"
    )
    annual_target: Mapped[str | None] = mapped_column(
        String(200),
        default=None,
        nullable=True,
        comment="年度目标值（字符串，保留未填语义）",
    )
    # 权重/赋分上限用 Numeric 存储但输出为字符串：前端的「空字符串 = 未填」不能丢（看板 §6.3 陷阱 1）
    weight: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2), default=None, nullable=True, comment="权重（%）"
    )
    cap_score: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2), default=None, nullable=True, comment="赋分上限"
    )
    strategy_level2_id: Mapped[str | None] = mapped_column(
        String(64),
        default=None,
        nullable=True,
        comment="旧系统二级战略ID（战略模块上线后回填，暂不建外键）",
    )
    index_library_id: Mapped[str | None] = mapped_column(
        String(64),
        default=None,
        nullable=True,
        comment="指标库ID（指标库模块上线后回填，暂不建外键）",
    )
    # 指标库跨模块稳定引用 + 版本快照：库条目后续修改/停用不回头改写已引用行（方案 §10.2 冻结契约）。
    index_library_uuid: Mapped[str | None] = mapped_column(
        String(64),
        default=None,
        nullable=True,
        index=True,
        comment="指标库条目UUID（稳定引用）",
    )
    index_snapshot: Mapped[dict | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="指标库引用快照（名称/类型/定义/版本）",
    )
    # 四列审批意见：每个审批节点对「这一条」指标的评审意见，只由对应节点写入，
    # 目标制定页只读展示（需求「二次修改 4」「三次修改 2」）。原 `improvement_note`
    # 只承载初审意见，已并入 `review_opinion` 并由迁移删除，避免第二事实来源。
    review_opinion: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="初审意见"
    )
    emt_opinion: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="分管EMT意见"
    )
    coo_opinion: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="COO意见"
    )
    ceo_opinion: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="CEO意见"
    )


class ContractApprovalModel(ModelMixin, UserMixin):
    """合约审批/签约流水（时间轴数据源）。"""

    __tablename__: str = "biz_contract_approval"
    __table_args__ = ({"comment": "目标制定流水表"},)

    contract_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_contract.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="合约ID",
    )
    round: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, comment="审批轮次（从 1 开始）"
    )
    node: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="节点（submit/review/emt/coo/ceo/sign）"
    )
    action: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True,
        comment="动作（submit/resubmit/approve/reject/sign_b/sign_a）",
    )
    operator_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="操作人ID",
    )
    operator_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="操作人姓名快照"
    )
    comment: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="审批意见/驳回原因"
    )
    adjustments: Mapped[list | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="初审目标调整明细"
    )
    operated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, comment="操作时间"
    )
