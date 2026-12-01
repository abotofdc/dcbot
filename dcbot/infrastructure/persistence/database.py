"""数据库连接与会话管理。"""
from contextlib import asynccontextmanager
import asyncio
from sqlalchemy import event
from sqlalchemy.orm.exc import StaleDataError
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from dcbot.infrastructure.persistence.models import Base


class Database:
    """封装 SQLAlchemy 异步引擎与会话工厂，供各 Repository 复用。"""

    def __init__(self, database_url: str) -> None:
        self._engine: AsyncEngine = create_async_engine(database_url)
        self._session_factory = async_sessionmaker(self._engine, expire_on_commit=False)

        if database_url.startswith("sqlite"):
            # WAL：读不挡写、写不挡读，降低并发读写时的锁冲突；
            # busy_timeout：遇到写锁时等待而非立即抛 "database is locked"。
            @event.listens_for(self._engine.sync_engine, "connect")
            def _set_sqlite_pragma(dbapi_connection, connection_record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.close()

    async def init_models(self) -> None:
        """创建数据表（首次启动时的建表操作）。"""
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        """获取一个新的数据库会话（带自动提交/回滚/关闭功能）。"""

        max_retries = 5
        for i in range(max_retries):
            async with self._session_factory() as session:
                try:
                    yield session
                    await session.commit()
                    break
                except StaleDataError:
                    await session.rollback()
                    await asyncio.sleep(0.1)  # 如果是并发冲突，等待一小段时间再重试
                    continue
                except Exception as e:
                    await session.rollback()
                    raise e
                finally:
                    await session.close()
            if i == max_retries - 1:
                raise RuntimeError("Max retries exceeded for database session.")

    async def close(self) -> None:
        """关闭数据库连接。"""
        await self._engine.dispose()
