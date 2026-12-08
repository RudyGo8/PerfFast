"""P2.5 统一审批与待办中心 · 路由。

路径前缀由 `app/api/v1/routers.py` 的域前缀 `/perf` 拼接，本文件只声明 `/inbox` 段。
本模块只读：审批动作仍走原业务接口或 P2.2 引擎接口，避免统一入口绕过业务校验。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute
from app.modules.perf.approval.workflow_notification import workflow_notification_revision

from .constants import PERM_INBOX_QUERY
from .schema import (
    InboxApprovalNotificationsSchema,
    InboxCountSchema,
    InboxDeptOptionSchema,
    InboxDetailSchema,
    InboxItemSchema,
    InboxMetaSchema,
    InboxQueryParam,
)
from .service import InboxService

InboxRouter = APIRouter(route_class=OperationLogRoute, prefix="/inbox", tags=["审批待办中心"])


@InboxRouter.get(
    "/approval-notifications",
    summary="查询我的未读审批通知",
    response_model=ResponseSchema[InboxApprovalNotificationsSchema],
)
async def list_approval_notifications_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    return SuccessResponse(data=await InboxService(auth, db).approval_notifications())


@InboxRouter.post(
    "/approval-notifications/{id}/read",
    summary="将我的审批通知标为已读",
    response_model=ResponseSchema[None],
)
async def mark_approval_notification_read_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    await InboxService(auth, db).mark_approval_notification_read(id)
    return SuccessResponse()


@InboxRouter.get(
    "/dept-options",
    summary="查询当前分类可见的责任部门",
    response_model=ResponseSchema[list[InboxDeptOptionSchema]],
)
async def get_inbox_dept_options_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    kind: Annotated[str, Query(description="分类（todo/done/initiated/cc）")],
) -> JSONResponse:
    return SuccessResponse(data=await InboxService(auth, db, across_identities=True).dept_options(kind))


@InboxRouter.get(
    "/list",
    summary="查询我的待办/已办/发起/抄送",
    response_model=ResponseSchema[PageResultSchema[InboxItemSchema]],
)
async def get_inbox_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    kind: Annotated[str, Query(description="分类（todo/done/initiated/cc）")],
    search: Annotated[InboxQueryParam, Depends()],
) -> JSONResponse:
    result = await InboxService(auth, db, across_identities=True).page(
        kind, page_no=page.page_no, page_size=page.page_size, search=search
    )
    return SuccessResponse(data=result, msg="查询待办列表成功")


@InboxRouter.get(
    "/detail",
    summary="查询统一流程详情",
    response_model=ResponseSchema[InboxDetailSchema],
)
async def get_inbox_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    biz_type: Annotated[str, Query(description="业务类型")],
    biz_id: Annotated[int, Query(ge=1, description="业务单据ID")],
    instance_id: Annotated[int | None, Query(ge=1, description="引擎实例ID（指定具体实例）")] = None,
    task_id: Annotated[int | None, Query(ge=1, description="运行任务ID")] = None,
) -> JSONResponse:
    result = await InboxService(auth, db, across_identities=True).detail(
        biz_type, biz_id, instance_id=instance_id, task_id=task_id,
    )
    return SuccessResponse(data=result, msg="查询流程详情成功")


@InboxRouter.get(
    "/counts",
    summary="查询各分类待办数量",
    response_model=ResponseSchema[InboxCountSchema],
)
async def get_inbox_counts_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await InboxService(auth, db, across_identities=True).counts()
    return SuccessResponse(data=result, msg="查询待办数量成功")


@InboxRouter.get(
    "/notification-revision",
    summary="查询当前收件人的工作流投递标记",
    response_model=ResponseSchema[int],
)
async def get_inbox_notification_revision_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    revision = await workflow_notification_revision(db, auth.user.id)
    return SuccessResponse(data=revision)


@InboxRouter.get(
    "/meta",
    summary="查询待办中心筛选项",
    response_model=ResponseSchema[InboxMetaSchema],
)
async def get_inbox_meta_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([PERM_INBOX_QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = InboxService(auth, db).meta()
    return SuccessResponse(data=result, msg="查询待办中心筛选项成功")
