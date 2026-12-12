"""AI 通用配置 · 业务服务。

密钥处理约定：
- 写入时加密落库（`CryptoUtil`），任何响应都不返回明文或密文；
- 修改时 `api_key` 省略表示保持不变，空字符串表示清除。
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from math import ceil
from time import perf_counter

from langchain_core.messages import HumanMessage
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.database import release_db_session
from app.core.exceptions import CustomException
from app.modules.ai.agent.model import AiAgentMessageModel
from app.modules.ai.agent.model_runtime import (
    CHAT_PURPOSES,
    attempt_timeout,
    build_chat_client,
    env_model,
    env_params,
    model_connection,
    model_params,
    resolved_models,
)
from app.modules.ai.harness.middleware import model_error_reason
from app.utils.crypto_util import CryptoUtil

from .crud import AiModelConfigCRUD, AiPromptTemplateCRUD
from .model import AiModelBindingModel, AiModelConfigModel, AiPromptTemplateModel
from .schema import (
    AiModelConfigCreateSchema,
    AiModelConfigOutSchema,
    AiModelConfigQueryParam,
    AiModelConfigUpdateSchema,
    AiPromptTemplateCreateSchema,
    AiPromptTemplateOutSchema,
    AiPromptTemplateQueryParam,
    AiPromptTemplateUpdateSchema,
    EffectiveModelOut,
    ModelBindingOut,
    ModelProbeOut,
    ModelPurpose,
    ModelUsageOut,
)

API_KEY_CONFIGURED = "已配置"
# 默认模型切换的事务级咨询锁：同一时刻只允许一个事务改默认，避免并发写出两个默认
DEFAULT_SWITCH_LOCK_KEY = 20261216


def _mask_api_key(cipher: str | None) -> str:
    """响应只告诉调用方「有没有配置密钥」。"""
    return API_KEY_CONFIGURED if cipher else ""


class AiModelConfigService:
    """模型配置：列表 / 详情 / 增改删 / 设默认。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db
        self.crud = AiModelConfigCRUD(auth, db)

    @property
    def _user_id(self) -> int | None:
        return self.auth.user.id if self.auth.user else None

    def _out(self, row: AiModelConfigModel) -> AiModelConfigOutSchema:
        return AiModelConfigOutSchema(
            id=row.id,
            uuid=row.uuid,
            created_time=row.created_time,
            updated_time=row.updated_time,
            is_deleted=row.is_deleted,
            name=row.name,
            provider=row.provider,
            model_name=row.model_name,
            base_url=row.base_url or "",
            api_key_masked=_mask_api_key(row.api_key_encrypted),
            params=row.params or {},
            is_default=bool(row.is_default),
            status=row.status,
            remark=row.remark or "",
        )

    async def _ensure_name_unique(self, name: str, exclude_id: int | None = None) -> None:
        stmt = select(AiModelConfigModel.id).where(
            AiModelConfigModel.name == name,
        )
        if exclude_id is not None:
            stmt = stmt.where(AiModelConfigModel.id != exclude_id)
        if await self.db.scalar(stmt) is not None:
            raise CustomException(msg=f"配置名称已存在：{name}", code=RET.CONFLICT.code)

    async def page(
        self, page_no: int = 1, page_size: int = 10, search: AiModelConfigQueryParam | None = None
    ) -> PageResultSchema[AiModelConfigOutSchema]:
        search = search or AiModelConfigQueryParam()
        conditions = [AiModelConfigModel.is_deleted.is_(False)]
        if search.provider:
            conditions.append(AiModelConfigModel.provider == search.provider)
        if search.status is not None:
            conditions.append(AiModelConfigModel.status == search.status)
        if search.is_default is not None:
            conditions.append(AiModelConfigModel.is_default.is_(search.is_default))
        if search.keyword:
            pattern = f"%{search.keyword.strip()}%"
            conditions.append(
                or_(AiModelConfigModel.name.ilike(pattern), AiModelConfigModel.model_name.ilike(pattern))
            )
        total = await self.db.scalar(select(func.count(AiModelConfigModel.id)).where(*conditions)) or 0
        offset = (page_no - 1) * page_size
        rows = (
            await self.db.execute(
                select(AiModelConfigModel)
                .where(*conditions)
                .order_by(AiModelConfigModel.is_default.desc(), AiModelConfigModel.updated_time.desc(), AiModelConfigModel.id.desc())
                .offset(offset)
                .limit(page_size)
            )
        ).scalars().all()
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=[self._out(row) for row in rows],
        )

    async def detail(self, id: int) -> AiModelConfigOutSchema:
        row = await self.crud.get(id=id)
        if row is None:
            raise CustomException(msg="模型配置不存在", code=RET.NOT_FOUND.code)
        return self._out(row)

    async def create(self, data: AiModelConfigCreateSchema) -> AiModelConfigOutSchema:
        await self._lock_default_changes()
        if data.is_default and data.status != 0:
            raise CustomException(msg="停用的配置不能设为默认模型", code=RET.PARAMERR.code)
        await self._ensure_name_unique(data.name)
        values = data.model_dump(exclude={"api_key", "is_default"})
        row = await self.crud.create(
            {
                **values,
                "api_key_encrypted": CryptoUtil.encrypt(data.api_key) if data.api_key else None,
                "created_id": self._user_id,
                "updated_id": self._user_id,
            }
        )
        if data.is_default:
            await self._switch_default(row)
        return self._out(row)

    async def update(self, id: int, data: AiModelConfigUpdateSchema) -> AiModelConfigOutSchema:
        await self._lock_default_changes()
        row = await self.crud.get(id=id)
        if row is None:
            raise CustomException(msg="模型配置不存在", code=RET.NOT_FOUND.code)
        values = {
            key: value
            for key, value in data.model_dump(exclude_unset=True, exclude={"api_key", "is_default"}).items()
            if value is not None
        }
        if data.is_default is True and values.get("status", row.status) != 0:
            raise CustomException(msg="停用的配置不能设为默认模型", code=RET.PARAMERR.code)
        if values.get("status") == 1 or data.is_default is False:
            values["is_default"] = False
        if "name" in values and values["name"] != row.name:
            await self._ensure_name_unique(values["name"], exclude_id=id)
        if "api_key" in data.model_fields_set:
            values["api_key_encrypted"] = CryptoUtil.encrypt(data.api_key) if data.api_key else None
        values["updated_id"] = self._user_id
        row = await self.crud.update(id, values)
        if data.is_default is True:
            await self._switch_default(row)
        if row.status != 0:
            await self.db.execute(delete(AiModelBindingModel).where(AiModelBindingModel.model_id == id))
        elif await self.db.scalar(select(AiModelBindingModel.purpose).where(
            AiModelBindingModel.model_id == id, AiModelBindingModel.purpose == "embedding",
        )):
            model_connection(row, "embedding")
        return self._out(row)

    async def delete(self, ids: list[int]) -> None:
        if not ids:
            return
        await self._lock_default_changes()
        await self.db.execute(delete(AiModelBindingModel).where(AiModelBindingModel.model_id.in_(ids)))
        await self.crud.set(ids, is_default=False)
        await self.crud.delete(ids)

    async def bindings(self) -> list[ModelBindingOut]:
        rows = (await self.db.execute(
            select(AiModelBindingModel.purpose, AiModelConfigModel.id, AiModelConfigModel.name, AiModelConfigModel.model_name)
            .join(AiModelConfigModel, AiModelConfigModel.id == AiModelBindingModel.model_id)
            .where(AiModelConfigModel.status == 0, AiModelConfigModel.is_deleted.is_(False))
            .order_by(AiModelBindingModel.purpose)
        )).all()
        return [ModelBindingOut(purpose=purpose, model_id=id, name=name, model_name=model) for purpose, id, name, model in rows]

    async def bind(self, id: int, purposes: set[ModelPurpose]) -> list[ModelBindingOut]:
        await self._lock_default_changes()
        row = await self.crud.get(id=id)
        if row is None:
            raise CustomException(msg="模型配置不存在", code=RET.NOT_FOUND.code)
        if purposes and row.status != 0:
            raise CustomException(msg="停用的配置不能绑定用途", code=RET.PARAMERR.code)
        locked = {purpose for purpose in CHAT_PURPOSES + ("vision",) if env_model(purpose)}
        if purposes & locked:
            raise CustomException(msg="该用途已由环境变量接管，不能重新绑定", code=RET.PARAMERR.code)
        for purpose in purposes:
            if not model_connection(row, purpose).api_key:
                raise CustomException(msg="请为该模型配置 API Key", code=RET.PARAMERR.code)
        await self.db.execute(delete(AiModelBindingModel).where(or_(
            (AiModelBindingModel.model_id == id) & AiModelBindingModel.purpose.not_in(locked),
            AiModelBindingModel.purpose.in_(purposes),
        )))
        self.db.add_all(AiModelBindingModel(purpose=purpose, model_id=id) for purpose in purposes)
        await self.db.flush()
        return await self.bindings()

    async def effective_models(self) -> list[EffectiveModelOut]:
        selected = await resolved_models(self.db, (*CHAT_PURPOSES, "vision", "embedding"))
        result = []
        for purpose, (row, source) in selected.items():
            connection = model_connection(row, purpose)
            params = model_params(row, purpose)
            result.append(EffectiveModelOut(
                purpose=purpose, model_name=connection.name, source=source,
                model_id=row.id if row else None, env_fields=list(env_params(purpose)),
                thinking_mode=params.get("thinking_mode"),
                temperature=params.get("temperature", 0.2) if purpose != "embedding" else None,
                max_tokens=params.get("max_tokens"),
                timeout_seconds=attempt_timeout(params) if purpose != "embedding" else None,
            ))
        return result

    async def probe(self, id: int | None, purpose: ModelPurpose) -> ModelProbeOut:
        if id is None:
            selection = await resolved_models(self.db, (purpose,))
            if purpose not in selection:
                raise CustomException(msg="该用途尚未配置", code=RET.PARAMERR.code)
            row, _ = selection[purpose]
            name = model_connection(row, purpose).name
        else:
            row = await self.crud.get(id=id)
            if row is None:
                raise CustomException(msg="模型配置不存在", code=RET.NOT_FOUND.code)
            name = row.model_name
        await release_db_session(self.db)
        started = perf_counter()
        reason = ""
        try:
            async with asyncio.timeout(12):
                if purpose == "embedding":
                    from app.modules.ai.rag.embedding import embed_texts

                    await embed_texts(["Connectivity check"], connection=model_connection(row, purpose))
                else:
                    model = build_chat_client(row, purpose, timeout=12, use_env=id is None)
                    content = "Reply OK."
                    if purpose == "vision":
                        content = [
                            {"type": "text", "text": "Confirm you received the image. Reply OK."},
                            {"type": "image_url", "image_url": {"url": "data:image/png;base64,"
                                "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAb0lEQVR4nO3PAQkAAAyEwO9feoshgnABdLep8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3IPanc8OLDQitxAAAAAElFTkSuQmCC"}},
                        ]
                    result = await model.ainvoke([HumanMessage(content=content)])
                    if not str(result.text).strip():
                        reason = "empty_response"
        except Exception as exc:
            reason = model_error_reason(exc)[0]
        return ModelProbeOut(ok=not reason, model_name=name, duration_ms=round((perf_counter() - started) * 1000), reason=reason)

    async def usage(self, days: int) -> list[ModelUsageOut]:
        # 复用已落库的会话 Trace，仅流式读取调用字段，不读对话正文或证据。
        rows = await self.db.stream_scalars(
            select(AiAgentMessageModel.extra["trace"]["model_calls"])
            .where(
                AiAgentMessageModel.role == "assistant", AiAgentMessageModel.is_deleted.is_(False),
                AiAgentMessageModel.created_time >= datetime.now(UTC) - timedelta(days=days),
            ).execution_options(yield_per=500)
        )
        groups: dict[tuple, dict] = {}
        async for calls in rows:
            for entry in calls or []:
                key = (entry["config_id"], entry["model"], entry["purpose"])
                group = groups.setdefault(key, {"durations": [], "successes": 0, "fallbacks": 0, "tokens": 0, "measured": 0})
                group["durations"].append(entry["duration_ms"])
                group["successes"] += entry["status"] == "ok"
                group["fallbacks"] += bool(entry["fallback_reason"])
                if entry["total_tokens"] is not None:
                    group["tokens"] += entry["total_tokens"]
                    group["measured"] += 1
        result = []
        for (id, model, purpose), group in groups.items():
            durations = sorted(group["durations"])
            count = len(durations)
            result.append(ModelUsageOut(
                model_id=id, model=model, purpose=purpose, calls=count,
                successes=group["successes"], fallbacks=group["fallbacks"],
                p50_ms=durations[ceil(count * 0.50) - 1], p95_ms=durations[ceil(count * 0.95) - 1],
                total_tokens=group["tokens"], measured_tokens=group["measured"],
            ))
        return sorted(result, key=lambda item: (-item.calls, item.model, item.purpose))

    async def set_default(self, id: int) -> AiModelConfigOutSchema:
        await self._lock_default_changes()
        row = await self.crud.get(id=id)
        if row is None:
            raise CustomException(msg="模型配置不存在", code=RET.NOT_FOUND.code)
        if row.status != 0:
            raise CustomException(msg="停用的配置不能设为默认模型", code=RET.PARAMERR.code)
        await self._switch_default(row)
        return self._out(row)

    async def _lock_default_changes(self) -> None:
        """先取得 PostgreSQL 事务锁，再读取或修改任何模型配置行。"""
        if self.db.get_bind().dialect.name == "postgresql":
            await self.db.execute(
                text("select pg_advisory_xact_lock(:key)"), {"key": DEFAULT_SWITCH_LOCK_KEY}
            )

    async def _switch_default(self, row: AiModelConfigModel) -> None:
        await self.db.execute(
            update(AiModelConfigModel)
            .where(AiModelConfigModel.id != row.id, AiModelConfigModel.is_default.is_(True))
            .values(is_default=False)
        )
        row.is_default = True
        await self.db.flush()
        await self.db.refresh(row)


