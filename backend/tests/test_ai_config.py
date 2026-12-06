"""AI 通用配置：模型接入与 Prompt 模板的服务层用例（SQLite 内存库）。"""

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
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
