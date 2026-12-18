"""绩效业务 · 战略域路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/strategy` 段。
权限码统一 `module_perf:strategy:<query|edit|maintain|export>`：查询类用 `query`，季度监控与支撑度
写入用 `edit`，战略三表维护及其人员选项用 `maintain`，仪表盘导出简报用 `export`。
"""

import urllib.parse
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, StreamResponse, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute
from app.utils.common_util import bytes2file_response

from .strategy_schema import (
    StrategyCloneResultOut,
    StrategyCloneSchema,
    StrategyContractOptionSchema,
    StrategyCreateSchema,
    StrategyDashboardOptions,
    StrategyDashboardOut,
    StrategyDashboardQuery,
    StrategyDeptOptionSchema,
    StrategyImportCheckOut,
    StrategyImportResultOut,
    StrategyImportSchema,
    StrategyL1CreateSchema,
    StrategyL1OutSchema,
    StrategyL1UpdateSchema,
    StrategyL2CreateSchema,
    StrategyL2OutSchema,
    StrategyL2UpdateSchema,
    StrategyMapOut,
    StrategyOutSchema,
    StrategyStatsOutSchema,
    StrategySupportOutSchema,
    StrategySupportQueryParam,
    StrategySupportSaveSchema,
    StrategySyncPeriodOption,
    StrategySyncPreviewOut,
    StrategySyncResultOut,
    StrategySyncSchema,
    StrategyTrackingHistorySchema,
    StrategyTrackingListQuery,
    StrategyTrackingOutSchema,
    StrategyTrackingQueryParam,
    StrategyTrackingSaveResultSchema,
    StrategyTrackingSaveSchema,
    StrategyTrackingStatsOut,
    StrategyTreeQueryParam,
    StrategyUpdateSchema,
    StrategyUserOptionSchema,
)
from .strategy_service import StrategyService

PerfStrategyRouter = APIRouter(
    route_class=OperationLogRoute, prefix="/strategy", tags=["绩效·战略管理"]
)


@PerfStrategyRouter.get(
    "/dashboard",
    summary="查询战略执行总览",
    response_model=ResponseSchema[StrategyDashboardOut],
)
async def get_strategy_dashboard(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[StrategyDashboardQuery, Query()],
) -> JSONResponse:
    return SuccessResponse(data=await StrategyService(auth, db).dashboard(search))


@PerfStrategyRouter.get("/dashboard/export", summary="导出战略执行简报")
async def export_strategy_dashboard_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:export"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[StrategyDashboardQuery, Query()],
) -> StreamingResponse:
    content, filename = await StrategyService(auth, db).dashboard_export(search)
    return StreamResponse(
        data=bytes2file_response(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename={urllib.parse.quote(filename)}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@PerfStrategyRouter.get(
    "/map",
    summary="查询战略地图首屏（选项 + 完整树）",
    response_model=ResponseSchema[StrategyMapOut],
)
async def get_strategy_map_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[StrategyTreeQueryParam, Query(description="战略地图筛选条件")],
) -> JSONResponse:
    result: StrategyMapOut = await StrategyService(auth, db).map(search)
    return SuccessResponse(data=result, msg="查询战略地图成功")


@PerfStrategyRouter.get(
    "/tree",
    summary="查询战略三级树",
    response_model=ResponseSchema[list[StrategyOutSchema]],
)
async def get_strategy_tree_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[StrategyTreeQueryParam, Query(description="战略树筛选条件")],
) -> JSONResponse:
    result: list[StrategyOutSchema] = await StrategyService(auth, db).tree(query=search)
    return SuccessResponse(data=result, msg="查询战略树成功")


@PerfStrategyRouter.get(
    "/filter-options",
    summary="查询策略筛选选项",
    response_model=ResponseSchema[StrategyDashboardOptions],
)
async def get_strategy_filter_options_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: StrategyDashboardOptions = await StrategyService(auth, db).filter_options()
    return SuccessResponse(data=result, msg="查询策略筛选选项成功")


@PerfStrategyRouter.get(
    "/stats",
    summary="查询战略地图统计",
    response_model=ResponseSchema[StrategyStatsOutSchema],
)
async def get_strategy_stats_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    year: Annotated[int | None, Query(ge=1000, le=9999)] = None,
) -> JSONResponse:
    result: StrategyStatsOutSchema = await StrategyService(auth, db).stats(year)
    return SuccessResponse(data=result, msg="查询战略统计成功")


