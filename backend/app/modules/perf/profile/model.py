"""个人与部门专属档案模型。

档案只承载「授权业务资料」：职责、目标、关注方向、经验与业务资料文件，
不采集无关个人隐私。文件本体复用制度知识库的存储与解析（``ai_knowledge_document``），
本表只登记结构化字段与附件引用，避免第二套文件管理与解析管线。
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin

SCOPE_PERSONAL = "personal"
SCOPE_DEPT = "dept"
PROFILE_SCOPES = (SCOPE_PERSONAL, SCOPE_DEPT)

STATUS_ACTIVE = "active"
STATUS_EXPIRED = "expired"
STATUS_ARCHIVED = "archived"
PROFILE_STATUSES = (STATUS_ACTIVE, STATUS_EXPIRED, STATUS_ARCHIVED)

# 档案正文允许的字段：个人与部门共用同一结构，缺失字段留空即可。
PROFILE_FIELDS = ("duty", "goals", "focus", "experience", "processes", "strategy")

# 分块口径：档案是短文本，关键词检索够用；版本变化时递增即可让旧内容退出。
PROFILE_INDEX_VERSION = "profile/v1"


class ProfileModel(ModelMixin):
    """一份个人或部门档案：结构化字段 + 附件引用 + 有效性。"""

    __tablename__: str = "biz_profile"
    __table_args__ = (
        UniqueConstraint("profile_id", name="uq_biz_profile_profile_id"),
        Index("ix_biz_profile_scope_owner", "scope_type", "owner_id", "status"),
        Index("ix_biz_profile_dept_status", "dept_id", "status"),
        {"comment": "个人与部门专属档案表"},
    )

    profile_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="对外档案标识（UUID）")
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False, comment="作用域（personal/dept）")
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="个人档案所属用户ID")
    dept_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="部门档案的部门ID")
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="档案标题")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="摘要（检索与展示）")
    content: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="结构化字段")
    keywords: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="词项串（检索预筛）")
    terms: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="词项权重（检索打分）")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=STATUS_ACTIVE, comment="状态")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="版本号")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="是否当前版本")
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True, comment="生效日期")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, comment="失效时间")
    required_permissions: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="访问所需权限")
    document_ids: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="附件（知识库文档ID）")
    source_ref: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="来源引用")
    index_version: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="索引口径版本")
    created_by: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="创建人")
    audit: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="操作轨迹（最多 50 条）")
