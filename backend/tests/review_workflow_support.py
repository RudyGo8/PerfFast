"""评价测试夹具：为 SQLite 临时库安装一份可执行的初审流程定义。

审核/校准入口要求真实流程实例；测试库只建业务表时没有种子流程，会以
「流程定义未启用」失败。这里复用生产模板，可只保留运营节点，不影响生产种子或业务代码。
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.review.workflow import REVIEW_INITIAL_BIZ_TYPE, REVIEW_INITIAL_DEFINITION_CODE
from scripts.workflow_templates import review_initial_document


def _document(*, include_emt: bool) -> dict:
    document = review_initial_document()
    if include_emt:
        return document
    nodes = [node for node in document["nodes"] if node["key"] != "emt_calibration"]
    edges = [edge for edge in document["edges"] if "emt_calibration" not in {edge["source"], edge["target"]}]
    edges.append({"key": "e_ops_end", "source": "ops_initial_review", "target": "end"})
    return {**document, "nodes": nodes, "edges": edges}


async def install_review_workflow(db: AsyncSession, *, include_emt: bool = False) -> None:
    """幂等安装 ``review_initial`` 测试流程；可按测试身份选择是否保留 EMT 节点。"""
    definition = await db.scalar(
        select(WorkflowDefinitionModel).where(
            WorkflowDefinitionModel.code == REVIEW_INITIAL_DEFINITION_CODE
        )
    )
    if definition is None:
        definition = WorkflowDefinitionModel(
            code=REVIEW_INITIAL_DEFINITION_CODE,
            name="指标自评初审（测试）",
            biz_type=REVIEW_INITIAL_BIZ_TYPE,
            status="enabled",
        )
        db.add(definition)
        await db.flush()
    elif definition.status != "enabled":
        definition.status = "enabled"
    document = WorkflowDefinitionDocument.model_validate(_document(include_emt=include_emt))
    version = await db.scalar(
        select(WorkflowVersionModel).where(
            WorkflowVersionModel.definition_id == definition.id,
            WorkflowVersionModel.status == "published",
        )
    )
    if version is None:
        db.add(
            WorkflowVersionModel(
                definition_id=definition.id,
                version_no=1,
                status="published",
                version_slot="published",
                schema_version="1.0",
                definition_json=document.model_dump(mode="json"),
            )
        )
    else:
        version.definition_json = document.model_dump(mode="json")
    await db.flush()
