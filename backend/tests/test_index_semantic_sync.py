"""指标向量增量同步一致性（需要真实 PostgreSQL + pgvector）。

覆盖：全量首同步、仅变更指标重建、Embedding 失败回滚、缓存失效、咨询锁互斥。
默认跳过；设置 AI_INTEGRATION_PG=1 后运行。
"""

import asyncio
import os
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path

import pytest
from sqlalchemy import delete, select, text

from app.config.setting import settings
from app.core.database import async_db_session
from app.modules.ai.rag.model import VectorChunkModel, VectorCollectionModel, VectorParentChunkModel
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.index_ai import semantic as semantic_module
from app.modules.perf.index_ai.semantic import IndexSemanticCatalog

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1"
    or settings.DATABASE_TYPE != "postgres"
    or not settings.VECTOR_STORE_ENABLE,
    reason="需要 PostgreSQL + pgvector：设置 AI_INTEGRATION_PG=1 后运行",
)

TENANT = "perf_index_it"
PREFIX = "perf-it:"


def _vector() -> list[float]:
    return [0.01] * 1536


def _fake_embed(calls: list[str]):
    async def embed(texts):
        calls.extend(texts)
        return [_vector() for _ in texts]

    return embed


async def _create_row(name: str) -> int:
    async with async_db_session() as db, db.begin():
        row = IndexLibraryModel(
            name=name,
            name_norm=name.lower(),
            code=f"IT-{uuid.uuid4().hex[:10]}",
            index_type="业务指标",
            category="集成测试",
            definition="= 1",
            target_ref="",
            status=0,
            version=1,
            depts_truncated=False,
            sort_order=0,
        )
        db.add(row)
        await db.flush()
        return row.id


async def _rename_row(row_id: int, name: str) -> None:
    async with async_db_session() as db, db.begin():
        row = await db.get(IndexLibraryModel, row_id)
        row.name = name


async def _cleanup(row_id: int) -> None:
    async with async_db_session() as db, db.begin():
        await db.execute(delete(VectorChunkModel).where(VectorChunkModel.tenant_id == TENANT))
        await db.execute(delete(VectorParentChunkModel).where(VectorParentChunkModel.tenant_id == TENANT))
        await db.execute(delete(VectorCollectionModel).where(VectorCollectionModel.name == TENANT))
        await db.execute(delete(IndexLibraryModel).where(IndexLibraryModel.id == row_id))


def _patch(monkeypatch, calls: list[str]) -> None:
    monkeypatch.setattr(semantic_module, "INDEX_TENANT", TENANT)
    monkeypatch.setattr(semantic_module, "CATALOG_PREFIX", PREFIX)
    monkeypatch.setattr(semantic_module, "embed_texts", _fake_embed(calls))
    IndexSemanticCatalog.invalidate()


def test_incremental_sync_and_embedding_failure(monkeypatch, test_client):
    """首同步写入全部指标；变更只重建一个；Embedding 失败不写入半成品。"""

    row_id = asyncio.run(_create_row("集成同步指标A"))
    calls: list[str] = []
    _patch(monkeypatch, calls)

    async def scenario():
        assert await IndexSemanticCatalog._sync() is True
        first_calls = len(calls)
        assert first_calls >= 1

        # 缓存新鲜期内并发调用不应重复嵌入（进程内锁 + TTL）
        calls.clear()
        async with async_db_session() as db:
            results = await asyncio.gather(
                IndexSemanticCatalog.ensure_synced(db), IndexSemanticCatalog.ensure_synced(db)
            )
        assert results == [True, True] and calls == []

        # 只改一个指标：只重建这一条
        await _rename_row(row_id, "集成同步指标A-变更")
        IndexSemanticCatalog.invalidate()
        calls.clear()
        assert await IndexSemanticCatalog._sync() is True
        assert len(calls) == 1 and "集成同步指标A-变更" in calls[0]

        # Embedding 异常：整体回滚，旧向量仍在，缓存不更新
        await _rename_row(row_id, "集成同步指标A-异常")
        IndexSemanticCatalog.invalidate()

        async def broken(_texts):
            raise RuntimeError("embedding down")

        monkeypatch.setattr(semantic_module, "embed_texts", broken)
        assert await IndexSemanticCatalog._sync() is False
        assert IndexSemanticCatalog._cache is None
        async with async_db_session() as db:
            chunk = await db.scalar(
                select(VectorChunkModel).where(
                    VectorChunkModel.tenant_id == TENANT, VectorChunkModel.filename == f"{PREFIX}{row_id}"
                )
            )
        assert chunk is not None and "集成同步指标A-变更" in chunk.text

        # 恢复后重试成功，向量更新
        monkeypatch.setattr(semantic_module, "embed_texts", _fake_embed(calls))
        calls.clear()
        assert await IndexSemanticCatalog._sync() is True
        async with async_db_session() as db:
            chunk = await db.scalar(
                select(VectorChunkModel).where(
                    VectorChunkModel.tenant_id == TENANT, VectorChunkModel.filename == f"{PREFIX}{row_id}"
                )
            )
        assert chunk is not None and "集成同步指标A-异常" in chunk.text

    try:
        asyncio.run(scenario())
    finally:
        asyncio.run(_cleanup(row_id))
        IndexSemanticCatalog.invalidate()


