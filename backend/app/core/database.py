from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.enums import EnvironmentEnum
from app.config.setting import settings
from app.core.base_model import MappedBase, is_active_table
from app.core.logger import logger


def create_sync_engine(db_url: str = settings.DB_URI) -> Engine:
    """创建同步数据库引擎。

    同步引擎仅供同步组件使用：APScheduler SQLAlchemyJobStore、代码生成器 Inspector
    （后者经 asyncio.to_thread 在线程池中调用，见 gencode/crud.py 的 _sync_* 方法）。
    请求侧一律走异步会话，勿在事件循环内直接使用本引擎。

    参数:
    - db_url (str): 数据库连接URL,默认从配置中获取。

    返回:
    - Engine: 同步数据库引擎。
    """
    try:
        engine: Engine = create_engine(
            url=db_url,
            echo=settings.DATABASE_ECHO,
            pool_pre_ping=settings.POOL_PRE_PING,
            pool_recycle=settings.POOL_RECYCLE,
        )
    except Exception as e:
        logger.error(f"❌ 数据库连接失败 {e}")
        raise
    return engine


def create_async_engine_and_session(db_url: str = settings.ASYNC_DB_URI) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """获取异步数据库会话连接。

    参数:
    - db_url (str): 异步数据库 URL，默认取配置项 ASYNC_DB_URI。

    返回:
    - tuple[AsyncEngine, async_sessionmaker[AsyncSession]]: 异步数据库引擎和会话工厂。
    """
    try:
        # 异步数据库引擎
        if settings.DATABASE_TYPE == "sqlite":
            async_engine = create_async_engine(
                url=db_url,
                echo=settings.DATABASE_ECHO,
                echo_pool=settings.ECHO_POOL,
                pool_pre_ping=settings.POOL_PRE_PING,
                pool_recycle=settings.POOL_RECYCLE,
                connect_args={"timeout": 30},  # 等待锁释放，避免并发写立即报 database is locked
            )

            @event.listens_for(async_engine.sync_engine, "connect")
            def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:
                """SQLite 启用 WAL + busy_timeout，提升读写并发（后台任务与请求并存时尤为必要）。"""
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.close()
        else:
            pool_kwargs: dict[str, Any] = {}
            # POOL_SIZE<=0 仅在非生产环境退化为 NullPool：测试里 TestClient 在独立线程/事件循环中跑应用，
            # 池化连接跨循环复用会报 "Future attached to a different loop"。生产误配时回落到默认池，
            # 不改变线上连接复用与性能。
            use_null_pool = settings.POOL_SIZE <= 0 and settings.ENVIRONMENT is not EnvironmentEnum.PROD
            if use_null_pool:
                pool_kwargs = {"poolclass": NullPool}
            else:
                pool_kwargs = {
                    "pool_size": settings.POOL_SIZE if settings.POOL_SIZE > 0 else 20,
                    "max_overflow": settings.MAX_OVERFLOW if settings.POOL_SIZE > 0 else 10,
                    "pool_timeout": settings.POOL_TIMEOUT,
                    "pool_use_lifo": settings.POOL_USE_LIFO,
                }
            async_engine = create_async_engine(
                url=db_url,
                echo=settings.DATABASE_ECHO,
                echo_pool=settings.ECHO_POOL,
                pool_pre_ping=settings.POOL_PRE_PING,
                pool_recycle=settings.POOL_RECYCLE,
                **pool_kwargs,
            )
    except Exception as e:
        logger.error(f"❌ 数据库连接失败 {e}")
        raise
    else:
        # 异步数据库会话工厂
        AsyncSessionLocal = async_sessionmaker[AsyncSession](
            bind=async_engine,
            autocommit=settings.AUTOCOMMIT,
            autoflush=settings.AUTOFLUSH if settings.AUTOFETCH is None else settings.AUTOFETCH,
            expire_on_commit=settings.EXPIRE_ON_COMMIT,
            class_=AsyncSession,
        )
        return async_engine, AsyncSessionLocal


engine = create_sync_engine()
async_engine, async_db_session = create_async_engine_and_session()


def _track_flush_writes(session, flush_context, instances) -> None:
    """ORM flush 前标记请求会话存在写入，供 release_db_session 拒绝回滚。"""
    if session.new or session.dirty or session.deleted:
        session.info["has_writes"] = True


def _track_statement_writes(state) -> None:
    """ORM DML（insert/update/delete）不经过 flush，同样标记为写入。"""
    if state.is_insert or state.is_update or state.is_delete:
        state.session.info["has_writes"] = True


def mark_request_session(session: AsyncSession) -> None:
    """标记 db_getter 会话并跟踪写入，供 release_db_session 做安全判定。"""
    session.info["request_managed"] = True
    event.listen(session.sync_session, "before_flush", _track_flush_writes)
    event.listen(session.sync_session, "do_orm_execute", _track_statement_writes)


async def release_db_session(db: AsyncSession) -> None:
    """等待外部服务（LLM/Embedding/HTTP）前归还数据库连接。

    仅对 ``db_getter`` 创建的请求会话生效（``info["request_managed"]``）；其它
    调用方自己持有 ``session.begin()`` 上下文时不做任何事，避免破坏其事务。

    安全性：只允许在只读阶段调用。若会话存在未提交写入（ORM 待 flush、已 flush
    未提交或 ORM DML），直接跳过释放并保留事务，绝不回滚业务写入；原始 SQL
    写入无法被事件捕获，调用方必须保证释放前没有 ``text("INSERT/UPDATE/DELETE")``。
    """
    if not db.info.get("request_managed"):
        return
    if db.info.get("has_writes") or db.new or db.dirty or db.deleted:
        logger.warning("release_db_session 跳过：请求会话存在未提交写入")
        return
    # 只用 close()：它内部回滚事务并归还连接，但不会像显式 rollback() 那样
    # 过期已加载的 ORM 对象，避免释放后访问已加载字段触发 DetachedInstanceError。
    await db.close()


async def create_tables() -> None:
    """创建数据库表（根据 ORM metadata）。

    仅创建当前配置下生效的表：依赖未启用扩展的表（如 pgvector 向量表）直接跳过。

    返回:
    - None
    """
    try:
        tables = [table for table in MappedBase.metadata.sorted_tables if is_active_table(table)]
        async with async_engine.begin() as conn:
            await conn.run_sync(lambda sync_conn: MappedBase.metadata.create_all(sync_conn, tables=tables))
    except Exception as e:
        logger.error(f"❌ 数据库表结构初始化失败: {e}")
        raise


async def drop_tables() -> None:
    """删除数据库表（根据 ORM metadata）。

    返回:
    - None
    """
    try:
        async with async_engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.drop_all)
    except Exception as e:
        logger.error(f"❌ 数据库表结构删除失败: {e}")
        raise
