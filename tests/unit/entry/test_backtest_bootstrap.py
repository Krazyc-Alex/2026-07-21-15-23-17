"""Step 10.7 Bootstrap 装配测试（BT-01~08）。

验证回测组合根 ``xpr/entry/backtest.py`` 的装配边界（§19）：
单实例身份 / 端到端回放 / 零 OKX 依赖 / 模式隔离 / 确定性 / 引擎生命周期唯一 /
配置纯净 / 报告包装等价。

不引入预测性抽象；仅装配既有对象（DP-33~39 / OBS-10.7-01~05）。
"""

from __future__ import annotations

import ast
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from xpr.adapters.backtest.historical_market_data import HistoricalMarketDataAdapter
from xpr.adapters.backtest.matching_engine import MatchingEngine
from xpr.adapters.backtest.simulation_account import SimulationAccount
from xpr.adapters.backtest.simulation_broker import SimulationBroker
from xpr.adapters.notification.logging_notification import LoggingNotificationAdapter
from xpr.adapters.persistence.in_memory_event_store import InMemoryEventStoreAdapter
from xpr.adapters.persistence.in_memory_repository import InMemoryRepositoryAdapter
from xpr.adapters.risk.in_memory_risk_adapter import InMemoryRiskAdapter
from xpr.domain.account.balance import Balance
from xpr.domain.fund_safety.safety_context import FundSafetyContext
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import MarginMode
from xpr.domain.shared.types import ClientOrderId, Interval, Price, Quantity, Symbol, Timestamp
from xpr.domain.strategy.signal import Signal, SignalDirection
from xpr.entry.backtest import _assemble_backtest, run_backtest, run_backtest_report
from xpr.use_cases.backtest.backtest_runner import BacktestRunner
from xpr.use_cases.backtest.config import BacktestConfig
from xpr.use_cases.backtest.metrics import MetricsCalculator
from xpr.use_cases.backtest.position_ledger import PositionLedger
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.runner import StrategyRunner
from xpr.use_cases.trading.config import TradingEngineConfig
from xpr.use_cases.trading.engine import TradingEngine
from xpr.use_cases.trading.order_intent import OrderIntent
from xpr.use_cases.trading.position_tracker import PositionTracker
from xpr.use_cases.trading.risk_gate import RiskGate

_M15_MS = 900_000
_H1_MS = 3_600_000
_SYMBOL = Symbol("XRP-USDT")


def _make_candle(
    interval: CandleInterval,
    open_ms: int,
    close_ms: int,
    price: float,
) -> Candle:
    """构造合法闭合 K 线（high=price+1, low=price-1 满足 OHLC 不变量）。"""
    p = Price(Decimal(str(price)))
    return Candle(
        symbol=_SYMBOL,
        interval=interval,
        open_time=Timestamp(open_ms),
        close_time=Timestamp(close_ms),
        open_price=p,
        high_price=Price(Decimal(str(price)) + Decimal("1")),
        low_price=Price(Decimal(str(price)) - Decimal("1")),
        close_price=p,
        volume=Quantity(Decimal("1")),
        volume_quote=Decimal("1"),
    )


def _make_candles() -> dict[CandleInterval, list[Candle]]:
    """构造明确上行双周期 K 线（缩短 EMA 周期以触发可操作信号）。

    15m 每根 +0.02，1h 每 4 根对应 +0.08，整体强上行 → H1 上行 + M15 多头 → LONG 信号，
    驱动真实成交链（broker → ledger）以验证装配闭环。
    """
    candles_15m: list[Candle] = []
    candles_1h: list[Candle] = []
    for i in range(25):
        t = i * _M15_MS
        candles_15m.append(_make_candle(CandleInterval.M15, t, t + _M15_MS, 0.50 + 0.02 * i))
    for j in range(7):
        t = j * _H1_MS
        candles_1h.append(_make_candle(CandleInterval.H1, t, t + _H1_MS, 0.50 + 0.02 * (4 * j)))
    return {CandleInterval.M15: candles_15m, CandleInterval.H1: candles_1h}


