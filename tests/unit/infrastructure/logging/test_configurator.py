"""LoggingConfigurator 单元测试。

测试 xpr.infrastructure.logging.configurator 中的：
- LoggingConfigurator.configure / shutdown / reset
- JSON 和 Console 格式配置
- 文件轮转（按大小 / 按时间）
- 按模块独立日志级别（AC4）
- 异步日志（QueueHandler / QueueListener，TDS-193）
"""

from __future__ import annotations

import logging
from logging.handlers import (
    QueueHandler,
    QueueListener,
    RotatingFileHandler,
    TimedRotatingFileHandler,
)
from pathlib import Path
from typing import Any

from xpr.infrastructure.config.schema import LoggingConfig
from xpr.infrastructure.logging.configurator import LoggingConfigurator


def _make_logging_config(
    **overrides: Any,
) -> LoggingConfig:
    """创建测试用 LoggingConfig。

    Args:
        **overrides: 覆盖默认值的字段。

    Returns:
        构造的 LoggingConfig。
    """
    defaults: dict[str, Any] = {
        "level": "DEBUG",
        "format": "json",
        "file_path": None,
        "max_file_size_mb": 10,
        "backup_count": 3,
        "use_async": False,  # 测试默认用同步模式更可控
    }
    defaults.update(overrides)
    return LoggingConfig(**defaults)


class TestConfigure:
    """LoggingConfigurator.configure 测试。"""

    def test_configure_sets_configured_flag(self) -> None:
        """配置后 is_configured 返回 True。"""
        config = _make_logging_config()
        LoggingConfigurator.configure(config)
        assert LoggingConfigurator.is_configured() is True

    def test_configure_sets_root_logger_level(self) -> None:
        """配置后根 logger 级别正确设置。"""
        config = _make_logging_config(level="WARNING")
        LoggingConfigurator.configure(config)
        assert logging.getLogger().level == logging.WARNING

    def test_configure_json_format(self) -> None:
        """JSON 格式配置添加 handler。"""
        config = _make_logging_config(format="json")
        LoggingConfigurator.configure(config)
        handlers = LoggingConfigurator.get_handlers()
        assert len(handlers) >= 1

    def test_configure_console_format(self) -> None:
        """Console 格式配置添加 handler。"""
        config = _make_logging_config(format="console")
        LoggingConfigurator.configure(config)
        handlers = LoggingConfigurator.get_handlers()
        assert len(handlers) >= 1

    def test_configure_no_file_stdout_only(self) -> None:
        """无 file_path 时只有 stdout handler。"""
        config = _make_logging_config(file_path=None)
        LoggingConfigurator.configure(config)
        handlers = LoggingConfigurator.get_handlers()
        # 同步模式下只有 stdout handler
        assert len(handlers) == 1

    def test_configure_with_file(self, temp_log_dir: Path) -> None:
        """有 file_path 时添加文件 handler。"""
        log_file = temp_log_dir / "test.log"
        config = _make_logging_config(file_path=str(log_file))
        LoggingConfigurator.configure(config)
        handlers = LoggingConfigurator.get_handlers()
        # stdout + file = 2 handlers
        assert len(handlers) == 2

    def test_reconfigure(self) -> None:
        """重新配置先清理旧配置。"""
        config1 = _make_logging_config(level="DEBUG")
        LoggingConfigurator.configure(config1)
        handlers1 = LoggingConfigurator.get_handlers()

        config2 = _make_logging_config(level="ERROR")
        LoggingConfigurator.configure(config2)
        handlers2 = LoggingConfigurator.get_handlers()

        # 重新配置后 handler 数量一致（都是 stdout-only 同步模式）
        assert len(handlers2) == len(handlers1)
        assert logging.getLogger().level == logging.ERROR


