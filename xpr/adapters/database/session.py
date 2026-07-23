"""异步会话工厂 — AsyncSession 管理。

依据 MASTER-033（SQLAlchemy 2.0 async）、DB-074（全部数据库操作使用 AsyncSession）。

提供从 AsyncEngine 构建 async_sessionmaker 的工厂函数。
会话通过异步上下文管理器使用（async with session_factory() as session），
确保事务边界清晰（依据 DB-110~112）。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker


def create_session_factory(
    engine: AsyncEngine,
    *,
    expire_on_commit: bool = False,
) -> async_sessionmaker[AsyncSession]:
    """从引擎创建异步会话工厂。

    Args:
        engine: 异步数据库引擎。
        expire_on_commit: 提交后是否过期对象（默认 False，避免重复查询）。

    Returns:
        async_sessionmaker 实例，调用后可获得 AsyncSession。
    """
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=expire_on_commit,
        autoflush=False,
        autocommit=False,
    )