def _make_config() -> BacktestConfig:
    """构造回测配置（缩短 EMA 周期以在少量 K 线内触发信号；不改生产默认语义）。"""
    return BacktestConfig(
        symbol=_SYMBOL,
        initial_balance=Balance(
            currency="USDT",
            total=Decimal("10000"),
            available=Decimal("10000"),
            frozen=Decimal("0"),
            equity=Decimal("10000"),
        ),
        candles=_make_candles(),
        strategy_config=StrategyConfig(
            symbol=_SYMBOL,
            trend_ema_period=5,
            ema_fast_period=3,
            ema_slow_period=6,
        ),
        max_position_size=Quantity(Decimal("10000")),
        fee_rate=Decimal("0.0005"),
        slippage=Decimal("0"),
        leverage=1,
    )


# --- BT-03 / BT-04 / BT-07：AST 依赖隔离扫描 ---

_ENTRY_BACKTEST_PATH = Path(__file__).resolve().parents[3] / "xpr" / "entry" / "backtest.py"


def _imported_modules_and_names(source: str) -> tuple[list[str], list[str]]:
    """解析源码，返回 (导入模块全名列表, 导入符号名列表)。"""
    tree = ast.parse(source)
    modules: list[str] = []
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                modules.append(node.module)
            for alias in node.names:
                names.append(alias.name)
    return modules, names


# --- BT-01 单实例身份 ---

async def test_bt01_ledger_identity() -> None:
    """同一 PositionLedger 穿透 broker / account / runner / engine；price_feed=broker。"""
    runner, _engine, ledger, broker, account = await _assemble_backtest(_make_config())
    assert broker._ledger is ledger
    assert account._ledger is ledger
    assert runner._ledger is ledger
    # OBS-10.7-04：price_feed 复用 broker（当前价单一真相源）。
    assert runner._price_feed is broker
    # engine 经 order=broker 写入同一 ledger。
    assert runner._strategy._engine._order._ledger is ledger


# --- BT-02 端到端回放链 ---

async def test_bt02_full_replay_chain() -> None:
    """历史 K 线 → run_backtest → 合法 BacktestResult，且真实成交链被驱动。"""
    result = await run_backtest(_make_config())
    # equity_curve：初始点 + 每根一根（mark_to_market）+ 每笔成交一根（apply_fill 快照）。
    # 至少含「初始点 + 每根一根」。
    adapter = HistoricalMarketDataAdapter(_make_candles())
    merged = [c async for c in adapter.stream_candles()]
    assert len(result.equity_curve) >= len(merged) + 1
    assert result.fills_count >= 1
    assert result.start_time is not None
    assert result.end_time >= result.start_time
    # 初始余额权益 == 终态窗口首点（未平仓时权益沿价格漂移，但结构正确）。
    assert result.initial_balance.equity == Decimal("10000")


# --- BT-03 零 OKX / aiohttp / websocket 依赖 ---

def test_bt03_zero_okx_dependency() -> None:
    """AST 校验 entry/backtest.py 不引入 OKX / aiohttp / websocket。"""
    modules, _names = _imported_modules_and_names(
        _ENTRY_BACKTEST_PATH.read_text(encoding="utf-8")
    )
    for mod in modules:
        assert not mod.startswith("xpr.adapters.okx")
        assert "aiohttp" not in mod
        assert "websocket" not in mod


# --- BT-04 模式隔离：不创建 OKX 客户端 ---

def test_bt04_backtest_isolation() -> None:
    """AST 校验不构造 OKX 客户端 / REST / WS / 工厂。"""
    modules, names = _imported_modules_and_names(
        _ENTRY_BACKTEST_PATH.read_text(encoding="utf-8")
    )
    for mod in modules:
        assert not mod.startswith("xpr.adapters.okx")
    assert "OKXWebSocketClient" not in names
    assert "OKXRestClient" not in names
    assert "build_okx_adapters" not in names


# --- BT-05 确定性 ---

