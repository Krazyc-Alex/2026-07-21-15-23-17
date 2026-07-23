"""Logging 模块测试 fixtures。"""

from __future__ import annotations

from pathlib import Path

import pytest

from xpr.infrastructure.logging.configurator import LoggingConfigurator
from xpr.infrastructure.logging.context import _log_context, _trace_id


@pytest.fixture(autouse=True)
def restore_logging() -> object:
    """每个测试后重置日志系统和上下文，防止状态泄漏。"""
    yield
    LoggingConfigurator.reset()
    # 清理 ContextVar 状态
    _trace_id.set(None)
    _log_context.set(None)


@pytest.fixture
def temp_log_dir(tmp_path: Path) -> Path:
    """临时日志目录。"""
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    return log_dir
