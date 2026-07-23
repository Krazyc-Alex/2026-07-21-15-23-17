"""策略异常层次 — StrategyError 及子类。

依据 AI-031（异常有层次）、STRAT- 规范。
异常层次：
    StrategyError (base)
    ├── InvalidSignalError     — 无效信号
    ├── InvalidStrategyStateError — 非法策略状态
    └── SizingError            — 仓位计算错误
"""

from __future__ import annotations


class StrategyError(Exception):
    """策略异常基类。

    所有策略相关异常的根。
    """

    def __init__(self, message: str, *, detail: str = "") -> None:
        """初始化策略异常。

        Args:
            message: 异常摘要信息。
            detail: 详细信息（可选，用于日志记录）。
        """
        super().__init__(message)
        self._message = message
        self._detail = detail

    @property
    def message(self) -> str:
        """异常摘要信息。"""
        return self._message

    @property
    def detail(self) -> str:
        """异常详细信息。"""
        return self._detail


class InvalidSignalError(StrategyError):
    """无效信号异常。

    策略收到无效信号时抛出。
    """

    def __init__(self, reason: str) -> None:
        """初始化无效信号异常。

        Args:
            reason: 无效原因。
        """
        super().__init__(
            f"无效信号：{reason}",
            detail=f"reason={reason}",
        )
        self.reason = reason


class InvalidStrategyStateError(StrategyError):
    """非法策略状态异常。

    策略状态机尝试非法转换时抛出。
    """

    def __init__(self, from_state: str, to_state: str) -> None:
        """初始化策略状态异常。

        Args:
            from_state: 当前状态。
            to_state: 目标状态。
        """
        super().__init__(
            f"非法策略状态转换：{from_state} -> {to_state}",
            detail=f"from={from_state}, to={to_state}",
        )
        self.from_state = from_state
        self.to_state = to_state


class SizingError(StrategyError):
    """仓位计算错误异常。

    仓位 sizing 计算失败时抛出。
    """

    def __init__(self, reason: str) -> None:
        """初始化仓位计算错误。

        Args:
            reason: 计算失败原因。
        """
        super().__init__(
            f"仓位计算错误：{reason}",
            detail=f"reason={reason}",
        )
        self.reason = reason