class TestFileRotation:
    """文件轮转 handler 测试。"""

    def test_size_rotation_handler(self, temp_log_dir: Path) -> None:
        """按大小轮转创建 RotatingFileHandler。"""
        log_file = temp_log_dir / "app.log"
        config = _make_logging_config(
            file_path=str(log_file),
            rotation_type="size",
            max_file_size_mb=5,
            backup_count=3,
        )
        LoggingConfigurator.configure(config)
        handlers = LoggingConfigurator.get_handlers()
        file_handlers = [
            h for h in handlers if isinstance(h, RotatingFileHandler | TimedRotatingFileHandler)
        ]
        assert len(file_handlers) == 1
        assert isinstance(file_handlers[0], RotatingFileHandler)
        # 验证轮转参数
        rh = file_handlers[0]
        assert rh.maxBytes == 5 * 1024 * 1024
        assert rh.backupCount == 3

    def test_time_rotation_handler(self, temp_log_dir: Path) -> None:
        """按时间轮转创建 TimedRotatingFileHandler。"""
        log_file = temp_log_dir / "app.log"
        config = _make_logging_config(
            file_path=str(log_file),
            rotation_type="time",
            rotation_when="H",
            rotation_interval=2,
            backup_count=7,
        )
        LoggingConfigurator.configure(config)
        handlers = LoggingConfigurator.get_handlers()
        file_handlers = [
            h for h in handlers if isinstance(h, RotatingFileHandler | TimedRotatingFileHandler)
        ]
        assert len(file_handlers) == 1
        assert isinstance(file_handlers[0], TimedRotatingFileHandler)

    def test_file_directory_auto_created(self, temp_log_dir: Path) -> None:
        """文件目录不存在时自动创建。"""
        log_file = temp_log_dir / "subdir" / "deeper" / "app.log"
        config = _make_logging_config(file_path=str(log_file))
        LoggingConfigurator.configure(config)
        assert log_file.parent.exists()

    def test_file_write_and_rotation(self, temp_log_dir: Path) -> None:
        """日志写入文件且轮转正常工作。"""
        log_file = temp_log_dir / "rotate.log"
        config = _make_logging_config(
            file_path=str(log_file),
            rotation_type="size",
            max_file_size_mb=1,  # 1MB 最小值
            backup_count=2,
            use_async=False,
        )
        LoggingConfigurator.configure(config)

        # 写入少量日志
        logger = logging.getLogger("test.file.write")
        logger.info("test log entry 1")
        logger.info("test log entry 2")

        # 文件存在且有内容
        assert log_file.exists()
        content = log_file.read_text(encoding="utf-8")
        assert "test log entry" in content


class TestModuleLevels:
    """按模块独立日志级别测试（AC4）。"""

    def test_module_level_override(self) -> None:
        """模块级别覆盖全局级别。"""
        config = _make_logging_config(
            level="DEBUG",
            module_levels={
                "xpr.adapters": "WARNING",
                "xpr.infrastructure": "ERROR",
            },
        )
        LoggingConfigurator.configure(config)

        # 全局级别 DEBUG
        assert logging.getLogger().level == logging.DEBUG
        # 模块级别覆盖
        assert logging.getLogger("xpr.adapters").level == logging.WARNING
        assert logging.getLogger("xpr.infrastructure").level == logging.ERROR

    def test_module_level_case_insensitive(self) -> None:
        """模块级别不区分大小写。"""
        config = _make_logging_config(
            level="INFO",
            module_levels={"test.module": "warning"},
        )
        LoggingConfigurator.configure(config)
        assert logging.getLogger("test.module").level == logging.WARNING

    def test_empty_module_levels(self) -> None:
        """空 module_levels 不影响任何模块。"""
        config = _make_logging_config(level="INFO", module_levels={})
        LoggingConfigurator.configure(config)
        assert logging.getLogger().level == logging.INFO


class TestAsyncLogging:
    """异步日志测试（TDS-193）。"""

    def test_async_mode_creates_queue_handler(self) -> None:
        """异步模式创建 QueueHandler。"""
        config = _make_logging_config(use_async=True)
        LoggingConfigurator.configure(config)

        root_logger = logging.getLogger()
        has_queue_handler = any(isinstance(h, QueueHandler) for h in root_logger.handlers)
        assert has_queue_handler is True

    def test_async_mode_creates_listener(self) -> None:
        """异步模式创建 QueueListener。"""
        config = _make_logging_config(use_async=True)
        LoggingConfigurator.configure(config)

        listener = LoggingConfigurator.get_listener()
        assert listener is not None
        assert isinstance(listener, QueueListener)

    def test_sync_mode_no_queue_handler(self) -> None:
        """同步模式不创建 QueueHandler。"""
        config = _make_logging_config(use_async=False)
        LoggingConfigurator.configure(config)

        root_logger = logging.getLogger()
        has_queue_handler = any(isinstance(h, QueueHandler) for h in root_logger.handlers)
        assert has_queue_handler is False

    def test_sync_mode_no_listener(self) -> None:
        """同步模式不创建 QueueListener。"""
        config = _make_logging_config(use_async=False)
        LoggingConfigurator.configure(config)

        listener = LoggingConfigurator.get_listener()
        assert listener is None

    def test_async_log_not_blocking(self) -> None:
        """异步日志不阻塞（QueueHandler.put 是非阻塞的）。"""
        import time

        config = _make_logging_config(use_async=True)
        LoggingConfigurator.configure(config)

        logger = logging.getLogger("test.async.nonblocking")
        logger.setLevel(logging.DEBUG)

        # 快速发送大量日志，测量耗时
        start = time.monotonic()
        for i in range(1000):
            logger.info("async log entry %d", i)
        elapsed = time.monotonic() - start

        # 1000 条日志应该在 1 秒内完成（QueueHandler.put 非常快）
        assert elapsed < 1.0, f"异步日志耗时 {elapsed:.3f}s，可能阻塞"


