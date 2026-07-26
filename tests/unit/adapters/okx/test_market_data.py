"""OKXMarketDataAdapter 测试（M5 Step 4b，C9 组合，AC10-ADD）。

使用 AsyncMock 验证委托正确性 + fetch 窗口过滤/升序 + get_latest_tick/get_orderbook
失败返回 None + stream 不产生 None（类型纯净性，AC10-ADD）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

from xpr.adapters.okx.errors import OKXAdapterError
from xpr.adapters.okx.market_data import OKXMarketDataAdapter
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.market.orderbook import OrderBook
from xpr.domain.market.tick import Tick
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp

SYMBOL = Symbol("XRP-USDT-SWAP")
M15 = CandleInterval.M15


def _candle(open_time_ms: int) -> Candle:
    """构造一根合法闭合 K 线（M15 周期）。"""
    return Candle(
        symbol=SYMBOL,
        interval=M15,
        open_time=Timestamp(open_time_ms),
        close_time=Timestamp(open_time_ms + M15.milliseconds),
        open_price=Price(Decimal("1")),
        high_price=Price(Decimal("2")),
        low_price=Price(Decimal("1")),
        close_price=Price(Decimal("1.5")),
        volume=Quantity(Decimal("10")),
        volume_quote=Decimal("15"),
    )


def _make_adapter() -> tuple[OKXMarketDataAdapter, AsyncMock, AsyncMock]:
    rest = AsyncMock()
    ws = AsyncMock()
    return OKXMarketDataAdapter(rest, ws), rest, ws


async def _collect(gen: object) -> list:
    out: list = []
    async for item in gen:  # type: ignore[attr-defined]
        out.append(item)
    return out


class TestSubscribeUnsubscribeDelegation:
    """流式订阅委托 WS（OKX-056，双周期由多次调用实现）。"""

    async def test_subscribe_delegates_to_ws(self) -> None:
        adapter, _rest, ws = _make_adapter()
        await adapter.subscribe_candles(SYMBOL, M15)
        ws.subscribe_candles.assert_awaited_once_with(SYMBOL, M15)

    async def test_unsubscribe_delegates_to_ws(self) -> None:
        adapter, _rest, ws = _make_adapter()
        await adapter.unsubscribe_candles(SYMBOL, M15)
        ws.unsubscribe_candles.assert_awaited_once_with(SYMBOL, M15)


class TestStreamCandles:
    """stream_candles 委托 WS，且类型纯净（仅 Candle，无 None，AC10-ADD）。"""

    async def test_stream_delegates_and_is_pure(self) -> None:
        adapter, _rest, ws = _make_adapter()

        async def _gen() -> AsyncIterator[Candle]:
            yield _candle(1000)
            yield _candle(2000)

        # stream_candles 是同步方法，返回异步生成器（非协程），用 MagicMock 而非 AsyncMock
        ws.stream_candles = MagicMock(return_value=_gen())
        out = await _collect(adapter.stream_candles())
        assert len(out) == 2
        assert all(isinstance(c, Candle) for c in out)
        assert None not in out
        ws.stream_candles.assert_called_once()


class TestFetchHistoricalCandles:
    """fetch_historical_candles 委托 REST + [start,end] 窗口过滤 + 升序（OKX-127 预留）。"""

    async def test_window_filter_and_ascending(self) -> None:
        adapter, rest, _ws = _make_adapter()
        # OKX 默认降序：3000, 2000, 1000
        rest.fetch_historical_candles.return_value = [
            _candle(3000),
            _candle(2000),
            _candle(1000),
        ]
        # 窗口 [1500, 3500]：保留 2000、3000，升序返回
        out = await adapter.fetch_historical_candles(
            SYMBOL, M15, Timestamp(1500), Timestamp(3500)
        )
        assert [c.open_time for c in out] == [Timestamp(2000), Timestamp(3000)]
        rest.fetch_historical_candles.assert_awaited_once()
        # limit 由窗口映射而来（2000ms // 900000ms + 1 = 1）
        _args, _kwargs = rest.fetch_historical_candles.call_args
        assert _kwargs["limit"] == 1

    async def test_empty_window_returns_empty(self) -> None:
        adapter, rest, _ws = _make_adapter()
        out = await adapter.fetch_historical_candles(
            SYMBOL, M15, Timestamp(5000), Timestamp(1000)
        )
        assert out == []
        rest.fetch_historical_candles.assert_not_awaited()


class TestLatestTickAndOrderBook:
    """get_latest_tick / get_orderbook 回退 REST；获取失败返回 None（端口契约）。"""

    async def test_get_latest_tick_delegates_to_rest(self) -> None:
        adapter, rest, _ws = _make_adapter()
        tick = Tick(
            symbol=SYMBOL,
            last_price=Price(Decimal("1.2")),
            last_quantity=Quantity(Decimal("3")),
            bid_price=Price(Decimal("1.1")),
            ask_price=Price(Decimal("1.3")),
            bid_quantity=Quantity(Decimal("4")),
            ask_quantity=Quantity(Decimal("5")),
            timestamp=Timestamp(1700000000000),
        )
        rest.get_ticker.return_value = tick
        result = await adapter.get_latest_tick(SYMBOL)
        assert result is tick
        rest.get_ticker.assert_awaited_once_with("XRP-USDT-SWAP")

    async def test_get_latest_tick_rest_failure_returns_none(self) -> None:
        adapter, rest, _ws = _make_adapter()
        rest.get_ticker.side_effect = OKXAdapterError("boom")
        assert await adapter.get_latest_tick(SYMBOL) is None

    async def test_get_orderbook_delegates_to_rest(self) -> None:
        adapter, rest, _ws = _make_adapter()
        book = OrderBook(symbol=SYMBOL, bids=[], asks=[], timestamp=Timestamp(1))
        rest.get_orderbook.return_value = book
        result = await adapter.get_orderbook(SYMBOL, depth=5)
        assert result is book
        rest.get_orderbook.assert_awaited_once_with("XRP-USDT-SWAP", size=5)

    async def test_get_orderbook_rest_failure_returns_none(self) -> None:
        adapter, rest, _ws = _make_adapter()
        rest.get_orderbook.side_effect = OKXAdapterError("boom")
        assert await adapter.get_orderbook(SYMBOL) is None