@PerfStrategyRouter.get(
    "/dept-options",
    summary="查询承接部门选项",
    response_model=ResponseSchema[list[StrategyDeptOptionSchema]],
)
async def get_strategy_dept_options_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: list[StrategyDeptOptionSchema] = await StrategyService(
        auth, db
    ).dept_options()
    return SuccessResponse(data=result, msg="查询承接部门成功")


@PerfStrategyRouter.get(
    "/user-options",
    summary="查询人员选项",
    response_model=ResponseSchema[list[StrategyUserOptionSchema]],
)
async def get_strategy_user_options_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: list[StrategyUserOptionSchema] = await StrategyService(
        auth, db
    ).user_options()
    return SuccessResponse(data=result, msg="查询人员选项成功")


@PerfStrategyRouter.get(
    "/options",
    summary="查询部门可承接的二级策略（合约引用契约）",
    response_model=ResponseSchema[list[StrategyContractOptionSchema]],
)
async def get_strategy_contract_options_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    dept_id: Annotated[int, Query(ge=1, description="考核部门ID")],
    year: Annotated[int | None, Query(ge=1000, le=9999)] = None,
    period_id: Annotated[int | None, Query(ge=1)] = None,
) -> JSONResponse:
    result = await StrategyService(auth, db).contract_options(dept_id, year, period_id)
    return SuccessResponse(data=result, msg="查询战略承接成功")


@PerfStrategyRouter.post(
    "/l1",
    status_code=201,
    summary="新建一级策略",
    response_model=ResponseSchema[StrategyL1OutSchema],
)
async def create_strategy_l1_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategyL1CreateSchema, Body(description="一级策略")],
) -> JSONResponse:
    result: StrategyL1OutSchema = await StrategyService(auth, db).create_l1(data=data)
    return SuccessResponse(data=result, msg="新建一级策略成功")


@PerfStrategyRouter.put(
    "/l1/{id}",
    summary="修改一级策略",
    response_model=ResponseSchema[StrategyL1OutSchema],
)
async def update_strategy_l1_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1, description="一级策略ID")],
    data: Annotated[StrategyL1UpdateSchema, Body(description="一级策略")],
) -> JSONResponse:
    result: StrategyL1OutSchema = await StrategyService(auth, db).update_l1(
        id=id, data=data
    )
    return SuccessResponse(data=result, msg="修改一级策略成功")


@PerfStrategyRouter.get(
    "/l2/children",
    summary="按需查询二级策略",
    response_model=ResponseSchema[dict[int, list[StrategyL2OutSchema]]],
)
async def get_strategy_l2_children_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    level1_ids: Annotated[
        list[int], Query(min_length=1, max_length=200, description="一级策略ID列表")
    ],
    include_inactive: Annotated[
        bool, Query(description="包含已停用的二级策略")
    ] = False,
    dept_name: Annotated[
        str | None,
        Query(max_length=200, description="承接部门名称（模糊匹配，与树接口同口径）"),
    ] = None,
) -> JSONResponse:
    result: dict[int, list[StrategyL2OutSchema]] = await StrategyService(
        auth, db
    ).l2_children(level1_ids, include_inactive=include_inactive, dept_name=dept_name)
    return SuccessResponse(data=result, msg="查询二级策略成功")


@PerfStrategyRouter.delete(
    "/l1/{id}", summary="删除一级策略", response_model=ResponseSchema[dict]
)
async def delete_strategy_l1_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1, description="一级策略ID")],
) -> JSONResponse:
    await StrategyService(auth, db).delete_l1(id=id)
    return SuccessResponse(data={"deleted": 1}, msg="删除一级策略成功")


@PerfStrategyRouter.post(
    "/l2",
    status_code=201,
    summary="新建二级策略",
    response_model=ResponseSchema[StrategyL2OutSchema],
)
async def create_strategy_l2_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategyL2CreateSchema, Body(description="二级策略")],
) -> JSONResponse:
    result: StrategyL2OutSchema = await StrategyService(auth, db).create_l2(data=data)
    return SuccessResponse(data=result, msg="新建二级策略成功")


@PerfStrategyRouter.put(
    "/l2/{id}",
    summary="修改二级策略",
    response_model=ResponseSchema[StrategyL2OutSchema],
)
async def update_strategy_l2_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1, description="二级策略ID")],
    data: Annotated[StrategyL2UpdateSchema, Body(description="二级策略")],
) -> JSONResponse:
    result: StrategyL2OutSchema = await StrategyService(auth, db).update_l2(
        id=id, data=data
    )
    return SuccessResponse(data=result, msg="修改二级策略成功")