async def test_bt05_deterministic_result() -> None:
    """同 config + candles 两次运行，equity_curve 与 metrics 逐点一致（E10）。"""
    r1 = await run_backtest(_make_config())
    r2 = await run_backtest(_make_config())
    eq1 = [(p.timestamp, p.equity, p.balance_total, p.unrealized_pnl) for p in r1.equity_curve]
    eq2 = [(p.timestamp, p.equity, p.balance_total, p.unrealized_pnl) for p in r2.equity_curve]
    assert eq1 == eq2
    assert MetricsCalculator.calculate(r1) == MetricsCalculator.calculate(r2)


# --- BT-06 引擎生命周期唯一（防双重 start）---

class CountingTradingEngine(TradingEngine):
    """计数引擎：验证 BacktestRunner.run() 生命周期所有权（DP-38）。"""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.start_calls = 0
        self.stop_calls = 0

    async def start(self) -> None:
        self.start_calls += 1
        await super().start()

    async def stop(self) -> None:
        self.stop_calls += 1
        await super().stop()


async def test_bt06_engine_lifecycle_only_once() -> None:
    """run() 内 engine.start()/stop() 各调用且仅一次（bootstrap 不重复管理）。"""
    config = _make_config()
    ledger = PositionLedger(config.initial_balance.total, leverage=config.leverage)
    broker = SimulationBroker(
        ledger, MatchingEngine(), fee_rate=config.fee_rate, slippage=config.slippage
    )
    account = SimulationAccount(ledger)
    adapter = HistoricalMarketDataAdapter(config.candles)
    candles = [c async for c in adapter.stream_candles()]
    risk_adapter = InMemoryRiskAdapter()
    repository_adapter: InMemoryRepositoryAdapter[Order] = InMemoryRepositoryAdapter[Order]()
    event_store_adapter = InMemoryEventStoreAdapter()
    notification_adapter = LoggingNotificationAdapter()
    fund_safety = FundSafetyContext()
    engine_config = TradingEngineConfig(
        leverage=config.leverage,
        margin_mode=MarginMode.CROSS,
        max_position_size=int(config.max_position_size),
    )
    risk_gate = RiskGate(risk=risk_adapter, fund_safety=fund_safety, rules=[])
    position_tracker = PositionTracker()
    engine = CountingTradingEngine(
        order=broker,
        market=adapter,
        account=account,
        risk=risk_adapter,
        repository=repository_adapter,
        notifier=notification_adapter,
        event_store=event_store_adapter,
        fund_safety=fund_safety,
        config=engine_config,
        risk_gate=risk_gate,
        position_tracker=position_tracker,
    )
    strategy = StrategyRunner(market=adapter, engine=engine, config=config.strategy_config)
    runner = BacktestRunner(
        candles=candles, strategy=strategy, price_feed=broker, ledger=ledger
    )
    await runner.run()
    assert engine.start_calls == 1
    assert engine.stop_calls == 1


# --- BT-07 配置纯净：不读 .env / SecretProvider / ConfigLoader ---

def test_bt07_config_boundary() -> None:
    """AST 校验不引入 SecretProvider / ConfigLoader / infrastructure.config。"""
    modules, names = _imported_modules_and_names(
        _ENTRY_BACKTEST_PATH.read_text(encoding="utf-8")
    )
    for mod in modules:
        assert not mod.startswith("xpr.infrastructure.config")
    assert "SecretProvider" not in names
    assert "ConfigLoader" not in names


# --- BT-08 报告包装等价 ---

async def test_bt08_report_wrapper_equivalence() -> None:
    """run_backtest_report == MetricsCalculator.calculate(run_backtest(config))。"""
    config = _make_config()
    result = await run_backtest(config)
    report = await run_backtest_report(config)
    expected = MetricsCalculator.calculate(result)
    assert report == expected


# --- BT-UNIT-01：BacktestConfig.Quantity → TradingEngineConfig.int → OrderIntent.size 单位保持 ---

