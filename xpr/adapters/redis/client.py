"""Redis 连接管理器 — 异步连接池。

依据 DB-090~103（Redis 数据结构与连接管理）、MASTER-035（Redis 7+）。
使用 redis.asyncio 的 ConnectionPool 复用连接（依据 DB-098 连接复用）。

配置完全由 RedisConfig 驱动：host/port/db/password/max_connections/
socket_timeout/health_check_interval（依据 DB-076 连接健康检查）。
"""

from __future__ import annotations

from redis.asyncio import ConnectionPool, Redis

from xpr.infrastructure.config.schema import RedisConfig


def create_redis_client(config: RedisConfig) -> Redis:
    """从配置创建异步 Redis 客户端（带连接池）。

    Args:
        config: Redis 配置。

    Returns:
        配置好的异步 Redis 客户端实例。
    """
    password = config.password.get_secret_value() if config.password is not None else None
    pool = ConnectionPool(
        host=config.host,
        port=config.port,
        db=config.db,
        password=password,
        max_connections=config.max_connections,
        socket_timeout=config.socket_timeout,
        socket_connect_timeout=config.socket_connect_timeout,
        health_check_interval=config.health_check_interval,
        decode_responses=config.decode_responses,
    )
    return Redis(connection_pool=pool)


async def close_redis_client(client: Redis) -> None:
    """关闭 Redis 客户端并释放连接池。

    Args:
        client: 待关闭的 Redis 客户端。
    """
    await client.aclose()
