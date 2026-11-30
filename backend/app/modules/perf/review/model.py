"""绩效业务 · 经营合约评价域模型。

边界约定：
- 评价记录**不建**到 `biz_contract_target` 的外键：合约模块与评价模块并行开发，且妙搭本身就是
  把指标名称/权重/得分快照冗余进评价记录（`score_reviews.indicator_details`）。
  因此本域按 `dept_id + period_id + index_name` 定位指标，合约目标调整不会改写已发生的评价。
- 分数列统一 `Numeric`，禁止 float 累加（方案 §7.6）。
- 0-100 分与 1.0~1.15 系数**分精度**：得分 `Numeric(8,2)`，拉平/加速/封顶/最终系数 `Numeric(8,4)`。
- `biz_perf_summary` 与评价同域：它是评价链路的终点，口径见方案 §7.7。
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class SelfEvalModel(ModelMixin, UserMixin):
    """指标自评（一行一个指标）。

    旧表 `self_evaluations` 以 `target_id` 关联合约目标，但 `targets` 表在旧库已断链（方案 §7.4）。
    新表把指标快照直接落库：`index_name` / `index_category` / `annual_target` / `weight`。
    `legacy_target_uuid` 仅保留旧主键做迁移追溯，不参与业务查询。
    G7 结论：旧自评页的「单项得分 / 加权得分 / 封顶分」三列在后端与 `targets` 表中均无字段，
    前端不渲染这三列；本表也不再造字段。自评阶段只记录 7 档进度与文字说明。
    """

    __tablename__: str = "biz_self_eval"
    __table_args__ = (
        UniqueConstraint("period_id", "dept_id", "index_name", name="uq_biz_self_eval_period_dept_index"),
        {"comment": "指标自评表"},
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
    index_name: Mapped[str] = mapped_column(String(500), nullable=False, index=True, comment="指标名称快照")
    index_category: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="指标类别快照")
    annual_target: Mapped[str] = mapped_column(String(500), nullable=False, default="", comment="年度目标值快照")
    weight: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="权重（百分数 0-100）")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="指标排序")
    progress_grade: Mapped[str] = mapped_column(String(30), nullable=False, default="not_started", index=True, comment="进度评价 7 档")
    self_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="进度档位换算分（0/15/40/65/85/100/110）")
    completion_description: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="完成情况说明")
    supporting_materials: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="支撑材料")
    next_quarter_plan: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="下季度改进计划")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", index=True, comment="状态（draft/submitted/reviewing/rejected/approved/finalized）")
    reject_reason: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="驳回原因")
    submit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="提交次数")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="提交时间")
    legacy_target_uuid: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, index=True, comment="旧库 target_id（仅追溯）")


class CrossReviewModel(ModelMixin, UserMixin):
    """跨部门互评。

    旧表一条记录 = 一个评价人对一个部门（`template_id` 实为部门 ID）的一套四维等级。
    新表把被评部门显式化为 `dept_id`；旧模板 `tpl_process_it` 无法匹配考核部门时 `dept_id` 为空，
    仅保留 `template_name` 快照，不伪造部门。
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
        comment="维度评分快照 [{dimensionId, dimensionName, grade}]",
    )
    comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="整体评价备注")
    legacy_uuid: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, unique=True, comment="旧库主键（仅追溯）")


class ScoreReviewModel(ModelMixin, UserMixin):
    """得分评审（EMT → COO 两级）。

    `indicator_details` 保留 JSONB：每项含名称/类型/权重/基础分/细项校正/原因，是评价时点的快照集合，
    拆表不会带来查询收益（详情整取整存），反而增加一次 JOIN。
    四类总体调整（EMT/团队/AI/CEO）由 JSONB 对扁平化为 value + reason 两列，避免 `{value,reason}` 空壳。
    """

    __tablename__: str = "biz_score_review"
    __table_args__ = (
        UniqueConstraint("period_id", "dept_id", name="uq_biz_score_review_period_dept"),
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
    final_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="最终得分（0-100 分口径）")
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
    judge_scores: Mapped[list | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="评委打分 [{judgeId,judgeName,score1,score2,score3,comment}]",
    )
    goal_trimmed_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="目标达成去极值分")
    team_trimmed_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="团队建设去极值分")
    ai_trimmed_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="AI 建设去极值分")
    final_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="综合得分（三维度等权）")
    overall_comment: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="总体评价")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", index=True, comment="状态（draft/submitted）")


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
    contract_final_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="经营合约初评最终分（0-100）")
    goal_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="目标达成得分（0-100）")
    team_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="团队建设得分（0-100）")
    ai_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="AI 建设得分（0-100）")
    comprehensive_score: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="综合得分（0-100）")
    performance_leveling: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=1, comment="绩效拉平系数（1.0~1.03）")
    accelerated_score: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0, comment="绩效加速后系数")
    emt_adjust: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="EMT 校准加减分")
    team_adjust: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="团队建设加减分")
    ai_adjust: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="AI 建设加减分")
    coo_capped_score: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0, comment="COO 校准封顶后系数（1.0~1.15）")
    ceo_adjust: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=0, comment="CEO 加减分")
    final_score: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=0, comment="最终组织绩效系数（1.0~1.15）")
    pbc_grade: Mapped[str | None] = mapped_column(String(2), default=None, nullable=True, index=True, comment="PBC 分档（A/B+/B/C）")
    rank: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="组内排名")
    adjustment_records: Mapped[dict | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="四组调整值与原因快照 {emtAdjust,teamAdjust,aiAdjust,ceoAdjust,specialNote}",
    )
    special_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="特殊说明")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="calculating", index=True, comment="状态（calculating/calibrated/archived）")
