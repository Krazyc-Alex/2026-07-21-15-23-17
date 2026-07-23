"""账户异常层次 — AccountError 及子类。

依据 AI-031（异常有层次）、AI-060（异常用于不可恢复场景）。
异常层次：
    AccountError (base)
    ├── InsufficientBalanceError    — 余额不足
    ├── PositionNotFoundError       — 仓位不存在
    └── AccountSyncError            — 账户同步失败
"""

from __future__ import annotations


class AccountError(Exception):
    """账户异常基类。

    所有账户相关异常的根。捕获此异常可处理所有账户层错误。
    """

    def __init__(self, message: str, *, detail: str = "") -> None:
        """初始化账户异常。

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


class InsufficientBalanceError(AccountError):
    """余额不足异常。

    下单保证金检查失败时抛出。
    """

    def __init__(self, required: str, available: str) -> None:
        """初始化余额不足异常。

        Args:
            required: 所需金额（字符串形式，避免 Decimal 格式问题）。
            available: 可用金额。
        """
        super().__init__(
            f"余额不足：需要 {required}，可用 {available}",
            detail=f"required={required}, available={available}",
        )
        self.required = required
        self.available = available


class PositionNotFoundError(AccountError):
    """仓位不存在异常。

    尝试操作不存在的仓位时抛出。
    """

    def __init__(self, symbol: str) -> None:
        """初始化仓位不存在异常。

        Args:
            symbol: 交易对标识。
        """
        super().__init__(
            f"仓位不存在：{symbol}",
            detail=f"symbol={symbol}",
        )
        self.symbol = symbol


class AccountSyncError(AccountError):
    """账户同步失败异常。

    OKX 账户数据同步失败时抛出。
    """

    def __init__(self, reason: str) -> None:
        """初始化账户同步失败异常。

        Args:
            reason: 同步失败原因。
        """
        super().__init__(
            f"账户同步失败：{reason}",
            detail=f"reason={reason}",
        )
        self.reason = reason
