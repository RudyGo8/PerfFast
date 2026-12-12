"""绩效业务 · 经营合约评价域模型。

边界约定：
- 评价记录**不建**到 `biz_contract_target` 的外键：合约模块与评价模块并行开发，且妙搭本身就是
  把指标名称/权重/得分快照冗余进评价记录（`score_reviews.indicator_details`）。
  因此本域按 `dept_id + period_id + index_name` 定位指标，合约目标调整不会改写已发生的评价。
- 分数列统一 `Numeric`，禁止 float 累加（方案 §7.6）。
- 0-100 分与 1.0~1.15 系数**分精度**：得分 `Numeric(8,2)`，拉平/加速/封顶/最终系数 `Numeric(8,4)`。
- `biz_perf_summary` 与评价同域：它是评价链路的终点，口径见方案 §7.7。
- 每个指标只保留一份可编辑自评行：实际完成值/完成说明/附件是**评价过程数据**；初审与校准分数
  仍以 `biz_score_review.indicator_details` 为唯一事实来源，自评行只做只读回显，避免第二事实来源。
- 对外输出由 `/perf/review/result` 的 `contract-evaluation/v1` 契约冻结，P8 不再直接读本域表。
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.config.setting import settings
from app.core.base_model import JSONType, ModelMixin, UserMixin
from app.utils.common_util import SqlalchemyUtil


class SelfEvalModel(ModelMixin, UserMixin):
    """指标自评（一行一个指标）。

    旧表 `self_evaluations` 以 `target_id` 关联合约目标，但 `targets` 表在旧库已断链（方案 §7.4）。
    新表把指标快照直接落库：`index_name` / `index_category` / `annual_target` / `weight`。
    `legacy_target_uuid` 仅保留旧主键做迁移追溯，不参与业务查询。

    定位键是 `contract_target_id`（合约指标明细的稳定 ID），不是指标名称：同一部门同期
    可以存在同名指标（如多条「项目综合评价」），按名称定位会串行。跨模块不建外键（合约模块
    与评价模块并行开发，合约重签也不应级联删除已发生的评价），但 ID 必须原样复用。
    合约目标被删除时该列为空，历史行为只按名称快照展示，不再参与新增评价。
    """

    __tablename__: str = "biz_self_eval"
    __table_args__ = (
        UniqueConstraint("period_id", "dept_id", "contract_target_id", name="uq_biz_self_eval_period_dept_target"),
        {"comment": "指标自评表"},
    )

    contract_target_id: Mapped[int | None] = mapped_column(
        Integer,
        default=None,
        nullable=True,
        index=True,
        comment="合约指标明细ID（稳定定位键，跨模块不建外键）",
    )
    # 指标库 UUID 随签约快照落到评价行：P6 证据包按 UUID 精确匹配，指标改名/停用后仍能对账。
    index_library_uuid: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="指标库条目UUID快照（P6 证据匹配键）"
    )
    cap_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), default=None, nullable=True, comment="赋分上限快照")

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
    dept_name: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="部门名称快照")
    index_name: Mapped[str] = mapped_column(String(500), nullable=False, index=True, comment="指标名称快照")
    index_category: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="指标类别快照")
    annual_target: Mapped[str] = mapped_column(String(500), nullable=False, default="", comment="年度目标值快照")
    weight: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="权重（百分数 0-100）")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="指标排序")
    progress_grade: Mapped[str] = mapped_column(String(30), nullable=False, default="not_started", index=True, comment="进度评价 7 档")
    self_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="进度档位换算分（0/15/40/65/85/100/110）")
    actual_value: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="实际完成值（文本，保留单位/区间/多行口径）")
    completion_description: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="完成情况说明")
    # 支撑材料保留旧文本列做历史兼容；附件引用走 JSONB，结构与数据合集一致（文件由统一存储上传）。
    supporting_materials: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="支撑材料")
    attachments: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True, comment="自评附件引用列表")
    next_quarter_plan: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="下季度改进计划")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", index=True, comment="状态（draft/submitted/reviewing/rejected/approved/finalized）")
    reject_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="驳回原因")
    submit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="提交次数")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="提交时间")
    legacy_target_uuid: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, index=True, comment="旧库 target_id（仅追溯）")


class SelfEvalRecordModel(ModelMixin, UserMixin):
    """自评主记录（一个部门 × 一个周期一行）。

    1210 评审口径：三方并行填报（财务 / 人力BP / 被考核人或辅助编辑者），
    主记录承载整体状态与三方的「上传」完成标记；指标明细仍落 `biz_self_eval`，
    避免把每行状态与上传标记重复存一份。
    """

    __tablename__: str = "biz_self_eval_record"
    __table_args__ = (
        UniqueConstraint("period_id", "dept_id", name="uq_biz_self_eval_record_period_dept"),
        {"comment": "自评主记录表（三方进度与状态）"},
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
    contract_id: Mapped[int | None] = mapped_column(
        Integer, default=None, nullable=True, index=True, comment="合约ID（发起考核时点，不建跨模块外键）"
    )
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="locked",
        index=True,
        comment="整体状态（locked/self_evaluating/submitted/rejected/archived）",
    )
    finance_uploaded: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=SqlalchemyUtil.get_boolean_server_default(settings.DATABASE_TYPE, False),
        comment="财务指标已上传",
    )
    hrbp_uploaded: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=SqlalchemyUtil.get_boolean_server_default(settings.DATABASE_TYPE, False),
        comment="团队管理指标已上传",
    )
    assistant_uploaded: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=SqlalchemyUtil.get_boolean_server_default(settings.DATABASE_TYPE, False),
        comment="辅助编辑者已上传业务/战略指标",
    )
    submitted_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="提交人ID（被考核人/乙方）",
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="提交初审时间"
    )
    reject_reason: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="初审驳回原因"
    )


class CrossReviewModel(ModelMixin, UserMixin):
    """跨部门互评：评价部门负责人对被评部门的一套维度评分（百分制）。

    `rater_dept_id` 是互评关系矩阵里的评价部门（行），`dept_id` 是被评部门（列）；
    同一评价人对同一被评部门同一周期只能提交一次。
    旧表一条记录 = 一个评价人对一个部门（`template_id` 实为部门 ID）的一套四维等级；
    旧模板 `tpl_process_it` 无法匹配考核部门时 `dept_id` 为空，仅保留 `template_name` 快照。
    历史等级记录没有百分制得分，不计入综合得分。
    """

    __tablename__: str = "biz_cross_review"
    __table_args__ = (
        UniqueConstraint("period_id", "reviewer_id", "dept_id", name="uq_biz_cross_review_period_reviewer_dept"),
        {"comment": "跨部门互评表"},
    )

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="被评部门ID（旧模板无法匹配时为空）",
    )
    dept_name: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="被评部门名称快照")
    rater_dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="评价部门ID（历史记录为空）",
    )
    rater_dept_name: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="评价部门名称快照")
    template_name: Mapped[str | None] = mapped_column(String(200), default=None, nullable=True, comment="旧模板名称快照")
    reviewer_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="评价人ID（旧测试账号未迁移时为空）",
    )
    reviewer_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="评价人姓名快照")
    dimension_scores: Mapped[list | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="维度评分快照 [{dimensionId, dimensionName, score}]；历史记录为 grade",
    )
    comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="整体评价备注")
    legacy_uuid: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, unique=True, comment="旧库主键（仅追溯）")


class CrossReviewConfigModel(ModelMixin, UserMixin):
    """跨部门互评配置（按周期一条，仅系统管理员可读写）。

    未保存过即视为该周期未开启；开启后互评关系矩阵里的评价部门才会收到任务。
    """

    __tablename__: str = "biz_cross_review_config"
    __table_args__ = (
        UniqueConstraint("period_id", name="uq_biz_cross_review_config_period"),
        {"comment": "跨部门互评配置表"},
    )

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="本期是否开启互评")
    peer_weight: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="计入组织绩效汇总权重（%），关闭时固定为 0")
    anonymous: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="匿名评议保护")
    trim_extremes: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="去极值均分算法")
    dimensions: Mapped[list | None] = mapped_column(
        JSONType, default=list, nullable=True, comment="评分维度模板 [{code,name,description,weight}]"
    )
    matrix: Mapped[list | None] = mapped_column(
        JSONType, default=list, nullable=True, comment="互评关系矩阵 [{rater_id,target_ids}]"
    )


class ScoreReviewModel(ModelMixin, UserMixin):
    """得分评审（EMT → COO 两级）。

    `indicator_details` 保留 JSONB：每项含名称/类型/权重/基础分/细项校正/原因，是评价时点的快照集合，
    拆表不会带来查询收益（详情整取整存），反而增加一次 JOIN。
    四类总体调整（EMT/团队/AI/CEO）由 JSONB 对扁平化为 value + reason 两列，避免 `{value,reason}` 空壳。
    """

    __tablename__: str = "biz_score_review"
    __table_args__ = (
        UniqueConstraint("period_id", "dept_id", name="uq_biz_score_review_period_dept"),
        # P2.5 待办中心：按「状态 + 周期/部门」取 EMT/COO 待评审
        Index("ix_biz_score_review_todo", "status", "period_id", "dept_id"),
        {"comment": "得分评审表"},
    )

    self_eval_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_self_eval.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="来源自评记录ID（旧数据指向首个自评项）",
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
    dept_name: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="部门名称快照")
    emt_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), default=None, nullable=True, comment="EMT 阶段得分")
    emt_comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="EMT 评语")
    emt_reviewer_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="EMT 评审人ID",
    )
    emt_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="EMT 评审时间")
    coo_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), default=None, nullable=True, comment="COO 阶段得分")
    coo_comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="COO 评语")
    coo_reviewer_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="COO 评审人ID",
    )
    coo_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="COO 评审时间")
    total_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="总分（Σ 加权得分，权重按 100 归一）")
    no_team_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="不含团队管理指标得分（剔除后同比还原权重）")
    final_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="初审最终得分（0-100 分口径）")
    # 1210 评审：初审（运营）与校准（分管 EMT）是两段独立状态；旧 status/review_stage 继续供
    # 待办、P8 汇总与历史数据使用，新页面只读写 audit_status / calibration_*。
    audit_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
        comment="初审状态（pending/audit_passed_pending_submit/submitted_calibration/rejected）",
    )
    auditor_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="初审人ID",
    )
    audited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="初审完成时间")
    audit_comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="总初审意见")
    pushed_to_calibration_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="提交校准时间"
    )
    calibration_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending_calibration",
        server_default="pending_calibration",
        index=True,
        comment="校准状态（pending_calibration/calibrated）",
    )
    calibration_delta: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2), default=None, nullable=True, comment="校准调分值（必填，维持原分填 0）"
    )
    calibration_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="校准说明（选填）")
    calibrated_score: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2), default=None, nullable=True, comment="校准后总分（初评得分 + 校准调分值）"
    )
    calibrated_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="校准人ID",
    )
    calibrated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="校准时间")
    adjustment_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="驳回原因")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending_emt", index=True, comment="状态（pending_emt/pending_coo/finalized/rejected）")
    review_stage: Mapped[str] = mapped_column(String(20), nullable=False, default="emt", index=True, comment="当前阶段（emt/coo/finalized）")
    emt_adjust_value: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="EMT 总体调整值")
    emt_adjust_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="EMT 调整原因")
    team_adjust_value: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="团队建设调整值")
    team_adjust_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="团队建设调整原因")
    ai_adjust_value: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="AI 建设调整值")
    ai_adjust_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="AI 建设调整原因")
    ceo_adjust_value: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="CEO 调整值")
    ceo_adjust_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="CEO 调整原因")
    indicator_details: Mapped[list | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="指标明细快照 [{name,type,weight,baseScore,adjustScore,adjustReason}]",
    )


class PresentationScoreModel(ModelMixin, UserMixin):
    """述职打分（3 维度 × N 评委，去极值后综合）。

    去极值口径逐字复刻妙搭 `trimmedAverage`：≤2 位评委取算术平均；≥3 位去掉一个最高分和
    一个最低分后取平均。三个维度等权 1/3 求综合分（原系统简化口径，Q2 待业务确认）。
    """

    __tablename__: str = "biz_presentation_score"
    __table_args__ = (
        UniqueConstraint("period_id", "dept_id", name="uq_biz_presentation_score_period_dept"),
        {"comment": "述职打分表"},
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
    dept_name: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="部门名称快照")
    presenter_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="述职人ID",
    )
    presenter_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="述职人姓名快照")
    org_type: Mapped[str] = mapped_column(String(50), nullable=False, default="", comment="组织类型快照")
    contract_org_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, index=True, comment="签约组织ID")
    contract_org_name: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="签约组织名称快照")
    judge_scores: Mapped[list | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="评委打分 [{judgeId,judgeName,score1,score2,score3,comment}]",
    )
    goal_raw_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="目标达成分（原始）")
    team_raw_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="组织与团队建设分（原始）")
    ai_raw_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="AI建设分（原始）")
    goal_trimmed_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="目标达成去极值分")
    team_trimmed_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="团队建设去极值分")
    ai_trimmed_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="AI 建设去极值分")
    overall_avg_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="整体平均分（三项去极值分等权）")
    final_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="综合得分（三维度等权，兼容旧字段）")
    remark: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="备注")
    overall_comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="总体评价")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="recorded", index=True, comment="状态（pending/recorded）")


class PerfSummaryModel(ModelMixin, UserMixin):
    """绩效汇总（粒度 `(period, dept)` 一行）。

    两套尺度并存（方案 §7.7）：
    - 0-100 分：`contract_final_score` / `goal_score` / `team_score` / `ai_score` / `comprehensive_score`
    - 系数：`performance_leveling` 1.0~1.03、`accelerated_score` / `coo_capped_score` / `final_score` 1.0~1.15
    因此得分列 `Numeric(8,2)`、系数列 `Numeric(8,4)`，**不得共用精度**。
    `rank` / `pbc_grade` 由服务层按分档规则重算，不信任导入快照。
    """

    __tablename__: str = "biz_perf_summary"
    __table_args__ = (
        UniqueConstraint("period_id", "dept_id", name="uq_biz_perf_summary_period_dept"),
        # 汇总页按周期 + 组织类型 + 状态筛选，统计与校验同条件复用该索引
        Index("ix_biz_perf_summary_period_org", "period_id", "org_type", "status"),
        {"comment": "绩效汇总表"},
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
    dept_name: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="部门名称快照")
    head_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="被考核人ID",
    )
    head_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="被考核人姓名快照")
    org_type: Mapped[str] = mapped_column(String(50), nullable=False, default="", index=True, comment="组织类型（PBC 分组依据）")
    org_score_range: Mapped[str] = mapped_column(String(20), nullable=False, default="", comment="组织绩效赋分区间快照（如 0.8-1.3）")
    emt_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="分管EMT姓名快照")
    # 稳定关联：重算时把「本次计算用了哪份合约、哪次评价结果」固化下来。
    # 不建跨模块外键：合约调整/重签、评价重跑都不应级联改写已核定的汇总结果。
    contract_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, index=True, comment="合约ID（计算时点）")
    contract_uuid: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="合约UUID快照")
    score_review_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="得分评审ID（计算时点）")
    presentation_score_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="述职打分ID（计算时点）")
    evaluation_snapshot: Mapped[dict | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="评价结果输出契约快照（P7 输出：评审/述职/指标明细）",
    )
    contract_final_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="经营合约初评最终分（0-100）")
    contract_score_note: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="经营合约得分权重还原备注")
    initial_rank: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="初评排序（全周期按初评最终分）")
    no_team_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="去掉团队管理指标后的得分")
    no_team_rank: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="去掉团队指标排序")
    goal_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="目标达成得分（0-100）")
    team_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="团队建设得分（0-100）")
    ai_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="AI 建设得分（0-100）")
    comprehensive_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="综合得分（0-100）")
    overall_avg_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="述职整体平均分")
    performance_leveling: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="绩效拉平系数（口径待业务确认，未配置规则时为空）")
    accelerated_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="①绩效加速后系数")
    emt_adjust: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="②EMT 校准加减分")
    team_adjust: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="③团队建设加减分")
    ai_adjust: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="④AI 建设加减分")
    emt_calibrated_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="②EMT 校准分数（系数口径）")
    coo_total_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="COO 校准分值（=①+②+③+④）")
    coo_final_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), default=None, nullable=True, comment="COO 校准绩效最终得分（含团队+AI红黑榜）")
    coo_final_adjusted: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="COO 校准最终得分（含 AI 红黑榜调整）")
    coo_capped_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="COO 校准封顶后系数")
    coo_capped: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=SqlalchemyUtil.get_boolean_server_default(settings.DATABASE_TYPE, False),
        comment="COO 校准分值是否触发赋分区间封顶/保底",
    )
    org_calibrated_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="组织绩效（经营体单独校准）")
    org_direct_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="组织绩效（直接结果）")
    ceo_adjust: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="⑤CEO 加减分")
    final_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), default=None, nullable=True, comment="最终组织绩效得分（系数口径）")
    pbc_grade: Mapped[str | None] = mapped_column(String(2), default=None, nullable=True, index=True, comment="PBC 结果（A/B+/B/C）")
    pbc_proposed: Mapped[str | None] = mapped_column(String(2), default=None, nullable=True, comment="PBC 结果（拟定，COO 可调）")
    pbc_adjust: Mapped[str | None] = mapped_column(String(2), default=None, nullable=True, comment="PBC 调整（CEO 可调档）")
    coo_sign_comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="COO 签批意见")
    ceo_sign_comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="CEO 签批意见")
    rank: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="组内排名")
    goal_rank: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="目标达成排序")
    team_rank: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="组织与团队建设排序")
    ai_rank: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="AI 建设排序")
    overall_avg_rank: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="整体平均分排序")
    coo_reviewer_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"), default=None, nullable=True, comment="COO 核定人ID"
    )
    coo_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="COO 核定时间")
    ceo_reviewer_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"), default=None, nullable=True, comment="CEO 核定人ID"
    )
    ceo_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="CEO 核定时间")
    adjustment_records: Mapped[dict | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="四组调整值与原因快照 {emtAdjust,teamAdjust,aiAdjust,ceoAdjust,specialNote}",
    )
    special_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="特殊校准说明")
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="calculating",
        index=True,
        comment="状态（not_evaluated/pending_evaluation/calculating/coo_reviewed/ceo_reviewed/calibrated/archived）",
    )
    snapshot_version: Mapped[int | None] = mapped_column(
        Integer, default=None, nullable=True, comment="最近一次冻结快照版本（biz_perf_summary_snapshot.version）"
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="归档时间（归档后只读，管理员亦不可改）"
    )


class PerfSummaryRuleModel(ModelMixin, UserMixin):
    """绩效汇总计算规则（按周期配置；`period_id` 为空表示全局默认规则）。

    业务口径现状（总体架构 §14 Q12/Q13）：绩效拉平、加速系数、封顶值、PBC 分档比例
    均无正式文档公式，只有 H1 历史结果，且历史结果之间存在无法用单一公式解释的差异。
    因此这些口径**不写死在代码里**：由本表按周期配置，未配置时汇总重算只落原始得分并标记
    「待配置」，不臆造系数。权重为 `comprehensive = Σ(权重 × 得分)` 的百分数权重。
    """

    __tablename__: str = "biz_perf_summary_rule"
    __table_args__ = (
        UniqueConstraint("period_id", name="uq_biz_perf_summary_rule_period"),
        {"comment": "绩效汇总计算规则表"},
    )

    period_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="考核周期ID（为空表示全局默认规则）",
    )
    contract_weight: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), default=None, nullable=True, comment="经营合约得分权重（%）")
    goal_weight: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), default=None, nullable=True, comment="述职-目标达成权重（%）")
    team_weight: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), default=None, nullable=True, comment="述职-组织与团队建设权重（%）")
    ai_weight: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), default=None, nullable=True, comment="述职-AI建设权重（%）")
    leveling_mode: Mapped[str] = mapped_column(
        String(30), nullable=False, default="manual", comment="拉平口径（manual:人工填写 / group_average_ratio:综合分÷组均值）"
    )
    acceleration_json: Mapped[dict | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="加速系数 {组织类型: 系数}"
    )
    cap_json: Mapped[dict | None] = mapped_column(JSONType, default=None, nullable=True, comment="封顶值 {组织类型: 系数上限}")
    pbc_json: Mapped[list | None] = mapped_column(
        JSONType, default=None, nullable=True, comment="PBC 分档 [{grade, ratio}]，ratio 为累计占比上界"
    )
    coo_final_mode: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="manual",
        comment="COO 绩效最终得分口径（manual:人工填写 / delta_from_contract:初评分+(COO分值-加速后)×100）",
    )
    remark: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="规则说明/待确认备注")
