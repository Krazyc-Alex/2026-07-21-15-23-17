"""集成测试骨架 — conftest.py。

M1 阶段仅骨架，具体集成测试在后续 Milestone 添加。
需要 Docker 环境（PostgreSQL + Redis）。
"""

from __future__ import annotations

import pytest

from xpr.infrastructure.logging.configurator import LoggingConfigurator


@pytest.fixture(scope="session")
def docker_compose_file() -> str:
    """Docker Compose 配置文件路径。"""
    return "deploy/docker/docker-compose.dev.yml"


@pytest.fixture(autouse=True)
def restore_logging() -> object:
    """每个测试后重置日志系统，防止 ApplicationBootstrap 配置的日志状态泄漏。"""
    yield
    LoggingConfigurator.reset()


# M4+ 阶段添加数据库集成测试 fixtures
# M5+ 阶段添加 OKX API 集成测试 fixtures
