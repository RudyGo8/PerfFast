"""绩效业务 · 经营合约评价域路由。

路由最终前缀：`/perf/review/*` 与 `/perf/summary/*`。
权限码统一 `module_perf:review:<动作>`，与 `backend/sql/sys_menu.json` 的按钮节点一致。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    CrossReviewDeptSchema,
    CrossReviewDimensionSchema,
    CrossReviewQueryParam,
    CrossReviewSubmissionSchema,
    CrossReviewSubmitSchema,
    EvaluationResultSchema,
    InitialReviewApproveSchema,
    InitialReviewGroupSchema,
    InitialReviewRejectSchema,
    PresentationQueryParam,
    PresentationSaveSchema,
    PresentationScoreItemSchema,
    ReviewOptionsSchema,
    ScoreReviewItemSchema,
    ScoreReviewQueryParam,
    ScoreReviewRejectSchema,
    ScoreReviewUpdateSchema,
    SelfEvalBatchSaveSchema,
    SelfEvalHistorySchema,
    SelfEvalListOutSchema,
    SelfEvalQueryParam,
    SummaryCalibrateSchema,
    SummaryCeoReviewSchema,
    SummaryCooReviewSchema,
    SummaryItemSchema,
    SummaryPeriodSchema,
    SummaryQueryParam,
    SummaryRecalculateOutSchema,
    SummaryRuleConfigSchema,
    SummaryRuleOutSchema,
    SummaryStatsSchema,
)
from .service import ReviewService, SummaryService

ReviewRouter = APIRouter(route_class=OperationLogRoute, prefix="/review", tags=["绩效·经营合约评价"])
SummaryRouter = APIRouter(route_class=OperationLogRoute, prefix="/summary", tags=["绩效·绩效汇总"])


# ==================== 下拉选项 ====================


@ReviewRouter.get("/options", summary="评价页周期与部门选项", response_model=ResponseSchema[ReviewOptionsSchema])
async def get_review_options_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """周期全量 + 当前用户可访问部门（评价页专用，避免依赖组织模块权限）。"""
    periods, depts = await ReviewService(auth, db).options()
    return SuccessResponse(data=ReviewOptionsSchema(periods=periods, depts=depts), msg="查询评价页选项成功")


# ==================== 1. 指标自评 ====================


@ReviewRouter.get("/self-evaluation", summary="查询指标自评", response_model=ResponseSchema[SelfEvalListOutSchema])
async def get_self_evaluation_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[SelfEvalQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    """按指标类别分组返回自评；`dept_id` 为空时取可访问的第一个部门。"""
    result = await ReviewService(auth, db).list_self_eval(period_code=search.period_code, dept_id=search.dept_id)
    return SuccessResponse(data=result, msg="查询指标自评成功")


@ReviewRouter.post("/self-evaluation/save", summary="保存自评草稿", response_model=ResponseSchema[dict])
async def save_self_evaluation_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:save"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SelfEvalBatchSaveSchema, Body(description="自评批量保存参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).save_self_eval(data=data)
    return SuccessResponse(data=result, msg="保存自评成功")


@ReviewRouter.post("/self-evaluation/submit", summary="提交自评", response_model=ResponseSchema[dict])
async def submit_self_evaluation_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:submit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SelfEvalBatchSaveSchema, Body(description="自评提交参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).submit_self_eval(data=data)
    return SuccessResponse(data=result, msg="提交自评成功")


@ReviewRouter.post("/self-evaluation/launch-review", summary="发起指标评审", response_model=ResponseSchema[dict])
async def launch_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:launch"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SelfEvalBatchSaveSchema, Body(description="发起评审参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).launch_review(data=data)
    return SuccessResponse(data=result, msg="发起指标评审成功")


@ReviewRouter.get("/self-evaluation/history", summary="查询自评历史记录", response_model=ResponseSchema[list[SelfEvalHistorySchema]])
async def get_self_evaluation_history_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_code: Annotated[str, Query(min_length=1, max_length=20, description="周期编码")],
    dept_id: Annotated[int, Query(ge=1, description="部门ID")],
) -> JSONResponse:
    """草稿保存、提交、发起评审与初审通过/驳回的时间轴（只追加审计）。"""
    result = await ReviewService(auth, db).self_eval_history(period_code=period_code, dept_id=dept_id)
    return SuccessResponse(data=result, msg="查询自评历史记录成功")


@ReviewRouter.get("/result", summary="评价结果契约（contract-evaluation/v1）", response_model=ResponseSchema[EvaluationResultSchema])
async def get_evaluation_result_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_code: Annotated[str, Query(min_length=1, max_length=20, description="周期编码")],
    dept_id: Annotated[int | None, Query(ge=1, description="部门ID；为空返回范围内全部部门")] = None,
) -> JSONResponse:
    """P8 汇总唯一消费入口：字段只允许向后追加，修改语义需提升契约版本。"""
    result = await ReviewService(auth, db).evaluation_result(period_code=period_code, dept_id=dept_id)
    return SuccessResponse(data=result, msg="查询评价结果成功")


# ==================== 2. 指标初评 ====================


@ReviewRouter.get("/initial-review/list", summary="查询待初审列表", response_model=ResponseSchema[list[InitialReviewGroupSchema]])
async def get_initial_review_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_code: Annotated[str | None, Query(max_length=20, description="周期编码")] = None,
) -> JSONResponse:
    result = await ReviewService(auth, db).list_initial_review(period_code=period_code)
    return SuccessResponse(data=result, msg="查询待初审列表成功")


@ReviewRouter.post("/initial-review/approve", summary="初审通过", response_model=ResponseSchema[dict])
async def approve_initial_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:approve"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[InitialReviewApproveSchema, Body(description="初审通过参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).approve_initial_review(data=data)
    return SuccessResponse(data=result, msg="初审通过成功")


@ReviewRouter.post("/initial-review/reject", summary="初审驳回", response_model=ResponseSchema[dict])
async def reject_initial_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:reject"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[InitialReviewRejectSchema, Body(description="初审驳回参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).reject_initial_review(data=data)
    return SuccessResponse(data=result, msg="初审驳回成功")


# ==================== 3. 得分评审 ====================


@ReviewRouter.get("/score-review/list", summary="查询得分评审列表", response_model=ResponseSchema[PageResultSchema[ScoreReviewItemSchema]])
async def get_score_review_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ScoreReviewQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await ReviewService(auth, db).page_score_review(page_no=page.page_no, page_size=page.page_size, search=search)
    return SuccessResponse(data=result, msg="查询得分评审列表成功")


@ReviewRouter.get("/score-review/{id}", summary="查询得分评审详情", response_model=ResponseSchema[ScoreReviewItemSchema])
async def get_score_review_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="得分评审ID", ge=1)],
) -> JSONResponse:
    result = await ReviewService(auth, db).get_score_review(id=id)
    return SuccessResponse(data=result, msg="查询得分评审详情成功")


@ReviewRouter.get("/score-review/{id}/history", summary="查询得分评审历史", response_model=ResponseSchema[list[SelfEvalHistorySchema]])
async def get_score_review_history_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="得分评审ID", ge=1)],
) -> JSONResponse:
    """保存校正、通过、驳回的时间轴（审计只追加，含调整依据）。"""
    result = await ReviewService(auth, db).score_review_history(id=id)
    return SuccessResponse(data=result, msg="查询得分评审历史成功")


@ReviewRouter.patch("/score-review/{id}", summary="保存得分校正", response_model=ResponseSchema[ScoreReviewItemSchema])
async def update_score_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:edit"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="得分评审ID", ge=1)],
    data: Annotated[ScoreReviewUpdateSchema, Body(description="得分校正参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).update_score_review(id=id, data=data)
    return SuccessResponse(data=result, msg="保存得分校正成功")


@ReviewRouter.post("/score-review/{id}/approve", summary="得分评审通过", response_model=ResponseSchema[ScoreReviewItemSchema])
async def approve_score_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:approve"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="得分评审ID", ge=1)],
) -> JSONResponse:
    result = await ReviewService(auth, db).approve_score_review(id=id)
    return SuccessResponse(data=result, msg="得分评审通过成功")


@ReviewRouter.post("/score-review/{id}/reject", summary="得分评审驳回", response_model=ResponseSchema[ScoreReviewItemSchema])
async def reject_score_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:reject"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="得分评审ID", ge=1)],
    data: Annotated[ScoreReviewRejectSchema, Body(description="驳回参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).reject_score_review(id=id, reason=data.reason)
    return SuccessResponse(data=result, msg="得分评审驳回成功")


# ==================== 4. 述职打分 ====================


@ReviewRouter.get("/presentation-score/list", summary="查询述职打分列表", response_model=ResponseSchema[list[PresentationScoreItemSchema]])
async def get_presentation_score_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[PresentationQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await ReviewService(auth, db).list_presentation_scores(period_code=search.period_code, dept_id=search.dept_id)
    return SuccessResponse(data=result, msg="查询述职打分列表成功")


@ReviewRouter.post("/presentation-score/save", summary="保存述职打分", response_model=ResponseSchema[PresentationScoreItemSchema])
async def save_presentation_score_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:present"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[PresentationSaveSchema, Body(description="述职打分参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).save_presentation_score(data=data)
    return SuccessResponse(data=result, msg="保存述职打分成功")


# ==================== 5. 跨部门互评 ====================


@ReviewRouter.get("/cross-review/template", summary="查询互评维度模板", response_model=ResponseSchema[list[CrossReviewDimensionSchema]])
async def get_cross_review_template_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await ReviewService(auth, db).cross_review_template()
    return SuccessResponse(data=result, msg="查询互评模板成功")


@ReviewRouter.get("/cross-review/dept", summary="查询互评部门卡片", response_model=ResponseSchema[list[CrossReviewDeptSchema]])
async def get_cross_review_dept_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[CrossReviewQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await ReviewService(auth, db).list_cross_review_depts(
        period_code=search.period_code, dept_type=search.dept_type, keyword=search.keyword
    )
    return SuccessResponse(data=result, msg="查询互评部门成功")


@ReviewRouter.get("/cross-review/submission", summary="查询我的互评提交", response_model=ResponseSchema[list[CrossReviewSubmissionSchema]])
async def get_cross_review_submission_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[CrossReviewQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await ReviewService(auth, db).list_cross_review_submissions(period_code=search.period_code)
    return SuccessResponse(data=result, msg="查询互评提交成功")


@ReviewRouter.post("/cross-review/submit", summary="提交跨部门互评", response_model=ResponseSchema[dict])
async def submit_cross_review_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:cross"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[CrossReviewSubmitSchema, Body(description="互评提交参数")],
) -> JSONResponse:
    result = await ReviewService(auth, db).submit_cross_review(data=data)
    return SuccessResponse(data=result, msg="提交跨部门互评成功")


# ==================== 6. 绩效汇总 ====================


@SummaryRouter.get("/list", summary="查询绩效汇总列表", response_model=ResponseSchema[PageResultSchema[SummaryItemSchema]])
async def get_summary_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[SummaryQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await SummaryService(auth, db).page(page_no=page.page_no, page_size=page.page_size, search=search)
    return SuccessResponse(data=result, msg="查询绩效汇总成功")


@SummaryRouter.get("/stats", summary="查询绩效汇总统计", response_model=ResponseSchema[SummaryStatsSchema])
async def get_summary_stats_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[SummaryQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await SummaryService(auth, db).stats(search=search)
    return SuccessResponse(data=result, msg="查询绩效汇总统计成功")


@SummaryRouter.post("/recalculate", summary="重新计算绩效汇总", response_model=ResponseSchema[SummaryRecalculateOutSchema])
async def recalculate_summary_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:recalculate"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SummaryPeriodSchema, Body(description="重算参数")],
) -> JSONResponse:
    result = await SummaryService(auth, db).recalculate(period_code=data.period_code)
    return SuccessResponse(data=SummaryRecalculateOutSchema(**result), msg="重新计算绩效汇总成功")


@SummaryRouter.patch("/{id}/calibrate", summary="校准绩效汇总", response_model=ResponseSchema[SummaryItemSchema])
async def calibrate_summary_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:calibrate"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="汇总记录ID", ge=1)],
    data: Annotated[SummaryCalibrateSchema, Body(description="校准参数")],
) -> JSONResponse:
    result = await SummaryService(auth, db).calibrate(id=id, data=data)
    return SuccessResponse(data=result, msg="校准绩效汇总成功")


@SummaryRouter.get("/rule", summary="查询绩效计算规则", response_model=ResponseSchema[SummaryRuleOutSchema | None])
async def get_summary_rule_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_code: Annotated[str | None, Query(max_length=20, description="周期编码；为空取全局默认规则")] = None,
) -> JSONResponse:
    """拉平/加速/封顶/综合权重/PBC 分档口径（业务未确认，按要求走配置，不写死在代码里）。"""
    result = await SummaryService(auth, db).get_rule(period_code=period_code)
    return SuccessResponse(data=result, msg="查询绩效计算规则成功")


@SummaryRouter.put("/rule", summary="保存绩效计算规则", response_model=ResponseSchema[SummaryRuleOutSchema])
async def save_summary_rule_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:recalculate"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SummaryRuleConfigSchema, Body(description="计算规则")],
) -> JSONResponse:
    result = await SummaryService(auth, db).save_rule(data=data)
    return SuccessResponse(data=result, msg="保存绩效计算规则成功")


@SummaryRouter.post("/coo-review", summary="COO 核定", response_model=ResponseSchema[dict])
async def coo_review_summary_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:calibrate"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SummaryCooReviewSchema, Body(description="COO 核定参数")],
) -> JSONResponse:
    result = await SummaryService(auth, db).coo_review(period_code=data.period_code, remark=data.remark)
    return SuccessResponse(data=result, msg="COO 核定成功")


@SummaryRouter.post("/ceo-review", summary="CEO 最终核定", response_model=ResponseSchema[dict])
async def ceo_review_summary_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:archive"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SummaryCeoReviewSchema, Body(description="CEO 核定参数")],
) -> JSONResponse:
    result = await SummaryService(auth, db).ceo_review(data=data)
    return SuccessResponse(data=result, msg="CEO 核定成功")


@SummaryRouter.post("/archive", summary="存档绩效汇总", response_model=ResponseSchema[dict])
async def archive_summary_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_perf:review:archive"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SummaryPeriodSchema, Body(description="存档参数")],
) -> JSONResponse:
    result = await SummaryService(auth, db).archive(period_code=data.period_code)
    return SuccessResponse(data=result, msg="存档绩效汇总成功")
