"""Step 9.5 StrategyRunner 单元测试（AC-RUNNER-01..05）。

验证：
- AC-RUNNER-01 行情唯一来源（仅 MarketDataPort / stream_candles / subscribe_candles / unsubscribe_candles）
- AC-RUNNER-02 闭环调用（Candle → TrendModel → SignalGenerator → TradingEngine.on_signal）
- AC-RUNNER-03 双周期隔离（1h 定趋势，15m 定入场；冲突不产生反方向信号）
- AC-RUNNER-04 失败安全（K 线不足 / NEUTRAL / strength=0 → 无信号、无异常）
- AC-RUNNER-05 生命周期（start 订阅双周期 / stop 取消任务退订，无后台泄漏）
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal

from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp
from xpr.domain.strategy.signal import Signal, SignalDirection
from xpr.ports.market_data_port import MarketDataPort
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.runner import StrategyRunner
from xpr.use_cases.strategy.trend_model import TrendDecision

SYMBOL = Symbol("XRP-USDT-SWAP")
H1_MS = 3_600_000
M15_MS = 900_000

# 小周期配置，便于用少量 K 线即可触发（ema_slow=5, trend_ema=5）。
SMALL_CFG = StrategyConfig(
    symbol=SYMBOL,
    entry_interval=CandleInterval.M15,
    trend_interval=CandleInterval.H1,
    ema_fast_period=3,
    ema_slow_period=5,
    trend_ema_period=5,
    strength_scale=Decimal("0.02"),
)


def _one(close: Decimal, interval: CandleInterval, ot: int, ct: int) -> Candle:
    hi = close + Decimal("0.01")
    lo = close - Decimal("0.01")
    return Candle(
        symbol=SYMBOL,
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


def _flat(n: int, price: Decimal, interval: CandleInterval, ms: int) -> list[Candle]:
    return [_one(price, interval, i * ms, i * ms + ms) for i in range(n)]


class _FakeEngine:
    """最小交易引擎桩：仅记录 on_signal 调用。"""

    def __init__(self) -> None:
        self.signals: list[Signal] = []
        self.signal_count = 0

    async def on_signal(self, signal: Signal) -> None:
        self.signal_count += 1
        self.signals.append(signal)


class _FakeMarket(MarketDataPort):
    """行情端口桩：有限/可定制的 K 线流，记录订阅与退订。"""

    def __init__(self, candles: list[Candle]) -> None:
        self._candles = list(candles)
        self.subscriptions: list[tuple[Symbol, CandleInterval]] = []
        self.unsubscriptions: list[tuple[Symbol, CandleInterval]] = []

    async def subscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        self.subscriptions.append((symbol, interval))

    async def unsubscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        self.unsubscriptions.append((symbol, interval))

    def stream_candles(self) -> AsyncIterator[Candle]:
        async def gen() -> AsyncIterator[Candle]:
            for c in self._candles:
                yield c

        return gen()

    async def fetch_historical_candles(self, *args, **kwargs) -> list[Candle]:
        return []

    async def get_latest_tick(self, *args, **kwargs):
        return None

    async def get_orderbook(self, *args, **kwargs):
        return None


async def _feed(runner: StrategyRunner, candles: list[Candle]) -> None:
    for c in candles:
        await runner._process_candle(c)


# --- AC-RUNNER-02：闭环调用（确定单次 LONG） ---


async def test_runner_closed_loop_emits_long_once() -> None:
    engine = _FakeEngine()
    runner = StrategyRunner(_FakeMarket([]), engine, SMALL_CFG)
    # 预热趋势窗口（H1 上行 → 偏向 LONG）
    await _feed(runner, _rising(6, Decimal("0.50"), Decimal("0.001"), CandleInterval.H1, H1_MS))
    # 4 根平盘 15m（窗口 < ema_slow，不足 → 无信号）
    await _feed(runner, _flat(4, Decimal("0.50"), CandleInterval.M15, M15_MS))
    # 第 5 根 15m 跳升 → 窗口充足 + 入场交叉 → LONG（单次）
    await runner._process_candle(_one(Decimal("0.55"), CandleInterval.M15, 4 * M15_MS, 5 * M15_MS))

    assert engine.signal_count == 1
    assert engine.signals[0].direction is SignalDirection.LONG
    assert engine.signals[0].symbol == SYMBOL


# --- AC-RUNNER-03：双周期隔离（冲突不产生反方向信号） ---


async def test_runner_isolation_h1_down_m15_up_no_long() -> None:
    engine = _FakeEngine()
    runner = StrategyRunner(_FakeMarket([]), engine, SMALL_CFG)
    await _feed(runner, _rising(6, Decimal("2.00"), Decimal("-0.001"), CandleInterval.H1, H1_MS))  # H1 下行
    await _feed(runner, _flat(4, Decimal("0.50"), CandleInterval.M15, M15_MS))
    await runner._process_candle(_one(Decimal("0.55"), CandleInterval.M15, 4 * M15_MS, 5 * M15_MS))  # M15 上行

    # H1 下行 + M15 上行 → 冲突 → NEUTRAL，不应下发 LONG
    assert engine.signal_count == 0


async def test_runner_isolation_h1_up_m15_down_no_short() -> None:
    engine = _FakeEngine()
    runner = StrategyRunner(_FakeMarket([]), engine, SMALL_CFG)
    await _feed(runner, _rising(6, Decimal("0.50"), Decimal("0.001"), CandleInterval.H1, H1_MS))  # H1 上行
    await _feed(runner, _flat(4, Decimal("0.60"), CandleInterval.M15, M15_MS))
    await runner._process_candle(_one(Decimal("0.55"), CandleInterval.M15, 4 * M15_MS, 5 * M15_MS))  # M15 下行

    # H1 上行 + M15 下行 → 冲突 → NEUTRAL，不应下发 SHORT
    assert engine.signal_count == 0


# --- AC-RUNNER-04：失败安全（不足 / NEUTRAL / 异常 → 无信号无异常） ---


async def test_runner_insufficient_window_no_signal_no_exception() -> None:
    engine = _FakeEngine()
    runner = StrategyRunner(_FakeMarket([]), engine, SMALL_CFG)
    # 仅各 1 根，远不足窗口
    await _feed(runner, _rising(1, Decimal("0.50"), Decimal("0.001"), CandleInterval.H1, H1_MS))
    await _feed(runner, _rising(1, Decimal("0.50"), Decimal("0.001"), CandleInterval.M15, M15_MS))

    assert engine.signal_count == 0  # 不崩溃、无信号


async def test_runner_trend_model_exception_is_safe() -> None:
    engine = _FakeEngine()
    runner = StrategyRunner(_FakeMarket([]), engine, SMALL_CFG)

    class _Boom:
        def evaluate(self, _a: object, _b: object) -> TrendDecision:
            raise RuntimeError("boom")

    runner._trend_model = _Boom()  # type: ignore[assignment]
    # 即便趋势模型崩溃，单根处理也不应向外抛异常
    await runner._process_candle(_one(Decimal("0.50"), CandleInterval.M15, 0, M15_MS))
    assert engine.signal_count == 0


async def test_runner_non_actionable_signal_is_suppressed() -> None:
    engine = _FakeEngine()
    runner = StrategyRunner(_FakeMarket([]), engine, SMALL_CFG)

    class _NaiveGen:
        def generate(self, _d: object, _c: object) -> Signal:
            return Signal(
                symbol=SYMBOL,
                direction=SignalDirection.LONG,
                strength=Decimal("0"),
                interval="15m",  # type: ignore[arg-type]
                close_price=Price(Decimal("0.50")),
                timestamp=Timestamp(0),
                reason="test",
            )

    runner._signal_generator = _NaiveGen()  # type: ignore[assignment]
    await _feed(runner, _rising(6, Decimal("0.50"), Decimal("0.001"), CandleInterval.H1, H1_MS))
    await _feed(runner, _flat(4, Decimal("0.50"), CandleInterval.M15, M15_MS))
    await _feed(runner, _rising(1, Decimal("0.50"), Decimal("0.002"), CandleInterval.M15, M15_MS))

    # strength=0 → 非可操作 → 抑制下发
    assert engine.signal_count == 0


async def test_runner_empty_entry_window_no_signal() -> None:
    engine = _FakeEngine()
    runner = StrategyRunner(_FakeMarket([]), engine, SMALL_CFG)
    await runner._evaluate_entry()
    assert engine.signal_count == 0


# --- AC-RUNNER-05：生命周期（start/stop/无泄漏） ---


async def test_runner_lifecycle_start_then_stop() -> None:
    candles = _rising(6, Decimal("0.50"), Decimal("0.001"), CandleInterval.H1, H1_MS) + _rising(
        6, Decimal("0.50"), Decimal("0.001"), CandleInterval.M15, M15_MS
    )
    engine = _FakeEngine()
    market = _FakeMarket(candles)
    runner = StrategyRunner(market, engine, SMALL_CFG)

    await runner.start()
    assert runner.is_running is True
    await runner._task  # 等待有限流自然结束

    assert runner.is_running is False
    assert (SYMBOL, CandleInterval.H1) in market.subscriptions
    assert (SYMBOL, CandleInterval.M15) in market.subscriptions
    assert engine.signal_count >= 1  # 闭环确实产信号

    # 自然结束后调用 stop 应退订（不报错、无泄漏）
    await runner.stop()
    assert (SYMBOL, CandleInterval.H1) in market.unsubscriptions
    assert (SYMBOL, CandleInterval.M15) in market.unsubscriptions
    assert runner._task is None


async def test_runner_stop_cancels_infinite_stream_no_leak() -> None:
    candle = _one(Decimal("0.50"), CandleInterval.M15, 0, M15_MS)

    class _InfMarket(_FakeMarket):
        def stream_candles(self) -> AsyncIterator[Candle]:
            async def gen() -> AsyncIterator[Candle]:
                while True:
                    yield candle
                    await asyncio.sleep(0.001)

            return gen()

    engine = _FakeEngine()
    market = _InfMarket([])
    runner = StrategyRunner(market, engine, SMALL_CFG)

    await runner.start()
    assert runner.is_running is True
    await asyncio.sleep(0.02)  # 让消费循环跑若干轮

    await runner.stop()
    assert runner.is_running is False
    assert runner._task is None
    assert (SYMBOL, CandleInterval.M15) in market.unsubscriptions
    assert (SYMBOL, CandleInterval.H1) in market.unsubscriptions


async def test_runner_double_start_is_idempotent() -> None:
    engine = _FakeEngine()
    market = _FakeMarket([])
    runner = StrategyRunner(market, engine, SMALL_CFG)

    await runner.start()
    await runner.start()  # 第二次应无效（不重复订阅）
    assert len(market.subscriptions) == 2  # 每个周期仅一次
    await runner.stop()


async def test_runner_stop_without_start_is_noop() -> None:
    engine = _FakeEngine()
    runner = StrategyRunner(_FakeMarket([]), engine, SMALL_CFG)
    await runner.stop()  # 不应抛异常
    assert runner.is_running is False


async def test_runner_stop_handles_unsubscribe_failure() -> None:
    engine = _FakeEngine()
    market = _FakeMarket([])  # 空流，start 后任务自然结束

    async def _boom(symbol: Symbol, interval: CandleInterval) -> None:
        raise RuntimeError("unsub fail")

    market.unsubscribe_candles = _boom  # type: ignore[method-assign]
    runner = StrategyRunner(market, engine, SMALL_CFG)

    await runner.start()
    await runner._task  # 等待空流自然结束
    # 退订失败应被安全吞掉（告警），不向外抛、无泄漏
    await runner.stop()
    assert runner.is_running is False
    assert runner._task is None
