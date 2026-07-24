"""K 线（Candle）值对象 — 行情数据的基本单元。

依据 ARCH-023（行情上下文）、OKX-060~070（K 线数据格式）。

Candle 是不可变值对象，表示一根已闭合的 K 线。
包含 OHLCV 数据和时间戳。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from xpr.domain.market.exceptions import InvalidCandleError, InvalidIntervalError
from xpr.domain.shared.types import Interval, Price, Quantity, Symbol, Timestamp


class CandleInterval(Enum):
    """K 线周期枚举。

    映射 OKX bar 参数值。本系统使用 15m（入场）和 1H（趋势）。

    Attributes:
        M1: 1 分钟。
        M5: 5 分钟。
        M15: 15 分钟（入场执行周期）。
        M30: 30 分钟。
        H1: 1 小时（趋势判断周期）。
        H4: 4 小时。
        D1: 1 天。
        W1: 1 周。
    """

    M1 = "1m"
    M5 = "5m"
    M15 = "15m"
    M30 = "30m"
    H1 = "1H"
    H4 = "4H"
    D1 = "1D"
    W1 = "1W"

    @property
    def milliseconds(self) -> int:
        """周期的毫秒数。"""
        return _INTERVAL_MS[self]

    @classmethod
    def from_string(cls, value: str) -> CandleInterval:
        """从字符串构造周期枚举。

        Args:
            value: OKX bar 参数值（如 "15m"、"1H"）。

        Returns:
            对应的 CandleInterval 枚举值。

        Raises:
            InvalidIntervalError: 不支持的周期字符串（领域异常，AI-031）。
        """
        for interval in cls:
            if interval.value == value:
                return interval
        raise InvalidIntervalError(value)


# 周期毫秒数查表（模块级常量，避免每次调用重建 dict）。
_INTERVAL_MS: dict[CandleInterval, int] = {
    CandleInterval.M1: 60_000,
    CandleInterval.M5: 300_000,
    CandleInterval.M15: 900_000,
    CandleInterval.M30: 1_800_000,
    CandleInterval.H1: 3_600_000,
    CandleInterval.H4: 14_400_000,
    CandleInterval.D1: 86_400_000,
    CandleInterval.W1: 604_800_000,
}


@dataclass(frozen=True)
class Candle:
    """K 线值对象（不可变）。

    表示一根已闭合的 K 线，包含 OHLCV 数据。

    OKX K 线数据格式：[ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]
    本对象仅保留闭合 K 线（confirm=1）。

    Attributes:
        symbol: 交易对。
        interval: K 线周期。
        open_time: 开盘时间（Unix 毫秒）。
        close_time: 收盘时间（Unix 毫秒）。
        open_price: 开盘价。
        high_price: 最高价。
        low_price: 最低价。
        close_price: 收盘价。
        volume: 成交量（合约张数）。
        volume_quote: 成交额（USDT）。
    """

    symbol: Symbol
    interval: CandleInterval
    open_time: Timestamp
    close_time: Timestamp
    open_price: Price
    high_price: Price
    low_price: Price
    close_price: Price
    volume: Quantity
    volume_quote: Decimal

    def __post_init__(self) -> None:
        """校验 K 线值对象不变量（M-2）。

        值对象必须永远合法（DDD）。K 线的 OHLC 存在天然不变量，
        任何数据源（交易所推送、DB 回读、回测 CSV）构造非法 K 线时
        立即抛出领域异常，避免坏数据静默污染指标计算。

        Raises:
            InvalidCandleError: 违背任一 OHLC/时间/量的不变量。
        """
        if self.high_price < self.low_price:
            raise InvalidCandleError(
                "high < low",
                detail=f"high={self.high_price}, low={self.low_price}",
            )
        if self.high_price < max(self.open_price, self.close_price):
            raise InvalidCandleError(
                "high < max(open, close)",
                detail=(
                    f"high={self.high_price}, open={self.open_price}, close={self.close_price}"
                ),
            )
        if self.low_price > min(self.open_price, self.close_price):
            raise InvalidCandleError(
                "low > min(open, close)",
                detail=(f"low={self.low_price}, open={self.open_price}, close={self.close_price}"),
            )
        if self.close_time <= self.open_time:
            raise InvalidCandleError(
                "close_time <= open_time",
                detail=f"open_time={self.open_time}, close_time={self.close_time}",
            )
        if self.volume < 0:
            raise InvalidCandleError(
                "volume < 0",
                detail=f"volume={self.volume}",
            )
        if self.volume_quote < 0:
            raise InvalidCandleError(
                "volume_quote < 0",
                detail=f"volume_quote={self.volume_quote}",
            )

    @property
    def body_size(self) -> Decimal:
        """K 线实体大小 = |收盘价 - 开盘价|。"""
        return abs(self.close_price - self.open_price)

    @property
    def range_size(self) -> Decimal:
        """K 线振幅 = 最高价 - 最低价。"""
        return self.high_price - self.low_price

    @property
    def is_bullish(self) -> bool:
        """是否为阳线（收盘价 >= 开盘价）。"""
        return self.close_price >= self.open_price

    @property
    def is_bearish(self) -> bool:
        """是否为阴线（收盘价 < 开盘价）。"""
        return self.close_price < self.open_price

    @property
    def upper_shadow(self) -> Decimal:
        """上影线长度 = 最高价 - max(开盘价, 收盘价)。"""
        return self.high_price - max(self.open_price, self.close_price)

    @property
    def lower_shadow(self) -> Decimal:
        """下影线长度 = min(开盘价, 收盘价) - 最低价。"""
        return min(self.open_price, self.close_price) - self.low_price

    def to_interval_string(self) -> Interval:
        """返回周期字符串表示。"""
        return Interval(self.interval.value)
