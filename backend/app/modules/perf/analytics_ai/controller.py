"""P9 智析 / 智数路由。

- 智析：概览、趋势、贡献、风险、报告，权限沿用 ``module_perf:review:query``；
  数据范围与汇总角色由 ``SummaryService`` / ``resolve_scope_dept_ids`` 在服务层判定。
- 智数：质量、覆盖、需求建议、自然语言受控查询、统计口径问答，按各自业务权限挂载。
- 所有接口只读，不写正式绩效/需求/评数据。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    AnalyticsAiQuery,
    AnalyticsContributionOut,
    AnalyticsOverviewOut,
    AnalyticsReportOut,
    AnalyticsReportRequest,
    AnalyticsRiskOut,
    AnalyticsTrendOut,
    CoverageOut,
    DataQualityOut,
    DataQueryOut,
    DataQueryRequest,
    DemandSuggestionOut,
    MetricDefinitionOut,
    MetricDefinitionRequest,
)
from .service import AnalyticsAiService, DataAiService

AnalyticsAiRouter = APIRouter(
    route_class=OperationLogRoute, prefix="/analytics/ai", tags=["绩效分析 AI（智析）"]
)
DataAiRouter = APIRouter(
    route_class=OperationLogRoute, prefix="/data/ai", tags=["数据智能 AI（智数）"]
)

ANALYTICS_PERMISSIONS = ["module_perf:review:query"]
QUALITY_PERMISSIONS = ["module_perf:data_quality:query"]
DEMAND_PERMISSIONS = ["module_perf:demand:query"]
QUERY_PERMISSIONS = ["module_perf:dashboard:query"]
INDEX_PERMISSIONS = ["module_perf:index:query"]


@AnalyticsAiRouter.post(
    "/overview",
    summary="绩效分析概览（部门/组织/指标达成/缺口）",
    response_model=ResponseSchema[AnalyticsOverviewOut],
)
async def analytics_overview_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(ANALYTICS_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AnalyticsAiQuery, Body(description="周期、部门与组织类型")],
) -> JSONResponse:
    return SuccessResponse(data=await AnalyticsAiService(auth, db).overview(data), msg="绩效分析概览完成")


@AnalyticsAiRouter.post(
    "/trend",
    summary="趋势与对比（同比/环比/部门对比/自评与最终）",
    response_model=ResponseSchema[AnalyticsTrendOut],
)
async def analytics_trend_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(ANALYTICS_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AnalyticsAiQuery, Body(description="周期、部门与组织类型")],
) -> JSONResponse:
    return SuccessResponse(data=await AnalyticsAiService(auth, db).trend(data), msg="趋势分析完成")


@AnalyticsAiRouter.post(
    "/contribution",
    summary="指标贡献分解（自评→最终或部门与基准）",
    response_model=ResponseSchema[AnalyticsContributionOut],
)
async def analytics_contribution_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(ANALYTICS_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AnalyticsAiQuery, Body(description="周期、部门与组织类型")],
) -> JSONResponse:
    return SuccessResponse(data=await AnalyticsAiService(auth, db).contribution(data), msg="贡献分析完成")


@AnalyticsAiRouter.post(
    "/risks",
    summary="绩效风险诊断（RulePack performance-analysis/v1）",
    response_model=ResponseSchema[AnalyticsRiskOut],
)
async def analytics_risk_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(ANALYTICS_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AnalyticsAiQuery, Body(description="周期、部门与组织类型")],
) -> JSONResponse:
    return SuccessResponse(data=await AnalyticsAiService(auth, db).risks(data), msg="风险诊断完成")


@AnalyticsAiRouter.post(
    "/report",
    summary="智能绩效报告（确定性统计 + 可选润色）",
    response_model=ResponseSchema[AnalyticsReportOut],
)
async def analytics_report_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(ANALYTICS_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AnalyticsReportRequest, Body(description="报告类型、范围与语义开关")],
) -> JSONResponse:
    return SuccessResponse(data=await AnalyticsAiService(auth, db).report(data), msg="绩效报告生成完成")


@DataAiRouter.post(
    "/quality",
    summary="数据质量诊断（六维：完整性/唯一性/一致性/时效性/有效性/可追溯性）",
    response_model=ResponseSchema[DataQualityOut],
)
async def data_quality_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(QUALITY_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AnalyticsAiQuery, Body(description="周期、部门与组织类型")],
) -> JSONResponse:
    return SuccessResponse(data=await DataAiService(auth, db).quality(data), msg="数据质量诊断完成")


@DataAiRouter.post(
    "/coverage",
    summary="指标与数据证据覆盖分析",
    response_model=ResponseSchema[CoverageOut],
)
async def data_coverage_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(QUALITY_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AnalyticsAiQuery, Body(description="周期、部门与组织类型")],
) -> JSONResponse:
    return SuccessResponse(data=await DataAiService(auth, db).coverage(data), msg="证据覆盖分析完成")


@DataAiRouter.post(
    "/demand-suggestions",
    summary="数据需求草稿建议（只返回建议，不创建需求）",
    response_model=ResponseSchema[DemandSuggestionOut],
)
async def data_demand_suggestion_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(DEMAND_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[AnalyticsAiQuery, Body(description="周期与部门")],
) -> JSONResponse:
    return SuccessResponse(data=await DataAiService(auth, db).demand_suggestions(data), msg="数据需求建议生成完成")


@DataAiRouter.post(
    "/query",
    summary="自然语言受控结构化查询（主题白名单，不执行自由 SQL）",
    response_model=ResponseSchema[DataQueryOut],
)
async def data_query_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(QUERY_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[DataQueryRequest, Body(description="问题、周期、部门与条数上限")],
) -> JSONResponse:
    return SuccessResponse(data=await DataAiService(auth, db).query(data), msg="数据查询完成")


@DataAiRouter.post(
    "/definition",
    summary="统计口径问答（指标定义/计算/来源/版本）",
    response_model=ResponseSchema[MetricDefinitionOut],
)
async def data_definition_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(INDEX_PERMISSIONS))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[MetricDefinitionRequest, Body(description="指标名称与周期")],
) -> JSONResponse:
    result = await DataAiService(auth, db).definition(data.keyword, data.period_code)
    return SuccessResponse(data=result, msg="统计口径查询完成")


__all__ = ["AnalyticsAiRouter", "DataAiRouter"]
