"""OKX 行情适配器（M5 Step 4b，C9 组合）。

依据 ARCH-043（行情数据端口）、C9（组合 rest+ws）、OKX-050~072（行情引擎）、
OKX-127（历史分页，预留）、AC10-ADD（None 过滤边界）、B15（不得由 OKXRestClient
直接实现 MarketDataPort）。

设计要点：
- ``OKXMarketDataAdapter`` 实现 ``MarketDataPort``，**组合** ``OKXRestClient``（历史/快照）
  与 ``OKXWebSocketClient``（流式），自身不持有任何 REST/WS 传输细节（C9）。
- 流式行情（``subscribe_candles`` / ``unsubscribe_candles`` / ``stream_candles``）全部委托
  ``ws_client``；历史 K 线 / Tick / 订单簿委托 ``rest_client`` 的助手方法。
- **AC10-ADD**：``stream_candles()`` 严格返回 ``AsyncIterator[Candle]``；``confirm=0`` 的
  未闭合 K 线已在 ``ws_client`` 读循环内由 ``okx_candle_to_domain`` 过滤（返回 ``None``
  不入队），适配器层仅透传闭合 K 线，绝不暴露 ``Candle | None`` 跨越端口边界。
- ``fetch_historical_candles(symbol, interval, start, end)``：将端口的 ``[start, end]`` 时间窗
  映射为 OKX ``limit``（受 OKX 单次上限约束），委托 ``rest_client`` 拉取后按窗口过滤并升序
  返回（OKX 默认降序）。分页（OKX-127）为后续优化项。
- ``get_latest_tick`` / ``get_orderbook``：直接回退 ``rest_client``（``ws_client`` 未订阅
  tickers/books 频道，Step 4 已冻结；WS 缓存为后续增强）。获取失败（无数据 / 网络错误）
  按端口契约返回 ``None``。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from xpr.adapters.okx.errors import OKXAdapterError
from xpr.adapters.okx.rest_client import OKXRestClient
from xpr.adapters.okx.ws_client import OKXWebSocketClient
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.market.orderbook import OrderBook
from xpr.domain.market.tick import Tick
from xpr.domain.shared.types import Symbol, Timestamp
from xpr.ports.market_data_port import MarketDataPort

# OKX /market/candles 单次请求最大条数（OKX-127 分页为后续优化）。
_MAX_HISTORICAL_LIMIT = 100


class OKXMarketDataAdapter(MarketDataPort):
    """OKX 行情适配器：组合 REST（历史/快照）+ WS（流式）（OKX-050~072，C9）。

    作为 ``MarketDataPort`` 的唯一实盘实现，向应用层屏蔽 OKX 双传输栈
    （REST 拉取 + WS 推送）的复杂度。
    """

    def __init__(self, rest: OKXRestClient, ws: OKXWebSocketClient) -> None:
        """初始化行情适配器。

        Args:
            rest: OKX REST 客户端（历史 K 线 / Tick / 订单簿助手方法）。
            ws: OKX WebSocket 客户端（流式 K 线生命周期管理，C9）。
        """
        self._rest = rest
        self._ws = ws

    async def subscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        """订阅 K 线推送（委托 WS，支持 15m+1H 双周期多次调用）。"""
        await self._ws.subscribe_candles(symbol, interval)

    async def unsubscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        """取消订阅 K 线推送（委托 WS）。"""
        await self._ws.unsubscribe_candles(symbol, interval)

    def stream_candles(self) -> AsyncIterator[Candle]:
        """获取 K 线推送流（AC10-ADD：仅 ``AsyncIterator[Candle]``，委托 WS）。

        ``confirm=0`` 的未闭合 K 线已在 WS 读循环内过滤，本方法只透传闭合 K 线。
        """
        return self._ws.stream_candles()

    async def fetch_historical_candles(
        self,
        symbol: Symbol,
        interval: CandleInterval,
        start: Timestamp,
        end: Timestamp,
    ) -> list[Candle]:
        """查询历史 K 线（委托 REST，按 ``[start, end]`` 窗口过滤并升序返回）。

        Args:
            symbol: 交易对。
            interval: K 线周期。
            start: 开始时间戳（Unix 毫秒）。
            end: 结束时间戳（Unix 毫秒）。

        Returns:
            落在窗口内、按时间升序的已闭合 K 线列表（``confirm=0`` 已由 REST 助手过滤）。
        """
        span_ms = int(end) - int(start)
        if span_ms <= 0:
            return []
        # 窗口内的 K 线根数（+1 含端点），受 OKX 单次上限约束。
        limit = min(_MAX_HISTORICAL_LIMIT, span_ms // interval.milliseconds + 1)
        raw = await self._rest.fetch_historical_candles(str(symbol), interval, limit=limit)
        # 按 [start, end] 窗口过滤并升序返回（OKX 默认降序）。
        windowed = [candle for candle in raw if start <= candle.open_time <= end]
        windowed.sort(key=lambda candle: candle.open_time)
        return windowed

    async def get_latest_tick(self, symbol: Symbol) -> Tick | None:
        """获取最新 Tick（回退 REST；获取失败返回 None）。"""
        try:
            return await self._rest.get_ticker(str(symbol))
        except OKXAdapterError:
            return None

    async def get_orderbook(self, symbol: Symbol, depth: int = 10) -> OrderBook | None:
        """获取订单簿深度（回退 REST；获取失败返回 None）。"""
        try:
            return await self._rest.get_orderbook(str(symbol), size=depth)
        except OKXAdapterError:
            return None
