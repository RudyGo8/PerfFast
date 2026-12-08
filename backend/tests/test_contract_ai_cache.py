"""P7 审查/简报缓存：版本绑定与失效判断（临时 SQLite，不触碰开发库）。"""

import asyncio
from datetime import UTC, datetime

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.modules.perf.contract_ai.model import ContractAiReportModel
from app.modules.perf.contract_ai.rules import RULE_VERSION
from app.modules.perf.contract_ai.service import ContractAiService


def _service(db) -> ContractAiService:
    auth = AuthSchema(user=CoreUserSchema(id=1, username="tester", name="测试"), is_admin=False)
    return ContractAiService(auth, db)


def test_report_cache_reuses_same_content_and_invalidates_on_change(test_client):
    async def run():
        async with async_db_session() as db:
            service = _service(db)
            await service._save_cache(
                contract_id=1,
                period_id=1,
                kind="review",
                content_hash="hash-a",
                version_no=0,
                payload={"contract_id": 1, "rules": []},
            )
            await db.commit()
            assert (await service._cached(1, "review", "hash-a")) is not None
            # 内容变化 → 旧缓存不返回
            assert (await service._cached(1, "review", "hash-b")) is None
            # 类型隔离
            assert (await service._cached(1, "brief", "hash-a")) is None

    asyncio.run(run())


def test_report_cache_invalidates_when_rule_version_changes(test_client):
    async def run():
        async with async_db_session() as db:
            service = _service(db)
            db.add(
                ContractAiReportModel(
                    contract_id=2,
                    period_id=1,
                    kind="review",
                    content_hash="hash-c",
                    rule_version="contract-review/v0",
                    version_no=0,
                    payload={"contract_id": 2},
                    operator_name="测试",
                    generated_at=datetime.now(UTC),
                )
            )
            await db.commit()
            assert (await service._cached(2, "review", "hash-c")) is None

    asyncio.run(run())


def test_saved_cache_uses_current_rule_version(test_client):
    async def run():
        async with async_db_session() as db:
            service = _service(db)
            await service._save_cache(
                contract_id=3,
                period_id=1,
                kind="review",
                content_hash="hash-d",
                version_no=2,
                payload={"contract_id": 3},
            )
            await db.commit()
            row = await service._cached(3, "review", "hash-d")
            assert row is not None
            assert row.rule_version == RULE_VERSION
            assert row.version_no == 2

    asyncio.run(run())
