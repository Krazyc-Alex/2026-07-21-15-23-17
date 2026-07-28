"""HistoricalMarketDataAdapter 测试（M10 Step 10.1，S1）。

验证：
- 订阅/退订簿记（端口契约）
- stream_candles 全局升序回放（双周期混合、确定性 tie-break）
- 回放确定性（重复遍历结果一致）
- fetch_historical_candles 按 [start,end] + 周期 + symbol 过滤并升序
- get_latest_tick / get_orderbook 按契约返回 None
- 接入真实 StrategyRunner 闭环（零 OKX 依赖、策略复用零漂移，AC2 数据层）
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from decimal import Decimal

from xpr.adapters.backtest.historical_market_data import HistoricalMarketDataAdapter
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp
from xpr.domain.strategy.signal import Signal
from xpr.ports.market_data_port import MarketDataPort
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.runner import StrategyRunner

SYMBOL = Symbol("XRP-USDT-SWAP")
OTHER = Symbol("BTC-USDT-SWAP")
H1_MS = 3_600_000
M15_MS = 900_000

SMALL_CFG = StrategyConfig(
    symbol=SYMBOL,
    entry_interval=CandleInterval.M15,
    trend_interval=CandleInterval.H1,
    ema_fast_period=3,
    ema_slow_period=5,
    trend_ema_period=5,
    strength_scale=Decimal("0.02"),
)


def _one(close: Decimal, interval: CandleInterval, ot: int, ct: int, symbol: Symbol = SYMBOL) -> Candle:
    hi = close + Decimal("0.01")
    lo = close - Decimal("0.01")
    return Candle(
        symbol=symbol,
        interval=interval,
        open_time=Timestamp(ot),
        close_time=Timestamp(ct),
        open_price=Price(close),
        high_price=Price(hi),
        low_price=Price(lo),
        close_price=Price(close),
        volume=Quantity(Decimal("1")),
        volume_quote=Decimal("1"),
    )


def _rising(n: int, start: Decimal, step: Decimal, interval: CandleInterval, ms: int) -> list[Candle]:
    out: list[Candle] = []
    price = start
    for i in range(n):
        ot = i * ms
        ct = ot + ms
        out.append(_one(price, interval, ot, ct))
        price += step
    return out


def _seq(n: int, start: Decimal, step: Decimal, interval: CandleInterval, base: int) -> list[Candle]:
    """构造顺序 K 线，open_time 从 base 起逐 1ms 递增（用于精确控制回放流序）。"""
    out: list[Candle] = []
    price = start
    for i in range(n):
        ot = base + i
        ct = ot + 1
        out.append(_one(price, interval, ot, ct))
        price += step
    return out


async def _collect(gen: AsyncIterator[Candle]) -> list[Candle]:
    out: list[Candle] = []
    async for candle in gen:
        out.append(candle)
    return out


class TestSubscriptionBookkeeping:
    """订阅/退订仅做簿记，无副作用（端口契约一致性）。"""

    async def test_subscribe_records_and_unsubscribe_removes(self) -> None:
        adapter = HistoricalMarketDataAdapter({})
        await adapter.subscribe_candles(SYMBOL, CandleInterval.M15)
        await adapter.subscribe_candles(SYMBOL, CandleInterval.H1)
        assert (SYMBOL, CandleInterval.M15) in adapter.subscribed
        assert (SYMBOL, CandleInterval.H1) in adapter.subscribed
        await adapter.unsubscribe_candles(SYMBOL, CandleInterval.M15)
        assert (SYMBOL, CandleInterval.M15) not in adapter.subscribed
        assert (SYMBOL, CandleInterval.H1) in adapter.subscribed

    async def test_unsubscribe_missing_is_safe(self) -> None:
        adapter = HistoricalMarketDataAdapter({})
        await adapter.unsubscribe_candles(SYMBOL, CandleInterval.M15)  # 不应抛
        assert adapter.subscribed == frozenset()


class TestStreamReplayOrder:
    """stream_candles 全局升序回放（双周期混合、确定性）。"""

    async def test_stream_is_globally_ascending_with_both_intervals(self) -> None:
        # 故意乱序输入，验证内部规整
        m15 = [_one(Decimal("1"), CandleInterval.M15, 2000, 2900), _one(Decimal("1"), CandleInterval.M15, 0, 900), _one(Decimal("1"), CandleInterval.M15, 1000, 1900)]
        h1 = [_one(Decimal("1"), CandleInterval.H1, 0, H1_MS), _one(Decimal("1"), CandleInterval.H1, H1_MS, 2 * H1_MS)]
        adapter = HistoricalMarketDataAdapter({CandleInterval.M15: m15, CandleInterval.H1: h1})

        out = await _collect(adapter.stream_candles())

        # 全局升序（按 open_time）
        times = [c.open_time for c in out]
        assert times == sorted(times)
        # 双周期均出现
        assert any(c.interval is CandleInterval.M15 for c in out)
        assert any(c.interval is CandleInterval.H1 for c in out)
        # 总数 = 两周期之和
        assert len(out) == 5

    async def test_stream_deterministic_tie_break_same_open_time(self) -> None:
        # 同 open_time 下 M15 先于 H1（确定性）
        m15_at_0 = _one(Decimal("1"), CandleInterval.M15, 0, M15_MS)
        h1_at_0 = _one(Decimal("1"), CandleInterval.H1, 0, H1_MS)
        adapter = HistoricalMarketDataAdapter({CandleInterval.M15: [m15_at_0], CandleInterval.H1: [h1_at_0]})

        out = await _collect(adapter.stream_candles())
        # 同级 open_time 下按 interval.value 稳定排序（"15m" < "1H" → M15 在前）
        assert out[0].interval is CandleInterval.M15
        assert out[1].interval is CandleInterval.H1

    async def test_replay_is_deterministic_across_calls(self) -> None:
        candles = {CandleInterval.M15: _rising(5, Decimal("1"), Decimal("0.1"), CandleInterval.M15, M15_MS), CandleInterval.H1: _rising(3, Decimal("1"), Decimal("0.5"), CandleInterval.H1, H1_MS)}
        adapter = HistoricalMarketDataAdapter(candles)

        run1 = await _collect(adapter.stream_candles())
        run2 = await _collect(adapter.stream_candles())
        assert run1 == run2  # 同输入 → 同输出（E10 确定性）

    async def test_empty_dataset_yields_nothing(self) -> None:
        adapter = HistoricalMarketDataAdapter({})
        out = await _collect(adapter.stream_candles())
        assert out == []


class TestFetchHistoricalCandles:
    """fetch_historical_candles 窗口 + 周期 + symbol 过滤并升序。"""

    async def test_window_interval_and_symbol_filter_ascending(self) -> None:
        m15 = [
            _one(Decimal("1"), CandleInterval.M15, 0, M15_MS, symbol=OTHER),
            _one(Decimal("1"), CandleInterval.M15, 1000, 1900),
            _one(Decimal("1"), CandleInterval.M15, 3000, 3900),
            _one(Decimal("1"), CandleInterval.M15, 5000, 5900),
        ]
        adapter = HistoricalMarketDataAdapter({CandleInterval.M15: m15})

        # 窗口 [1500, 5500]，且 symbol=SYMBOL（排除 OTHER 那根）
        out = await adapter.fetch_historical_candles(
            SYMBOL, CandleInterval.M15, Timestamp(1500), Timestamp(5500)
        )
        assert [c.open_time for c in out] == [Timestamp(3000), Timestamp(5000)]
        assert all(c.symbol == SYMBOL for c in out)

    async def test_unknown_interval_returns_empty(self) -> None:
        adapter = HistoricalMarketDataAdapter({CandleInterval.M15: _rising(2, Decimal("1"), Decimal("0.1"), CandleInterval.M15, M15_MS)})
        out = await adapter.fetch_historical_candles(SYMBOL, CandleInterval.H1, Timestamp(0), Timestamp(10_000_000))
        assert out == []

    async def test_end_before_start_returns_empty(self) -> None:
        adapter = HistoricalMarketDataAdapter({CandleInterval.M15: _rising(2, Decimal("1"), Decimal("0.1"), CandleInterval.M15, M15_MS)})
        out = await adapter.fetch_historical_candles(SYMBOL, CandleInterval.M15, Timestamp(5000), Timestamp(1000))
        assert out == []


class TestUnusedRealtimeMethods:
    """回测无需实时盘口/ Tick，按端口契约返回 None。"""

    async def test_get_latest_tick_returns_none(self) -> None:
        adapter = HistoricalMarketDataAdapter({})
        assert await adapter.get_latest_tick(SYMBOL) is None

    async def test_get_orderbook_returns_none(self) -> None:
        adapter = HistoricalMarketDataAdapter({})
        assert await adapter.get_orderbook(SYMBOL) is None


class TestStrategyRunnerIntegration:
    """HistoricalMarketDataAdapter 驱动真实 StrategyRunner 闭环（AC2 零漂移，数据层）。"""

    async def test_adapter_feeds_strategy_runner_and_emits_signals(self) -> None:
        # H1 时间戳全部早于 M15 → 回放流序即「先 6 根 H1 趋势，再 6 根 M15 入场」，
        # 复刻已验证的触发序列（TrendModel 仅依赖收盘价序列，与绝对时间戳无关）。
        candles = {
            CandleInterval.H1: _seq(6, Decimal("0.50"), Decimal("0.001"), CandleInterval.H1, base=0),
            CandleInterval.M15: _seq(6, Decimal("0.50"), Decimal("0.001"), CandleInterval.M15, base=100),
        }
        engine = _FakeEngine()
        market = HistoricalMarketDataAdapter(candles)
        runner = StrategyRunner(market, engine, SMALL_CFG)

        await runner.start()
        assert runner.is_running is True
        await runner._task  # 等待有限回放流自然结束

        assert runner.is_running is False
        # 双周期均已订阅
        assert (SYMBOL, CandleInterval.H1) in market.subscribed
        assert (SYMBOL, CandleInterval.M15) in market.subscribed
        # 闭环确实经 HistoricalMarketDataAdapter 产出信号（零 OKX 依赖）
        assert engine.signal_count >= 1

        await runner.stop()
        # StrategyRunner.stop 退订双周期，适配器簿记应清空
        assert market.subscribed == frozenset()

    async def test_adapter_implements_market_data_port(self) -> None:
        adapter = HistoricalMarketDataAdapter({})
        assert isinstance(adapter, MarketDataPort)


class _FakeEngine:
    """最小交易引擎桩：仅记录 on_signal 调用。"""

    def __init__(self) -> None:
        self.signals: list[Signal] = []
        self.signal_count = 0

    async def on_signal(self, signal: Signal) -> None:
        self.signal_count += 1
        self.signals.append(signal)
