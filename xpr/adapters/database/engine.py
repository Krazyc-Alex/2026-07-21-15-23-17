"""异步数据库引擎工厂 — 连接池管理。

依据 MASTER-033（SQLAlchemy 2.0 async）、DB-076（连接池 min=5/max=20/timeout=30/健康检查 300s）、
DB-127（生产 SSL/TLS）、TDS-174（连接池配置）。

提供从 DatabaseConfig 构建 AsyncEngine 的工厂函数，连接池参数完全由配置驱动。
引擎创建不在此模块执行（由 bootstrap 在启动时调用），本模块仅暴露纯函数工厂。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from xpr.infrastructure.config.schema import DatabaseConfig


def create_engine(config: DatabaseConfig) -> AsyncEngine:
    """从配置创建异步数据库引擎。

    依据 DB-076 配置连接池参数：
        - pool_size（min_size）
        - max_overflow（max_size - pool_size）
        - pool_timeout（获取连接超时）
        - pool_recycle（连接回收间隔，健康检查）
        - pool_pre_ping（取出连接前健康检查）

    生产环境通过 config.ssl_mode 强制 SSL（依据 DB-127）。

    Args:
        config: 数据库配置（含连接池与 SSL 参数）。

    Returns:
        配置好的 AsyncEngine 实例。

    Raises:
        ValueError: 连接池参数非法（pool_size <= 0 等，由 Pydantic 校验覆盖）。
    """
    engine = create_async_engine(
        config.url,
        echo=config.echo,
        echo_pool=False,
        pool_size=config.pool_size,
        max_overflow=config.max_overflow,
        pool_timeout=config.pool_timeout,
        pool_recycle=config.pool_recycle,
        pool_pre_ping=config.pool_pre_ping,
        pool_use_lifo=False,
        future=True,
    )
    return engine


async def dispose_engine(engine: AsyncEngine) -> None:
    """释放引擎连接池资源。

    在应用关闭时调用（bootstrap.shutdown），确保异步连接正确关闭。

    Args:
        engine: 待释放的 AsyncEngine。
    """
    await engine.dispose()