def _make_actionable_long_signal(strength: Decimal = Decimal("1.0")) -> Signal:
    """构造可操作多头信号（仅用于 OrderIntent.from_signal 公共 API 验证，不触私有成员）。"""
    return Signal(
        symbol=_SYMBOL,
        direction=SignalDirection.LONG,
        strength=strength,
        interval=Interval("15m"),
        close_price=Price(Decimal("0.55")),
        timestamp=Timestamp(1_700_000_000_000),
        reason="bt-unit-fixture",
    )


async def test_btunit01_config_quantity_bridges_to_int() -> None:
    """BacktestConfig.max_position_size(Quantity) 经装配桥接提取为同合约数 int（无截断）。

    ``int(config.max_position_size) == 10000`` 证明桥接仅做同单位(Decimal→int)提取，
    而非 balance*leverage(=10000) 推导（数值巧合但来源不同，由 BT-UNIT-02 异值证伪推导）。
    """
    config = _make_config()  # max_position_size = Quantity(Decimal("10000"))
    assert int(config.max_position_size) == 10_000
    # 桥接在装配内被实际执行（run_backtest 调用 _assemble_backtest），happy path 不抛且产出合法结果。
    result = await run_backtest(config)
    assert result.fills_count >= 1


async def test_btunit01_quantity_flows_to_order_intent_size() -> None:
    """max_position_size(int 合约张数) 经未改动的 OrderIntent.from_signal 公共 API → size: Quantity。

    验证链路 BacktestConfig.Quantity → TradingEngineConfig.int → OrderIntent.size，
    单位保持合约张数（Quantity 仍为张数），采用 ADR-021 冻结的 from_signal 公共 API。
    """
    config = _make_config()
    signal = _make_actionable_long_signal(strength=Decimal("0.8"))
    intent = OrderIntent.from_signal(
        signal,
        leverage=1,
        margin_mode=MarginMode.CROSS,
        max_position_size=int(config.max_position_size),
        client_order_id=ClientOrderId("bt-unit-01"),
    )
    expected_units = max(1, round(int(config.max_position_size) * float(signal.strength)))
    assert intent.size == Quantity(Decimal(expected_units))


# --- BT-UNIT-02：_derive_max_position_size 已删，sizing 来源为显式 500 而非 balance*leverage=10000 ---

def test_btunit02_derive_function_removed() -> None:
    """AST 校验 xpr/entry/backtest.py 不再定义 _derive_max_position_size。"""
    source = _ENTRY_BACKTEST_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "_derive_max_position_size" not in func_names


async def test_btunit02_sizing_uses_explicit_not_balance() -> None:
    """异值 500 证明 sizing = 500×strength，而非 10000(balance*leverage)×strength。

    结构证明 bug 已消除：即便 balance*leverage=10000 与旧值巧合，实际 sizing 仅取显式 500。
    """
    config = replace(_make_config(), max_position_size=Quantity(Decimal("500")))
    signal = _make_actionable_long_signal(strength=Decimal("0.8"))
    intent = OrderIntent.from_signal(
        signal,
        leverage=1,
        margin_mode=MarginMode.CROSS,
        max_position_size=int(config.max_position_size),
        client_order_id=ClientOrderId("bt-unit-02"),
    )
    from_explicit = max(1, round(500 * float(signal.strength)))  # 400
    from_balance = max(1, round(10_000 * float(signal.strength)))  # 8000
    assert intent.size == Quantity(Decimal(from_explicit))
    assert intent.size != Quantity(Decimal(from_balance))
    # 端到端公共结果：首笔多头成交 quantity ≤ 500（显式上限），绝非 ~10000（旧推导）。
    result = await run_backtest(config)
    assert result.fills_count >= 1
    first_long = next(f for f in result.fills if f.side.is_buy)
    assert Decimal(first_long.quantity) <= Decimal("500")


# --- 桥接整数校验：禁止小数合约张数静默截断 ---

async def test_btunit_bridge_rejects_fractional_contracts() -> None:
    """max_position_size=Quantity(Decimal("10.5")) 在装配桥接处须抛 ValueError（禁截断）。"""
    config = replace(_make_config(), max_position_size=Quantity(Decimal("10.5")))
    with pytest.raises(ValueError):
        await _assemble_backtest(config)

