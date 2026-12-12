"""绩效业务 · 数据需求（数据合集）模型。

旧表 `data_demands` 12 行的列取舍：
- `index_name` 与 `demand_content` 逐行相同（旧服务写入时 `indexName = demandContent`），合并为 `demand_content`；
- `data_value / data_source / provider_open_id / provider_name / dept_internal_note` 在旧库全为空，
  其中人字段已由 `owner_id` 承载、部门填报段已由 `update_note / attachments / data_links` 承载；
- `period` 文本改为 `period_id` 外键（周期是全局主数据，见 `perf/period/model.py`）；
- `provider_dept_id`（uuid）→ `sys_dept.id`，`owner_user_id`（open_id）→ `sys_user.id`，
  两者都保留姓名快照列用于历史留痕与人员删除后的展示。
- 三个 JSONB（`supporting_indexes / attachments / data_links`）旧库全为 `[]`，结构保留不依赖。

P6.1 起补充运营闭环字段：
- `data_source`：数据来源（旧库该列全为空，本次按需求重新启用）；
- `feedback*`：运营对填报结果的反馈/退回说明。承接部门内部备注（`dept_internal_note`）
  与运营反馈分开存放，口径参考 OpenProject Journal 的 internal/visible 区分：
  部门内部备注只给承接方看，运营反馈必须回流给承接方。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class DataDemandModel(ModelMixin, UserMixin):
    """数据需求（运营提出 → 承接部门填报）。"""

    __tablename__: str = "biz_data_demand"
    __table_args__ = (
        # 数据合集列表与进度都按「周期 + 状态」过滤；单列索引之外再补一个组合索引，
        # 避免周期内数据量增长后走两段位图扫描。
        Index("ix_biz_data_demand_period_status", "period_id", "status", "is_deleted"),
        {"comment": "数据需求（数据合集）表"},
    )

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    source_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="biz", index=True, comment="数据来源（biz 数据需求提报 / ops 上传数据 / dw 数仓数据对接）"
    )
    demand_content: Mapped[str] = mapped_column(Text, nullable=False, comment="数据需求内容（旧 index_name + demand_content）")
    demand_description: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="需求说明")
    category: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, index=True, comment="需求分类")
    data_source: Mapped[str | None] = mapped_column(String(200), default=None, nullable=True, comment="数据来源（系统/台账/手工统计等）")
    supporting_indexes: Mapped[list | None] = mapped_column(
        JSONType,
        default=list,
        nullable=True,
        comment="支撑指标引用 [{index_id, index_uuid, index_name, index_code}]（指标库稳定引用）",
    )
    provider_dept_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="承接部门ID",
    )
    provider_dept_name: Mapped[str | None] = mapped_column(String(200), default=None, nullable=True, comment="承接部门名称快照")
    applied_depts: Mapped[list | None] = mapped_column(
        JSONType,
        default=list,
        nullable=True,
        comment="涉及应用部门 [{dept_id, dept_name}]（旧表「涉及应用部门」多值列）",
    )
    owner_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        index=True,
        comment="承接负责人ID",
    )
    owner_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="承接负责人姓名快照")
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="填报截止时间")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="提交时间")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending_takeover", comment="状态（pending_takeover/updating/completed/overdue）"
    )
    remark: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="运营备注")
    feedback: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="运营反馈/退回说明")
    feedback_by_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sys_user.id", ondelete="SET NULL", onupdate="CASCADE"),
        default=None,
        nullable=True,
        comment="反馈人ID",
    )
    feedback_by_name: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, comment="反馈人姓名快照")
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="反馈时间")
    update_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="承接部门更新说明")
    attachments: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True, comment="附件引用列表")
    data_links: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True, comment="数据链接列表（label/url）")
    dept_internal_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="部门内部备注")


class DataDemandIndexModel(ModelMixin, UserMixin):
    """数据需求 ↔ 指标库（稳定关联）。

    JSON 列 `supporting_indexes` 继续保存展示快照（历史留痕不受指标库后续改名影响），
    本表只承担**查询与关联**：P7 按指标 UUID 取证据、列表按指标过滤都走这里。
    与 `biz_index_library.depts` + `biz_index_library_dept` 的既有做法一致。
    """

    __tablename__: str = "biz_data_demand_index"
    __table_args__ = (
        UniqueConstraint("demand_id", "index_id", name="uq_biz_data_demand_index"),
        {"comment": "数据需求支撑指标关联表"},
    )

    demand_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_data_demand.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="数据需求ID",
    )
    index_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_index_library.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="指标库ID",
    )
    index_uuid: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, index=True, comment="指标库UUID（稳定引用）")
    index_name: Mapped[str] = mapped_column(String(500), nullable=False, default="", comment="指标名称快照")
    index_code: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="指标编号快照")


class DataDemandDeptModel(ModelMixin, UserMixin):
    """数据需求 ↔ 涉及应用部门（稳定关联）。

    `applied_depts` JSON 保留名称快照用于展示；本表用于按部门检索与 P7 证据回流。
    """

    __tablename__: str = "biz_data_demand_dept"
    __table_args__ = (
        UniqueConstraint("demand_id", "dept_id", name="uq_biz_data_demand_dept"),
        {"comment": "数据需求应用部门关联表"},
    )

    demand_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_data_demand.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="数据需求ID",
    )
    dept_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sys_dept.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="应用部门ID",
    )

class DwTableCatalogModel(ModelMixin, UserMixin):
    """数仓数据表目录（运营维护，供「数仓数据对接」勾选已有数仓表）。"""

    __tablename__: str = "biz_dw_table_catalog"
    __table_args__ = ({"comment": "数仓数据表目录表"},)

    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True, comment="数仓表名（如 dws_fin_revenue_bu_m）")
    domain: Mapped[str] = mapped_column(String(50), nullable=False, default="自定义", comment="所属数据域")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="口径说明")
