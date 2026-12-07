"""标准业务流程定义的幂等初始化（部署激活时执行）。

六个定义来自业务已确认的模板：
- `contract_approval`：经营合约四级审批链；
- `index_create/index_update/index_delete/index_inclusion`：指标增删改与收录；
- `review_initial`：指标自评初审与校准。

规则：
- 定义不存在：新建 enabled 定义并发布 v1（写校验结果、checksum、发布时间）；
- 已有已发布版本：完全跳过，不覆盖设计器里的人工调整；
- 只有草稿/归档、没有已发布版本：追加下一个版本并发布，草稿保留；
- 指定审批人/抄送人按用户名在目标库解析，缺失则整体阻断且不写库，绝不复制开发环境用户 ID。

用法：
    cd backend && uv run python -m scripts.seed_workflows --dry-run
    cd backend && uv run python -m scripts.seed_workflows --apply
    # 目标库默认取 env/.env.<ENVIRONMENT>；隔离库用 --target-url 覆盖
"""

from __future__ import annotations

import argparse
import asyncio
import os
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_constants import (
    DEFINITION_ENABLED,
    VERSION_PUBLISHED,
)
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
from app.modules.perf.approval.workflow_validation import validate_definition
from app.modules.perf.contract.workflow import (
    CONTRACT_APPROVAL_BASIS,
    CONTRACT_BIZ_TYPE,
    CONTRACT_WORKFLOW_CODE,
    CONTRACT_WORKFLOW_NAME,
    contract_workflow_document,
)
from app.modules.perf.index.constants import INDEX_BIZ_TYPE
from app.modules.system.user.model import UserModel
from scripts.verify_workflows import verify_definitions
from scripts.workflow_templates import (
    INDEX_APPROVER_NAME,
    INDEX_APPROVER_USERNAME,
    INDEX_CC_NAME,
    INDEX_CC_USERNAME,
    INDEX_DEFINITION_DESCRIPTION,
    REVIEW_BIZ_TYPE,
    REVIEW_DEFINITION_CODE,
    REVIEW_DEFINITION_DESCRIPTION,
    REVIEW_DEFINITION_NAME,
    SCENE_NAMES,
    build_index_documents,
    review_initial_document,
)

PUBLISHER_NAME = "系统初始化"
VERSION_REMARK = "标准业务流程初始化"
CONTRACT_DESCRIPTION = f"{CONTRACT_APPROVAL_BASIS}；部署初始化固化，变更需重新发布版本。"


@dataclass(frozen=True)
class StandardDefinition:
    code: str
    name: str
    biz_type: str
    description: str
    document: WorkflowDefinitionDocument


def _build_definitions(approver_id: int, cc_id: int) -> list[StandardDefinition]:
    index_documents = build_index_documents(approver_id, cc_id)
    return [
        StandardDefinition(
            code=CONTRACT_WORKFLOW_CODE,
            name=CONTRACT_WORKFLOW_NAME,
            biz_type=CONTRACT_BIZ_TYPE,
            description=CONTRACT_DESCRIPTION,
            document=contract_workflow_document(),
        ),
        *[
            StandardDefinition(
                code=f"index_{scene}",
                name=SCENE_NAMES[scene],
                biz_type=INDEX_BIZ_TYPE,
                description=INDEX_DEFINITION_DESCRIPTION,
                document=document,
            )
            for scene, document in index_documents.items()
        ],
        StandardDefinition(
            code=REVIEW_DEFINITION_CODE,
            name=REVIEW_DEFINITION_NAME,
            biz_type=REVIEW_BIZ_TYPE,
            description=REVIEW_DEFINITION_DESCRIPTION,
            document=WorkflowDefinitionDocument.model_validate(review_initial_document()),
        ),
    ]


