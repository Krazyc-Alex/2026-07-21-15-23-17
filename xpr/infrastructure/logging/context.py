"""日志上下文管理 — trace_id 与上下文字段注入。

依据 TDS-191（trace_id 贯穿一次请求的所有日志）。
使用 contextvars.ContextVar 存储 trace_id 和额外上下文字段，
确保 asyncio 任务间的上下文隔离（每个 Task 拥有独立的上下文副本）。
"""

from __future__ import annotations

import contextvars
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

# trace_id 上下文变量，贯穿一次请求的所有日志（TDS-191）
_trace_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("xpr_trace_id", default=None)

# 额外上下文字段（如 order_id, request_id 等）
# 使用 None 作为默认值，避免可变对象作为 ContextVar 默认值（B039）
_log_context: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "xpr_log_context", default=None
)


def get_trace_id() -> str | None:
    """获取当前上下文的 trace_id。

    Returns:
        当前 trace_id，未设置时返回 None。
    """
    return _trace_id.get()


def set_trace_id(trace_id: str | None) -> contextvars.Token[str | None]:
    """设置 trace_id。

    Args:
        trace_id: 要设置的 trace_id，None 表示清除。

    Returns:
        ContextVar token，用于后续 reset。
    """
    return _trace_id.set(trace_id)


def get_log_context() -> dict[str, Any]:
    """获取当前上下文的额外字段副本。

    Returns:
        上下文字段的浅拷贝。
    """
    current = _log_context.get()
    return dict(current) if current is not None else {}


def generate_trace_id() -> str:
    """生成唯一 trace_id。

    使用 UUID4 的十六进制表示，32 字符无连字符。

    Returns:
        唯一 trace_id 字符串。
    """
    return uuid.uuid4().hex


def bind_context(**fields: Any) -> contextvars.Token[dict[str, Any] | None]:
    """绑定上下文字段（持久化，非上下文管理器）。

    将字段合并到当前上下文。与 log_context 不同，此函数不会自动恢复，
    需要调用者保存返回的 token 并在适当时机调用 reset_log_context。

    Args:
        **fields: 要绑定的上下文字段。

    Returns:
        ContextVar token，用于后续 reset_log_context。
    """
    current = _log_context.get()
    base = dict(current) if current is not None else {}
    base.update(fields)
    return _log_context.set(base)


def reset_log_context(token: contextvars.Token[dict[str, Any] | None]) -> None:
    """恢复上下文字段到之前的状态。

    Args:
        token: bind_context 返回的 token。
    """
    _log_context.reset(token)


@contextmanager
def log_context(
    *,
    trace_id: str | None = None,
    **fields: Any,
) -> Iterator[dict[str, Any]]:
    """日志上下文管理器。

    自动注入 trace_id 和额外字段到上下文。退出时恢复原始上下文。
    依据 TDS-191：trace_id 贯穿一次请求的所有日志。

    用法::

        with log_context(order_id="12345", request_id="req-001") as ctx:
            logger.info("订单提交")  # 自动包含 trace_id, order_id, request_id
            logger.info("订单成交")  # 同一 trace_id

    Args:
        trace_id: 追踪 ID，None 则自动生成。
        **fields: 额外上下文字段（如 order_id, request_id）。

    Yields:
        当前上下文的字段字典（包含 trace_id 和所有额外字段）。
    """
    tid = trace_id or generate_trace_id()
    trace_token = _trace_id.set(tid)

    current = _log_context.get()
    old_ctx = dict(current) if current is not None else {}
    new_ctx = {**old_ctx, **fields}
    ctx_token = _log_context.set(new_ctx)

    try:
        yield {**new_ctx, "trace_id": tid}
    finally:
        _trace_id.reset(trace_token)
        _log_context.reset(ctx_token)
