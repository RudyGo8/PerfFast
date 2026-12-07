"""请求会话释放：只对 db_getter 会话生效，存在未提交写入时拒绝释放。"""

import asyncio

from sqlalchemy import delete, select, text, update

from app.core.database import async_db_session, mark_request_session, release_db_session
from app.core.dependencies import db_getter
from app.modules.system.log.model import OperationLogModel
from app.modules.system.user.model import UserModel


def _log(username: str) -> OperationLogModel:
    return OperationLogModel(
        username=username,
        request_path="/perf/test",
        request_method="GET",
        request_payload="{}",
        response_code=200,
        response_json="{}",
        process_time="0.01s",
        description="release test",
        request_ip="127.0.0.1",
    )


async def _count(username: str) -> int:
    async with async_db_session() as db:
        rows = (await db.scalars(select(OperationLogModel).where(OperationLogModel.username == username))).all()
        return len(rows)


def test_release_request_session_and_reuse(test_client):
    """释放后连接归还，但同一会话仍可开新事务继续查询。"""

    async def scenario():
        async with async_db_session() as db:
            mark_request_session(db)
            assert (await db.execute(text("SELECT 1"))).scalar() == 1
            await release_db_session(db)
            assert db.in_transaction() is False
            assert (await db.execute(text("SELECT 2"))).scalar() == 2
            await db.commit()

    asyncio.run(scenario())


def test_release_keeps_loaded_orm_attributes(test_client):
    """释放会分离 ORM 对象，但已加载字段仍可读，会话可继续查询。"""

    async def scenario():
        async with async_db_session() as db:
            mark_request_session(db)
            user = (await db.scalars(select(UserModel).limit(1))).first()
            name = user.name
            await release_db_session(db)
            assert user.name == name
            assert (await db.execute(text("SELECT 1"))).scalar() == 1

    asyncio.run(scenario())


def test_release_refuses_pending_write(test_client):
    """ORM 待 flush 写入必须阻止释放，不能被回滚。"""

    async def scenario():
        async with async_db_session() as db:
            mark_request_session(db)
            db.add(_log("__release_pending__"))
            await release_db_session(db)
            assert db.in_transaction() is True
            assert len(db.new) == 1
            await db.rollback()

    asyncio.run(scenario())
    assert asyncio.run(_count("__release_pending__")) == 0


def test_release_refuses_flushed_write(test_client):
    """已 flush 未提交的写入同样阻止释放。"""

    async def scenario():
        async with async_db_session() as db:
            mark_request_session(db)
            db.add(_log("__release_flushed__"))
            await db.flush()
            assert not db.new
            await release_db_session(db)
            assert db.info.get("has_writes") is True
            assert db.in_transaction() is True
            await db.rollback()

    asyncio.run(scenario())
    assert asyncio.run(_count("__release_flushed__")) == 0


def test_release_refuses_orm_dml(test_client):
    """ORM update/delete 不经过 flush，也必须阻止释放。"""

    async def scenario():
        async with async_db_session() as db:
            mark_request_session(db)
            await db.execute(update(UserModel).where(UserModel.id == -1).values(name="noop"))
            await release_db_session(db)
            assert db.info.get("has_writes") is True
            assert db.in_transaction() is True
            await db.rollback()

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


def test_db_getter_commits_on_success_and_rolls_back_on_error(test_client):
    """请求会话正常结束提交；异常结束回滚，不留下半成品数据。"""

    async def scenario():
        gen = db_getter()
        session = await gen.__anext__()
        session.add(_log("__release_commit__"))
        try:
            await gen.__anext__()
        except StopAsyncIteration:
            pass
        assert await _count("__release_commit__") == 1

        gen2 = db_getter()
        session2 = await gen2.__anext__()
        session2.add(_log("__release_rollback__"))
        try:
            await gen2.athrow(RuntimeError("boom"))
        except RuntimeError:
            pass
        assert await _count("__release_rollback__") == 0

        async with async_db_session() as db, db.begin():
            await db.execute(delete(OperationLogModel).where(OperationLogModel.username == "__release_commit__"))

    asyncio.run(scenario())