async def _active_user_id(db: AsyncSession, username: str) -> int | None:
    """按稳定用户名解析启用账号；同名工号必须唯一。"""
    ids = (
        await db.execute(
            select(UserModel.id).where(
                UserModel.username == username,
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    return int(ids[0]) if len(ids) == 1 else None


def _validate(document: WorkflowDefinitionDocument) -> None:
    result = validate_definition(document)
    if not result.publishable:
        issues = "；".join(issue.message for issue in result.issues)
        raise SystemExit(f"流程定义校验未通过：{issues}")


async def _ensure_definition(db: AsyncSession, spec: StandardDefinition, *, apply: bool) -> str:
    definition = await db.scalar(
        select(WorkflowDefinitionModel).where(
            WorkflowDefinitionModel.code == spec.code,
            WorkflowDefinitionModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    if definition is None:
        deleted = await db.scalar(
            select(WorkflowDefinitionModel).where(
                WorkflowDefinitionModel.code == spec.code,
                WorkflowDefinitionModel.is_deleted.is_(True),  # noqa: E712
            )
        )
        if deleted is not None:
            return f"[blocked] 同编码定义 id={deleted.id} 已被删除，唯一约束不允许重建，需人工恢复或改名"
    if definition is not None:
        published = await db.scalar(
            select(WorkflowVersionModel).where(
                WorkflowVersionModel.definition_id == definition.id,
                WorkflowVersionModel.status == VERSION_PUBLISHED,
                WorkflowVersionModel.version_slot == VERSION_PUBLISHED,
                WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
            )
        )
        if published is not None:
            return f"[skip] 已发布 v{published.version_no}，保持现状"
        occupied = await db.scalar(
            select(WorkflowVersionModel).where(
                WorkflowVersionModel.definition_id == definition.id,
                WorkflowVersionModel.version_slot == VERSION_PUBLISHED,
                WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
            )
        )
        if occupied is not None:
            return f"[blocked] 发布槽位被 v{occupied.version_no}（{occupied.status}）占用，需人工核对"
        published_any = await db.scalar(
            select(WorkflowVersionModel).where(
                WorkflowVersionModel.definition_id == definition.id,
                WorkflowVersionModel.status == VERSION_PUBLISHED,
                WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
            )
        )
        if published_any is not None:
            return f"[blocked] v{published_any.version_no} 状态为已发布但未占用发布槽位，需人工核对"
        if definition.status != DEFINITION_ENABLED:
            return f"[blocked] 定义未启用（status={definition.status}）"
        latest = await db.scalar(
            select(func.max(WorkflowVersionModel.version_no)).where(
                WorkflowVersionModel.definition_id == definition.id,
                WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
            )
        )
        version_no = int(latest or 0) + 1
        if not apply:
            return f"[dry-run] 为已有定义追加并发布 v{version_no}（草稿保留）"
    else:
        version_no = 1
        if not apply:
            return "[dry-run] 新建定义并发布 v1"
        definition = WorkflowDefinitionModel(
            code=spec.code,
            name=spec.name,
            biz_type=spec.biz_type,
            description=spec.description,
            status=DEFINITION_ENABLED,
        )
        db.add(definition)
        await db.flush()

    payload = spec.document.model_dump(mode="json")
    result = validate_definition(spec.document)
    db.add(
        WorkflowVersionModel(
            definition_id=definition.id,
            version_no=version_no,
            status=VERSION_PUBLISHED,
            version_slot=VERSION_PUBLISHED,
            schema_version=spec.document.schema_version,
            definition_json=payload,
            checksum=WorkflowDefinitionService._checksum(payload),
            validation_result=result.model_dump(mode="json"),
            remark=VERSION_REMARK,
            published_at=datetime.now(UTC),
            published_name=PUBLISHER_NAME,
        )
    )
    return f"[apply] 已发布 v{version_no}"


async def run(apply: bool, target_url: str | None = None) -> int:
    from app.config.setting import settings

    engine, session_factory = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    if engine is not None:
        print(f"目标库：{engine.url.host or '本地'}/{engine.url.database}")
    else:
        print(f"目标库：{settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}")
    print(f"模式：{'--apply（写库）' if apply else '--dry-run（只校验，不写库）'}")
    try:
        async with session_factory() as db:
            workflow_tables_exist = True
            if not apply:
                if db.get_bind().dialect.name == "postgresql":
                    await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
                connection = await db.connection()
                tables = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
                workflow_tables = {WorkflowDefinitionModel.__tablename__, WorkflowVersionModel.__tablename__}
                if set(tables) & workflow_tables and not workflow_tables.issubset(tables):
                    print("[blocked] 流程表结构不完整")
                    return 1
                workflow_tables_exist = workflow_tables.issubset(tables)

            approver_id = await _active_user_id(db, INDEX_APPROVER_USERNAME)
            cc_id = await _active_user_id(db, INDEX_CC_USERNAME)
            missing = []
            if approver_id is None:
                missing.append(f"{INDEX_APPROVER_NAME}（username {INDEX_APPROVER_USERNAME}）")
            if cc_id is None:
                missing.append(f"{INDEX_CC_NAME}（username {INDEX_CC_USERNAME}）")
            if missing:
                print(f"[blocked] 目标库缺少唯一启用账号：{'、'.join(missing)}；指标四个流程不创建，未写库")
                for scene in SCENE_NAMES:
                    print(f"  index_{scene}：待人员补齐后重试")
                return 1

            outcomes: dict[str, str] = {}
            planned: dict[str, WorkflowDefinitionDocument] = {}
            for spec in _build_definitions(approver_id, cc_id):
                _validate(spec.document)
                if workflow_tables_exist:
                    outcome = await _ensure_definition(db, spec, apply=apply)
                else:
                    outcome = "[dry-run] 迁移建表后新建定义并发布 v1"
                if outcome.startswith("[blocked]"):
                    print(f"  {spec.code}：{outcome}")
                    return 1
                if outcome.startswith("[dry-run]"):
                    planned[spec.code] = spec.document
                outcomes[spec.code] = outcome

            if apply:
                await db.flush()
            if await verify_definitions(db, planned=planned):
                print("校验失败，未保存本次流程变更")
                return 1
            if apply:
                await db.commit()
            for code, outcome in outcomes.items():
                print(f"  {code}：{outcome}")
    finally:
        if engine is not None:
            await engine.dispose()
    if not apply:
        print("校验：dry-run 未写库；加 --apply 生效")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="标准业务流程定义初始化（幂等），默认 --dry-run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只校验不写库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入目标库")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings",
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(run(apply=args.apply, target_url=args.target_url))
    except SQLAlchemyError as exc:
        raise SystemExit(f"标准业务流程检查失败（{type(exc).__name__}），请核对数据库连接与表结构") from None
    raise SystemExit(result)


if __name__ == "__main__":
    main()
