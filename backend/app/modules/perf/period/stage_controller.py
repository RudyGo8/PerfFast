"""考核排期 · 阶段控制台路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/schedule/stage` 段。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .stage_schema import (
    StageLaunchOutSchema,
    StageLaunchSchema,
    StageNotifyLogOutSchema,
    StageOutSchema,
    StageOverviewSchema,
    StageRuleSchema,
    StageSwitchSchema,
    StageUpdateSchema,
)
from .stage_service import PeriodStageService

PeriodStageRouter = APIRouter(route_class=OperationLogRoute, prefix="/schedule/stage", tags=["考核排期·阶段"])


@PeriodStageRouter.get("/overview", summary="查询阶段排期总览", response_model=ResponseSchema[StageOverviewSchema])
async def get_stage_overview_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_id: Annotated[int, Query(description="考核周期ID", ge=1)],
) -> JSONResponse:
    result: StageOverviewSchema = await PeriodStageService(auth, db).overview(period_id=period_id)
    return SuccessResponse(data=result, msg="查询阶段排期总览成功")


@PeriodStageRouter.put("/{id}", summary="维护阶段排期", response_model=ResponseSchema[StageOutSchema])
async def update_stage_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="阶段ID", ge=1)],
    data: Annotated[StageUpdateSchema, Body(description="阶段排期参数")],
) -> JSONResponse:
    result: StageOutSchema = await PeriodStageService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result, msg="维护阶段排期成功")


@PeriodStageRouter.patch("/{id}/switch", summary="切换阶段总开关", response_model=ResponseSchema[StageOutSchema])
async def switch_stage_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="阶段ID", ge=1)],
    data: Annotated[StageSwitchSchema, Body(description="开关状态")],
) -> JSONResponse:
    result: StageOutSchema = await PeriodStageService(auth, db).toggle(id=id, data=data)
    return SuccessResponse(data=result, msg="切换阶段总开关成功")


@PeriodStageRouter.put("/{id}/rule", summary="保存催办规则", response_model=ResponseSchema[StageOutSchema])
async def update_stage_rule_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="阶段ID", ge=1)],
    data: Annotated[StageRuleSchema, Body(description="催办规则参数")],
) -> JSONResponse:
    result: StageOutSchema = await PeriodStageService(auth, db).update_rule(id=id, data=data)
    return SuccessResponse(data=result, msg="保存催办规则成功")


@PeriodStageRouter.post("/{id}/remind", summary="立即催办", response_model=ResponseSchema[StageNotifyLogOutSchema])
async def remind_stage_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="阶段ID", ge=1)],
) -> JSONResponse:
    result: StageNotifyLogOutSchema = await PeriodStageService(auth, db).remind(id=id)
    return SuccessResponse(data=result, msg="已发送催办通知")


@PeriodStageRouter.get("/logs", summary="查询通知与催办留痕", response_model=ResponseSchema[list[StageNotifyLogOutSchema]])
async def get_stage_logs_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_id: Annotated[int, Query(description="考核周期ID", ge=1)],
    stage_code: Annotated[str | None, Query(max_length=30, description="阶段码；为空取整周期")] = None,
) -> JSONResponse:
    result: list[StageNotifyLogOutSchema] = await PeriodStageService(auth, db).logs(
        period_id=period_id, stage_code=stage_code
    )
    return SuccessResponse(data=result, msg="查询通知留痕成功")


@PeriodStageRouter.post("/launch", summary="一键发起编制/签约/考核", response_model=ResponseSchema[StageLaunchOutSchema])
async def launch_stage_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:schedule:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StageLaunchSchema, Body(description="一键发起参数")],
) -> JSONResponse:
    result: StageLaunchOutSchema = await PeriodStageService(auth, db).launch(data=data)
    return SuccessResponse(data=result, msg="校验完成" if data.dry_run else "发起成功")
