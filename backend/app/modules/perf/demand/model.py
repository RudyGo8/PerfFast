"""绩效业务 · 数据需求（数据合集）模型。

旧表 `data_demands` 12 行的列取舍：
- `index_name` 与 `demand_content` 逐行相同（旧服务写入时 `indexName = demandContent`），合并为 `demand_content`；
- `data_value / data_source / provider_open_id / provider_name / dept_internal_note` 在旧库全为空，
  其中人字段已由 `owner_id` 承载、部门填报段已由 `update_note / attachments / data_links` 承载；
- `period` 文本改为 `period_id` 外键（周期是全局主数据，见 `perf/period/model.py`）；
- `provider_dept_id`（uuid）→ `sys_dept.id`，`owner_user_id`（open_id）→ `sys_user.id`，
  两者都保留姓名快照列用于历史留痕与人员删除后的展示。
- 三个 JSONB（`supporting_indexes / attachments / data_links`）旧库全为 `[]`，结构保留不依赖。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class DataDemandModel(ModelMixin, UserMixin):
    """数据需求（运营提出 → 承接部门填报）。"""

    __tablename__: str = "biz_data_demand"
    __table_args__ = ({"comment": "数据需求（数据合集）表"},)

    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    demand_content: Mapped[str] = mapped_column(Text, nullable=False, comment="数据需求内容（旧 index_name + demand_content）")
    demand_description: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="需求说明")
    category: Mapped[str | None] = mapped_column(String(100), default=None, nullable=True, index=True, comment="需求分类")
    supporting_indexes: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True, comment="支撑指标引用（id/name 列表）")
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
    update_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="承接部门更新说明")
    attachments: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True, comment="附件引用列表")
    data_links: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True, comment="数据链接列表（label/url）")
    dept_internal_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="部门内部备注")
