"""请求会话释放：只对 db_getter 会话生效，释放后可继续使用。"""

import asyncio

from sqlalchemy import text

from app.core.database import async_db_session, release_db_session


def test_release_request_session_and_reuse(test_client):
    """释放后连接归还，但同一会话仍可开新事务继续查询。"""

    async def scenario():
        async with async_db_session() as db:
            db.info["request_managed"] = True
            assert (await db.execute(text("SELECT 1"))).scalar() == 1
            await release_db_session(db)
            assert db.in_transaction() is False
            assert (await db.execute(text("SELECT 2"))).scalar() == 2
            await db.commit()

    asyncio.run(scenario())


def test_release_ignores_caller_owned_transaction(test_client):
    """调用方自持事务时不做任何事，避免破坏其 session.begin() 上下文。"""

    async def scenario():
        async with async_db_session() as db, db.begin():
            await db.execute(text("SELECT 1"))
            await release_db_session(db)
            assert db.in_transaction() is True
            assert (await db.execute(text("SELECT 2"))).scalar() == 2

    asyncio.run(scenario())
