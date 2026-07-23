"""日志系统 — 结构化日志、上下文注入、文件轮转、异步日志。

依据 MS-003（M3 日志系统）、TDS-190~193、CODE-080~091。

公共 API：
    LoggingConfigurator: 日志系统配置器
    StructuredLogger: 结构化日志记录器
    get_logger: 获取 StructuredLogger 实例
    log_context: 日志上下文管理器（trace_id + 上下文字段）
    get_trace_id: 获取当前 trace_id
    set_trace_id: 设置 trace_id
    generate_trace_id: 生成唯一 trace_id
    bind_context: 持久化绑定上下文字段
    reset_log_context: 恢复上下文字段
    StructuredJSONFormatter: JSON 格式 formatter
    ConsoleFormatter: 控制台格式 formatter
"""

from xpr.infrastructure.logging.configurator import LoggingConfigurator
from xpr.infrastructure.logging.context import (
    bind_context,
    generate_trace_id,
    get_log_context,
    get_trace_id,
    log_context,
    reset_log_context,
    set_trace_id,
)
from xpr.infrastructure.logging.formatter import ConsoleFormatter, StructuredJSONFormatter
from xpr.infrastructure.logging.logger import StructuredLogger, get_logger

__all__ = [
    "ConsoleFormatter",
    "LoggingConfigurator",
    "StructuredJSONFormatter",
    "StructuredLogger",
    "bind_context",
    "generate_trace_id",
    "get_log_context",
    "get_logger",
    "get_trace_id",
    "log_context",
    "reset_log_context",
    "set_trace_id",
]
