from typing import Annotated

from fastapi import APIRouter, Depends, File, Path, Security, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter

from .schema import MappingConfirmation, MappingPreview, MappingRequest, MappingResult, MappingUserOption, PeriodOption
from .service import MAX_UPLOAD_SIZE, OrgMappingService, read_mapping_workbook

OrgMappingRouter = APIRouter(prefix="/org-mapping", tags=["绩效周期人员映射"])
ReadAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:dept:query"]))]
WriteAuth = Annotated[AuthSchema, Security(AuthPermission(["module_perf:dept:edit"]))]
Db = Annotated[AsyncSession, Depends(db_getter)]
PeriodId = Annotated[int, Path(ge=1)]


@OrgMappingRouter.get("/periods", response_model=ResponseSchema[list[PeriodOption]])
async def list_mapping_periods(auth: ReadAuth, db: Db):
    return SuccessResponse(data=await OrgMappingService(auth, db).periods())


@OrgMappingRouter.get("/user-options", response_model=ResponseSchema[list[MappingUserOption]])
async def list_mapping_user_options(auth: WriteAuth, db: Db):
    return SuccessResponse(data=await OrgMappingService(auth, db).user_options())


@OrgMappingRouter.get("/{period_id}", response_model=ResponseSchema[MappingResult])
async def get_mapping(period_id: PeriodId, auth: ReadAuth, db: Db):
    return SuccessResponse(data=await OrgMappingService(auth, db).detail(period_id))


@OrgMappingRouter.post("/{period_id}/import-preview", response_model=ResponseSchema[MappingPreview])
async def preview_workbook(period_id: PeriodId, auth: WriteAuth, db: Db, file: Annotated[UploadFile, File()]):
    service = OrgMappingService(auth, db)
    await service._require_editor()
    rows = await run_in_threadpool(read_mapping_workbook, await file.read(MAX_UPLOAD_SIZE + 1))
    return SuccessResponse(data=await service.preview(period_id, rows))


@OrgMappingRouter.post("/{period_id}/preview", response_model=ResponseSchema[MappingPreview])
async def preview_mapping(period_id: PeriodId, auth: WriteAuth, db: Db, payload: MappingRequest):
    return SuccessResponse(data=await OrgMappingService(auth, db).preview(period_id, payload.rows))


@OrgMappingRouter.post("/{period_id}/confirm", response_model=ResponseSchema[MappingResult])
async def confirm_mapping(period_id: PeriodId, auth: WriteAuth, db: Db, payload: MappingConfirmation):
    return SuccessResponse(data=await OrgMappingService(auth, db).confirm(period_id, payload.rows, payload.preview_token))
