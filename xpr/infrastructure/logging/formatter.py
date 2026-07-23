"""结构化日志 Formatter — JSON 格式 + 敏感字段自动脱敏。

依据 TDS-190（JSON 格式，含 timestamp/level/module/trace_id/上下文）、
TDS-192（敏感字段自动脱敏）、CODE-080~091（日志格式与脱敏规则）。

提供两种 Formatter：
- StructuredJSONFormatter：JSON 输出，可被 ELK / Loki 解析（AC1）
- ConsoleFormatter：人类可读格式，开发环境使用
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from xpr.infrastructure.config.masking import is_sensitive_field, mask_secret
from xpr.infrastructure.logging.context import get_log_context, get_trace_id

# 标准 LogRecord 属性集合（用于区分 extra 字段）
_STANDARD_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "taskName",
    }
)


def _mask_value(key: str, value: Any) -> Any:
    """如果字段名是敏感字段，对其值进行脱敏。

    依据 CODE-090/091：敏感字段自动脱敏。

    Args:
        key: 字段名。
        value: 字段值。

    Returns:
        脱敏后的值（如果是敏感字段），或原始值。
    """
    if isinstance(value, str) and is_sensitive_field(key):
        return mask_secret(value)
    return value


def _mask_dict(data: dict[str, Any]) -> dict[str, Any]:
    """递归脱敏字典中的敏感字段。

    依据 CODE-091：formatter 自动脱敏已知敏感字段。

    Args:
        data: 原始字典。

    Returns:
        脱敏后的字典副本。
    """
    result: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, dict):
            result[key] = _mask_dict(value)
        elif isinstance(value, list):
            result[key] = [
                _mask_dict(item) if isinstance(item, dict) else _mask_value(key, item)
                for item in value
            ]
        else:
            result[key] = _mask_value(key, value)
    return result


class StructuredJSONFormatter(logging.Formatter):
    """JSON 结构化日志 Formatter。

    输出 JSON 格式日志，包含以下字段（依据 CODE-080/TDS-190）：
    - timestamp: ISO 8601 时间戳
    - level: 日志级别
    - logger: logger 名称
    - module: 模块名
    - trace_id: 追踪 ID（TDS-191）
    - message: 日志消息
    - 上下文字段: 来自 log_context 管理器和 StructuredLogger 的 kwargs

    敏感字段（api_key/secret/passphrase/sign 等）自动脱敏（TDS-192/CODE-090/091）。
    """

    def __init__(self, date_format: str = "%Y-%m-%dT%H:%M:%S.%fZ") -> None:
        """初始化 JSON Formatter。

        Args:
            date_format: 时间戳格式字符串，默认 ISO 8601。
        """
        self._date_format = date_format

    def format(self, record: logging.LogRecord) -> str:
        """格式化日志记录为 JSON 字符串。

        Args:
            record: 原始日志记录。

        Returns:
            JSON 格式的日志字符串。
        """
        # 依据 CODE-080：构建 JSON 日志基础字段
        log_entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).strftime(self._date_format),
            "level": record.levelname,
            "logger": record.name,
            "module": record.module,
            "trace_id": get_trace_id(),
            "message": record.getMessage(),
        }

        # 合并上下文字段（来自 log_context 管理器）
        ctx = get_log_context()
        log_entry.update(ctx)

        # 提取 extra 字段（标准 logging 的 extra= 参数）
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                log_entry[key] = value

        # 提取 StructuredLogger 的结构化字段
        structured = getattr(record, "_structured", None)
        if isinstance(structured, dict):
            log_entry.update(structured)

        # 依据 TDS-192/CODE-091：敏感字段自动脱敏
        log_entry = _mask_dict(log_entry)

        # 异常信息
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            log_entry["stack_info"] = self.formatStack(record.stack_info)

        return json.dumps(log_entry, ensure_ascii=False, default=str)


class ConsoleFormatter(logging.Formatter):
    """人类可读控制台 Formatter（开发环境使用）。

    格式：[时间] [级别] [logger] [trace_id] 消息 key=value key=value

    敏感字段同样自动脱敏（CODE-090/091）。
    """

    # 级别颜色映射（ANSI 转义码）
    _LEVEL_COLORS: dict[str, str] = {
        "DEBUG": "\033[36m",  # cyan
        "INFO": "\033[32m",  # green
        "WARNING": "\033[33m",  # yellow
        "ERROR": "\033[31m",  # red
        "CRITICAL": "\033[35m",  # magenta
    }
    _RESET_COLOR: str = "\033[0m"

    def __init__(
        self,
        date_format: str = "%H:%M:%S",
        use_color: bool = True,
    ) -> None:
        """初始化控制台 Formatter。

        Args:
            date_format: 时间戳格式，默认只显示时分秒。
            use_color: 是否使用 ANSI 颜色。
        """
        self._date_format = date_format
        self._use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        """格式化日志记录为人类可读字符串。

        Args:
            record: 原始日志记录。

        Returns:
            人类可读的日志字符串。
        """
        timestamp = datetime.fromtimestamp(record.created, tz=UTC).strftime(self._date_format)

        trace_id = get_trace_id()
        trace_short = trace_id[:8] if trace_id else "-"

        level_str = record.levelname
        if self._use_color:
            color = self._LEVEL_COLORS.get(record.levelname, "")
            level_str = f"{color}{level_str:<8s}{self._RESET_COLOR}"

        parts: list[str] = [
            f"[{timestamp}]",
            f"[{level_str}]",
            f"[{record.name}]",
            f"[{trace_short}]",
            record.getMessage(),
        ]

        # 上下文字段
        ctx = get_log_context()
        for key, value in ctx.items():
            parts.append(f"{key}={_mask_value(key, value)}")

        # extra 字段
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                parts.append(f"{key}={_mask_value(key, value)}")

        # StructuredLogger 的结构化字段
        structured = getattr(record, "_structured", None)
        if isinstance(structured, dict):
            for key, value in structured.items():
                parts.append(f"{key}={_mask_value(key, value)}")

        result = " ".join(parts)

        if record.exc_info:
            result += "\n" + self.formatException(record.exc_info)
        if record.stack_info:
            result += "\n" + self.formatStack(record.stack_info)

        return result
