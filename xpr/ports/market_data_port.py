"""行情数据端口 — 行情数据订阅与查询的抽象接口。

依据 ARCH-043（行情数据端口定义）、ARCH-053（端口只依赖领域层）。
端口由适配器层实现（OKX WebSocket 适配器 / 回测模拟行情源）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.market.orderbook import OrderBook
from xpr.domain.market.tick import Tick
from xpr.domain.shared.types import Symbol, Timestamp


class MarketDataPort(ABC):
    """行情数据端口抽象基类。

    定义行情数据的订阅和查询接口，由适配器层实现。
    实盘模式由 OKX WebSocket 适配器实现，回测模式由模拟行情源实现。

    依据 ARCH-043：行情数据端口是系统唯一的行情抽象边界。
    """

    @abstractmethod
    async def subscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        """订阅 K 线推送。

        订阅后，每当 K 线闭合时通过 stream_candles 推送。

        Args:
            symbol: 交易对。
            interval: K 线周期（枚举，M-9 端口周期类型统一为 CandleInterval）。
        """

    @abstractmethod
    async def unsubscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        """取消订阅 K 线推送。

        Args:
            symbol: 交易对。
            interval: K 线周期（枚举，M-9 端口周期类型统一为 CandleInterval）。
        """

    @abstractmethod
    def stream_candles(self) -> AsyncIterator[Candle]:
        """获取 K 线推送流。

        返回异步迭代器，每次 yield 一根已闭合的 K 线。
        需先调用 subscribe_candles 订阅。

        Returns:
            K 线异步流。
        """

    @abstractmethod
    async def fetch_historical_candles(
        self,
        symbol: Symbol,
        interval: CandleInterval,
        start: Timestamp,
        end: Timestamp,
    ) -> list[Candle]:
        """查询历史 K 线。

        Args:
            symbol: 交易对。
            interval: K 线周期。
            start: 开始时间戳（Unix 毫秒）。
            end: 结束时间戳（Unix 毫秒）。

        Returns:
            历史 K 线列表（按时间升序）。
        """

    @abstractmethod
    async def get_latest_tick(self, symbol: Symbol) -> Tick | None:
        """获取最新 Tick。

        Args:
            symbol: 交易对。

        Returns:
            最新 Tick，无数据时返回 None。
        """

    @abstractmethod
    async def get_orderbook(self, symbol: Symbol, depth: int = 10) -> OrderBook | None:
        """获取订单簿深度。

        Args:
            symbol: 交易对。
            depth: 深度层数（默认 10）。

        Returns:
            订单簿，无数据时返回 None。
        """
