"""回测历史行情适配器（M10 Step 10.1，S1）。

实现 ``MarketDataPort``，按时间顺序**确定性回放**历史 K 线，作为 ``StrategyRunner``
在 BACKTEST 下的行情来源，替代实盘 OKX WS/REST。零 OKX / 零网络依赖（E5）。

设计要点：
- 构造时接收按 ``CandleInterval`` 分组的已闭合 K 线（``15m`` / ``1h``），
  各周期内部按 ``open_time`` 升序规整。
- ``stream_candles()`` 将双周期 K 线**合并为单一全局升序流**（按 ``open_time``，
  同级以 ``interval`` 为确定性 tie-break）逐个 yield，不区分周期先后——
  适配器**不解释周期关系**，由 ``StrategyRunner`` 按 ``Candle.interval`` 维护各周期
  滚动窗口（与实盘 WS 多周期订阅语义一致，AC2 零策略漂移）。
- 回放完全确定性：事件时间 = ``Candle.open_time``，无随机源、无实时时钟（E10）。
- ``fetch_historical_candles`` 按 ``[start, end]`` 窗口过滤并升序返回（对齐 OKX 语义）。
- ``get_latest_tick`` / ``get_orderbook`` 回测无需实时盘口，按端口契约返回 ``None``。

``subscribe_candles`` / ``unsubscribe_candles`` 仅做订阅簿记（无副作用），
保持与端口契约一致；回放场景下流产出整段历史数据（契约 §3.2「产出全部 K 线」）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence

from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.market.orderbook import OrderBook
from xpr.domain.market.tick import Tick
from xpr.domain.shared.types import Symbol, Timestamp
from xpr.ports.market_data_port import MarketDataPort


class HistoricalMarketDataAdapter(MarketDataPort):
    """回测历史行情适配器——确定性回放，替代实盘行情源（M10 S1）。"""

    def __init__(self, candles: Mapping[CandleInterval, Sequence[Candle]]) -> None:
        """构造历史行情适配器。

        Args:
            candles: 按周期分组的已闭合历史 K 线。各周期内部被强制按 ``open_time``
                升序规整；双周期在此合并为单一全局升序回放流。
        """
        # 各周期内部按 open_time 升序规整。
        self._by_interval: dict[CandleInterval, list[Candle]] = {
            interval: sorted(seq, key=lambda candle: candle.open_time)
            for interval, seq in candles.items()
        }
        # 双周期合并为单一全局升序回放流（Adapter 不解释周期关系）。
        # 次级键 interval.value（字符串，确定性）保证同级时间戳下的稳定顺序。
        self._merged: list[Candle] = sorted(
            (candle for seq in self._by_interval.values() for candle in seq),
            key=lambda candle: (candle.open_time, candle.interval.value),
        )
        # 订阅簿记（仅可观测性 / 端口契约一致性，不影响回放内容）。
        self._subscribed: set[tuple[Symbol, CandleInterval]] = set()

    @property
    def subscribed(self) -> frozenset[tuple[Symbol, CandleInterval]]:
        """已记录的订阅 (symbol, interval) 集合（只读视图）。"""
        return frozenset(self._subscribed)

    async def subscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        """记录 K 线订阅（回放簿记，无副作用）。"""
        self._subscribed.add((symbol, interval))

    async def unsubscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        """取消 K 线订阅（回放簿记，无副作用）。"""
        self._subscribed.discard((symbol, interval))

    def stream_candles(self) -> AsyncIterator[Candle]:
        """获取回放 K 线流（单一全局升序，产出全部历史 K 线）。

        Returns:
            异步迭代器，按 ``(open_time, interval)`` 升序逐个 yield 整段历史 K 线
            （双周期混合，不区分周期先后）。每次调用返回独立生成器，可重复遍历。
        """
        return self._replay()

    async def _replay(self) -> AsyncIterator[Candle]:
        for candle in self._merged:
            yield candle

    async def fetch_historical_candles(
        self,
        symbol: Symbol,
        interval: CandleInterval,
        start: Timestamp,
        end: Timestamp,
    ) -> list[Candle]:
        """查询历史 K 线（按 ``[start, end]`` 窗口过滤并升序返回，对齐 OKX 语义）。

        Args:
            symbol: 交易对（用于跨周期数据内的 symbol 过滤）。
            interval: K 线周期。
            start: 开始时间戳（Unix 毫秒）。
            end: 结束时间戳（Unix 毫秒）。

        Returns:
            落在窗口内、按时间升序的已闭合 K 线列表；未知周期返回空列表。
        """
        seq = self._by_interval.get(interval)
        if seq is None:
            return []
        windowed = [
            candle
            for candle in seq
            if candle.symbol == symbol and start <= candle.open_time <= end
        ]
        windowed.sort(key=lambda candle: candle.open_time)
        return windowed

    async def get_latest_tick(self, symbol: Symbol) -> Tick | None:
        """回测无需实时 Tick，按端口契约返回 None。"""
        return None

    async def get_orderbook(self, symbol: Symbol, depth: int = 10) -> OrderBook | None:
        """回测无需实时盘口，按端口契约返回 None。"""
        return None
