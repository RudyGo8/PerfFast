"""AI 通用配置：模型接入与 Prompt 模板的服务层用例（SQLite 内存库）。"""

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.ai.agent.model import AiAgentMessageModel
from app.modules.ai.agent.model_runtime import chat_route, embedding_defaults, load_chat_model, load_chat_models
from app.modules.ai.config.model import AiModelConfigModel
from app.modules.ai.config.schema import (
    AiModelConfigCreateSchema,
    AiModelConfigQueryParam,
    AiModelConfigUpdateSchema,
    AiPromptTemplateCreateSchema,
    AiPromptTemplateQueryParam,
    AiPromptTemplateUpdateSchema,
)
from app.modules.ai.config.service import AiModelConfigService, AiPromptTemplateService


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
def auth():
    return AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))


async def test_model_config_encrypts_key_and_keeps_default_unique(db, auth):
    service = AiModelConfigService(auth, db)
    primary = await service.create(
        AiModelConfigCreateSchema(name="主模型", provider="openai", model_name="gpt-4o", api_key="sk-test-123", is_default=True)
    )
    assert primary.api_key_masked == "已配置"

    row = (await db.execute(select(AiModelConfigModel).where(AiModelConfigModel.name == "主模型"))).scalars().one()
    assert row.api_key_encrypted and row.api_key_encrypted != "sk-test-123", "密钥必须密文落库"

    backup = await service.create(
        AiModelConfigCreateSchema(name="备模型", provider="custom", model_name="qwen-max", is_default=True)
    )
    rows = {item.name: item for item in (await db.execute(select(AiModelConfigModel))).scalars().all()}
    assert rows["主模型"].is_default is False and rows["备模型"].is_default is True
    assert backup.api_key_masked == ""

    # 连续切换三次后仍然只有一个默认（并发切换由 PG advisory lock 串行化）
    third = await service.create(AiModelConfigCreateSchema(name="第三模型", model_name="m3", is_default=True))
    defaults = [item for item in (await db.execute(select(AiModelConfigModel))).scalars().all() if item.is_default]
    assert [item.id for item in defaults] == [third.id]

    # 修改时不传 api_key 保持不变；传空串清除
    await service.update(primary.id, AiModelConfigUpdateSchema(remark="改了备注"))
    refreshed = await db.get(AiModelConfigModel, primary.id)
    assert refreshed.api_key_encrypted is not None
    await service.update(primary.id, AiModelConfigUpdateSchema(api_key=""))
    refreshed = await db.get(AiModelConfigModel, primary.id)
    assert refreshed.api_key_encrypted is None

    # 重名拒绝
    with pytest.raises(CustomException):
        await service.create(AiModelConfigCreateSchema(name="备模型", model_name="dup"))


async def test_model_config_disable_clears_default_and_set_default_refuses_disabled(db, auth):
    service = AiModelConfigService(auth, db)
    item = await service.create(AiModelConfigCreateSchema(name="唯一模型", model_name="m1", is_default=True))
    await service.update(item.id, AiModelConfigUpdateSchema(status=1))
    row = await db.get(AiModelConfigModel, item.id)
    assert row.is_default is False, "停用后不能继续作为默认模型"
    with pytest.raises(CustomException):
        await service.set_default(item.id)


async def test_model_config_page_filters(db, auth):
    service = AiModelConfigService(auth, db)
    await service.create(AiModelConfigCreateSchema(name="GPT 主", provider="openai", model_name="gpt-4o"))
    await service.create(AiModelConfigCreateSchema(name="Claude 备", provider="anthropic", model_name="claude-sonnet"))
    by_provider = await service.page(search=AiModelConfigQueryParam(provider="anthropic"))
    assert [item.name for item in by_provider.items] == ["Claude 备"]
    by_keyword = await service.page(search=AiModelConfigQueryParam(keyword="gpt"))
    assert [item.name for item in by_keyword.items] == ["GPT 主"]


async def test_model_bindings_resolve_defaults_and_protect_embedding_space(db, auth, monkeypatch, legacy_model_env):
    monkeypatch.setattr(settings, "RAG_EMBEDDING_BASE_URL", "https://embedding.invalid/v1")
    monkeypatch.setattr(settings, "RAG_EMBEDDING_API_KEY", "emb-secret")
    service = AiModelConfigService(auth, db)
    main = await service.create(AiModelConfigCreateSchema(name="main", model_name="provider-main", api_key="main-key", is_default=True))
    fast = await service.create(AiModelConfigCreateSchema(name="fast", model_name="provider-fast", api_key="fast-key"))
    vectors = await service.create(AiModelConfigCreateSchema(
        name="vectors", model_name=embedding_defaults().name, base_url=embedding_defaults().base_url,
    ))
    with pytest.raises(CustomException, match="现有嵌入模型"):
        await service.bind(fast.id, {"embedding"})
    await service.bind(fast.id, {"fast", "vision"})
    await service.bind(vectors.id, {"embedding"})
    await service.bind(main.id, {"main", "vision"})
    selected = chat_route(await load_chat_models(db), None, "fast", "test")
    assert selected.primary.name == "provider-fast" and selected.primary.source == "binding"
    assert (await load_chat_model(db, "vision"))[1] == "provider-main"
    assert {row.purpose: row.model_id for row in await service.bindings()} == {
        "embedding": vectors.id, "fast": fast.id, "main": main.id, "vision": main.id,
    }
    await service.update(fast.id, AiModelConfigUpdateSchema(status=1))
    selected = chat_route(await load_chat_models(db), None, "fast", "test")
    assert selected.primary.name == "provider-main" and selected.primary.source == "global_default"
    assert (await load_chat_model(db, "fast"))[1] == "provider-main"
    await service.delete([main.id])
    assert [item.purpose for item in await service.bindings()] == ["embedding"]