@PerfStrategyRouter.delete(
    "/l2/{id}", summary="删除二级策略", response_model=ResponseSchema[dict]
)
async def delete_strategy_l2_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1, description="二级策略ID")],
) -> JSONResponse:
    await StrategyService(auth, db).delete_l2(id=id)
    return SuccessResponse(data={"deleted": 1}, msg="删除二级策略成功")


@PerfStrategyRouter.get(
    "/tracking/periods",
    summary="查询季度监控周期列表",
    response_model=ResponseSchema[list[str]],
)
async def get_tracking_periods_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result: list[str] = await StrategyService(auth, db).tracking_periods()
    return SuccessResponse(data=result, msg="查询跟踪周期成功")


@PerfStrategyRouter.get(
    "/tracking/stats",
    summary="查询季度监控统计卡",
    response_model=ResponseSchema[StrategyTrackingStatsOut],
)
async def get_tracking_stats_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[
        StrategyTrackingQueryParam, Query(description="季度监控筛选条件")
    ],
) -> JSONResponse:
    result: StrategyTrackingStatsOut = await StrategyService(auth, db).tracking_stats(
        search
    )
    return SuccessResponse(data=result, msg="查询季度监控统计成功")


@PerfStrategyRouter.get(
    "/tracking",
    summary="查询季度监控列表",
    response_model=ResponseSchema[PageResultSchema[StrategyTrackingOutSchema]],
)
async def get_tracking_list_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[StrategyTrackingListQuery, Query(description="季度监控筛选条件")],
) -> JSONResponse:
    result: PageResultSchema[StrategyTrackingOutSchema] = await StrategyService(
        auth, db
    ).tracking_page(
        page_no=search.page_no,
        page_size=search.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询季度监控列表成功")


@PerfStrategyRouter.get(
    "/tracking/{id}/history",
    summary="查询季度监控历史版本",
    response_model=ResponseSchema[list[StrategyTrackingHistorySchema]],
)
async def get_tracking_history_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    return SuccessResponse(data=await StrategyService(auth, db).tracking_history(id))


@PerfStrategyRouter.post(
    "/tracking/save",
    summary="批量保存季度监控",
    response_model=ResponseSchema[StrategyTrackingSaveResultSchema],
)
async def save_tracking_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategyTrackingSaveSchema, Body(description="季度监控记录列表")],
) -> JSONResponse:
    """季度监控保存。

    权限门禁用 `strategy:edit`（运营/被考核人/编辑者/EMT 均持有），实际可写范围由
    `StrategyService.tracking_save` 按「主数据维护角色 / quarterly_tracking 部门授权」判定。
    旧门禁 `strategy:maintain` 没有任何业务角色持有，只有管理员能保存，与需求不符。
    """
    saved_count: int = await StrategyService(auth, db).tracking_save(data=data)
    result = StrategyTrackingSaveResultSchema(saved_count=saved_count)
    return SuccessResponse(data=result, msg="保存季度监控成功")


@PerfStrategyRouter.get(
    "/support/list",
    summary="查询战略执行支撑度列表",
    response_model=ResponseSchema[PageResultSchema[StrategySupportOutSchema]],
)
async def get_support_list_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[StrategySupportQueryParam, Query(description="支撑度筛选条件")],
) -> JSONResponse:
    result: PageResultSchema[StrategySupportOutSchema] = await StrategyService(
        auth, db
    ).support_page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
    )
    return SuccessResponse(data=result, msg="查询战略支撑度列表成功")


@PerfStrategyRouter.post(
    "/support/save",
    summary="录入或修改战略执行支撑度",
    response_model=ResponseSchema[StrategySupportOutSchema],
)
async def save_support_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategySupportSaveSchema, Body(description="支撑度评分")],
) -> JSONResponse:
    result: StrategySupportOutSchema = await StrategyService(auth, db).support_save(
        data=data
    )
    return SuccessResponse(data=result, msg="保存战略支撑度成功")


