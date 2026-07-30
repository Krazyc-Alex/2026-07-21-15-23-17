"""Step 10.8 Integration Validation 集成测试（IV-01~05，§20）。

验证回测端到端闭环一致性：
- IV-01 Result → Metrics 闭环等价
- IV-02 HistoricalMarketDataAdapter 多周期排序（(open_time, interval.value) 非降序）
- IV-03 ClosedTrade 黑盒重放预言机验证（partial-close 必须发生，flip 可选）
- IV-04 Deterministic Replay 双跑金融字段一致（排除 ID 类非确定字段）
- IV-05 安全边界 AST：回测模块集零 OKX / aiohttp / websocket / SecretProvider /
  ConfigLoader / os.getenv / datetime.now / time.time / random / uuid4

本文件为纯验证，不修改任何生产代码（§20 EX 边界）。仅装配既有对象、读取
``BacktestResult`` / ``BacktestMetrics`` 公共字段，不读取 PositionLedger / 策略 / 信号
内部状态（ADR-012 黑盒验证）。

标记：integration
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pytest

from xpr.adapters.backtest.historical_market_data import HistoricalMarketDataAdapter
from xpr.domain.account.balance import Balance
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.order.entities import Fill
from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp
from xpr.entry.backtest import run_backtest, run_backtest_report
from xpr.use_cases.backtest.backtest_runner import BacktestResult
from xpr.use_cases.backtest.closed_trade import ClosedTrade
from xpr.use_cases.backtest.config import BacktestConfig
from xpr.use_cases.backtest.metrics import MetricsCalculator
from xpr.use_cases.backtest.position_ledger import EquityPoint
from xpr.use_cases.strategy.config import StrategyConfig

M15_MS = 900_000
H1_MS = 3_600_000
_SYM = Symbol("XRP-USDT")

# --- 数据集构造助手 ---

_ZERO = Decimal("0")


def _make_candle(interval: CandleInterval, open_ms: int, close_ms: int, price: float) -> Candle:
    """构造合法闭合 K 线（high=price+1, low=price-1 满足 OHLC 不变量）。"""
    p = Price(Decimal(str(price)))
    return Candle(
        symbol=_SYM,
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


def _uptrend_multi_period_candles() -> dict[CandleInterval, list[Candle]]:
    """明确上行双周期 K 线（缩短 EMA 周期触发可操作 LONG 信号）。

    故意逆序提供（H1 先于 M15、时间戳降序），验证 adapter 按
    ``(open_time, interval.value)`` 重排为全局升序流（IV-02）。
    """
    c15: list[Candle] = []
    c1: list[Candle] = []
    for i in range(25):
        t = i * M15_MS
        c15.append(_make_candle(CandleInterval.M15, t, t + M15_MS, 0.50 + 0.02 * i))
    for j in range(7):
        t = j * H1_MS
        c1.append(_make_candle(CandleInterval.H1, t, t + H1_MS, 0.50 + 0.02 * (4 * j)))
    return {CandleInterval.M15: list(reversed(c15)), CandleInterval.H1: list(reversed(c1))}


def _round_trip_candles() -> dict[CandleInterval, list[Candle]]:
    """先涨后跌 round-trip 数据集——驱动真实成交链并产生平仓（含部分平仓）。

    M15 每 15min 一根，H1 每 60min 一根，价格先升至峰值再回落，使策略先开多、后
    反手卖出，触发多笔平仓（§20 T4：partial-close 必须发生）。
    """
    prices: list[float] = []
    n_up, n_down = 20, 20
    for i in range(n_up):
        prices.append(0.50 + 0.02 * i)
    peak = prices[-1]
    for i in range(1, n_down + 1):
        prices.append(peak - 0.02 * i)
    c15 = [_make_candle(CandleInterval.M15, i * M15_MS, (i + 1) * M15_MS, prices[i]) for i in range(len(prices))]
    c1 = [_make_candle(CandleInterval.H1, j * M15_MS, j * M15_MS + H1_MS, prices[j]) for j in range(0, len(prices), 4)]
    return {CandleInterval.M15: c15, CandleInterval.H1: c1}


def _make_config(candles: dict[CandleInterval, list[Candle]]) -> BacktestConfig:
    """构造回测配置（缩短 EMA 周期以在少量 K 线内触发信号；不改生产默认语义）。

    注意（M11.2）：``max_position_size=Quantity(Decimal("10000"))`` 为**显式合约张数**，
    非 ``balance.total * leverage`` 推导值（旧 ``_derive_max_position_size`` 已删，ADR-021）。
    数值恰等于旧推导值，但语义已变；保留 10000 以维持 IV-03 partial-close 强约束动力学。
    """
    return BacktestConfig(
        symbol=_SYM,
        initial_balance=Balance(
            currency="USDT",
            total=Decimal("10000"),
            available=Decimal("10000"),
            frozen=Decimal("0"),
            equity=Decimal("10000"),
        ),
        candles=candles,
        strategy_config=StrategyConfig(
            symbol=_SYM,
            trend_ema_period=5,
            ema_fast_period=3,
            ema_slow_period=6,
        ),
        max_position_size=Quantity(Decimal("10000")),
        fee_rate=Decimal("0.0005"),
        slippage=Decimal("0"),
        leverage=1,
    )


# --- IV-03 黑盒重放预言机 ---


@dataclass
class _ExpectedClose:
    side: PositionSide
    quantity: Quantity
    fill_qty: Quantity
    is_partial: bool


def _expected_closed_trades(fills: list[Fill]) -> list[_ExpectedClose]:
    """按 ``fills`` 顺序黑盒重放净仓位，对每笔 opposing fill 推定期望 ClosedTrade。

    与 ``PositionLedger._reduce_or_flip`` 行为对齐（每笔 opposing fill 恰好 1 笔平仓，
    ``quantity = min(fill.qty, pos_before)``），但不读取任何私有状态（ADR-012）。
    """
    expected: list[_ExpectedClose] = []
    positions: dict[Symbol, tuple[PositionSide, Decimal]] = {}
    for f in fills:
        sym = f.symbol
        side, size = positions.get(sym, (PositionSide.NONE, _ZERO))
        is_buy = f.side.is_buy
        qty = Decimal(f.quantity)
        if side is PositionSide.NONE:
            new_side = PositionSide.LONG if is_buy else PositionSide.SHORT
            positions[sym] = (new_side, qty)
        elif (is_buy and side is PositionSide.LONG) or (not is_buy and side is PositionSide.SHORT):
            positions[sym] = (side, size + qty)
        else:
            closed = min(qty, size)
            is_partial = qty > size
            expected.append(
                _ExpectedClose(
                    side=side,
                    quantity=Quantity(closed),
                    fill_qty=Quantity(qty),
                    is_partial=is_partial,
                )
            )
            if qty < size:
                positions[sym] = (side, size - qty)
            elif qty == size:
                positions[sym] = (PositionSide.NONE, _ZERO)
            else:
                new_side = PositionSide.SHORT if side is PositionSide.LONG else PositionSide.LONG
                positions[sym] = (new_side, qty - size)
    return expected


def _same_sign(a: Decimal, b: Decimal) -> bool:
    if a == _ZERO and b == _ZERO:
        return True
    return (a > _ZERO) == (b > _ZERO)


# --- IV-01 独立重算助手（纯读取 BacktestResult 公共字段，不引入第二状态源）---


def _recompute_total_return(result: BacktestResult) -> Decimal:
    initial = result.initial_balance.equity
    if initial == _ZERO:
        return _ZERO
    return (result.final_balance.equity - initial) / initial


def _recompute_max_drawdown(equity_curve: list[EquityPoint]) -> Decimal:
    if not equity_curve:
        return _ZERO
    peak = equity_curve[0].equity
    max_dd = _ZERO
    for point in equity_curve:
        eq = point.equity
        if eq > peak:
            peak = eq
        if peak == _ZERO:
            continue
        dd = (peak - eq) / peak
        if dd > max_dd:
            max_dd = dd
    return max_dd


def _recompute_win_rate(closed: list[ClosedTrade]) -> Decimal:
    n = len(closed)
    if n == 0:
        return _ZERO
    wins = sum(1 for t in closed if t.realized_pnl > _ZERO)
    return Decimal(wins) / Decimal(n)


def _recompute_profit_factor(closed: list[ClosedTrade]) -> Decimal:
    gross_profit = sum((t.realized_pnl for t in closed if t.realized_pnl > _ZERO), _ZERO)
    gross_loss = sum((-t.realized_pnl for t in closed if t.realized_pnl < _ZERO), _ZERO)
    if gross_loss == _ZERO:
        if gross_profit == _ZERO:
            return _ZERO
        return Decimal("Infinity")
    return gross_profit / gross_loss


def _closed_trade_financial_fields(trades: list[ClosedTrade]) -> list[tuple[object, ...]]:
    """提取 ClosedTrade 的金融字段（排除 trade_id / order_id / client_order_id 等非确定 ID）。"""
    return [
        (c.symbol, c.side, c.entry_price, c.exit_price, c.quantity, c.realized_pnl, c.fee, c.opened_at, c.closed_at)
        for c in trades
    ]


# --- IV-01 Result → Metrics 闭环 ---


@pytest.mark.integration
async def test_iv01_result_metrics_closure() -> None:
    """run_backtest_report == MetricsCalculator.calculate(run_backtest)，且指标可由
    公共字段独立重算对齐（DP-26 / OBS-10.7-03 薄包装，无第二状态源）。"""
    config = _make_config(_round_trip_candles())
    result = await run_backtest(config)
    report = await run_backtest_report(config)
    expected = MetricsCalculator.calculate(result)
    # 薄包装等价
    assert report == expected
    # 独立重算 4 个核心指标，逐字段对齐（验证纯计算、无隐藏状态）
    assert report.total_return == _recompute_total_return(result)
    assert report.max_drawdown == _recompute_max_drawdown(result.equity_curve)
    assert report.win_rate == _recompute_win_rate(result.closed_trades)
    assert report.profit_factor == _recompute_profit_factor(result.closed_trades)


# --- IV-02 多周期排序 ---


@pytest.mark.integration
async def test_iv02_multi_period_ordering() -> None:
    """stream_candles() 按 (open_time, interval.value) 非降序；run_backtest 处理全部 K 线。"""
    candles = _uptrend_multi_period_candles()
    adapter = HistoricalMarketDataAdapter(candles)
    streamed = [c async for c in adapter.stream_candles()]
    keys = [(c.open_time, c.interval.value) for c in streamed]
    # 排序依据冻结为二元组 (open_time, interval.value)，非单 timestamp。
    assert keys == sorted(keys)

    config = _make_config(candles)
    result = await run_backtest(config)
    merged = [c async for c in HistoricalMarketDataAdapter(candles).stream_candles()]
    # 回测处理全部 K 线（每根至少一次 mark_to_market 采样 + 成交采样）。
    assert len(result.equity_curve) >= len(merged) + 1
    assert result.fills_count >= 1
    assert result.end_time == merged[-1].close_time


# --- IV-03 ClosedTrade 黑盒重放验证 ---


@pytest.mark.integration
async def test_iv03_closed_trade_correctness() -> None:
    """fills 黑盒重放预言机逐笔对齐 ClosedTrade（partial-close 必须发生，flip 可选）。"""
    result = await run_backtest(_make_config(_round_trip_candles()))
    # 防空验证：必须至少产生一笔平仓。
    assert len(result.closed_trades) > 0

    expected = _expected_closed_trades(result.fills)
    # 1:1 同序对齐。
    assert len(expected) == len(result.closed_trades)

    partial_occurred = any(e.is_partial for e in expected)
    assert partial_occurred  # §20：partial-close 必须发生（强约束）

    for exp, ct in zip(expected, result.closed_trades, strict=True):
        assert ct.side == exp.side
        assert ct.quantity == exp.quantity
        # realized_pnl 符号须与 (side, exit vs entry) 一致。
        exit_minus_entry = Decimal(ct.exit_price) - Decimal(ct.entry_price)
        direction = Decimal("1") if ct.side is PositionSide.LONG else Decimal("-1")
        assert _same_sign(exit_minus_entry * direction, ct.realized_pnl)
        # 平仓手续费非负；开仓时间不晚于平仓时间。
        assert ct.fee >= _ZERO
        assert ct.opened_at <= ct.closed_at


# --- IV-04 确定性复跑 ---


@pytest.mark.integration
async def test_iv04_deterministic_replay() -> None:
    """同 config 双跑：equity_curve / closed_trades（金融字段）/ metrics 逐条一致。

    排除非确定字段 trade_id / order_id / client_order_id / uuid（OBS-10.8-01）；
    金融字段使用 Decimal 等式（禁 float approx，DP-30）。
    """
    config = _make_config(_round_trip_candles())
    r1 = await run_backtest(config)
    r2 = await run_backtest(config)

    eq1 = [(p.timestamp, p.equity, p.balance_total, p.unrealized_pnl) for p in r1.equity_curve]
    eq2 = [(p.timestamp, p.equity, p.balance_total, p.unrealized_pnl) for p in r2.equity_curve]
    assert eq1 == eq2

    ct_fields = _closed_trade_financial_fields
    assert ct_fields(r1.closed_trades) == ct_fields(r2.closed_trades)

    # 成交数量一致（不比较非确定 ID）。
    assert len(r1.fills) == len(r2.fills)

    # 指标 Decimal 等式（含可能的 Infinity 处理）。
    assert MetricsCalculator.calculate(r1) == MetricsCalculator.calculate(r2)


# --- IV-05 安全边界 AST ---


_ROOT = Path(__file__).resolve().parents[2]
_MODULE_PATHS = (
    [_ROOT / "xpr" / "entry" / "backtest.py"]
    + list((_ROOT / "xpr" / "use_cases" / "backtest").glob("*.py"))
    + list((_ROOT / "xpr" / "adapters" / "backtest").glob("*.py"))
)

_FORBIDDEN_MODULE_EXACT = {"os", "time", "random", "uuid", "datetime"}
_FORBIDDEN_MODULE_SUBSTR = ("xpr.adapters.okx", "aiohttp", "websocket")
_FORBIDDEN_NAMES = {"SecretProvider", "ConfigLoader"}
_FORBIDDEN_ATTR = {"getenv", "now", "uuid4"}


def _forbidden_in_source(source: str) -> list[str]:
    """AST 扫描源码，返回违反安全边界的依赖列表。"""
    tree = ast.parse(source)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                if mod in _FORBIDDEN_MODULE_EXACT or any(s in mod for s in _FORBIDDEN_MODULE_SUBSTR):
                    violations.append(f"import {mod}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod in _FORBIDDEN_MODULE_EXACT or any(s in mod for s in _FORBIDDEN_MODULE_SUBSTR):
                violations.append(f"from {mod}")
            for alias in node.names:
                if alias.name in _FORBIDDEN_NAMES:
                    violations.append(f"import name {alias.name}")
        elif isinstance(node, ast.Attribute):
            if node.attr in _FORBIDDEN_ATTR:
                violations.append(f"attribute {node.attr}")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr in _FORBIDDEN_ATTR:
                violations.append(f"call {func.attr}")
    return violations


@pytest.mark.integration
def test_iv05_safety_boundary() -> None:
    """AST 扫描回测模块集：禁 OKX / aiohttp / websocket / SecretProvider / ConfigLoader /
    os.getenv / datetime.now / time.time / random / uuid4（DP-36 / DP-39 / AC-BT-03）。"""
    all_violations: list[str] = []
    for path in _MODULE_PATHS:
        violations = _forbidden_in_source(path.read_text(encoding="utf-8"))
        all_violations.extend(f"{path.name}: {v}" for v in violations)
    assert all_violations == []
