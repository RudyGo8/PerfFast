"""绩效业务 · 经营合约模型。

旧系统把目标存在 `contracts.targets_detail` JSONB 里，关系表 `targets` 已断链
（两行 `contract_id` 全部指向不存在的合约，见迁移方案 §7.4 #1）。新系统拆四张表：

- `biz_contract`：合约主体与状态机（审批 7 态 + 签约 4 态，两套状态相互独立）；
- `biz_contract_target`：目标行，由 JSONB 解析重建，来源 `source` 决定前端锁定矩阵；
- `biz_contract_approval`：审批/签约流水（提交、重提、4 级审批、双签）；
- `biz_contract_version`：签约冻结的不可变快照（V1），后续合约调整追加 V2+。

版本模型对齐 Frappe `Version`（追加不可变的历史记录）与 OpenMetadata `EntityHistory`
（版本号 + 变更说明）：快照是签约时刻的完整镜像，历史合约与自评只读快照，不回头
关联可变的指标库/战略数据（方案 §4.10.3）。目标行 `uuid` 是跨模块稳定引用键，
保存/驳回/重提/签约都不换行，冻结快照同时保留 `id` 与 `uuid` 供下游对账。

合约与目标用 `ModelMixin.uuid` 承担迁移键：迁移脚本把旧 `contracts.id` / `targets_detail[].id`
原样写入，重复执行按 uuid 幂等 upsert；业务接口对外只用 int 主键。
"""

from datetime import datetime
from decimal import Decimal

from app.config.setting import settings
from app.core.base_model import JSONType, ModelMixin, UserMixin
from app.utils.common_util import SqlalchemyUtil
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column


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
    version_no: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="当前冻结版本号（0=未冻结）",
    )
    reject_reason: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="最近一次驳回原因"
    )

    # 四方并行编制：财务/人力BP/战略管理各自「提交给乙方部门负责人」的完成标记，
    # 只表示该部分编制完成，不推进审批状态；本人再次保存草稿即自动撤回标记。
    strategy_ready: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=SqlalchemyUtil.get_boolean_server_default(
            settings.DATABASE_TYPE, False
        ),
        comment="战略指标已核验提交",
    )
    finance_ready: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=SqlalchemyUtil.get_boolean_server_default(
            settings.DATABASE_TYPE, False
        ),
        comment="财务指标已编制提交",
    )
    hrbp_ready: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=SqlalchemyUtil.get_boolean_server_default(
            settings.DATABASE_TYPE, False
        ),
        comment="团队管理指标已编制提交",
    )

    # 1209 评审：签约归档后由总裁办运营/管理员在合约总表「发起考核」，
    # 解锁该部门本周期的 P7.1 完成情况录入，并向自评人（乙方）发送提醒。
    evaluation_launched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
        nullable=True,
        comment="发起考核时间（空=未发起）",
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
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
        nullable=True,
        index=True,
        comment="归档时间（归档后只读）",
    )
    archive_reason: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="归档原因"
    )


class ContractTargetModel(ModelMixin, UserMixin):
    """合约目标行（旧 `targets_detail` JSONB 的一行）。"""

    __tablename__: str = "biz_contract_target"
    __table_args__ = (
        UniqueConstraint("contract_id", "seq", name="uq_biz_contract_target_seq"),
        # 战略承接自动带入的幂等键：同一合约同一二级策略只能有一行，并发保存也不会重复导入
        Index(
            "uq_biz_contract_target_strategy",
            "contract_id",
            "strategy_level2_id",
            unique=True,
            postgresql_where=text("source = 'strategy' AND NOT is_deleted"),
            sqlite_where=text("source = 'strategy' AND NOT is_deleted"),
        ),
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
    # 1207 评审：属性决定是否占权重；底限型/红黑榜权重固定为 0（页面显示「不占权重」）。
    attribute: Mapped[str] = mapped_column(
        String(20),
        default="权重指标",
        server_default="权重指标",
        nullable=False,
        index=True,
        comment="指标属性（权重指标/底限型指标/红黑榜）",
    )
    data_source_dept: Mapped[str | None] = mapped_column(
        String(200), default=None, nullable=True, comment="取数源（一级部门名称快照）"
    )
    measure_dimension: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="定义与公式"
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
    __table_args__ = (
        # 详情时间轴按 (contract_id, operated_time) 排序，避免全表排序
        Index("ix_biz_contract_approval_timeline", "contract_id", "operated_time"),
        {"comment": "目标制定流水表"},
    )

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
    # 逐条意见的节点快照：四列意见只保留最新值，驳回重提后会被同列覆盖；
    # 审批流水按节点追加一份写入值，历史轮次的逐条意见仍可追溯（对齐 Flowable Comment 的追加语义）。
    opinions: Mapped[list | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="本节点逐条审批意见快照"
    )
    target_diffs: Mapped[list | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="审批期在线改字段/删指标留痕"
    )
    operated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, comment="操作时间"
    )


