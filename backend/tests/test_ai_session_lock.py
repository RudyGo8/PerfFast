"""会话执行锁：数据库级互斥、过期接管与令牌校验。"""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.modules.ai.agent.lock import AgentSessionLock
from app.modules.ai.agent.model import AiAgentSessionModel
from app.modules.ai.agent.schema import AgentSessionCreateSchema
from app.modules.ai.agent.service import AgentSessionService


def _auth(user_id: int = 1) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=user_id, username="locker", is_superuser=True),
        is_admin=True,
        permissions=["*:*:*"],
        identity={"kind": "admin", "role_code": "SUPER_ADMIN", "dept_id": None},
    )


async def _create_session(auth: AuthSchema) -> str:
    async with async_db_session() as db, db.begin():
        return (await AgentSessionService(auth, db).create(AgentSessionCreateSchema(title="锁测试"))).session_id


def test_session_lock_is_exclusive_and_released(test_client):
    auth = _auth()

    async def scenario():
        session_id = await _create_session(auth)
        lock = AgentSessionLock(ttl_seconds=60)
        first = await lock.acquire(session_id, 1)
        second = await lock.acquire(session_id, 1)
        await lock.release(session_id, first)
        third = await lock.acquire(session_id, 1)
        await lock.release(session_id, third)
        return first, second, third

    first, second, third = asyncio.run(scenario())
    assert first and second is None
    assert third and third != first


def test_expired_lock_can_be_taken_over(test_client):
    auth = _auth()

    async def scenario():
        session_id = await _create_session(auth)
        lock = AgentSessionLock(ttl_seconds=60)
        token = await lock.acquire(session_id, 1)
        async with async_db_session() as db:
            await db.execute(
                update(AiAgentSessionModel)
                .where(AiAgentSessionModel.session_id == session_id)
                .values(lock_expires_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1))
            )
            await db.commit()
        takeover = await lock.acquire(session_id, 1)
        await lock.release(session_id, takeover)
        return token, takeover

    token, takeover = asyncio.run(scenario())
    assert token and takeover and takeover != token


def test_release_with_wrong_token_keeps_lock(test_client):
    auth = _auth()

    async def scenario():
        session_id = await _create_session(auth)
        lock = AgentSessionLock(ttl_seconds=60)
        token = await lock.acquire(session_id, 1)
        await lock.release(session_id, "not-owner")
        blocked = await lock.acquire(session_id, 1)
        await lock.release(session_id, token)
        return token, blocked

    token, blocked = asyncio.run(scenario())
    assert token and blocked is None
