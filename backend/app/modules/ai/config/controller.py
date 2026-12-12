"""AI 通用配置 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/ai` 拼接：
- `/ai/model/*`：大模型接入配置
- `/ai/prompt/*`：Prompt 模板

权限沿用菜单里已定义的两枚配置权限，不新增权限码。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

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
    ModelBindingIn,
    ModelBindingOut,
    ModelProbeOut,
    ModelPurpose,
    ModelUsageOut,
)
from .service import AiModelConfigService, AiPromptTemplateService

AiModelConfigRouter = APIRouter(route_class=OperationLogRoute, prefix="/model", tags=["AI·模型配置"])
AiPromptTemplateRouter = APIRouter(route_class=OperationLogRoute, prefix="/prompt", tags=["AI·Prompt 配置"])


@AiModelConfigRouter.get("/bindings", summary="查询模型用途绑定", response_model=ResponseSchema[list[ModelBindingOut]])
async def model_bindings_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    return SuccessResponse(data=await AiModelConfigService(auth, db).bindings())


@AiModelConfigRouter.put("/bindings/{id}", summary="更新模型用途绑定", response_model=ResponseSchema[list[ModelBindingOut]])
async def update_model_bindings_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1)],
    data: ModelBindingIn,
) -> JSONResponse:
    return SuccessResponse(data=await AiModelConfigService(auth, db).bind(id, data.purposes), msg="已保存模型用途")


@AiModelConfigRouter.get("/effective", summary="查询生效模型", response_model=ResponseSchema[list[EffectiveModelOut]])
async def effective_models_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    return SuccessResponse(data=await AiModelConfigService(auth, db).effective_models())


@AiModelConfigRouter.post("/probe", summary="测试生效模型", response_model=ResponseSchema[ModelProbeOut])
async def probe_effective_model_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    purpose: ModelPurpose,
) -> JSONResponse:
    return SuccessResponse(data=await AiModelConfigService(auth, db).probe(None, purpose))


@AiModelConfigRouter.post("/probe/{id}", summary="测试模型连通性", response_model=ResponseSchema[ModelProbeOut])
async def probe_model_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1)],
    purpose: ModelPurpose = "main",
) -> JSONResponse:
    return SuccessResponse(data=await AiModelConfigService(auth, db).probe(id, purpose))


@AiModelConfigRouter.get("/usage", summary="查询模型调用统计", response_model=ResponseSchema[list[ModelUsageOut]])
async def model_usage_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    days: Annotated[int, Query(ge=1, le=30)] = 7,
) -> JSONResponse:
    return SuccessResponse(data=await AiModelConfigService(auth, db).usage(days))


@AiModelConfigRouter.get("/list", summary="查询模型配置列表", response_model=ResponseSchema[PageResultSchema[AiModelConfigOutSchema]])
async def get_model_config_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[AiModelConfigQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await AiModelConfigService(auth, db).page(page_no=page.page_no, page_size=page.page_size, search=search)
    return SuccessResponse(data=result, msg="查询模型配置成功")


@AiModelConfigRouter.get("/detail/{id}", summary="查询模型配置详情", response_model=ResponseSchema[AiModelConfigOutSchema])
async def get_model_config_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="配置ID", ge=1)],
) -> JSONResponse:
    result = await AiModelConfigService(auth, db).detail(id=id)
    return SuccessResponse(data=result, msg="查询模型配置详情成功")


@AiModelConfigRouter.post("/create", status_code=status.HTTP_201_CREATED, summary="新增模型配置", response_model=ResponseSchema[AiModelConfigOutSchema])
async def create_model_config_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AiModelConfigCreateSchema, Body(description="模型配置参数")],
) -> JSONResponse:
    result = await AiModelConfigService(auth, db).create(data=data)
    return SuccessResponse(data=result, msg="新增模型配置成功")


@AiModelConfigRouter.put("/update/{id}", summary="修改模型配置", response_model=ResponseSchema[AiModelConfigOutSchema])
async def update_model_config_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="配置ID", ge=1)],
    data: Annotated[AiModelConfigUpdateSchema, Body(description="模型配置修改参数")],
) -> JSONResponse:
    result = await AiModelConfigService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result, msg="修改模型配置成功")


@AiModelConfigRouter.patch("/default/{id}", summary="设为默认模型", response_model=ResponseSchema[AiModelConfigOutSchema])
async def set_default_model_config_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="配置ID", ge=1)],
) -> JSONResponse:
    result = await AiModelConfigService(auth, db).set_default(id=id)
    return SuccessResponse(data=result, msg="设为默认模型成功")


@AiModelConfigRouter.delete("/delete", summary="删除模型配置", response_model=ResponseSchema[dict])
async def delete_model_config_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:model:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    ids: Annotated[list[int], Body(description="配置ID列表")],
) -> JSONResponse:
    await AiModelConfigService(auth, db).delete(ids=ids)
    return SuccessResponse(data={"deleted": len(ids)}, msg="删除模型配置成功")


@AiPromptTemplateRouter.get("/list", summary="查询 Prompt 模板列表", response_model=ResponseSchema[PageResultSchema[AiPromptTemplateOutSchema]])
async def get_prompt_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:prompt:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[AiPromptTemplateQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await AiPromptTemplateService(auth, db).page(page_no=page.page_no, page_size=page.page_size, search=search)
    return SuccessResponse(data=result, msg="查询 Prompt 模板成功")


@AiPromptTemplateRouter.get("/detail/{id}", summary="查询 Prompt 模板详情", response_model=ResponseSchema[AiPromptTemplateOutSchema])
async def get_prompt_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:prompt:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="模板ID", ge=1)],
) -> JSONResponse:
    result = await AiPromptTemplateService(auth, db).detail(id=id)
    return SuccessResponse(data=result, msg="查询 Prompt 模板详情成功")


@AiPromptTemplateRouter.post("/create", status_code=status.HTTP_201_CREATED, summary="新增 Prompt 模板", response_model=ResponseSchema[AiPromptTemplateOutSchema])
async def create_prompt_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:prompt:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AiPromptTemplateCreateSchema, Body(description="Prompt 模板参数")],
) -> JSONResponse:
    result = await AiPromptTemplateService(auth, db).create(data=data)
    return SuccessResponse(data=result, msg="新增 Prompt 模板成功")


@AiPromptTemplateRouter.put("/update/{id}", summary="修改 Prompt 模板", response_model=ResponseSchema[AiPromptTemplateOutSchema])
async def update_prompt_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:prompt:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="模板ID", ge=1)],
    data: Annotated[AiPromptTemplateUpdateSchema, Body(description="Prompt 模板修改参数")],
) -> JSONResponse:
    result = await AiPromptTemplateService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result, msg="修改 Prompt 模板成功")


@AiPromptTemplateRouter.delete("/delete", summary="删除 Prompt 模板", response_model=ResponseSchema[dict])
async def delete_prompt_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_ai:prompt:config"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    ids: Annotated[list[int], Body(description="模板ID列表")],
) -> JSONResponse:
    await AiPromptTemplateService(auth, db).delete(ids=ids)
    return SuccessResponse(data={"deleted": len(ids)}, msg="删除 Prompt 模板成功")
