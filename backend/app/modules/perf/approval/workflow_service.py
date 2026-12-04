"""P2.1 流程定义管理：新建、草稿保存、校验、发布、版本历史、启停。

边界：
- 只管理定义与版本，不启动/推进任何流程实例（运行引擎在 P2.2）；
- 已发布版本不可变：草稿保存只允许 `status='draft'`；
- 发布要求校验 errors 与 warnings 都为空，未明确的业务规则只能停留在草稿；
- 事务由 HTTP 层 `db_getter` 统一提交，本层只 `flush`。
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException

from .model import WorkflowDefinitionModel, WorkflowVersionModel
from .workflow_constants import (
    DEFINITION_DISABLED,
    DEFINITION_DRAFT,
    DEFINITION_ENABLED,
    VERSION_ARCHIVED,
    VERSION_DRAFT,
    VERSION_PUBLISHED,
)
from .workflow_registry import workflow_document_validators, workflow_services
from .workflow_schema import (
    WorkflowDefinitionCreateSchema,
    WorkflowDefinitionDetailSchema,
    WorkflowDefinitionDocument,
    WorkflowDefinitionOutSchema,
    WorkflowDefinitionQueryParam,
    WorkflowDefinitionUpdateSchema,
    WorkflowValidationIssueSchema,
    WorkflowValidationResultSchema,
    WorkflowVersionCreateSchema,
    WorkflowVersionDraftSchema,
    WorkflowVersionOutSchema,
    WorkflowVersionSummarySchema,
)
from .workflow_validation import validate_definition


class WorkflowDefinitionService:
    """流程定义管理服务。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    # ------------------------------------------------------------------ #
    # 定义
    # ------------------------------------------------------------------ #
    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: WorkflowDefinitionQueryParam | None = None,
    ) -> PageResultSchema[WorkflowDefinitionOutSchema]:
        """定义分页列表；版本号由一次性批量查询回填，避免 N+1。"""
        conditions = [WorkflowDefinitionModel.is_deleted.is_(False)]
        if search:
            if search.code:
                conditions.append(WorkflowDefinitionModel.code.ilike(f"%{search.code}%"))
            if search.name:
                conditions.append(WorkflowDefinitionModel.name.ilike(f"%{search.name}%"))
            if search.biz_type:
                conditions.append(WorkflowDefinitionModel.biz_type == search.biz_type)
            if search.status:
                conditions.append(WorkflowDefinitionModel.status == search.status)

        total = (
            await self.db.execute(select(func.count()).select_from(WorkflowDefinitionModel).where(*conditions))
        ).scalar() or 0
        stmt = (
            select(WorkflowDefinitionModel)
            .where(*conditions)
            .order_by(WorkflowDefinitionModel.updated_time.desc(), WorkflowDefinitionModel.id.desc())
            .offset((page_no - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        versions = await self._versions_by_definition([row.id for row in rows])
        return PageResultSchema[WorkflowDefinitionOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[self._definition_out(row, versions.get(row.id, [])) for row in rows],
        )

    async def detail(self, id: int) -> WorkflowDefinitionDetailSchema:
        """定义详情 + 全部版本摘要。"""
        definition = await self._get_definition_or_404(id)
        versions = await self._versions_by_definition([definition.id])
        base = self._definition_out(definition, versions.get(definition.id, []))
        return WorkflowDefinitionDetailSchema(
            **base.model_dump(),
            versions=[WorkflowVersionSummarySchema.model_validate(row) for row in versions.get(definition.id, [])],
        )

    async def create(self, data: WorkflowDefinitionCreateSchema) -> WorkflowDefinitionDetailSchema:
        """新建定义；可同时落一份版本 1 草稿。"""
        exists = (
            await self.db.execute(select(WorkflowDefinitionModel.id).where(WorkflowDefinitionModel.code == data.code))
        ).scalar()
        if exists is not None:
            raise CustomException(msg=f"流程编码已存在：{data.code}", code=RET.CONFLICT.code)

        actor_id, _ = self._actor()
        definition = WorkflowDefinitionModel(
            code=data.code,
            name=data.name,
            biz_type=data.biz_type,
            description=data.description,
            status=DEFINITION_DRAFT,
            created_id=actor_id,
            updated_id=actor_id,
        )
        self.db.add(definition)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise CustomException(msg=f"流程编码已存在：{data.code}", code=RET.CONFLICT.code) from exc

        if data.definition_json is not None:
            await self._create_version(definition, data.definition_json, remark=None)
        return await self.detail(definition.id)

    async def update(self, id: int, data: WorkflowDefinitionUpdateSchema) -> WorkflowDefinitionDetailSchema:
        """修改元数据；编码与业务类型不可变。"""
        definition = await self._get_definition_or_404(id, for_update=True)
        payload = data.model_dump(exclude_unset=True)
        for field, value in payload.items():
            setattr(definition, field, value)
        definition.updated_id = self._actor()[0]
        await self.db.flush()
        return await self.detail(id)

    async def enable(self, id: int) -> WorkflowDefinitionOutSchema:
        """启用定义：必须存在已发布版本。"""
        definition = await self._get_definition_or_404(id, for_update=True)
        published = await self._published_version(definition.id)
        if published is None:
            raise CustomException(msg="流程尚无已发布版本，无法启用", code=RET.CONFLICT.code)
        definition.status = DEFINITION_ENABLED
        definition.updated_id = self._actor()[0]
        await self.db.flush()
        await self.db.refresh(definition)
        versions = await self._versions_by_definition([definition.id])
        return self._definition_out(definition, versions.get(definition.id, []))

    async def disable(self, id: int) -> WorkflowDefinitionOutSchema:
        """停用定义：已发布版本保留，运行中的实例不受影响（P2.2 启动时校验）。"""
        definition = await self._get_definition_or_404(id, for_update=True)
        definition.status = DEFINITION_DISABLED
        definition.updated_id = self._actor()[0]
        await self.db.flush()
        await self.db.refresh(definition)
        versions = await self._versions_by_definition([definition.id])
        return self._definition_out(definition, versions.get(definition.id, []))

    # ------------------------------------------------------------------ #
    # 版本
    # ------------------------------------------------------------------ #
    async def list_versions(self, definition_id: int) -> list[WorkflowVersionSummarySchema]:
        """版本历史，按版本号倒序。"""
        await self._get_definition_or_404(definition_id)
        rows = (await self.db.execute(
            select(WorkflowVersionModel)
            .where(
                WorkflowVersionModel.definition_id == definition_id,
                WorkflowVersionModel.is_deleted.is_(False),
            )
            .order_by(WorkflowVersionModel.version_no.desc())
        )).scalars().all()
        return [WorkflowVersionSummarySchema.model_validate(row) for row in rows]

    async def create_version(self, definition_id: int, data: WorkflowVersionCreateSchema) -> WorkflowVersionOutSchema:
        """基于当前已发布版本复制新草稿；同一时间只允许一个草稿版本。"""
        definition = await self._get_definition_or_404(definition_id, for_update=True)
        draft = (
            await self.db.execute(
                select(WorkflowVersionModel.id).where(
                    WorkflowVersionModel.definition_id == definition.id,
                    WorkflowVersionModel.status == VERSION_DRAFT,
                    WorkflowVersionModel.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        if draft is not None:
            raise CustomException(msg="该流程已有草稿版本，请先编辑或发布", code=RET.CONFLICT.code)

        base = await self._published_version(definition.id)
        document = (
            WorkflowDefinitionDocument.model_validate(deepcopy(base.definition_json))
            if base is not None
            else WorkflowDefinitionDocument()
        )
        version = await self._create_version(
            definition, document, remark=data.remark, layout=deepcopy(base.layout_json) if base else None
        )
        return WorkflowVersionOutSchema.model_validate(version)

    async def get_version(self, id: int) -> WorkflowVersionOutSchema:
        """版本详情。"""
        version = await self._get_version_or_404(id)
        return WorkflowVersionOutSchema.model_validate(version)

    async def save_draft(self, id: int, data: WorkflowVersionDraftSchema) -> WorkflowVersionOutSchema:
        """保存草稿；发布后不可变。允许保存不完整/未通过校验的文档。"""
        version = await self._get_version_or_404(id, for_update=True)
        self._ensure_draft(version)
        version.definition_json = data.definition_json.model_dump(mode="json")
        version.schema_version = data.definition_json.schema_version
        layout = (
            data.model_dump(mode="json", include={"layout_json"})["layout_json"]
            if "layout_json" in data.model_fields_set
            else version.layout_json
        )
        if layout is None:
            version.layout_json = None
        else:
            node_keys = {node.key for node in data.definition_json.nodes}
            version.layout_json = {key: position for key, position in layout.items() if key in node_keys}
        if data.remark is not None:
            version.remark = data.remark
        version.updated_id = self._actor()[0]
        self._store_validation(version)
        await self.db.flush()
        await self.db.refresh(version)
        return WorkflowVersionOutSchema.model_validate(version)

    async def validate(self, id: int) -> WorkflowValidationResultSchema:
        """校验版本文档；草稿会记录最近一次校验结果。"""
        version = await self._get_version_or_404(id)
        result = self._validate_row(version)
        if version.status == VERSION_DRAFT:
            version.updated_id = self._actor()[0]
            version.validation_result = result.model_dump(mode="json")
            await self.db.flush()
        return result

    async def publish(self, id: int) -> WorkflowVersionOutSchema:
        """发布草稿：校验通过后归档旧发布版本，并把定义置为启用。"""
        version = await self._get_version_or_404(id)
        definition = await self._get_definition_or_404(version.definition_id, for_update=True)
        # 定义行锁释放后再读版本，避免两个并发发布都基于旧状态通过
        version = await self._get_version_or_404(id, for_update=True)
        self._ensure_draft(version)

        result = self._validate_row(version)
        version.validation_result = result.model_dump(mode="json")
        if not result.publishable:
            first = result.issues[0]
            raise CustomException(
                msg=f"流程定义校验未通过：{first.message}（共 {len(result.issues)} 项）",
                code=RET.PARAMERR.code,
            )
        # 业务确认钩子：固定审批链由业务模块校验，未确认的链路只能停留在草稿
        document = WorkflowDefinitionDocument.model_validate(version.definition_json)
        validator = workflow_document_validators.get(definition.biz_type)
        business_issues = validator(document) if validator is not None else []
        if business_issues:
            raise CustomException(
                msg=f"流程与已确认的业务规则不一致，禁止发布：{business_issues[0]}",
                code=RET.PARAMERR.code,
            )

        actor_id, actor_name = self._actor()
        now = datetime.now(UTC)
        previous = (
            await self.db.execute(
                select(WorkflowVersionModel).where(
                    WorkflowVersionModel.definition_id == definition.id,
                    WorkflowVersionModel.status == VERSION_PUBLISHED,
                    WorkflowVersionModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for item in previous:
            item.status = VERSION_ARCHIVED
            item.version_slot = None
            item.updated_id = actor_id

        version.status = VERSION_PUBLISHED
        version.version_slot = VERSION_PUBLISHED
        version.checksum = self._checksum(version.definition_json)
        version.published_at = now
        version.published_id = actor_id
        version.published_name = actor_name
        version.updated_id = actor_id
        definition.status = DEFINITION_ENABLED
        definition.updated_id = actor_id
        await self.db.flush()
        await self.db.refresh(version)
        return WorkflowVersionOutSchema.model_validate(version)

    async def get_enabled_version(self, definition_id: int) -> WorkflowVersionModel | None:
        """P2.2 启动实例时使用：取已启用定义的当前发布版本。"""
        definition = await self._get_definition_or_404(definition_id)
        if definition.status != DEFINITION_ENABLED:
            return None
        return await self._published_version(definition.id)

    # ------------------------------------------------------------------ #
    # 内部
    # ------------------------------------------------------------------ #
    async def _create_version(
        self,
        definition: WorkflowDefinitionModel,
        document: WorkflowDefinitionDocument,
        *,
        remark: str | None,
        layout: dict | None = None,
    ) -> WorkflowVersionModel:
        latest = (
            await self.db.execute(
                select(func.max(WorkflowVersionModel.version_no)).where(
                    WorkflowVersionModel.definition_id == definition.id
                )
            )
        ).scalar() or 0
        actor_id, _ = self._actor()
        version = WorkflowVersionModel(
            definition_id=definition.id,
            version_no=latest + 1,
            status=VERSION_DRAFT,
            version_slot=VERSION_DRAFT,
            schema_version=document.schema_version,
            definition_json=document.model_dump(mode="json"),
            layout_json=layout,
            remark=remark,
            created_id=actor_id,
            updated_id=actor_id,
        )
        self.db.add(version)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise CustomException(msg="版本号或草稿槽位冲突，请刷新后重试", code=RET.CONFLICT.code) from exc
        self._store_validation(version)
        await self.db.flush()
        await self.db.refresh(version)
        return version

    async def _published_version(self, definition_id: int) -> WorkflowVersionModel | None:
        return (
            await self.db.execute(
                select(WorkflowVersionModel)
                .where(
                    WorkflowVersionModel.definition_id == definition_id,
                    WorkflowVersionModel.status == VERSION_PUBLISHED,
                    WorkflowVersionModel.is_deleted.is_(False),
                )
                .order_by(WorkflowVersionModel.version_no.desc())
                .limit(1)
            )
        ).scalars().first()

    async def _versions_by_definition(self, definition_ids: list[int]) -> dict[int, list[WorkflowVersionModel]]:
        if not definition_ids:
            return {}
        rows = (await self.db.execute(
            select(WorkflowVersionModel)
            .where(
                WorkflowVersionModel.definition_id.in_(definition_ids),
                WorkflowVersionModel.is_deleted.is_(False),
            )
            .order_by(WorkflowVersionModel.version_no.desc())
        )).scalars().all()
        grouped: dict[int, list[WorkflowVersionModel]] = {}
        for row in rows:
            grouped.setdefault(row.definition_id, []).append(row)
        return grouped

    async def _get_definition_or_404(self, id: int, *, for_update: bool = False) -> WorkflowDefinitionModel:
        stmt = select(WorkflowDefinitionModel).where(
            WorkflowDefinitionModel.id == id,
            WorkflowDefinitionModel.is_deleted.is_(False),
        )
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row = (await self.db.execute(stmt)).scalars().first()
        if row is None:
            raise CustomException(msg="流程定义不存在", code=RET.NOT_FOUND.code)
        return row

    async def _get_version_or_404(self, id: int, *, for_update: bool = False) -> WorkflowVersionModel:
        stmt = select(WorkflowVersionModel).where(
            WorkflowVersionModel.id == id,
            WorkflowVersionModel.is_deleted.is_(False),
        )
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row = (await self.db.execute(stmt)).scalars().first()
        if row is None:
            raise CustomException(msg="流程版本不存在", code=RET.NOT_FOUND.code)
        return row

    @staticmethod
    def _ensure_draft(version: WorkflowVersionModel) -> None:
        if version.status != VERSION_DRAFT:
            raise CustomException(msg="已发布版本不可修改，请创建新版本", code=RET.CONFLICT.code)

    def _validate_row(self, version: WorkflowVersionModel) -> WorkflowValidationResultSchema:
        try:
            document = WorkflowDefinitionDocument.model_validate(version.definition_json)
        except ValidationError as exc:
            return WorkflowValidationResultSchema(
                errors=[
                    WorkflowValidationIssueSchema(
                        code="INVALID_DOCUMENT",
                        message=f"流程定义文档结构非法：{exc.errors()[0].get('msg', '未知错误')}",
                    )
                ]
            )
        return validate_definition(document, registered_services=workflow_services)

    def _store_validation(self, version: WorkflowVersionModel) -> None:
        version.validation_result = self._validate_row(version).model_dump(mode="json")

    def _definition_out(
        self, definition: WorkflowDefinitionModel, versions: list[WorkflowVersionModel]
    ) -> WorkflowDefinitionOutSchema:
        latest = versions[0].version_no if versions else None
        published = next((row.version_no for row in versions if row.status == VERSION_PUBLISHED), None)
        return WorkflowDefinitionOutSchema(
            id=definition.id,
            uuid=definition.uuid,
            created_time=definition.created_time,
            updated_time=definition.updated_time,
            is_deleted=definition.is_deleted,
            deleted_time=definition.deleted_time,
            code=definition.code,
            name=definition.name,
            biz_type=definition.biz_type,
            description=definition.description,
            status=definition.status,
            latest_version_no=latest,
            published_version_no=published,
        )

    @staticmethod
    def _checksum(document: dict) -> str:
        canonical = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _actor(self) -> tuple[int, str | None]:
        user = self.auth.user
        if user is None or user.id is None:
            raise CustomException(msg="未登录", code=RET.UNAUTHORIZED.code)
        return user.id, user.name


__all__ = ["WorkflowDefinitionService"]
