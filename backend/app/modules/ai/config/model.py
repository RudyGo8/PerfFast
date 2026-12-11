"""AI 通用配置 · 大模型接入与 Prompt 模板。

表名沿用 `ai_*` 前缀，与业务模块无关：
- `ai_model_config`：大模型接入配置；API Key 只存密文，响应只返回「是否已配置」；
- `ai_prompt_template`：可复用 Prompt 模板，按场景归类。
"""

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, MappedBase, ModelMixin, UserMixin

# 提供方白名单；新增提供方需同步前端下拉与调用方适配
MODEL_PROVIDERS: tuple[str, ...] = ("openai", "anthropic", "custom", "local")
# Prompt 使用场景
PROMPT_SCENES: tuple[str, ...] = ("chat", "rag", "agent", "custom")


class AiModelConfigModel(ModelMixin, UserMixin):
    """大模型接入配置。"""

    __tablename__: str = "ai_model_config"
    __table_args__ = (
        UniqueConstraint("name", name="uq_ai_model_config_name"),
        CheckConstraint("NOT is_default OR (status = 0 AND NOT is_deleted)", name="ck_ai_model_config_default_active"),
        Index(
            "uq_ai_model_config_single_default", "is_default", unique=True,
            postgresql_where=text("is_default"), sqlite_where=text("is_default"),
        ).ddl_if(dialect=("postgresql", "sqlite")),
        # 默认模型查询：列表按「启用 + 默认」排序
        Index("ix_ai_model_config_status_default", "status", "is_default"),
        # 与 `ModelMixin.__table_args__` 保持一致：子类覆盖后基类索引不再生效
        Index("ix_ai_model_config_status_deleted", "status", "is_deleted"),
        Index("ix_ai_model_config_created_deleted", "created_time", "is_deleted"),
        {"comment": "AI 模型接入配置表"},
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False, comment="配置名称（唯一）")
    provider: Mapped[str] = mapped_column(String(30), nullable=False, default="openai", comment="提供方")
    model_name: Mapped[str] = mapped_column(String(200), nullable=False, comment="模型标识（如 gpt-4o）")
    base_url: Mapped[str] = mapped_column(String(500), nullable=False, default="", comment="接口地址（空=提供方默认）")
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True, comment="API Key 密文（不返回明文）")
    params: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict, comment="采样参数（temperature/max_tokens 等）")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否默认模型（全局唯一）")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="状态（0启用 1停用）")
    remark: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="备注")


class AiModelBindingModel(MappedBase):
    """每种用途绑定一个模型配置，同一个配置可负责多种用途。"""

    __tablename__ = "ai_model_binding"
    __table_args__ = (
        CheckConstraint("purpose IN ('fast', 'main', 'fallback', 'embedding', 'vision')", name="ck_ai_model_binding_purpose"),
    )

    purpose: Mapped[str] = mapped_column(String(16), primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("ai_model_config.id", ondelete="CASCADE"), nullable=False, index=True)


class AiPromptTemplateModel(ModelMixin, UserMixin):
    """Prompt 模板。"""

    __tablename__: str = "ai_prompt_template"
    __table_args__ = (
        UniqueConstraint("code", name="uq_ai_prompt_template_code"),
        Index("ix_ai_prompt_template_scene_status", "scene", "status"),
        Index("ix_ai_prompt_template_status_deleted", "status", "is_deleted"),
        Index("ix_ai_prompt_template_created_deleted", "created_time", "is_deleted"),
        {"comment": "AI Prompt 模板表"},
    )

    code: Mapped[str] = mapped_column(String(100), nullable=False, comment="模板编码（唯一，英文小写）")
    name: Mapped[str] = mapped_column(String(200), nullable=False, comment="模板名称")
    scene: Mapped[str] = mapped_column(String(30), nullable=False, default="chat", comment="使用场景")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="模板内容（支持 {变量}）")
    variables: Mapped[list] = mapped_column(JSONType, nullable=False, default=list, comment="变量名列表")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="状态（0启用 1停用）")
    remark: Mapped[str] = mapped_column(Text, nullable=False, default="", comment="备注")
