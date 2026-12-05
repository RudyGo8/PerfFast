"""AI 通用配置 · 业务服务。

密钥处理约定：
- 写入时加密落库（`CryptoUtil`），任何响应都不返回明文或密文；
- 修改时 `api_key` 省略表示保持不变，空字符串表示清除。
"""

from __future__ import annotations

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.utils.crypto_util import CryptoUtil

from .crud import AiModelConfigCRUD, AiPromptTemplateCRUD
from .model import AiModelConfigModel, AiPromptTemplateModel
from .schema import (
    AiModelConfigCreateSchema,
    AiModelConfigOutSchema,
    AiModelConfigQueryParam,
    AiModelConfigUpdateSchema,
    AiPromptTemplateCreateSchema,
    AiPromptTemplateOutSchema,
    AiPromptTemplateQueryParam,
    AiPromptTemplateUpdateSchema,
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
            AiModelConfigModel.is_deleted.is_(False),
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
        await self._ensure_name_unique(data.name)
        values = data.model_dump(exclude={"api_key"})
        row = await self.crud.create(
            {
                **values,
                "api_key_encrypted": CryptoUtil.encrypt(data.api_key) if data.api_key else None,
                "created_id": self._user_id,
                "updated_id": self._user_id,
            }
        )
        if data.is_default:
            await self._switch_default(row.id)
        await self.db.flush()
        return self._out(row)

    async def update(self, id: int, data: AiModelConfigUpdateSchema) -> AiModelConfigOutSchema:
        row = await self.crud.get(id=id)
        if row is None:
            raise CustomException(msg="模型配置不存在", code=RET.NOT_FOUND.code)
        values = {
            key: value
            for key, value in data.model_dump(exclude_unset=True, exclude={"api_key"}).items()
            if value is not None
        }
        if "name" in values and values["name"] != row.name:
            await self._ensure_name_unique(values["name"], exclude_id=id)
        if "api_key" in data.model_fields_set:
            values["api_key_encrypted"] = CryptoUtil.encrypt(data.api_key) if data.api_key else None
        values["updated_id"] = self._user_id
        await self.crud.update(id, values)
        # 停用即失去默认资格，避免默认模型指向停用配置
        if values.get("status") == 1:
            await self.db.execute(
                update(AiModelConfigModel).where(AiModelConfigModel.id == id).values(is_default=False)
            )
        if data.is_default is True:
            await self._switch_default(id)
        elif data.is_default is False:
            # 显式取消默认：允许系统暂时没有默认模型，不自动改指其他配置
            await self.db.execute(
                update(AiModelConfigModel).where(AiModelConfigModel.id == id).values(is_default=False)
            )
        await self.db.flush()
        refreshed = await self.crud.get(id=id)
        return self._out(refreshed or row)

    async def delete(self, ids: list[int]) -> None:
        if not ids:
            return
        await self.crud.delete(ids)

    async def set_default(self, id: int) -> AiModelConfigOutSchema:
        row = await self.crud.get(id=id)
        if row is None:
            raise CustomException(msg="模型配置不存在", code=RET.NOT_FOUND.code)
        if row.status != 0:
            raise CustomException(msg="停用的配置不能设为默认模型", code=RET.PARAMERR.code)
        await self._switch_default(id)
        await self.db.flush()
        return self._out(row)

    async def _switch_default(self, id: int) -> None:
        """默认模型全局唯一：先清空其他行，再落当前行。

        PostgreSQL 用事务级 advisory lock 串行化「清空 + 置位」，并发切换不会同时成功；
        其他方言（SQLite/MySQL）没有等价锁，保持单事务语义。
        """
        bind = self.db.get_bind()
        if getattr(getattr(bind, "dialect", None), "name", "") == "postgresql":
            await self.db.execute(
                text("select pg_advisory_xact_lock(:key)"), {"key": DEFAULT_SWITCH_LOCK_KEY}
            )
        await self.db.execute(
            update(AiModelConfigModel)
            .where(AiModelConfigModel.id != id, AiModelConfigModel.is_default.is_(True))
            .values(is_default=False)
        )
        await self.db.execute(
            update(AiModelConfigModel).where(AiModelConfigModel.id == id).values(is_default=True)
        )
        row = await self.crud.get(id=id)
        if row is not None:
            row.is_default = True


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
