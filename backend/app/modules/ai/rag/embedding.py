"""可配置的嵌入服务（OpenAI 兼容 ``/embeddings`` 接口）。

模型、维度、Base URL 与 Key 全部来自配置；维度与表结构不一致时直接拒绝，
避免写入不可检索的向量。
"""

import asyncio
from time import perf_counter

import httpx
from langchain_core.messages import HumanMessage
from langchain_core.messages.utils import count_tokens_approximately

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.ai.agent.model_runtime import ModelConnection, bound_model, model_connection
from app.modules.ai.harness.contracts import BudgetExceeded, current_run, persist_reserved_budget
from app.modules.ai.harness.middleware import model_error_reason
from app.modules.ai.rag.model import VECTOR_DIMENSION

# 复用连接池：语义检索每次只嵌入一条查询，重复握手会直接抬高 AI 首字延迟。
_client: httpx.AsyncClient | None = None
_client_loop: asyncio.AbstractEventLoop | None = None


def _get_client() -> httpx.AsyncClient:
    global _client, _client_loop
    loop = asyncio.get_running_loop()
    if _client is None or _client.is_closed or _client_loop is not loop:
        _client = httpx.AsyncClient(
            timeout=60.0,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        _client_loop = loop
    return _client


async def close_embedding_client() -> None:
    """应用关闭时释放连接；跨事件循环的旧客户端直接丢弃（无法安全关闭）。"""
    global _client, _client_loop
    if _client is not None and not _client.is_closed and _client_loop is asyncio.get_running_loop():
        await _client.aclose()
    _client = None
    _client_loop = None


def check_dimension() -> None:
    """启动/使用前的维度一致性校验。"""
    if settings.RAG_EMBEDDING_DIM != VECTOR_DIMENSION:
        raise ValueError(
            f"RAG_EMBEDDING_DIM={settings.RAG_EMBEDDING_DIM} 与向量表结构 {VECTOR_DIMENSION} 不一致，"
            "请修改表结构并迁移后再启用"
        )


async def embed_texts(texts: list[str], *, connection: ModelConnection | None = None) -> list[list[float]]:
    """保留既有嵌入空间，动态绑定只可使用同一模型标识、地址和维度。"""
    if not texts:
        return []
    check_dimension()
    run = current_run.get()
    if run is not None and run.execution_level == "L0":
        raise BudgetExceeded("L0 不允许调用嵌入模型")
    config_id = None
    if connection is None:
        async with async_db_session() as db:
            row = await bound_model(db, "embedding")
            connection = model_connection(row, "embedding")
            config_id = row.id if row is not None else None
    if not connection.base_url or not connection.api_key:
        raise CustomException(msg="未配置嵌入服务：请检查 Embedding 用途绑定或 RAG_EMBEDDING_*")

    vectors: list[list[float]] = []
    batch_size = max(1, settings.RAG_EMBEDDING_BATCH_SIZE)
    client = _get_client()
    async with asyncio.timeout(settings.RAG_EMBEDDING_TIMEOUT_SECONDS):
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            reservation = None
            if run is not None:
                run.budget.consume("models")
                reservation = run.budget.reserve_tokens(count_tokens_approximately([HumanMessage(content=item) for item in batch]))
                await persist_reserved_budget()
            started = perf_counter()
            usage = None
            error = ""
            try:
                response = await client.post(
                    f"{connection.base_url}/embeddings",
                    headers={"Authorization": f"Bearer {connection.api_key}", "Content-Type": "application/json"},
                    json={"model": connection.name, "input": batch, "dimensions": settings.RAG_EMBEDDING_DIM},
                )
                response.raise_for_status()
                payload = response.json()
                batch_vectors = [item["embedding"] for item in payload.get("data", [])]
                if len(batch_vectors) != len(batch) or any(len(vector) != settings.RAG_EMBEDDING_DIM for vector in batch_vectors):
                    raise CustomException(msg="嵌入服务返回的向量数量或维度不一致")
                vectors.extend(batch_vectors)
                reported = (payload.get("usage") or {}).get("total_tokens")
                if type(reported) is int and reported >= 0:
                    usage = reported
            except BaseException as exc:
                error = model_error_reason(exc)[0]
                if isinstance(exc, httpx.HTTPStatusError):
                    logger.warning(f"嵌入请求失败 status={exc.response.status_code}")
                    raise CustomException(msg=f"嵌入服务返回 {exc.response.status_code}") from exc
                raise
            finally:
                if run is not None:
                    run.budget.model_calls.append({
                        "config_id": config_id, "model": connection.name, "provider": connection.provider,
                        "purpose": "embedding", "route_reason": "existing_vector_space",
                        "source": "binding" if config_id is not None else "environment_default", "fallback_reason": "",
                        "total_tokens": usage, "duration_ms": round((perf_counter() - started) * 1000, 2),
                        "status": "error" if error else "ok", "error": error,
                    })
                    if usage is not None:
                        run.budget.settle_tokens(reservation, usage)
    return vectors
