"""发布已确认的经营合约四级审批流程（幂等）。

审批链取自《经营合约管理系统搭建需求》：
总裁办运营初审 → 分管 EMT 审批 → COO 审批 → CEO 审批，任一环节驳回退回被考核人，
重提后从初审重新开始。P2 设计器可保存任意草稿，但 `contract_chain_issues` 注册为
发布前业务校验器：偏离该链路的版本无法发布；本脚本只创建/发布这一份已确认模板。

用法：
    cd backend && uv run python -m scripts.seed_contract_workflow --dry-run
    cd backend && uv run python -m scripts.seed_contract_workflow --apply
"""

from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy 关系映射
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_constants import (
    DEFINITION_ENABLED,
    VERSION_DRAFT,
    VERSION_PUBLISHED,
)
from app.modules.perf.approval.workflow_schema import (
    WorkflowDefinitionCreateSchema,
    WorkflowDefinitionDocument,
    WorkflowDefinitionUpdateSchema,
    WorkflowVersionCreateSchema,
    WorkflowVersionDraftSchema,
)
from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
from app.modules.perf.contract.workflow import (
    CONTRACT_APPROVAL_BASIS,
    CONTRACT_BIZ_TYPE,
    CONTRACT_WORKFLOW_CODE,
    CONTRACT_WORKFLOW_NAME,
    contract_chain_issues,
    contract_workflow_document,
)
from app.modules.system.user.model import UserModel

DESCRIPTION = f"{CONTRACT_APPROVAL_BASIS}：总裁办运营初审 → 分管EMT → COO → CEO；驳回退回被考核人，重提后从初审重新开始。变更需业务确认后重新发布版本。"
REMARK = f"{CONTRACT_APPROVAL_BASIS}固化（P5.1）"


async def _actor(db) -> AuthSchema:
    user = await db.scalar(
        select(UserModel).where(
            UserModel.username == "super",
            UserModel.status == 0,
            UserModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    if user is None:
        raise SystemExit("未找到可用的发布操作人（super）")
    return AuthSchema(user=CoreUserSchema(id=user.id, name=user.name))


async def _sync_description(service: WorkflowDefinitionService, definition: WorkflowDefinitionModel, apply: bool) -> bool:
    """已存在定义的描述若缺失审批依据，同步为当前业务确认版本（只改元数据）。"""
    if definition.description == DESCRIPTION:
        return False
    print("[metadata] 同步定义描述为已确认的审批依据")
    if apply:
        await service.update(definition.id, WorkflowDefinitionUpdateSchema(description=DESCRIPTION))
    return apply


async def _seed(apply: bool) -> None:
    document = contract_workflow_document()
    issues = contract_chain_issues(document)
    if issues:
        raise SystemExit(f"内置流程模板与已确认链路不一致：{issues[0]}")

    engine = create_async_engine(settings.ASYNC_DB_URI)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as db:
            auth = await _actor(db)
            service = WorkflowDefinitionService(auth, db)
            definition = await db.scalar(
                select(WorkflowDefinitionModel).where(
                    WorkflowDefinitionModel.code == CONTRACT_WORKFLOW_CODE,
                    WorkflowDefinitionModel.is_deleted.is_(False),  # noqa: E712
                )
            )
            if definition is None:
                print(f"[create] {CONTRACT_WORKFLOW_CODE} v1（草稿→发布）")
                if apply:
                    detail = await service.create(
                        WorkflowDefinitionCreateSchema(
                            code=CONTRACT_WORKFLOW_CODE,
                            name=CONTRACT_WORKFLOW_NAME,
                            biz_type=CONTRACT_BIZ_TYPE,
                            description=DESCRIPTION,
                            definition_json=document,
                        )
                    )
                    draft = next((item for item in detail.versions if item.status == VERSION_DRAFT), None)
                    if draft is None:
                        raise SystemExit("创建定义后未生成草稿版本")
                    await service.save_draft(
                        draft.id,
                        WorkflowVersionDraftSchema(definition_json=document, remark=REMARK),
                    )
                    await service.publish(draft.id)
                    await db.commit()
                print("[ok] 已发布" if apply else "[dry-run] 将创建并发布 v1")
                return

            published = await db.scalar(
                select(WorkflowVersionModel)
                .where(
                    WorkflowVersionModel.definition_id == definition.id,
                    WorkflowVersionModel.status == VERSION_PUBLISHED,
                    WorkflowVersionModel.version_slot == VERSION_PUBLISHED,
                    WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(WorkflowVersionModel.version_no.desc())
            )
            if published is not None:
                current = WorkflowDefinitionDocument.model_validate(published.definition_json)
                current_issues = contract_chain_issues(current)
                if current_issues:
                    raise SystemExit(f"已发布版本 v{published.version_no} 与已确认链路不一致，拒绝覆盖：{current_issues[0]}")
                metadata_changed = await _sync_description(service, definition, apply)
                if definition.status != DEFINITION_ENABLED:
                    print("[enable] 定义已发布但未启用，切换为 enabled")
                    if apply:
                        await service.enable(definition.id)
                        await db.commit()
                elif metadata_changed:
                    await db.commit()
                else:
                    print(f"[noop] 已发布 v{published.version_no} 且已启用")
                return

            draft = await db.scalar(
                select(WorkflowVersionModel)
                .where(
                    WorkflowVersionModel.definition_id == definition.id,
                    WorkflowVersionModel.status == VERSION_DRAFT,
                    WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(WorkflowVersionModel.version_no.desc())
            )
            await _sync_description(service, definition, apply)
            draft_id = draft.id if draft is not None else None
            if draft is None:
                print("[version] 创建新草稿版本")
                if apply:
                    created = await service.create_version(definition.id, WorkflowVersionCreateSchema(remark=REMARK))
                    draft_id = created.id
            print(f"[publish] v{draft.version_no if draft is not None else 'new'}")
            if apply:
                if draft_id is None:
                    raise SystemExit("创建草稿版本失败")
                await service.save_draft(
                    draft_id,
                    WorkflowVersionDraftSchema(definition_json=document, remark=REMARK),
                )
                await service.publish(draft_id)
                await db.commit()
            print("[ok] 已发布" if apply else "[dry-run] 将发布草稿版本")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="发布经营合约四级审批流程")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="只打印将要执行的动作（默认）")
    group.add_argument("--apply", action="store_true", help="实际写入数据库")
    args = parser.parse_args()
    asyncio.run(_seed(apply=args.apply))


if __name__ == "__main__":
    main()
