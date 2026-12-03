"""P2.1 流程定义管理 · 路由。

流程管理与普通业务审批权限完全隔离，使用独立权限码：
- 查询：`module_perf:workflow:query`
- 新建/草稿/编辑：`module_perf:workflow:edit`
- 发布：`module_perf:workflow:publish`
- 启停：`module_perf:workflow:manage`

拥有合约/指标审批权限不代表可以查看或修改流程定义。
本批次只提供 API，不开发流程设计器与流程定义页面。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .workflow_constants import (
    PERM_WORKFLOW_EDIT,
    PERM_WORKFLOW_MANAGE,
    PERM_WORKFLOW_PUBLISH,
    PERM_WORKFLOW_QUERY,
)
from .workflow_registry import workflow_services
from .workflow_schema import (
    WorkflowDefinitionCreateSchema,
    WorkflowDefinitionDetailSchema,
    WorkflowDefinitionOutSchema,
    WorkflowDefinitionQueryParam,
    WorkflowDefinitionUpdateSchema,
    WorkflowValidationResultSchema,
    WorkflowVersionCreateSchema,
    WorkflowVersionDraftSchema,
    WorkflowVersionOutSchema,
    WorkflowVersionSummarySchema,
)
from .workflow_service import WorkflowDefinitionService

WorkflowRouter = APIRouter(route_class=OperationLogRoute, prefix="/workflow", tags=["公共工作流"])


@WorkflowRouter.get(
    "/service-keys",
    summary="查询流程节点可用的服务键",
    response_model=ResponseSchema[list[str]],
    dependencies=[Security(AuthPermission([PERM_WORKFLOW_QUERY]))],
)
async def list_workflow_service_keys_controller() -> JSONResponse:
    return SuccessResponse(data=sorted(workflow_services), msg="查询流程服务键成功")


@WorkflowRouter.get(
    "/definition/list",
    summary="查询流程定义列表",
    response_model=ResponseSchema[PageResultSchema[WorkflowDefinitionOutSchema]],
)
async def get_workflow_definition_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[WorkflowDefinitionQueryParam, Query(description="流程定义查询条件")],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).page(
        page_no=page.page_no, page_size=page.page_size, search=search
    )
    return SuccessResponse(data=result, msg="查询流程定义列表成功")


@WorkflowRouter.post(
    "/definition/create",
    status_code=status.HTTP_201_CREATED,
    summary="新建流程定义",
    response_model=ResponseSchema[WorkflowDefinitionDetailSchema],
)
async def create_workflow_definition_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_EDIT]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[WorkflowDefinitionCreateSchema, Body(description="流程定义创建参数")],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).create(data=data)
    return SuccessResponse(data=result, msg="新建流程定义成功")


@WorkflowRouter.put(
    "/definition/update/{id}",
    summary="修改流程定义元数据",
    response_model=ResponseSchema[WorkflowDefinitionDetailSchema],
)
async def update_workflow_definition_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_EDIT]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程定义ID", ge=1)],
    data: Annotated[WorkflowDefinitionUpdateSchema, Body(description="流程定义修改参数")],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result, msg="修改流程定义成功")


@WorkflowRouter.post(
    "/definition/{id}/enable",
    summary="启用流程定义",
    response_model=ResponseSchema[WorkflowDefinitionOutSchema],
)
async def enable_workflow_definition_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_MANAGE]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程定义ID", ge=1)],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).enable(id=id)
    return SuccessResponse(data=result, msg="启用流程定义成功")


@WorkflowRouter.post(
    "/definition/{id}/disable",
    summary="停用流程定义",
    response_model=ResponseSchema[WorkflowDefinitionOutSchema],
)
async def disable_workflow_definition_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_MANAGE]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程定义ID", ge=1)],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).disable(id=id)
    return SuccessResponse(data=result, msg="停用流程定义成功")


@WorkflowRouter.get(
    "/definition/{id}",
    summary="查询流程定义详情",
    response_model=ResponseSchema[WorkflowDefinitionDetailSchema],
)
async def get_workflow_definition_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程定义ID", ge=1)],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).detail(id=id)
    return SuccessResponse(data=result, msg="查询流程定义详情成功")


@WorkflowRouter.get(
    "/definition/{id}/versions",
    summary="查询流程版本历史",
    response_model=ResponseSchema[list[WorkflowVersionSummarySchema]],
)
async def list_workflow_versions_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程定义ID", ge=1)],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).list_versions(definition_id=id)
    return SuccessResponse(data=result, msg="查询流程版本历史成功")


@WorkflowRouter.post(
    "/definition/{id}/versions",
    status_code=status.HTTP_201_CREATED,
    summary="从已发布版本创建新草稿",
    response_model=ResponseSchema[WorkflowVersionOutSchema],
)
async def create_workflow_version_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_EDIT]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程定义ID", ge=1)],
    data: Annotated[WorkflowVersionCreateSchema, Body(description="版本创建参数")],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).create_version(definition_id=id, data=data)
    return SuccessResponse(data=result, msg="创建流程草稿版本成功")


@WorkflowRouter.get(
    "/version/{id}",
    summary="查询流程版本详情",
    response_model=ResponseSchema[WorkflowVersionOutSchema],
)
async def get_workflow_version_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程版本ID", ge=1)],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).get_version(id=id)
    return SuccessResponse(data=result, msg="查询流程版本详情成功")


@WorkflowRouter.put(
    "/version/{id}",
    summary="保存流程草稿",
    response_model=ResponseSchema[WorkflowVersionOutSchema],
)
async def save_workflow_draft_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_EDIT]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程版本ID", ge=1)],
    data: Annotated[WorkflowVersionDraftSchema, Body(description="流程草稿参数")],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).save_draft(id=id, data=data)
    return SuccessResponse(data=result, msg="保存流程草稿成功")


@WorkflowRouter.post(
    "/version/{id}/validate",
    summary="校验流程定义",
    response_model=ResponseSchema[WorkflowValidationResultSchema],
)
async def validate_workflow_version_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程版本ID", ge=1)],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).validate(id=id)
    return SuccessResponse(data=result, msg="校验流程定义成功")


@WorkflowRouter.post(
    "/version/{id}/publish",
    summary="发布流程版本",
    response_model=ResponseSchema[WorkflowVersionOutSchema],
)
async def publish_workflow_version_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_WORKFLOW_PUBLISH]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="流程版本ID", ge=1)],
) -> JSONResponse:
    result = await WorkflowDefinitionService(auth, db).publish(id=id)
    return SuccessResponse(data=result, msg="发布流程版本成功")
