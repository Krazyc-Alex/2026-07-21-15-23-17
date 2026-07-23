"""资金安全异常层次 — FundSafetyError 及子类。

P1-3 优化项：独立资金安全上下文。
依据 AI-031（异常有层次）、PRD-190~199（资金安全测试）。

异常层次：
    FundSafetyError (base)
    ├── DuplicateOrderError    — 重复下单
    ├── PositionOverflowError  — 仓位失控
    └── APIAnomalyError        — API 异常
"""

from __future__ import annotations


class FundSafetyError(Exception):
    """资金安全异常基类。

    独立于风控引擎（domain/risk/），专注于交易后异常检测和防护。
    风控引擎关注交易前检查（余额/保证金/回撤等）。
    资金安全关注交易后异常（重复下单/API异常/仓位失控）。
    """

    def __init__(self, message: str, *, detail: str = "") -> None:
        """初始化资金安全异常。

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


class DuplicateOrderError(FundSafetyError):
    """重复下单异常。

    检测到相同 client_order_id 的订单重复提交时抛出。
    """

    def __init__(self, client_order_id: str) -> None:
        """初始化重复下单异常。

        Args:
            client_order_id: 重复的客户端订单 ID。
        """
        super().__init__(
            f"重复下单检测：{client_order_id}",
            detail=f"client_order_id={client_order_id}",
        )
        self.client_order_id = client_order_id


class PositionOverflowError(FundSafetyError):
    """仓位失控异常。

    实际持仓超出预期范围时抛出。
    """

    def __init__(self, symbol: str, expected: str, actual: str) -> None:
        """初始化仓位失控异常。

        Args:
            symbol: 交易对。
            expected: 预期仓位。
            actual: 实际仓位。
        """
        super().__init__(
            f"仓位失控：{symbol} 预期 {expected}，实际 {actual}",
            detail=f"symbol={symbol}, expected={expected}, actual={actual}",
        )
        self.symbol = symbol
        self.expected = expected
        self.actual = actual


class APIAnomalyError(FundSafetyError):
    """API 异常异常。

    OKX API 调用频率异常或返回异常时抛出。
    """

    def __init__(self, anomaly_type: str, detail: str = "") -> None:
        """初始化 API 异常。

        Args:
            anomaly_type: 异常类型（如 "rate_limit_exceeded"、"unexpected_response"）。
            detail: 详细信息。
        """
        super().__init__(
            f"API 异常：{anomaly_type}",
            detail=detail,
        )
        self.anomaly_type = anomaly_type
