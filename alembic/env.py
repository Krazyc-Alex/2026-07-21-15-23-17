"""Alembic 环境配置（异步 SQLAlchemy 2.0）。

依据 DB-080~086（Alembic 迁移规范）、MASTER-033（async 风格）。
通过 ConfigLoader 读取 DatabaseConfig 注入 sqlalchemy.url，支持
offline（生成 SQL）/ online（异步连接执行）两种模式。

环境变量：
    XPR_ENV        运行环境（默认 development）
    XPR_CONFIG_DIR 配置目录（默认 deploy/config）
    XPR_ENV_FILE   .env 文件路径（可选）
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# 将项目根目录加入 sys.path，使本脚本可 import xpr 包
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from xpr.adapters.database.models import Base
from xpr.infrastructure.config import ConfigLoader
from xpr.infrastructure.config.schema import SystemConfig

config = context.config

# 元数据来源：ORM 模型 Base.metadata（autogenerate 比对基准）
target_metadata = Base.metadata


def _load_database_url() -> str:
    """从 DatabaseConfig 加载实际数据库 URL，覆盖 alembic.ini 占位符。"""
    environment = os.environ.get("XPR_ENV", "development")
    config_dir = os.environ.get("XPR_CONFIG_DIR", str(PROJECT_ROOT / "deploy" / "config"))
    env_file = os.environ.get("XPR_ENV_FILE")
    loader = ConfigLoader(config_dir, Path(env_file) if env_file else None)
    system_config: SystemConfig = loader.load(environment)
    return str(system_config.database.url)


config.set_main_option("sqlalchemy.url", _load_database_url())


def run_migrations_offline() -> None:
    """Offline 模式：仅生成 SQL，不连接数据库（用于审查 / CI 产出 SQL）。"""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_name="postgresql",
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    """Online 模式：在给定连接上执行迁移。"""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_migrations_online() -> None:
    """Online 模式：建立异步引擎并连接执行迁移。"""
    section = config.get_section(config.config_ini_section, {})
    connectable = async_engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Online 模式入口（同步包装异步执行）。"""
    asyncio.run(_run_migrations_online())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
