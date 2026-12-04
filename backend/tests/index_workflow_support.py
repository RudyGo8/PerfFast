"""指标工作流测试夹具：既有用户/角色 + 场景流程定义。

只用于测试环境，不修改生产种子；流程定义编码按 P3.4 场景前缀命名。
"""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.index.constants import (
    INDEX_BIZ_TYPE,
    WORKFLOW_SCENE_CODE_PREFIX,
    WORKFLOW_SCENE_CREATE,
    WORKFLOW_SCENE_DELETE,
    WORKFLOW_SCENE_INCLUSION,
    WORKFLOW_SCENE_UPDATE,
)


def business_auth(
    user_id: int,
    name: str,
    role_code: str = "president_office_ops",
    *,
    kind: str = "role",
    dept_id: int | None = None,
) -> AuthSchema:
    """带实际生效身份的会话；指标发起/审批必须走当前身份。"""
    return AuthSchema(
        user=CoreUserSchema(id=user_id, name=name, dept_id=dept_id),
        identity={"kind": kind, "role_code": role_code, "dept_id": dept_id},
    )


def approval_document(approvals: int, role_code: str = "president_office_ops") -> dict:
    nodes = [{"key": "start", "type": "START", "name": "开始"}]
    edges = []
    previous = "start"
    for index in range(1, approvals + 1):
        key = f"approve_{index}"
        nodes.append(
            {
                "key": key,
                "type": "APPROVAL",
                "name": f"审批节点{index}",
                "handler": {"mode": "ROLE", "role_codes": [role_code]},
                "approve_mode": "ANY",
                "operations": ["approve", "reject"],
                "reject_to": "start",
            }
        )
        edges.append({"key": f"e_{previous}_{key}", "source": previous, "target": key})
        previous = key
    nodes.append({"key": "end", "type": "END", "name": "结束"})
    edges.append({"key": f"e_{previous}_end", "source": previous, "target": "end"})
    return {
        "nodes": nodes,
        "edges": edges,
        "settings": {"resubmit_policy": "allow"},
    }


async def disable_enabled_index_workflows(
    db: AsyncSession, *, keep_codes: set[str] | None = None
) -> None:
    """停用其它启用的指标流程。

    场景流程要求同一场景只有一个启用定义；测试库可能残留上一轮用例或别处配置的
    流程，先停用可避免"多个启用流程"把与流程无关的用例打挂。
    """
    statement = select(WorkflowDefinitionModel.id).where(
        WorkflowDefinitionModel.biz_type == INDEX_BIZ_TYPE,
        WorkflowDefinitionModel.status == "enabled",
        WorkflowDefinitionModel.is_deleted.is_(False),  # noqa: E712
    )
    if keep_codes:
        statement = statement.where(WorkflowDefinitionModel.code.not_in(keep_codes))
    ids = (await db.execute(statement)).scalars().all()
    if ids:
        await db.execute(
            update(WorkflowDefinitionModel)
            .where(WorkflowDefinitionModel.id.in_(ids))
            .values(status="disabled")
        )


async def install_index_workflows(
    db: AsyncSession,
    *,
    approvals: int = 3,
    inclusion_approvals: int = 1,
    suffix: str = "",
) -> dict[str, tuple[WorkflowDefinitionModel, WorkflowVersionModel]]:
    """为四类指标场景各装一份启用且已发布的流程（同一测试库幂等）。"""
    result: dict[str, tuple[WorkflowDefinitionModel, WorkflowVersionModel]] = {}
    codes: set[str] = set()
    for scene in (WORKFLOW_SCENE_CREATE, WORKFLOW_SCENE_UPDATE, WORKFLOW_SCENE_DELETE, WORKFLOW_SCENE_INCLUSION):
        code = f"{WORKFLOW_SCENE_CODE_PREFIX[scene]}{suffix}"
        codes.add(code)
        definition = await db.scalar(
            select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.code == code)
        )
        if definition is None:
            definition = WorkflowDefinitionModel(
                code=code,
                name=f"{scene}测试流程",
                biz_type=INDEX_BIZ_TYPE,
                status="enabled",
            )
            db.add(definition)
            await db.flush()
        elif definition.status != "enabled":
            definition.status = "enabled"
        version = await db.scalar(
            select(WorkflowVersionModel).where(
                WorkflowVersionModel.definition_id == definition.id,
                WorkflowVersionModel.status == "published",
            )
        )
        if version is None:
            document = WorkflowDefinitionDocument.model_validate(
                approval_document(inclusion_approvals if scene == WORKFLOW_SCENE_INCLUSION else approvals)
            )
            version = WorkflowVersionModel(
                definition_id=definition.id,
                version_no=1,
                status="published",
                version_slot="published",
                schema_version="1.0",
                definition_json=document.model_dump(mode="json"),
            )
            db.add(version)
            await db.flush()
        result[scene] = (definition, version)
    await disable_enabled_index_workflows(db, keep_codes=codes)
    return result