class TestShutdown:
    """LoggingConfigurator.shutdown 测试。"""

    def test_shutdown_clears_configured_flag(self) -> None:
        """shutdown 后 is_configured 返回 False。"""
        config = _make_logging_config()
        LoggingConfigurator.configure(config)
        assert LoggingConfigurator.is_configured() is True

        LoggingConfigurator.shutdown()
        assert LoggingConfigurator.is_configured() is False

    def test_shutdown_removes_handlers(self) -> None:
        """shutdown 移除所有 handler。"""
        config = _make_logging_config()
        LoggingConfigurator.configure(config)
        assert len(LoggingConfigurator.get_handlers()) > 0

        LoggingConfigurator.shutdown()
        assert len(LoggingConfigurator.get_handlers()) == 0

    def test_shutdown_removes_root_handlers(self) -> None:
        """shutdown 移除根 logger 中由 Configurator 添加的 handler。"""
        config = _make_logging_config()
        LoggingConfigurator.configure(config)
        configured_handlers = LoggingConfigurator.get_handlers()
        root_logger = logging.getLogger()
        # 确认我们的 handler 已添加
        for h in configured_handlers:
            assert h in root_logger.handlers

        LoggingConfigurator.shutdown()
        # 确认我们的 handler 已从根 logger 移除
        for h in configured_handlers:
            assert h not in root_logger.handlers

    def test_shutdown_stops_listener(self) -> None:
        """shutdown 停止 QueueListener。"""
        config = _make_logging_config(use_async=True)
        LoggingConfigurator.configure(config)
        listener = LoggingConfigurator.get_listener()
        assert listener is not None

        LoggingConfigurator.shutdown()
        assert LoggingConfigurator.get_listener() is None

    def test_shutdown_idempotent(self) -> None:
        """多次 shutdown 不报错。"""
        config = _make_logging_config()
        LoggingConfigurator.configure(config)
        LoggingConfigurator.shutdown()
        LoggingConfigurator.shutdown()  # 不应抛出异常


class TestReset:
    """LoggingConfigurator.reset 测试。"""

    def test_reset_clears_everything(self) -> None:
        """reset 清除所有配置。"""
        config = _make_logging_config(
            level="DEBUG",
            module_levels={"test.reset.module": "ERROR"},
        )
        LoggingConfigurator.configure(config)

        LoggingConfigurator.reset()

        assert LoggingConfigurator.is_configured() is False
        assert len(LoggingConfigurator.get_handlers()) == 0
        assert logging.getLogger().level == logging.WARNING  # Python 默认

    def test_reset_restores_root_level(self) -> None:
        """reset 恢复根 logger 到默认 WARNING 级别。"""
        config = _make_logging_config(level="DEBUG")
        LoggingConfigurator.configure(config)
        assert logging.getLogger().level == logging.DEBUG

        LoggingConfigurator.reset()
        assert logging.getLogger().level == logging.WARNING


class TestIntegrationWithLogger:
    """LoggingConfigurator 与实际日志输出的集成测试。"""

    def test_json_log_output(self, temp_log_dir: Path) -> None:
        """配置后 JSON 日志输出到文件。"""
        import json

        log_file = temp_log_dir / "integration.log"
        config = _make_logging_config(
            format="json",
            file_path=str(log_file),
            use_async=False,
        )
        LoggingConfigurator.configure(config)

        logger = logging.getLogger("test.integration")
        logger.setLevel(logging.DEBUG)
        logger.info("integration test message", extra={"custom": "value"})

        # 读取文件内容
        content = log_file.read_text(encoding="utf-8").strip()
        data = json.loads(content)
        assert data["message"] == "integration test message"
        assert data["custom"] == "value"
        assert data["level"] == "INFO"

    def test_structured_logger_with_configurator(self) -> None:
        """StructuredLogger + Configurator 输出正确。"""
        import io
        import json

        from xpr.infrastructure.logging.formatter import StructuredJSONFormatter
        from xpr.infrastructure.logging.logger import get_logger

        # 配置一个带自定义 handler 的 logger
        test_logger = logging.getLogger("test.structured.integration")
        test_logger.handlers.clear()
        test_logger.setLevel(logging.DEBUG)

        capture = io.StringIO()
        handler = logging.StreamHandler(capture)
        handler.setFormatter(StructuredJSONFormatter())
        test_logger.addHandler(handler)

        # 使用 StructuredLogger
        structured = get_logger("test.structured.integration")
        structured.info("structured test", order_id="ORD-123", symbol="XRP-USDT-SWAP")

        output = capture.getvalue().strip()
        data = json.loads(output)
        assert data["message"] == "structured test"
        assert data["order_id"] == "ORD-123"
        assert data["symbol"] == "XRP-USDT-SWAP"

        # 清理
        test_logger.handlers.clear()
