"""BacktestRunner 单元测试（M10 Step 10.5, BR-01~09）。

验证 BacktestRunner 的编排职责边界（ADR-019 / Contract §17）：
- BR-01 单根 K 线链路（无信号）：update_market → process_candle → mark_to_market 顺序正确
- BR-02 双周期零漂移：StrategyRunner 窗口按周期精确路由，计数匹配
- BR-03 无未来函数：成交 fill.timestamp == 信号 K 线 close_time（价格注入先于信号）
- BR-04 equity_curve 每根追加采样点
- BR-05 标记一致性：final_balance.equity == equity_curve[-1].equity
- BR-06 BacktestResult 字段/类型正确，禁 metrics 字段
- BR-07 确定性：同输入两次回放 → equity_curve / final_balance 一致（financial-state determinism）
- BR-08 生命周期：engine.start()/stop() 被调用，无异步任务泄漏
- BR-09 静态门禁：backtest_runner.py / _protocols.py 零 xpr.adapters.okx/aiohttp/websocket

测试用「双层替身」隔离 BacktestRunner 的编排职责：
- 价格注入源 FakePriceFeed（结构性满足 PriceFeedProtocol）用于窥探调用顺序；
  需要真实成交时直接注入 SimulationBroker（其 update_market 即撮合价源，OBS-10.5-02）。
- 引擎以 FillProducingEngine 替身（复刻 engine.on_signal → OrderPort 契约）驱动
  **真实** SimulationBroker → MatchingEngine → PositionLedger 成交链；真实 TradingEngine
  路径由 M8 覆盖、并将在 10.7 bootstrap 集成验证。
- 真实 StrategyRunner 用于 BR-02 验证零漂移路由。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import cast

from xpr.adapters.backtest.matching_engine import MatchingEngine
from xpr.adapters.backtest.simulation_broker import SimulationBroker
from xpr.domain.account.balance import Balance
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.market.orderbook import OrderBook
from xpr.domain.market.tick import Tick
from xpr.domain.order.entities import Fill
from xpr.domain.order.value_objects import ClientOrderId, OrderRequest, OrderSide, OrderType
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp
from xpr.domain.strategy.signal import Signal, SignalDirection
from xpr.ports.market_data_port import MarketDataPort
from xpr.use_cases.backtest.backtest_runner import BacktestResult, BacktestRunner
from xpr.use_cases.backtest.position_ledger import EquityPoint, PositionLedger
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.runner import StrategyRunner
from xpr.use_cases.trading.engine import TradingEngine

# --- 测试替身 / 构造辅助 ---


def make_candle(
    symbol: Symbol,
    interval: CandleInterval,
    open_time_ms: int,
    close_time_ms: int,
    price: Decimal,
    volume: Decimal = Decimal("1"),
) -> Candle:
    """构造一根合法闭合 K 线（high/low 包裹 open/close，满足 Candle 不变量）。"""
    return Candle(
        symbol=symbol,
        interval=interval,
        open_time=Timestamp(open_time_ms),
        close_time=Timestamp(close_time_ms),
        open_price=Price(price),
        high_price=Price(price + Decimal("1")),
        low_price=Price(price - Decimal("1")),
        close_price=Price(price),
        volume=Quantity(volume),
        volume_quote=Decimal("0"),
    )


def make_broker_ledger(starting: Decimal = Decimal("1000")) -> tuple[SimulationBroker, PositionLedger]:
    """构造真实回测成交链：PositionLedger（真相源）+ MatchingEngine + SimulationBroker。"""
    ledger = PositionLedger(starting)
    matcher = MatchingEngine()
    broker = SimulationBroker(ledger, matcher)
    return broker, ledger


class StubMarketDataPort(MarketDataPort):
    """行情端口桩（仅满足 StrategyRunner 构造；回测不订阅实时流）。"""

    async def subscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        return None

    async def unsubscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        return None

    async def stream_candles(self) -> AsyncIterator[Candle]:
        # 回测路径不订阅实时流；提供空异步迭代器满足端口契约
        for _ in ():
            yield Candle(  # pragma: no cover - 不可达占位
                symbol=Symbol("XRP-USDT-SWAP"),
                interval=CandleInterval.M15,
                open_time=Timestamp(0),
                close_time=Timestamp(1),
                open_price=Price(Decimal("0")),
                high_price=Price(Decimal("0")),
                low_price=Price(Decimal("0")),
                close_price=Price(Decimal("0")),
                volume=Quantity(Decimal("0")),
                volume_quote=Decimal("0"),
            )

    async def fetch_historical_candles(
        self, symbol: Symbol, interval: CandleInterval, start: Timestamp, end: Timestamp
    ) -> list[Candle]:
        return []

    async def get_latest_tick(self, symbol: Symbol) -> Tick | None:
        return None

    async def get_orderbook(self, symbol: Symbol, depth: int = 10) -> OrderBook | None:
        return None


class FakePriceFeed:
    """PriceFeedProtocol 替身：记录 update_market 调用顺序供断言。"""

    def __init__(self) -> None:
        self.calls: list[tuple[Price, Timestamp]] = []
        self.last_price: Price | None = None
        self.last_ts: Timestamp | None = None

    def update_market(self, price: Price, timestamp: Timestamp) -> None:
        self.calls.append((price, timestamp))
        self.last_price = price
        self.last_ts = timestamp


class FillProducingEngine:
    """TradingEngine 替身：复刻 on_signal → OrderPort 契约，驱动真实 broker 成交。

    仅用于隔离 BacktestRunner 编排职责；真实 TradingEngine 路径由 M8 + 10.7 覆盖。
    """

    def __init__(self, broker: SimulationBroker) -> None:
        self._broker = broker
        self.started = False
        self.stopped = False
        self.signals: list[Signal] = []
        self._counter = 0

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.stopped = True

    async def on_signal(self, signal: Signal) -> None:
        self.signals.append(signal)
        if not signal.is_actionable:
            return
        # 无未来函数：信号触发时 broker 当前价必须等于该 K 线收盘价（update_market 已先行注入）
        assert self._broker._current_price == signal.close_price, (
            "look-ahead: price_feed.update_market 未在 process_candle 之前注入当前价"
        )
        self._counter += 1
        request = OrderRequest(
            symbol=signal.symbol,
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Quantity(Decimal("10")),
            client_order_id=ClientOrderId(f"bt-{self._counter}"),
        )
        await self._broker.place_order(request)


class ScriptedStrategy:
    """策略替身：仅在 entry 周期 K 线触发可操作信号（信号即该 K 线收盘，无未来数据）。

    BacktestRunner 经 ``_engine`` / ``process_candle`` 引用，结构满足 StrategyRunner 接口。
    """

    def __init__(self, engine: FillProducingEngine, symbol: Symbol, entry: CandleInterval) -> None:
        self._engine = engine
        self._symbol = symbol
        self._entry = entry
        self.processed: list[Candle] = []

    async def process_candle(self, candle: Candle) -> None:
        self.processed.append(candle)
        if candle.interval == self._entry:
            signal = Signal(
                symbol=self._symbol,
                direction=SignalDirection.LONG,
                strength=Decimal("1"),
                interval=candle.to_interval_string(),
                close_price=candle.close_price,
                timestamp=candle.close_time,
                reason="scripted",
            )
            await self._engine.on_signal(signal)


# --- BR-01：单根 K 线链路（无信号，trend 周期不触发交易链）---


async def test_br01_single_candle_chain_no_signal() -> None:
    symbol = Symbol("XRP-USDT-SWAP")
    config = StrategyConfig(symbol=symbol)
    broker, ledger = make_broker_ledger()
    engine = FillProducingEngine(broker)
    price_feed = FakePriceFeed()
    candle = make_candle(symbol, CandleInterval.H1, 0, 3_600_000, Decimal("10"))

    strategy = StrategyRunner(
        market=StubMarketDataPort(),
        engine=cast(TradingEngine, engine),
        config=config,
    )
    runner = BacktestRunner(
        candles=[candle], strategy=strategy, price_feed=price_feed, ledger=ledger
    )
    result = await runner.run()

    # DP-21 ①：update_market 以 close 价/时间注入一次
    assert price_feed.calls == [(Price(Decimal("10")), Timestamp(3_600_000))]
    # DP-21 ②：trend 周期仅更新趋势窗口，无信号、无成交
    assert list(strategy._window_trend) == [candle]
    assert engine.signals == []
    assert result.fills == []
    assert result.fills_count == 0
    # DP-21 ③+④：每根 mark 一次 → 初始 1 点 + 1 点 = 2
    assert len(result.equity_curve) == 2
    assert result.initial_balance == result.final_balance
    assert engine.started and engine.stopped


# --- BR-02：双周期零漂移（真实 StrategyRunner 窗口路由）---


async def test_br02_dual_period_zero_drift() -> None:
    symbol = Symbol("XRP-USDT-SWAP")
    config = StrategyConfig(symbol=symbol)
    broker, ledger = make_broker_ledger()
    engine = FillProducingEngine(broker)
    price_feed = FakePriceFeed()

    # 构造双周期 K 线并按 (open_time, interval.value) 全局升序合并（与 HistoricalAdapter 一致）
    entry_candles = [
        make_candle(symbol, CandleInterval.M15, 900_000 * i, 900_000 * i + 1, Decimal("10"))
        for i in range(1, 7)
    ]  # 6 根 15m
    trend_candles = [
        make_candle(symbol, CandleInterval.H1, 3_600_000 * i, 3_600_000 * i + 1, Decimal("10"))
        for i in range(1, 3)
    ]  # 2 根 1H
    merged = sorted(
        entry_candles + trend_candles, key=lambda c: (c.open_time, c.interval.value)
    )

    strategy = StrategyRunner(
        market=StubMarketDataPort(),
        engine=cast(TradingEngine, engine),
        config=config,
    )
    runner = BacktestRunner(
        candles=merged, strategy=strategy, price_feed=price_feed, ledger=ledger
    )
    await runner.run()

    # 零漂移：每根 K 线精确路由至对应周期窗口，计数完全匹配
    assert len(strategy._window_entry) == 6
    assert len(strategy._window_trend) == 2
    # 每根 K 线都经历了 update_market（价格注入先于 process_candle）
    assert len(price_feed.calls) == len(merged)


# --- BR-03：无未来函数（fill 时间戳 == 信号 K 线 close_time）---


async def test_br03_no_lookahead_fill_timestamp() -> None:
    symbol = Symbol("XRP-USDT-SWAP")
    broker, ledger = make_broker_ledger()
    engine = FillProducingEngine(broker)
    entry_candle = make_candle(symbol, CandleInterval.M15, 900_000, 1_800_000, Decimal("10"))
    strategy = ScriptedStrategy(engine, symbol, CandleInterval.M15)

    # 真实成交必须将 broker 同时作为 price_feed（OBS-10.5-02：同一实例）
    runner = BacktestRunner(
        candles=[entry_candle],
        strategy=cast(StrategyRunner, strategy),
        price_feed=broker,
        ledger=ledger,
    )
    result = await runner.run()

    assert len(result.fills) == 1
    fill = result.fills[0]
    # 撮合价来自该 K 线 close；fill 时间戳 == candle.close_time（无未来数据）
    assert fill.timestamp == entry_candle.close_time
    assert fill.price == entry_candle.close_price
    # 信号收盘价 == 注入价（由 engine.on_signal 内部断言保证顺序）
    assert engine.signals[0].close_price == entry_candle.close_price


# --- BR-04：equity_curve 每根追加采样点 ---


async def test_br04_equity_curve_grows_each_candle() -> None:
    symbol = Symbol("XRP-USDT-SWAP")
    config = StrategyConfig(symbol=symbol)
    broker, ledger = make_broker_ledger()
    engine = FillProducingEngine(broker)
    price_feed = FakePriceFeed()

    n = 5
    candles = [
        make_candle(symbol, CandleInterval.H1, 3_600_000 * i, 3_600_000 * i + 1, Decimal("10"))
        for i in range(1, n + 1)
    ]
    strategy = StrategyRunner(
        market=StubMarketDataPort(),
        engine=cast(TradingEngine, engine),
        config=config,
    )
    runner = BacktestRunner(
        candles=candles, strategy=strategy, price_feed=price_feed, ledger=ledger
    )
    result = await runner.run()

    # 无成交 → 每根仅 mark 一次：初始 1 + N
    assert len(result.equity_curve) == 1 + n
    # 末 N 个采样点的时间戳 == 各 K 线 close_time，严格升序
    sampled = [p.timestamp for p in result.equity_curve[1:]]
    assert sampled == [c.close_time for c in candles]
    assert sampled == sorted(sampled)


# --- BR-05：标记一致性 ---


async def test_br05_mark_consistency() -> None:
    symbol = Symbol("XRP-USDT-SWAP")
    config = StrategyConfig(symbol=symbol)
    broker, ledger = make_broker_ledger()
    engine = FillProducingEngine(broker)
    price_feed = FakePriceFeed()
    candle = make_candle(symbol, CandleInterval.H1, 0, 3_600_000, Decimal("10"))

    strategy = StrategyRunner(
        market=StubMarketDataPort(),
        engine=cast(TradingEngine, engine),
        config=config,
    )
    runner = BacktestRunner(
        candles=[candle], strategy=strategy, price_feed=price_feed, ledger=ledger
    )
    result = await runner.run()

    assert result.final_balance.equity == result.equity_curve[-1].equity
    assert result.final_balance == ledger.get_balance()


# --- BR-06：BacktestResult 字段/类型正确，禁 metrics ---


async def test_br06_result_fields_and_types() -> None:
    symbol = Symbol("XRP-USDT-SWAP")
    config = StrategyConfig(symbol=symbol)
    broker, ledger = make_broker_ledger()
    engine = FillProducingEngine(broker)
    price_feed = FakePriceFeed()
    candle = make_candle(symbol, CandleInterval.H1, 0, 3_600_000, Decimal("10"))

    strategy = StrategyRunner(
        market=StubMarketDataPort(),
        engine=cast(TradingEngine, engine),
        config=config,
    )
    runner = BacktestRunner(
        candles=[candle], strategy=strategy, price_feed=price_feed, ledger=ledger
    )
    result = await runner.run()

    assert isinstance(result, BacktestResult)
    # Timestamp 为 NewType(int)，运行时 isinstance 不可用 NewType；校验 int 底层类型
    assert isinstance(result.start_time, int)
    assert isinstance(result.end_time, int)
    assert isinstance(result.initial_balance, Balance)
    assert isinstance(result.final_balance, Balance)
    assert isinstance(result.fills_count, int)
    assert isinstance(result.equity_curve, list)
    assert all(isinstance(p, EquityPoint) for p in result.equity_curve)
    assert isinstance(result.fills, list)
    assert all(isinstance(f, Fill) for f in result.fills)
    # DP-22 红线：禁止 metrics 字段
    for forbidden in ("sharpe_ratio", "max_drawdown", "win_rate", "profit_factor"):
        assert not hasattr(result, forbidden)


# --- BR-07：确定性（financial-state determinism）---


async def test_br07_deterministic_replay() -> None:
    symbol = Symbol("XRP-USDT-SWAP")

    def build() -> tuple[BacktestRunner, FillProducingEngine]:
        broker, ledger = make_broker_ledger()
        engine = FillProducingEngine(broker)
        candles = [
            make_candle(
                symbol,
                CandleInterval.M15,
                900_000 * i,
                900_000 * i + 1,
                Decimal("10") + Decimal("0.01") * i,
            )
            for i in range(1, 6)
        ]
        strategy = ScriptedStrategy(engine, symbol, CandleInterval.M15)
        runner = BacktestRunner(
            candles=candles,
            strategy=cast(StrategyRunner, strategy),
            price_feed=broker,
            ledger=ledger,
        )
        return runner, engine

    r1, _ = build()
    res1 = await r1.run()
    r2, _ = build()
    res2 = await r2.run()

    # 财务状态跨 run 完全一致（OBS-10.5-01 Fill ID 非确定不阻塞，此处 fill 用固定 ID 亦一致）
    assert res1.equity_curve == res2.equity_curve
    assert res1.final_balance == res2.final_balance
    assert res1.fills_count == res2.fills_count


# --- BR-08：引擎生命周期 + 无异步任务泄漏 ---


async def test_br08_engine_lifecycle_no_task_leak() -> None:
    symbol = Symbol("XRP-USDT-SWAP")
    config = StrategyConfig(symbol=symbol)
    broker, ledger = make_broker_ledger()
    engine = FillProducingEngine(broker)
    price_feed = FakePriceFeed()
    candle = make_candle(symbol, CandleInterval.H1, 0, 3_600_000, Decimal("10"))

    strategy = StrategyRunner(
        market=StubMarketDataPort(),
        engine=cast(TradingEngine, engine),
        config=config,
    )
    runner = BacktestRunner(
        candles=[candle], strategy=strategy, price_feed=price_feed, ledger=ledger
    )

    before = asyncio.all_tasks()
    await runner.run()
    after = asyncio.all_tasks()

    assert engine.started and engine.stopped
    # FakeEngine.start 不派生后台任务 → 回放前后任务集合不变（无泄漏）
    assert before == after


# --- BR-09：静态门禁（零禁用导入，AST 解析实际 import，避开文档注释）---


def test_br09_no_forbidden_imports() -> None:
    import ast
    import pathlib

    import xpr.use_cases.backtest._protocols as proto_mod
    import xpr.use_cases.backtest.backtest_runner as runner_mod

    forbidden_modules = {"xpr.adapters.okx", "aiohttp"}
    forbidden_fragments = ("websocket",)

    for mod in (proto_mod, runner_mod):
        src_file = mod.__file__
        assert src_file is not None
        tree = ast.parse(pathlib.Path(src_file).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for name in names:
                assert name not in forbidden_modules, f"{mod.__name__} 含禁用模块导入: {name}"
                assert not any(frag in name for frag in forbidden_fragments), (
                    f"{mod.__name__} 含禁用模块片段: {name}"
                )