_PROCESS_SCRIPT = textwrap.dedent(
    """
    import asyncio
    import os

    import app.api.v1.routers  # noqa: F401  载入全部 ORM 模型，避免关系解析失败
    from app.core.database import async_db_session
    from app.modules.perf.index_ai import semantic as semantic_module

    semantic_module.INDEX_TENANT = os.environ["SYNC_TEST_TENANT"]
    semantic_module.CATALOG_PREFIX = os.environ["SYNC_TEST_PREFIX"]

    async def embed(texts):
        with open(os.environ["SYNC_TEST_LOG"], "a", encoding="utf-8") as handle:
            handle.write(f"embed {len(texts)}\\n")
        await asyncio.sleep(0.5)
        return [[0.01] * 1536 for _ in texts]

    semantic_module.embed_texts = embed

    async def main():
        async with async_db_session() as db:
            result = await semantic_module.IndexSemanticCatalog.ensure_synced(db)
        with open(os.environ["SYNC_TEST_LOG"], "a", encoding="utf-8") as handle:
            handle.write(f"result {result} enabled {semantic_module._enabled()}\\n")

    asyncio.run(main())
    """
)


def test_two_processes_sync_changed_index_once(monkeypatch, test_client, tmp_path):
    """两个进程同时同步：咨询锁保证只有一方重建变更指标，最终状态一致。"""

    row_id = asyncio.run(_create_row("集成多进程指标"))
    calls: list[str] = []
    _patch(monkeypatch, calls)

    async def first_sync():
        assert await IndexSemanticCatalog._sync() is True

    asyncio.run(first_sync())
    asyncio.run(_rename_row(row_id, "集成多进程指标-变更"))
    IndexSemanticCatalog.invalidate()

    log_path = tmp_path / "embeds.log"
    backend = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env.update(
        {
            "SYNC_TEST_TENANT": TENANT,
            "SYNC_TEST_PREFIX": PREFIX,
            "SYNC_TEST_LOG": str(log_path),
            "PYTHONPATH": str(backend),
            "ENVIRONMENT": "dev",
        }
    )
    try:
        processes = [
            subprocess.Popen(
                [sys.executable, "-c", _PROCESS_SCRIPT],
                cwd=str(backend),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for _ in range(2)
        ]
        for process in processes:
            _, stderr = process.communicate(timeout=60)
            assert process.returncode == 0, stderr.decode()[-800:]

        lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        embedded = sum(int(line.split()[1]) for line in lines if line.startswith("embed "))
        assert embedded == 1, f"只应重建变更指标一次，实际 {embedded}: {lines}"

        async def check():
            async with async_db_session() as db:
                chunk = await db.scalar(
                    select(VectorChunkModel).where(
                        VectorChunkModel.tenant_id == TENANT,
                        VectorChunkModel.filename == f"{PREFIX}{row_id}",
                    )
                )
            assert chunk is not None and "集成多进程指标-变更" in chunk.text

        asyncio.run(check())
    finally:
        asyncio.run(_cleanup(row_id))
        IndexSemanticCatalog.invalidate()


def test_advisory_lock_blocks_second_sync(test_client):
    """两个会话同时申请同步锁，只有一个成功；释放后另一个可获取。"""

    async def scenario():
        key = f"{TENANT}:catalog-sync"
        async with async_db_session() as first, async_db_session() as second:
            await first.begin()
            await second.begin()
            got_first = await first.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtext(:key))"), {"key": key}
            )
            got_second = await second.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtext(:key))"), {"key": key}
            )
            await first.rollback()
            got_after = await second.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtext(:key))"), {"key": key}
            )
            await second.rollback()
            return got_first, got_second, got_after

    got_first, got_second, got_after = asyncio.run(scenario())
    assert got_first is True
    assert got_second is False
    assert got_after is True
