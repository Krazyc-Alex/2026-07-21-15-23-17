"""行情异常层次 — MarketDataError 及子类。

依据 AI-031（异常有层次）、AI-060（异常用于不可恢复场景）。
异常层次：
    MarketDataError (base)
    ├── CandleFormatError        — K 线数据格式错误
    ├── InvalidCandleError       — K 线不变量违背（OHLC 关系非法）
    ├── InvalidIntervalError     — 不支持的周期
    └── MarketDataTimeoutError   — 行情数据超时
"""

from __future__ import annotations


class MarketDataError(Exception):
    """行情异常基类。

    所有行情数据相关异常的根。
    """

    def __init__(self, message: str, *, detail: str = "") -> None:
        """初始化行情异常。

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


class CandleFormatError(MarketDataError):
    """K 线数据格式错误。

    OKX 返回的 K 线数据格式不符合预期时抛出。
    """

    def __init__(self, raw_data: str) -> None:
        """初始化 K 线格式错误。

        Args:
            raw_data: 原始数据字符串。
        """
        super().__init__(
            "K 线数据格式错误",
            detail=f"raw_data={raw_data[:200]}",
        )
        self.raw_data = raw_data


class InvalidCandleError(MarketDataError):
    """K 线不变量违背异常。

    K 线的 OHLC 关系不满足值对象不变量时抛出，例如：
    high < max(open, close)、low > min(open, close)、
    high < low、close_time <= open_time、volume < 0。
    """

    def __init__(self, reason: str, *, detail: str = "") -> None:
        """初始化 K 线不变量违背异常。

        Args:
            reason: 违背的不变量描述。
            detail: 详细信息（可选，用于日志记录）。
        """
        super().__init__(
            f"K 线不变量违背：{reason}",
            detail=detail,
        )
        self.reason = reason


class InvalidIntervalError(MarketDataError):
    """不支持的周期异常。

    传入的 K 线周期不在支持列表中时抛出。
    """

    def __init__(self, interval: str) -> None:
        """初始化不支持的周期异常。

        Args:
            interval: 不支持的周期字符串。
        """
        super().__init__(
            f"不支持的 K 线周期：{interval}",
            detail=f"interval={interval}",
        )
        self.interval = interval


class MarketDataTimeoutError(MarketDataError):
    """行情数据超时异常。

    WebSocket 或 REST 请求超时时抛出。
    """

    def __init__(self, operation: str, timeout_ms: int) -> None:
        """初始化行情数据超时异常。

        Args:
            operation: 超时的操作名称。
            timeout_ms: 超时阈值（毫秒）。
        """
        super().__init__(
            f"行情数据超时：{operation}（{timeout_ms}ms）",
            detail=f"operation={operation}, timeout_ms={timeout_ms}",
        )
        self.operation = operation
        self.timeout_ms = timeout_ms