class AiPromptTemplateService:
    """Prompt 模板：列表 / 详情 / 增改删。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db
        self.crud = AiPromptTemplateCRUD(auth, db)

    @property
    def _user_id(self) -> int | None:
        return self.auth.user.id if self.auth.user else None

    def _out(self, row: AiPromptTemplateModel) -> AiPromptTemplateOutSchema:
        return AiPromptTemplateOutSchema(
            id=row.id,
            uuid=row.uuid,
            created_time=row.created_time,
            updated_time=row.updated_time,
            is_deleted=row.is_deleted,
            code=row.code,
            name=row.name,
            scene=row.scene,
            content=row.content or "",
            variables=row.variables or [],
            status=row.status,
            remark=row.remark or "",
        )

    async def _ensure_code_unique(self, code: str, exclude_id: int | None = None) -> None:
        stmt = select(AiPromptTemplateModel.id).where(
            AiPromptTemplateModel.code == code,
            AiPromptTemplateModel.is_deleted.is_(False),
        )
        if exclude_id is not None:
            stmt = stmt.where(AiPromptTemplateModel.id != exclude_id)
        if await self.db.scalar(stmt) is not None:
            raise CustomException(msg=f"模板编码已存在：{code}", code=RET.CONFLICT.code)

    async def page(
        self, page_no: int = 1, page_size: int = 10, search: AiPromptTemplateQueryParam | None = None
    ) -> PageResultSchema[AiPromptTemplateOutSchema]:
        search = search or AiPromptTemplateQueryParam()
        conditions = [AiPromptTemplateModel.is_deleted.is_(False)]
        if search.scene:
            conditions.append(AiPromptTemplateModel.scene == search.scene)
        if search.status is not None:
            conditions.append(AiPromptTemplateModel.status == search.status)
        if search.keyword:
            pattern = f"%{search.keyword.strip()}%"
            conditions.append(
                or_(AiPromptTemplateModel.code.ilike(pattern), AiPromptTemplateModel.name.ilike(pattern))
            )
        total = await self.db.scalar(select(func.count(AiPromptTemplateModel.id)).where(*conditions)) or 0
        offset = (page_no - 1) * page_size
        rows = (
            await self.db.execute(
                select(AiPromptTemplateModel)
                .where(*conditions)
                .order_by(AiPromptTemplateModel.updated_time.desc(), AiPromptTemplateModel.id.desc())
                .offset(offset)
                .limit(page_size)
            )
        ).scalars().all()
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=[self._out(row) for row in rows],
        )

    async def detail(self, id: int) -> AiPromptTemplateOutSchema:
        row = await self.crud.get(id=id)
        if row is None:
            raise CustomException(msg="Prompt 模板不存在", code=RET.NOT_FOUND.code)
        return self._out(row)

    async def create(self, data: AiPromptTemplateCreateSchema) -> AiPromptTemplateOutSchema:
        await self._ensure_code_unique(data.code)
        row = await self.crud.create(
            {
                **data.model_dump(),
                "created_id": self._user_id,
                "updated_id": self._user_id,
            }
        )
        await self.db.flush()
        return self._out(row)

    async def update(self, id: int, data: AiPromptTemplateUpdateSchema) -> AiPromptTemplateOutSchema:
        row = await self.crud.get(id=id)
        if row is None:
            raise CustomException(msg="Prompt 模板不存在", code=RET.NOT_FOUND.code)
        values = {key: value for key, value in data.model_dump(exclude_unset=True).items() if value is not None}
        if "code" in values and values["code"] != row.code:
            await self._ensure_code_unique(values["code"], exclude_id=id)
        values["updated_id"] = self._user_id
        updated = await self.crud.update(id, values)
        await self.db.flush()
        return self._out(updated)

    async def delete(self, ids: list[int]) -> None:
        if not ids:
            return
        await self.crud.delete(ids)
