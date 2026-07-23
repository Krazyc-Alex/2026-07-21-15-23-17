"""LoggingConfigurator — 日志系统配置器。

依据 TDS-190（日志架构：文件轮转 + stdout）、TDS-193（异步日志不阻塞事件循环）、
AC4（日志级别可按模块独立配置）、AC5（异步日志不阻塞事件循环）。

配置流程：
1. 创建 formatter（JSON 或 Console）
2. 创建 handlers（stdout + 可选文件轮转）
3. 配置异步日志（QueueHandler + QueueListener）
4. 设置全局日志级别
5. 配置按模块独立日志级别（AC4）

异步日志架构（TDS-193）::

    应用代码 → QueueHandler（非阻塞）→ Queue → QueueListener（独立线程）
                                                         ├── StreamHandler（stdout）
                                                         └── RotatingFileHandler（文件轮转）
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import (
    QueueHandler,
    QueueListener,
    RotatingFileHandler,
    TimedRotatingFileHandler,
)
from pathlib import Path
from queue import Queue
from typing import Any

from xpr.infrastructure.config.schema import LoggingConfig
from xpr.infrastructure.logging.formatter import ConsoleFormatter, StructuredJSONFormatter

# QueueListener 实例引用，用于 shutdown 时停止
_listener: QueueListener | None = None

# 已注册的 handler 列表，用于 shutdown 时清理
_handlers: list[logging.Handler] = []

# 标记是否已配置
_configured: bool = False


class LoggingConfigurator:
    """日志系统配置器。

    依据 TDS-190/TDS-193 配置结构化日志系统：
    - JSON 格式输出（可被 ELK / Loki 解析）
    - 文件轮转（按大小或按时间）
    - stdout 输出（Docker logs 采集）
    - 异步日志（QueueHandler + QueueListener，不阻塞事件循环）
    - 按模块独立日志级别（AC4）

    使用方式::

        LoggingConfigurator.configure(config.logging)
        # ... 应用运行 ...
        LoggingConfigurator.shutdown()
    """

    @staticmethod
    def configure(config: LoggingConfig) -> None:
        """配置日志系统。

        依据 TDS-190（日志架构）、TDS-193（异步日志）。
        如果已配置，先清理旧配置再重新配置。

        Args:
            config: 日志配置。
        """
        global _configured, _handlers, _listener  # noqa: PLW0603

        # 如果已配置，先清理
        if _configured:
            LoggingConfigurator.shutdown()

        # 创建 formatter
        formatter: logging.Formatter
        if config.format == "json":
            formatter = StructuredJSONFormatter(date_format=config.date_format)
        else:
            formatter = ConsoleFormatter(date_format="%H:%M:%S", use_color=True)

        # 创建实际 handlers（QueueListener 会将日志分发到这些 handlers）
        actual_handlers: list[logging.Handler] = []

        # stdout handler（Docker logs 采集，依据 TDS-190 架构图）
        stdout_handler = logging.StreamHandler(sys.stdout)
        stdout_handler.setFormatter(formatter)
        actual_handlers.append(stdout_handler)

        # 文件 handler（可选，依据 TDS-190 架构图：文件轮转）
        if config.file_path is not None:
            file_handler = LoggingConfigurator._create_file_handler(config)
            file_handler.setFormatter(formatter)
            actual_handlers.append(file_handler)

        # 依据 TDS-193：异步日志不阻塞事件循环
        if config.use_async:
            # QueueHandler 只是将 record 放入队列（非阻塞），
            # QueueListener 在独立线程中读取队列并分发到实际 handlers
            log_queue: Queue[logging.LogRecord] = Queue()
            queue_handler = QueueHandler(log_queue)

            _listener = QueueListener(log_queue, *actual_handlers, respect_handler_level=True)
            _listener.start()

            root_logger = logging.getLogger()
            root_logger.addHandler(queue_handler)

            # 保存 handlers 引用用于清理
            _handlers = [queue_handler]
            _handlers.extend(actual_handlers)
        else:
            # 同步模式：直接添加 handlers
            root_logger = logging.getLogger()
            for handler in actual_handlers:
                root_logger.addHandler(handler)

            _handlers = list(actual_handlers)

        # 设置全局日志级别
        root_logger.setLevel(config.level)

        # 依据 AC4：按模块独立配置日志级别
        for module_name, level in config.module_levels.items():
            logging.getLogger(module_name).setLevel(level)

        _configured = True

    @staticmethod
    def _create_file_handler(config: LoggingConfig) -> logging.Handler:
        """创建文件轮转 handler。

        依据 TDS-190 架构图：文件轮转（按 100MB + 按天）。
        支持两种轮转策略：按大小（RotatingFileHandler）和按时间（TimedRotatingFileHandler）。

        Args:
            config: 日志配置。

        Returns:
            文件轮转 handler 实例。

        Raises:
            OSError: 无法创建日志目录。
        """
        log_path = Path(config.file_path)  # type: ignore[arg-type]
        log_path.parent.mkdir(parents=True, exist_ok=True)

        if config.rotation_type == "size":
            return RotatingFileHandler(
                filename=str(log_path),
                maxBytes=config.max_file_size_mb * 1024 * 1024,
                backupCount=config.backup_count,
                encoding="utf-8",
            )
        # rotation_type == "time"
        return TimedRotatingFileHandler(
            filename=str(log_path),
            when=config.rotation_when,
            interval=config.rotation_interval,
            backupCount=config.backup_count,
            encoding="utf-8",
        )

    @staticmethod
    def shutdown() -> None:
        """关闭日志系统，释放资源。

        停止 QueueListener（异步模式）并移除所有 handler。
        应在应用关闭时调用。
        """
        global _configured, _handlers, _listener  # noqa: PLW0603

        if _listener is not None:
            _listener.stop()
            _listener = None

        root_logger = logging.getLogger()

        for handler in _handlers:
            root_logger.removeHandler(handler)
            handler.close()
        _handlers = []

        _configured = False

    @staticmethod
    def is_configured() -> bool:
        """检查日志系统是否已配置。

        Returns:
            True 如果已配置。
        """
        return _configured

    @staticmethod
    def get_handlers() -> list[logging.Handler]:
        """获取已注册的 handler 列表（主要用于测试）。

        Returns:
            handler 列表的副本。
        """
        return list(_handlers)

    @staticmethod
    def get_listener() -> QueueListener | None:
        """获取 QueueListener 实例（主要用于测试）。

        Returns:
            QueueListener 实例，同步模式或未配置时返回 None。
        """
        return _listener

    @staticmethod
    def reset() -> None:
        """重置日志配置到 Python 默认状态。

        移除所有 handler，重置为 WARNING 级别。
        主要用于测试隔离。
        """
        LoggingConfigurator.shutdown()

        root_logger = logging.getLogger()
        # 移除所有剩余 handler
        for handler in list(root_logger.handlers):
            root_logger.removeHandler(handler)
            handler.close()
        root_logger.setLevel(logging.WARNING)

        # 重置所有已配置模块的级别
        # 遍历 logger 管理器中的所有 logger
        manager = logging.Logger.manager
        logger_dict: dict[str, Any] = manager.loggerDict
        for name in list(logger_dict.keys()):
            logger_obj = logger_dict[name]
            if isinstance(logger_obj, logging.Logger):
                logger_obj.setLevel(logging.NOTSET)


# 常量：Python 默认日志级别，供外部引用
DEFAULT_LEVEL: int = logging.WARNING
