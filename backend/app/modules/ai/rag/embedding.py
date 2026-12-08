"""可配置的嵌入服务（OpenAI 兼容 ``/embeddings`` 接口）。

模型、维度、Base URL 与 Key 全部来自配置；维度与表结构不一致时直接拒绝，
避免写入不可检索的向量。
"""

import asyncio

import httpx

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.ai.harness.contracts import current_run, persist_reserved_budget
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


def _base_url() -> str:
    return (settings.RAG_EMBEDDING_BASE_URL or settings.OPENAI_BASE_URL or "").rstrip("/")


def _api_key() -> str:
    return settings.RAG_EMBEDDING_API_KEY or settings.OPENAI_API_KEY


def check_dimension() -> None:
    """启动/使用前的维度一致性校验。"""
    if settings.RAG_EMBEDDING_DIM != VECTOR_DIMENSION:
        raise ValueError(
            f"RAG_EMBEDDING_DIM={settings.RAG_EMBEDDING_DIM} 与向量表结构 {VECTOR_DIMENSION} 不一致，"
            "请修改表结构并迁移后再启用"
        )


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """批量生成稠密向量；任何一条失败都抛错，不写入部分结果。"""
    if not texts:
        return []
    check_dimension()
    base_url, api_key = _base_url(), _api_key()
    if not base_url or not api_key:
        raise CustomException(msg="未配置嵌入服务：请设置 RAG_EMBEDDING_BASE_URL / RAG_EMBEDDING_API_KEY 或 OPENAI_*")

    vectors: list[list[float]] = []
    batch_size = max(1, settings.RAG_EMBEDDING_BATCH_SIZE)
    client = _get_client()
    # 嵌入调用同样属于外部模型调用：受任务预算与超时约束，不能在 Agent 链路里无界等待。
    async with asyncio.timeout(settings.RAG_EMBEDDING_TIMEOUT_SECONDS):
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            run = current_run.get()
            if run is not None:
                run.budget.consume("models")
                await persist_reserved_budget()
            response = await client.post(
                f"{base_url}/embeddings",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": settings.RAG_EMBEDDING_MODEL, "input": batch, "dimensions": settings.RAG_EMBEDDING_DIM},
            )
            if response.status_code >= 400:
                logger.warning(f"嵌入请求失败 status={response.status_code}")
                raise CustomException(msg=f"嵌入服务返回 {response.status_code}: {response.text[:200]}")
            payload = response.json()
            vectors.extend(item["embedding"] for item in payload.get("data", []))
    if len(vectors) != len(texts):
        raise CustomException(msg=f"嵌入返回数量不一致：期望 {len(texts)}，实际 {len(vectors)}")
    return vectors