# ============================ 年度生命周期：导入 / 克隆 / 同步经营合约 ============================
# 权限门禁用 `strategy:maintain`，服务层再限定为系统管理员与战略管理角色（总裁办运营只读）。
@PerfStrategyRouter.post(
    "/import/check",
    summary="年度策略导入校验预览",
    response_model=ResponseSchema[StrategyImportCheckOut],
)
async def check_strategy_import_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategyImportSchema, Body(description="三表导入数据")],
) -> JSONResponse:
    result: StrategyImportCheckOut = await StrategyService(auth, db).import_check(
        data=data
    )
    return SuccessResponse(data=result, msg="导入校验完成")


@PerfStrategyRouter.post(
    "/import",
    summary="一键导入年度策略",
    response_model=ResponseSchema[StrategyImportResultOut],
)
async def import_strategy_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategyImportSchema, Body(description="三表导入数据")],
) -> JSONResponse:
    result: StrategyImportResultOut = await StrategyService(auth, db).import_strategy(
        data=data
    )
    return SuccessResponse(data=result, msg="导入年度策略成功")


@PerfStrategyRouter.post(
    "/clone-year",
    summary="复制上年初始化新年度",
    response_model=ResponseSchema[StrategyCloneResultOut],
)
async def clone_strategy_year_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategyCloneSchema, Body(description="源年度与目标年度")],
) -> JSONResponse:
    result: StrategyCloneResultOut = await StrategyService(auth, db).clone_year(
        data=data
    )
    return SuccessResponse(data=result, msg="初始化新年度成功")


@PerfStrategyRouter.get(
    "/sync-contracts/periods",
    summary="查询可同步的半年度合约周期",
    response_model=ResponseSchema[list[StrategySyncPeriodOption]],
)
async def list_strategy_sync_periods_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    year: Annotated[int, Query(ge=1000, le=9999, description="战略年度")],
) -> JSONResponse:
    result = await StrategyService(auth, db).sync_periods(year)
    return SuccessResponse(data=result, msg="查询可同步周期成功")


@PerfStrategyRouter.get(
    "/sync-contracts/preview",
    summary="同步战略指标至经营合约预览",
    response_model=ResponseSchema[StrategySyncPreviewOut],
)
async def preview_strategy_sync_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    year: Annotated[int, Query(ge=1000, le=9999, description="战略年度")],
    period_code: Annotated[
        str,
        Query(
            min_length=1, max_length=20, description="目标经营合约周期编码（如 26H1）"
        ),
    ],
) -> JSONResponse:
    result: StrategySyncPreviewOut = await StrategyService(auth, db).sync_preview(
        year, period_code
    )
    return SuccessResponse(data=result, msg="同步预览成功")


@PerfStrategyRouter.post(
    "/sync-contracts",
    summary="同步战略指标至经营合约",
    response_model=ResponseSchema[StrategySyncResultOut],
)
async def sync_strategy_contracts_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategySyncSchema, Body(description="战略年度与目标合约周期")],
) -> JSONResponse:
    result: StrategySyncResultOut = await StrategyService(auth, db).sync_contracts(
        data=data
    )
    return SuccessResponse(data=result, msg="同步战略指标成功")


# ============================ 战略主题维护 ============================
# 注意：通用 `/{id}` 路由必须放在所有具体路径之后，避免 `l1`/`l2` 被当成 ID 解析。
@PerfStrategyRouter.post(
    "",
    status_code=201,
    summary="新建战略主题",
    response_model=ResponseSchema[StrategyOutSchema],
)
async def create_strategy_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[StrategyCreateSchema, Body(description="战略主题")],
) -> JSONResponse:
    result: StrategyOutSchema = await StrategyService(auth, db).create_strategy(
        data=data
    )
    return SuccessResponse(data=result, msg="新建战略主题成功")


@PerfStrategyRouter.put(
    "/{id}", summary="修改战略主题", response_model=ResponseSchema[StrategyOutSchema]
)
async def update_strategy_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1, description="战略ID")],
    data: Annotated[StrategyUpdateSchema, Body(description="战略主题")],
) -> JSONResponse:
    result: StrategyOutSchema = await StrategyService(auth, db).update_strategy(
        id=id, data=data
    )
    return SuccessResponse(data=result, msg="修改战略主题成功")


@PerfStrategyRouter.delete(
    "/{id}", summary="删除战略主题", response_model=ResponseSchema[dict]
)
async def delete_strategy_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:strategy:maintain"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1, description="战略ID")],
) -> JSONResponse:
    await StrategyService(auth, db).delete_strategy(id=id)
    return SuccessResponse(data={"deleted": 1}, msg="删除战略主题成功")