class ContractVersionModel(ModelMixin, UserMixin):
    """经营合约冻结版本（签约时写入 V1，合约调整审批通过后追加 V2+）。

    对齐 Frappe `Version` 与 OpenMetadata `EntityHistory`：历史版本只追加、不修改，
    `snapshot` 是完整合约镜像（主体 + 目标 + 意见 + 合计），下游（自评/评分/审计）
    只读快照，不回头关联可变的指标库与战略数据。`contract.version_no` 指向当前版本。
    """

    __tablename__: str = "biz_contract_version"
    __table_args__ = (
        UniqueConstraint("contract_id", "version_no", name="uq_biz_contract_version"),
        Index("ix_biz_contract_version_contract", "contract_id", "created_time"),
        {"comment": "经营合约版本表"},
    )

    contract_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_contract.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="合约ID",
    )
    version_no: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="版本号（从 1 递增）"
    )
    version_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="signed",
        comment="版本类型（signed/amended）",
    )
    snapshot_origin: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="signing",
        server_default="signing",
        comment="快照来源（signing=真实签约时写入；backfill=历史重建）",
    )
    reason: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="版本原因（签约/调整说明）"
    )
    operator_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="操作人姓名快照"
    )
    snapshot: Mapped[dict] = mapped_column(
        JSONType, nullable=False, comment="合约完整快照"
    )


class ContractTrackingModel(ModelMixin, UserMixin):
    """合约指标季度监控（设计 §4.5 第二条线）。

    被考核人对已签约指标按季度记录计划、实际进展与完成率；记录只追加：
    `revisions` 保存每次填报的快照，主行只承载最新值。季度结束后标记 `locked`，
    服务层拒绝继续改写（历史仍可读），与战略季度监控的「只追加、锁定」口径一致。
    """

    __tablename__: str = "biz_contract_tracking"
    __table_args__ = (
        UniqueConstraint(
            "contract_target_id",
            "quarter",
            name="uq_biz_contract_tracking_target_quarter",
        ),
        Index(
            "ix_biz_contract_tracking_period_dept", "period_id", "dept_id", "quarter"
        ),
        {"comment": "合约指标季度监控表"},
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
    contract_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_contract.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="合约ID（只读快照来源）",
    )
    contract_target_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_contract_target.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="合约指标明细ID（稳定定位键）",
    )
    index_name: Mapped[str] = mapped_column(
        String(500), nullable=False, default="", comment="指标名称快照"
    )
    quarter: Mapped[str] = mapped_column(
        String(10), nullable=False, index=True, comment="季度编码（如 2026Q3）"
    )
    # SQLite 反射把空串默认值渲染为 `''`；用 text("''") 保持 metadata 与自举库一致。
    plan_content: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=text("''"), comment="季度计划"
    )
    actual_progress: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=text("''"), comment="实际进展"
    )
    completion_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), default=None, nullable=True, comment="完成率（0-100）"
    )
    revisions: Mapped[list | None] = mapped_column(
        JSON, default=list, nullable=True, comment="历史填报快照（只追加）"
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
        comment="状态（draft/submitted/locked）",
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="最近提交时间"
    )
    locked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
        nullable=True,
        comment="锁定时间（季度结束后只读）",
    )
