"""交易信号值对象 — 信号方向与强度。

依据 ARCH-022（策略上下文）、STRAT-020~025（信号定义）。

Signal 是不可变值对象，表示策略产生的交易信号。
包含方向（多/空/中性）和强度（0-1）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from xpr.domain.shared.types import Interval, Price, Symbol, Timestamp
from xpr.domain.strategy.exceptions import InvalidSignalError


class SignalDirection(Enum):
    """信号方向。

    Attributes:
        LONG: 多头信号（建议开多或平空）。
        SHORT: 空头信号（建议开空或平多）。
        NEUTRAL: 中性信号（无操作建议）。
    """

    LONG = "long"
    SHORT = "short"
    NEUTRAL = "neutral"

    @property
    def is_long(self) -> bool:
        """是否为多头信号。"""
        return self == SignalDirection.LONG

    @property
    def is_short(self) -> bool:
        """是否为空头信号。"""
        return self == SignalDirection.SHORT

    @property
    def is_neutral(self) -> bool:
        """是否为中性信号。"""
        return self == SignalDirection.NEUTRAL

    @property
    def is_actionable(self) -> bool:
        """是否为可操作信号（非中性）。"""
        return self != SignalDirection.NEUTRAL


@dataclass(frozen=True)
class Signal:
    """交易信号（不可变值对象）。

    策略产生的交易信号，包含方向、强度和时间信息。

    依据 STRAT-020：信号由策略 on_signal 方法产生，包含方向和强度。
    依据 STRAT-030：信号强度 0-1，用于仓位 sizing。

    Attributes:
        symbol: 交易对。
        direction: 信号方向。
        strength: 信号强度（0.0-1.0，1.0 为最强）。
        interval: 信号来源 K 线周期。
        close_price: 信号产生时的收盘价。
        timestamp: 信号时间戳（Unix 毫秒）。
        reason: 信号产生原因（用于日志和审计）。
    """

    symbol: Symbol
    direction: SignalDirection
    strength: Decimal
    interval: Interval
    close_price: Price
    timestamp: Timestamp
    reason: str = ""

    def validate(self) -> None:
        """验证信号参数合法性。

        Raises:
            InvalidSignalError: 信号强度超出 0-1 范围。
        """
        if self.strength < 0 or self.strength > 1:
            raise InvalidSignalError(f"信号强度必须在 0-1 范围内：{self.strength}")

    @property
    def is_actionable(self) -> bool:
        """是否为可操作信号（方向非中性且强度 > 0）。"""
        return self.direction.is_actionable and self.strength > 0

    @property
    def is_strong(self) -> bool:
        """是否为强信号（强度 >= 0.7）。"""
        return self.strength >= Decimal("0.7")