async def test_model_usage_groups_recorded_attempts_without_guessing_tokens(db, auth):
    calls = [
        {
            "config_id": 5, "model": "fast", "purpose": "fast", "duration_ms": 12, "status": "ok",
            "total_tokens": 7, "fallback_reason": "",
        },
        {
            "config_id": 5, "model": "fast", "purpose": "fast", "duration_ms": 40, "status": "error",
            "total_tokens": None, "fallback_reason": "",
        },
        {
            "config_id": 6, "model": "standby", "purpose": "fast", "duration_ms": 55, "status": "ok",
            "total_tokens": 8, "fallback_reason": "http_429",
        },
    ]
    db.add(AiAgentMessageModel(session_id="example", owner_id=1, role="assistant", extra={"trace": {"model_calls": calls}}))
    await db.flush()
    first, second = await AiModelConfigService(auth, db).usage(7)
    assert (first.calls, first.successes, first.p50_ms, first.p95_ms, first.total_tokens, first.measured_tokens) == (2, 1, 12, 40, 7, 1)
    assert second.fallbacks == 1


async def test_prompt_template_crud_and_unique_code(db, auth):
    service = AiPromptTemplateService(auth, db)
    created = await service.create(
        AiPromptTemplateCreateSchema(
            code="summary.monthly", name="月度总结", scene="chat", content="请总结 {dept} 的月度表现", variables=["dept"]
        )
    )
    assert created.code == "summary.monthly"

    with pytest.raises(CustomException):
        await service.create(AiPromptTemplateCreateSchema(code="summary.monthly", name="重复编码"))

    with pytest.raises(ValidationError):
        AiPromptTemplateCreateSchema(code="Bad Code", name="非法编码")

    updated = await service.update(created.id, AiPromptTemplateUpdateSchema(content="新内容"))
    assert updated.content == "新内容"

    listing = await service.page(search=AiPromptTemplateQueryParam(scene="chat"))
    assert listing.total == 1
    await service.delete([created.id])
    assert (await service.page(search=AiPromptTemplateQueryParam(scene="chat"))).total == 0


async def test_env_first_routes_and_binding_restore(db, auth, monkeypatch, legacy_model_env):
    service = AiModelConfigService(auth, db)
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "synthetic")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "legacy")
    row = await service.create(AiModelConfigCreateSchema(
        name="old", model_name="bound", params={"temperature": 0.9, "max_tokens": 25},
    ))
    await service.bind(row.id, {"fast"})
    monkeypatch.setattr(settings, "AI_FAST_MODEL", "new")
    monkeypatch.setattr(settings, "AI_FAST_THINKING", False)
    monkeypatch.setattr(settings, "AI_FAST_TEMPERATURE", 0.0)
    monkeypatch.setattr(settings, "AI_FAST_MAX_TOKENS", 123)
    monkeypatch.setattr(settings, "AI_FAST_TIMEOUT", 7)
    monkeypatch.setattr(settings, "AI_VISION_MODEL", "image")
    monkeypatch.setattr(settings, "AI_MAIN_THINKING", True)
    models = await load_chat_models(db)
    assert "fallback" not in models
    assert models["main"].source == "environment_default" and models["main"].name == "legacy"
    assert models["main"].client.extra_body == {"enable_thinking": True}
    fast = models["fast"]
    assert fast.source == "environment" and fast.config_id is None and fast.name == "new"
    assert (fast.timeout_seconds, fast.max_output_tokens) == (7, 123)
    assert fast.client.temperature == 0 and fast.client.extra_body == {"enable_thinking": False}
    direct, name = await load_chat_model(db, "fast", timeout=12)
    assert direct.request_timeout == 7 and name == fast.name
    assert (await load_chat_model(db, "vision"))[1] == "image"
    with pytest.raises(CustomException, match="环境变量"):
        await service.bind(row.id, {"fast"})
    await service.bind(row.id, set())
    monkeypatch.setattr(settings, "AI_FAST_MODEL", "")
    restored = (await load_chat_models(db))["fast"]
    assert restored.name == "bound" and restored.client.temperature == 0
    assert restored.max_output_tokens == 123
    monkeypatch.setattr(settings, "AI_FALLBACK_MODEL", "spare")
    assert chat_route(await load_chat_models(db), None, "main", "test").fallback.name == "spare"


def test_env_settings_normalization_and_limits(monkeypatch):
    from app.config.setting import Settings

    monkeypatch.setenv("AI_MAIN_MODEL", "  runtime  ")
    monkeypatch.setenv("AI_FAST_TIMEOUT", "")
    monkeypatch.setenv("AI_MAIN_THINKING", "false")
    config = Settings(_env_file=None)
    assert config.AI_MAIN_MODEL == "runtime" and config.AI_FAST_TIMEOUT is None
    assert config.AI_MAIN_THINKING is False
    for field in ("AI_VISION_MAX_TOKENS", "AI_FALLBACK_TIMEOUT", "AI_FAST_TEMPERATURE"):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{field: -1})
