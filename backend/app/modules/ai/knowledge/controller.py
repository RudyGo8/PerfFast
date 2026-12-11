"""制度知识库接口：上传入库、清单、条款预览、检索、版本治理与索引任务。

权限沿用已有的 ``module_ai:rag:*`` 三段式，避免与既有角色授权脱节：
query 读、upload 写（上传/改版本/重建索引）、delete 删除。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, Path, Security, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.exceptions import CustomException
from app.core.router_class import OperationLogRoute
from app.modules.ai.harness.contracts import Principal
from app.modules.ai.knowledge.access import KnowledgeAccess
from app.modules.ai.knowledge.service import KnowledgeService, index_document, prepare_upload
from app.modules.ai.knowledge.task import enqueue_index, index_task_status

from .schema import (
    KnowledgeClauseListOut,
    KnowledgeDocumentIn,
    KnowledgeDocumentListOut,
    KnowledgeDocumentOut,
    KnowledgeDocumentUpdate,
    KnowledgeIndexOut,
    KnowledgeSearchIn,
    KnowledgeSearchOut,
    KnowledgeTaskOut,
    KnowledgeUploadOut,
)

KnowledgeRouter = APIRouter(route_class=OperationLogRoute, prefix="/knowledge", tags=["AI 制度知识库"])

QUERY = "module_ai:rag:query"
UPLOAD = "module_ai:rag:upload"
DELETE = "module_ai:rag:delete"


def _principal(auth: AuthSchema) -> Principal:
    return Principal.from_auth(auth)


def _can_inline(file_size: int) -> bool:
    """小文件同步入库；大文件或没有后台 worker 时按既有约定同步执行，避免任务无人消费。"""
    if file_size <= max(0, settings.KNOWLEDGE_DOC_INLINE_MAX_MB) * 1024 * 1024:
        return True
    return not (settings.AI_HARNESS_ENABLE and settings.AI_AGENT_WORKER_ENABLE and settings.DATABASE_TYPE == "postgres")


@KnowledgeRouter.post("/documents", summary="上传制度文档并解析入库", response_model=ResponseSchema[KnowledgeUploadOut])
async def upload_document_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([UPLOAD]))],
    file: Annotated[UploadFile, File(description="PDF/DOCX/XLSX/Markdown/TXT 制度文档")],
    meta: Annotated[str, Form(description="制度元数据 JSON（版本、生效时间、适用范围等）")] = "{}",
    publish_new: Annotated[bool, Form(description="默认将新登记文档设为现行")] = False,
) -> JSONResponse:
    # 只应用调用方显式给出的字段：复用已入库内容时不能把缺省值当成修改。
    payload = KnowledgeDocumentIn.model_validate_json(meta or "{}").model_dump(exclude_unset=True)
    access = KnowledgeAccess.from_auth(auth)
    document = await prepare_upload(access, file, payload, publish_new=publish_new)
    document_id = document["document_id"]
    if not _can_inline(document["file_size"]):
        task = await enqueue_index(_principal(auth), document_id)
        return SuccessResponse(
            data=KnowledgeUploadOut(document_id=document_id, task_id=task.task_id, status="queued"),
            msg="文档已提交后台解析入库",
        )
    result = await index_document(document_id)
    return SuccessResponse(
        data=KnowledgeUploadOut(
            document_id=document_id,
            clauses=int(result.get("clauses") or 0),
            warnings=list(result.get("warnings") or []),
            vector_indexed=bool(result.get("vector_indexed")),
            degraded=str(result.get("degraded") or ""),
            status="indexed",
        ),
        msg="制度文档入库成功",
    )


@KnowledgeRouter.get("/documents", summary="制度文档清单", response_model=ResponseSchema[KnowledgeDocumentListOut])
async def list_documents_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    category: str = "",
    status: str = "",
    keyword: str = "",
) -> JSONResponse:
    rows = await KnowledgeService(KnowledgeAccess.from_auth(auth), db).list_documents(
        category=category, status=status, keyword=keyword
    )
    return SuccessResponse(data={"documents": rows}, msg="获取制度清单成功")


@KnowledgeRouter.get("/documents/{document_id}", summary="制度文档详情", response_model=ResponseSchema[KnowledgeDocumentOut])
async def get_document_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    document_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    data = await KnowledgeService(KnowledgeAccess.from_auth(auth), db).get_document(document_id)
    return SuccessResponse(data=data, msg="获取制度详情成功")


@KnowledgeRouter.get(
    "/documents/{document_id}/clauses", summary="条款预览", response_model=ResponseSchema[KnowledgeClauseListOut]
)
async def list_clauses_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    document_id: Annotated[str, Path(min_length=8, max_length=64)],
    page: int = 1,
    size: int = 30,
) -> JSONResponse:
    data = await KnowledgeService(KnowledgeAccess.from_auth(auth), db).clauses(
        document_id, page=max(1, page), size=min(max(1, size), 100)
    )
    return SuccessResponse(data=data, msg="获取条款成功")


@KnowledgeRouter.put(
    "/documents/{document_id}", summary="更新制度元数据/版本/范围", response_model=ResponseSchema[KnowledgeDocumentOut]
)
async def update_document_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([UPLOAD]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    document_id: Annotated[str, Path(min_length=8, max_length=64)],
    data: Annotated[KnowledgeDocumentUpdate, Body(description="待更新的元数据")],
) -> JSONResponse:
    payload = data.model_dump(exclude_unset=True)
    result = await KnowledgeService(KnowledgeAccess.from_auth(auth), db).update_document(document_id, payload)
    return SuccessResponse(data=result, msg="制度信息已更新")


@KnowledgeRouter.post(
    "/documents/{document_id}/reindex", summary="重建索引", response_model=ResponseSchema[KnowledgeIndexOut]
)
async def reindex_document_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([UPLOAD]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    document_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    # 先按当前身份校验管理权限；入库本身用独立的短会话执行。
    result = await KnowledgeService(KnowledgeAccess.from_auth(auth), db).reindex(document_id)
    return SuccessResponse(data=result, msg="索引重建完成")


@KnowledgeRouter.delete("/documents/{document_id}", summary="删除制度文档及其条款", response_model=ResponseSchema)
async def delete_document_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([DELETE]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    document_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    result = await KnowledgeService(KnowledgeAccess.from_auth(auth), db).delete_document(document_id)
    return SuccessResponse(data=result, msg="删除成功")


@KnowledgeRouter.get("/tasks/{task_id}", summary="制度入库任务进度", response_model=ResponseSchema[KnowledgeTaskOut])
async def index_task_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    task_id: Annotated[str, Path(min_length=8, max_length=64)],
) -> JSONResponse:
    data = await index_task_status(_principal(auth), task_id)
    if not data:
        raise CustomException(msg="入库任务不存在")
    return SuccessResponse(data=data, msg="获取入库任务成功")


@KnowledgeRouter.post("/search", summary="制度原文检索", response_model=ResponseSchema[KnowledgeSearchOut])
async def search_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission([QUERY]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[KnowledgeSearchIn, Body(description="检索条件")],
) -> JSONResponse:
    result = await KnowledgeService(KnowledgeAccess.from_auth(auth), db).search(
        data.query, top_k=data.top_k or None, category=data.category
    )
    return SuccessResponse(data=result, msg="检索成功")
