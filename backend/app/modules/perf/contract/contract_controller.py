"""经营合约 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/contract` 段。
权限码统一三段式 `module_perf:contract:<操作>`，与 `backend/sql/sys_menu.json` 的按钮节点一致。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute
from app.modules.perf.inbox.constants import PERM_INBOX_QUERY
from app.modules.perf.inbox.service import InboxService

from .contract_schema import (
    ContractApprovalStatsOutSchema,
    ContractApproveSchema,
    ContractArchiveOutSchema,
    ContractArchiveSchema,
    ContractBatchSubmitOutSchema,
    ContractBatchSubmitSchema,
    ContractDetailOutSchema,
    ContractEvaluationBatchLaunchOutSchema,
    ContractEvaluationBatchLaunchSchema,
    ContractEvaluationLaunchSchema,
    ContractLegacyResetSchema,
    ContractLibraryOptionSchema,
    ContractLibraryQueryParam,
    ContractOptionsOutSchema,
    ContractOutSchema,
    ContractPendingSignQueryParam,
    ContractQueryParam,
    ContractRejectSchema,
    ContractRemindBatchSchema,
    ContractRemindOutSchema,
    ContractRemindSchema,
    ContractSignedOutSchema,
    ContractSignedQueryParam,
    ContractSignInitiateBatchOutSchema,
    ContractSignInitiateBatchSchema,
    ContractSignInitiateSchema,
    ContractSignRejectSchema,
    ContractSignSchema,
    ContractStatsOutSchema,
    ContractStrategyOptionSchema,
    ContractSubmitSchema,
    ContractTargetSaveSchema,
    ContractTargetSheetOutSchema,
    ContractTargetSheetQueryParam,
    ContractTrackingOutSchema,
    ContractTrackingQueryParam,
    ContractTrackingSaveSchema,
    ContractTransferSchema,
    ContractVersionOutSchema,
)
from .contract_service import ContractService
from .contract_tracking_service import ContractTrackingService

ContractRouter = APIRouter(
    route_class=OperationLogRoute, prefix="/contract", tags=["经营合约"]
)


@ContractRouter.get(
    "/task/detail/{id}",
    summary="按待办身份查询合约详情",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def get_contract_task_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1)],
    task_id: Annotated[int | None, Query(ge=1)] = None,
) -> JSONResponse:
    biz_type = "contract_sign" if task_id is None else "contract"
    operation = "sign" if task_id is None else "approve"
    task_auth = await InboxService(auth, db).task_auth(
        biz_type,
        id,
        permission=f"module_perf:contract:{operation}",
        task_id=task_id,
    )
    await AuthPermission(["module_perf:contract:query"])(task_auth)
    return SuccessResponse(data=await ContractService(task_auth, db).detail(id=id))


@ContractRouter.post(
    "/task/{task_id}/approve",
    summary="按待办身份审批合约",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def approve_contract_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    task_id: Annotated[int, Path(ge=1)],
    data: ContractApproveSchema,
) -> JSONResponse:
    task_auth = await InboxService(auth, db).task_auth(
        "contract",
        data.contract_id,
        permission="module_perf:contract:approve",
        task_id=task_id,
    )
    result = await ContractService(task_auth, db).approve(
        data, expected_task_id=task_id
    )
    return SuccessResponse(data=result, msg="合约审批通过成功")


@ContractRouter.post(
    "/task/{task_id}/reject",
    summary="按待办身份驳回合约",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def reject_contract_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    task_id: Annotated[int, Path(ge=1)],
    data: ContractRejectSchema,
) -> JSONResponse:
    task_auth = await InboxService(auth, db).task_auth(
        "contract",
        data.contract_id,
        permission="module_perf:contract:approve",
        task_id=task_id,
    )
    result = await ContractService(task_auth, db).reject(data, expected_task_id=task_id)
    return SuccessResponse(data=result, msg="合约审批驳回成功")


@ContractRouter.post(
    "/task/sign",
    summary="按待办身份签署合约",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def sign_contract_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: ContractSignSchema,
) -> JSONResponse:
    task_auth = await InboxService(auth, db).task_auth(
        "contract_sign",
        data.contract_id,
        permission="module_perf:contract:sign",
    )
    return SuccessResponse(
        data=await ContractService(task_auth, db).sign(data), msg="合约签署成功"
    )


@ContractRouter.post(
    "/task/reject-sign",
    summary="按待办身份拒签合约",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def reject_contract_sign_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: ContractSignRejectSchema,
) -> JSONResponse:
    task_auth = await InboxService(auth, db).task_auth(
        "contract_sign",
        data.contract_id,
        permission="module_perf:contract:sign",
    )
    return SuccessResponse(
        data=await ContractService(task_auth, db).reject_sign(data),
        msg="拒签成功，已退回总裁办运营处理",
    )


@ContractRouter.get(
    "/list",
    summary="查询合约列表",
    response_model=ResponseSchema[PageResultSchema[ContractOutSchema]],
)
async def get_contract_list_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ContractQueryParam, Query(description="合约查询条件")],
) -> JSONResponse:
    result = await ContractService(auth, db).page(
        page_no=page.page_no, page_size=page.page_size, search=search
    )
    return SuccessResponse(data=result, msg="查询合约列表成功")


@ContractRouter.get(
    "/my",
    summary="查询我的合约",
    response_model=ResponseSchema[PageResultSchema[ContractOutSchema]],
)
async def get_my_contract_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ContractQueryParam, Query(description="合约查询条件")],
) -> JSONResponse:
    result = await ContractService(auth, db).my(
        page_no=page.page_no, page_size=page.page_size, search=search
    )
    return SuccessResponse(data=result, msg="查询我的合约成功")


@ContractRouter.get(
    "/pending-approval",
    summary="查询待审批合约",
    response_model=ResponseSchema[PageResultSchema[ContractOutSchema]],
)
async def get_pending_approval_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ContractQueryParam, Query(description="合约查询条件")],
) -> JSONResponse:
    result = await ContractService(auth, db).pending_approval(
        page_no=page.page_no, page_size=page.page_size, search=search
    )
    return SuccessResponse(data=result, msg="查询待审批合约成功")


@ContractRouter.get(
    "/coo-buffer",
    summary="查询已初审待提交 COO 缓冲池",
    response_model=ResponseSchema[PageResultSchema[ContractOutSchema]],
)
async def get_contract_coo_buffer_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:approve"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ContractQueryParam, Query(description="缓冲池查询条件")],
) -> JSONResponse:
    result = await ContractService(auth, db).coo_buffer(
        page_no=page.page_no, page_size=page.page_size, search=search
    )
    return SuccessResponse(data=result, msg="查询缓冲池成功")


@ContractRouter.post(
    "/coo-buffer/batch-submit",
    summary="批量提交 COO 审批",
    response_model=ResponseSchema[ContractBatchSubmitOutSchema],
)
async def batch_submit_contract_coo_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:approve"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractBatchSubmitSchema, Body(description="批量提交请求")],
) -> JSONResponse:
    result = await ContractService(auth, db).batch_submit_coo(data)
    return SuccessResponse(data=result, msg="批量提交完成")


@ContractRouter.get(
    "/pending-sign",
    summary="查询待签约合约",
    response_model=ResponseSchema[PageResultSchema[ContractOutSchema]],
)
async def get_pending_sign_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[
        ContractPendingSignQueryParam, Query(description="待签约查询条件")
    ],
) -> JSONResponse:
    result = await ContractService(auth, db).pending_sign(
        page_no=page.page_no, page_size=page.page_size, search=search
    )
    return SuccessResponse(data=result, msg="查询待签约合约成功")


@ContractRouter.get(
    "/summary",
    summary="查询合约总表",
    response_model=ResponseSchema[PageResultSchema[ContractOutSchema]],
)
async def get_contract_summary_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ContractQueryParam, Query(description="合约查询条件")],
) -> JSONResponse:
    result = await ContractService(auth, db).page(
        page_no=page.page_no, page_size=page.page_size, search=search
    )
    return SuccessResponse(data=result, msg="查询合约总表成功")


@ContractRouter.get(
    "/stats",
    summary="查询合约统计卡片",
    response_model=ResponseSchema[ContractStatsOutSchema],
)
async def get_contract_stats_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[ContractQueryParam, Query(description="合约查询条件")],
) -> JSONResponse:
    result = await ContractService(auth, db).stats(search=search)
    return SuccessResponse(data=result, msg="查询合约统计成功")


@ContractRouter.get(
    "/approval-stats",
    summary="查询审批页统计卡片",
    response_model=ResponseSchema[ContractApprovalStatsOutSchema],
)
async def get_contract_approval_stats_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[ContractQueryParam, Query(description="合约查询条件")],
) -> JSONResponse:
    result = await ContractService(auth, db).approval_stats(search=search)
    return SuccessResponse(data=result, msg="查询合约审批统计成功")


@ContractRouter.get(
    "/options",
    summary="查询目标制定页选项",
    response_model=ResponseSchema[ContractOptionsOutSchema],
)
async def get_contract_options_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    period_id: int | None = None,
) -> JSONResponse:
    result = await ContractService(auth, db).options(period_id)
    return SuccessResponse(data=result, msg="查询合约选项成功")


@ContractRouter.get(
    "/target/sheet",
    summary="查询目标矩阵整表",
    response_model=ResponseSchema[ContractTargetSheetOutSchema],
)
async def get_contract_target_sheet_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[
        ContractTargetSheetQueryParam, Query(description="目标矩阵查询条件")
    ],
) -> JSONResponse:
    result = await ContractService(auth, db).target_sheet(
        contract_id=search.contract_id,
        dept_id=search.dept_id,
        period_id=search.period_id,
    )
    return SuccessResponse(data=result, msg="查询目标矩阵成功")


@ContractRouter.get(
    "/target/strategy-options",
    summary="查询部门战略承接指标",
    response_model=ResponseSchema[list[ContractStrategyOptionSchema]],
)
async def get_contract_strategy_options_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    dept_id: Annotated[int, Query(description="考核部门ID", ge=1)],
    period_id: Annotated[
        int | None, Query(description="考核周期ID（按周期解析部门范围）", ge=1)
    ] = None,
) -> JSONResponse:
    result = await ContractService(auth, db).strategy_options(
        dept_id=dept_id, period_id=period_id
    )
    return SuccessResponse(data=result, msg="查询战略承接指标成功")


@ContractRouter.get(
    "/target/library-options",
    summary="查询可选指标库指标",
    response_model=ResponseSchema[list[ContractLibraryOptionSchema]],
)
async def get_contract_library_options_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[ContractLibraryQueryParam, Query(description="指标库查询条件")],
) -> JSONResponse:
    result = await ContractService(auth, db).library_options(
        dept_id=search.dept_id,
        index_type=search.index_type,
        keyword=search.keyword,
        period_id=search.period_id,
    )
    return SuccessResponse(data=result, msg="查询指标库选项成功")


@ContractRouter.get(
    "/signed-snapshot",
    summary="查询已签约合约与指标明细快照",
    response_model=ResponseSchema[ContractSignedOutSchema],
)
async def get_contract_signed_snapshot_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[
        ContractSignedQueryParam, Query(description="已签约合约查询条件")
    ],
) -> JSONResponse:
    result = await ContractService(auth, db).signed_snapshot(
        dept_id=search.dept_id,
        period_id=search.period_id,
        period_code=search.period_code,
    )
    return SuccessResponse(data=result, msg="查询已签约合约快照成功")


@ContractRouter.get(
    "/versions/{id}",
    summary="查询合约版本历史",
    response_model=ResponseSchema[list[ContractVersionOutSchema]],
)
async def get_contract_versions_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="合约ID", ge=1)],
) -> JSONResponse:
    result: list[ContractVersionOutSchema] = await ContractService(auth, db).versions(
        id=id
    )
    return SuccessResponse(data=result, msg="查询合约版本历史成功")


@ContractRouter.get(
    "/detail/{id}",
    summary="查询合约详情",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def get_contract_detail_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="合约ID", ge=1)],
) -> JSONResponse:
    result = await ContractService(auth, db).detail(id=id)
    return SuccessResponse(data=result, msg="查询合约详情成功")


@ContractRouter.post(
    "/target/save",
    summary="保存合约目标",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def save_contract_targets_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractTargetSaveSchema, Body(description="目标矩阵保存参数")],
) -> JSONResponse:
    result = await ContractService(auth, db).save_targets(data=data)
    return SuccessResponse(data=result, msg="保存合约目标成功")


@ContractRouter.post(
    "/target/submit-section",
    summary="提交本人负责的编制部分给乙方",
    response_model=ResponseSchema[ContractTargetSheetOutSchema],
)
async def submit_contract_section_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractTargetSaveSchema, Body(description="目标矩阵保存参数")],
) -> JSONResponse:
    """财务 / 人力BP / 战略管理：保存后把本人负责的部分标记为完成，交给乙方汇总提交。"""
    result = await ContractService(auth, db).submit_section(data=data)
    return SuccessResponse(data=result, msg="已提交给乙方部门负责人")


@ContractRouter.post(
    "/target/submit",
    summary="提交合约审批",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def submit_contract_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:submit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractSubmitSchema, Body(description="提交参数")],
) -> JSONResponse:
    result = await ContractService(auth, db).submit(data=data)
    return SuccessResponse(data=result, msg="提交合约审批成功")


@ContractRouter.post(
    "/evaluation/launch",
    summary="发起考核",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def launch_contract_evaluation_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractEvaluationLaunchSchema, Body(description="发起考核参数")],
) -> JSONResponse:
    """签约归档后解锁该部门 P7.1 完成情况录入，并提醒自评人（乙方）录入。"""
    result = await ContractService(auth, db).launch_evaluation(data=data)
    return SuccessResponse(data=result, msg="已发起考核")


@ContractRouter.post(
    "/evaluation/launch-batch",
    summary="一键批量发起考核",
    response_model=ResponseSchema[ContractEvaluationBatchLaunchOutSchema],
)
async def launch_contract_evaluation_batch_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[
        ContractEvaluationBatchLaunchSchema, Body(description="批量发起考核参数")
    ],
) -> JSONResponse:
    """扫描当前筛选范围内已签约归档且未发起的合约；`dry_run` 只返回预览清单。"""
    result = await ContractService(auth, db).launch_evaluation_batch(data=data)
    return SuccessResponse(data=result, msg="批量发起考核完成")


@ContractRouter.post(
    "/remind",
    summary="飞书催办当前卡点责任人",
    response_model=ResponseSchema[ContractRemindOutSchema],
)
async def remind_contract_holder_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractRemindSchema, Body(description="催办参数")],
) -> JSONResponse:
    """按需模拟发送：解析当前卡点责任人并落审计，不调用外部飞书接口。"""
    result = await ContractService(auth, db).remind(data=data)
    return SuccessResponse(data=result, msg="已发送飞书催办（模拟）")


@ContractRouter.post(
    "/remind-batch",
    summary="批量飞书催办未完成部门",
    response_model=ResponseSchema[ContractRemindOutSchema],
)
async def remind_contract_holders_batch_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractRemindBatchSchema, Body(description="批量催办参数")],
) -> JSONResponse:
    """扫描当前筛选范围内未完成签约归档的合约，逐一解析责任人并落审计。"""
    result = await ContractService(auth, db).remind_batch(data=data)
    return SuccessResponse(data=result, msg="已批量发送飞书催办（模拟）")


@ContractRouter.post(
    "/legacy/reset",
    summary="重置历史在途合约",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def reset_legacy_contract_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[
        ContractLegacyResetSchema, Body(description="历史在途合约重置参数")
    ],
) -> JSONResponse:
    """接入 P2 前遗留的在途合约退回草稿；仅运营/管理员，且不补造审批记录。"""
    result = await ContractService(auth, db).reset_legacy_in_flight(data=data)
    return SuccessResponse(data=result, msg="历史在途合约已退回草稿")


@ContractRouter.post(
    "/approve",
    summary="审批通过",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def approve_contract_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:approve"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractApproveSchema, Body(description="审批通过参数")],
) -> JSONResponse:
    result = await ContractService(auth, db).approve(data=data)
    return SuccessResponse(data=result, msg="合约审批通过成功")


@ContractRouter.post(
    "/reject",
    summary="审批驳回",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def reject_contract_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:approve"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractRejectSchema, Body(description="驳回参数")],
) -> JSONResponse:
    result = await ContractService(auth, db).reject(data=data)
    return SuccessResponse(data=result, msg="合约驳回成功")


@ContractRouter.post(
    "/sign/initiate",
    summary="发起合约签约",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def initiate_contract_sign_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: ContractSignInitiateSchema,
) -> JSONResponse:
    """审批通过后由总裁办运营发起签约。"""
    result = await ContractService(auth, db).initiate_sign(data)
    return SuccessResponse(data=result, msg="发起合约签约成功")


@ContractRouter.post(
    "/sign/initiate-batch",
    summary="一键发起合约签约",
    response_model=ResponseSchema[ContractSignInitiateBatchOutSchema],
)
async def initiate_contract_sign_batch_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[
        ContractSignInitiateBatchSchema, Body(description="一键发起签约参数")
    ],
) -> JSONResponse:
    """批量发起当前筛选范围内审批通过且未发起签约的合约。"""
    result = await ContractService(auth, db).initiate_sign_batch(data)
    return SuccessResponse(data=result, msg="一键发起合约签约完成")


@ContractRouter.post(
    "/sign/reject",
    summary="拒签合约",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def reject_contract_sign_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:sign"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: ContractSignRejectSchema,
) -> JSONResponse:
    """当前待签方拒签，合约退回运营修改并重新审批。"""
    result = await ContractService(auth, db).reject_sign(data)
    return SuccessResponse(data=result, msg="拒签成功，已退回总裁办运营处理")


@ContractRouter.post(
    "/sign", summary="签署合约", response_model=ResponseSchema[ContractDetailOutSchema]
)
async def sign_contract_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:sign"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractSignSchema, Body(description="签署参数")],
) -> JSONResponse:
    result = await ContractService(auth, db).sign(data=data)
    return SuccessResponse(data=result, msg="合约签署成功")


# ==================== P7.6 季度监控 / 归属人变更 / 归档 ====================


@ContractRouter.get(
    "/tracking",
    summary="查询合约指标季度监控",
    response_model=ResponseSchema[ContractTrackingOutSchema],
)
async def get_contract_tracking_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:query"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    search: Annotated[ContractTrackingQueryParam, Query(description="查询条件")],
) -> JSONResponse:
    result = await ContractTrackingService(auth, db).list(
        period_code=search.period_code, dept_id=search.dept_id, quarter=search.quarter
    )
    return SuccessResponse(data=result, msg="查询季度监控成功")


@ContractRouter.post(
    "/tracking/save",
    summary="保存合约指标季度监控",
    response_model=ResponseSchema[ContractTrackingOutSchema],
)
async def save_contract_tracking_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractTrackingSaveSchema, Body(description="季度监控参数")],
) -> JSONResponse:
    result = await ContractTrackingService(auth, db).save(data=data)
    return SuccessResponse(data=result, msg="保存季度监控成功")


@ContractRouter.post(
    "/transfer",
    summary="变更合约归属人",
    response_model=ResponseSchema[ContractDetailOutSchema],
)
async def transfer_contract_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractTransferSchema, Body(description="归属人变更参数")],
) -> JSONResponse:
    result = await ContractService(auth, db).transfer(data=data)
    return SuccessResponse(data=result, msg="变更归属人成功")


@ContractRouter.post(
    "/archive",
    summary="按周期一键归档合约",
    response_model=ResponseSchema[ContractArchiveOutSchema],
)
async def archive_contract_controller(
    auth: Annotated[
        AuthSchema, Security(AuthPermission(["module_perf:contract:edit"]))
    ],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[ContractArchiveSchema, Body(description="归档参数")],
) -> JSONResponse:
    result = await ContractService(auth, db).archive(data=data)
    return SuccessResponse(data=result, msg="合约归档完成")
