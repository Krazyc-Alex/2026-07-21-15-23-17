"""MetricsCalculator 单元测试（M10 Step 10.6, MC-01~11）。

验证 Step 10.6 Metrics 绩效指标边界（Contract §18 / DP-26~32）：
- MC-01 总收益率（含初权益==0 边界）
- MC-02 最大回撤（含案例 100/120/90/110 → 25%）
- MC-03 夏普（含 std==0 → 0）
- MC-04 胜率（10 笔 6 胜 → 60%）
- MC-05 盈亏比（正常 / profit>0&loss=0→Infinity / 双零→0）
- MC-06 空结果全体 0
- MC-07 零波动（equity 恒定 → sharpe/return/dd 全 0）
- MC-08 确定性（同输入两次 → 完全一致）
- MC-09 依赖隔离（AST：零 PositionLedger/SimulationBroker/adapters/websocket/aiohttp）
- MC-10 由 git 门禁保证（xpr/domain diff 空，非单测范畴）
- MC-11 DP-31 捕获验证（部分平仓 / 反手仅平仓部分记一笔）

测试构造 ``BacktestResult`` 直接驱动 ``MetricsCalculator``（纯结果层，不进入执行链）。
MC-11 直接驱动真实 ``PositionLedger`` 验证 ``closed_trades()`` 由 owner 产出。
"""

from __future__ import annotations

import ast
import pathlib
from decimal import Decimal

from xpr.domain.account.balance import Balance
from xpr.domain.order.entities import Fill
from xpr.domain.order.value_objects import OrderSide
from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import (
    ExchangeOrderId,
    Price,
    Quantity,
    Symbol,
    Timestamp,
    TradeId,
)
from xpr.use_cases.backtest.backtest_runner import BacktestResult
from xpr.use_cases.backtest.closed_trade import ClosedTrade
from xpr.use_cases.backtest.metrics import BacktestMetrics, MetricsCalculator
from xpr.use_cases.backtest.position_ledger import EquityPoint, PositionLedger

_SYM = Symbol("XRP-USDT-SWAP")


# --- 构造辅助 ---


def make_balance(equity: Decimal, total: Decimal | None = None) -> Balance:
    """构造余额快照（equity 默认等于 total，无未实现盈亏）。"""
    t = total if total is not None else equity
    return Balance(
        currency="USDT",
        total=t,
        available=t,
        frozen=Decimal("0"),
        equity=equity,
        timestamp=Timestamp(0),
    )


def make_equity_point(equity: Decimal, ts: int = 0) -> EquityPoint:
    """构造权益曲线采样点。"""
    return EquityPoint(
        timestamp=Timestamp(ts),
        equity=equity,
        balance_total=equity,
        unrealized_pnl=Decimal("0"),
    )


def make_closed_trade(
    realized: Decimal,
    *,
    side: PositionSide = PositionSide.LONG,
    fee: Decimal = Decimal("0"),
    qty: Decimal = Decimal("10"),
) -> ClosedTrade:
    """构造一笔已平仓交易结果（默认多头盈利场景）。"""
    return ClosedTrade(
        symbol=_SYM,
        side=side,
        entry_price=Price(Decimal("100")),
        exit_price=Price(Decimal("110")),
        quantity=Quantity(qty),
        realized_pnl=realized,
        fee=fee,
        opened_at=Timestamp(0),
        closed_at=Timestamp(1),
    )


def make_result(
    initial_equity: Decimal,
    final_equity: Decimal,
    equity_curve: list[EquityPoint],
    closed: list[ClosedTrade],
    start: int = 0,
    end: int = 1,
) -> BacktestResult:
    """构造回测原始结果（仅 Metrics 所需字段，填占位 fills）。"""
    return BacktestResult(
        start_time=Timestamp(start),
        end_time=Timestamp(end),
        initial_balance=make_balance(initial_equity),
        final_balance=make_balance(final_equity),
        fills_count=0,
        equity_curve=equity_curve,
        fills=[],
        closed_trades=closed,
    )


def _fill(
    symbol: Symbol,
    side: OrderSide,
    qty: Decimal,
    price: Decimal,
    fee: Decimal,
    ts: int,
) -> Fill:
    """构造一笔 Fill（供 PositionLedger.closed_trades 验证）。"""
    return Fill(
        trade_id=TradeId(f"t-{ts}-{qty}"),
        order_id=ExchangeOrderId(f"o-{ts}"),
        symbol=symbol,
        side=side,
        price=Price(price),
        quantity=Quantity(qty),
        fee=fee,
        fee_currency="USDT",
        timestamp=Timestamp(ts),
    )


# --- MC-01：总收益率 ---


def test_mc01_total_return() -> None:
    r = make_result(
        Decimal("1000"),
        Decimal("1200"),
        [make_equity_point(Decimal("1000")), make_equity_point(Decimal("1200"), 1)],
        [],
    )
    assert MetricsCalculator.calculate(r).total_return == Decimal("0.2")


def test_mc01_total_return_zero_initial() -> None:
    r = make_result(
        Decimal("0"),
        Decimal("100"),
        [make_equity_point(Decimal("0")), make_equity_point(Decimal("100"), 1)],
        [],
    )
    assert MetricsCalculator.calculate(r).total_return == Decimal("0")


# --- MC-02：最大回撤 ---


def test_mc02_max_drawdown() -> None:
    curve = [make_equity_point(Decimal(x)) for x in (100, 120, 90, 110)]
    r = make_result(Decimal("100"), Decimal("110"), curve, [])
    # peak=120, 最大回撤=(120-90)/120=0.25
    assert MetricsCalculator.calculate(r).max_drawdown == Decimal("0.25")


def test_mc02_max_drawdown_empty_curve() -> None:
    # 空权益曲线（防御边界，DP-32：峰值==0 → 0）
    r = make_result(Decimal("0"), Decimal("0"), [], [])
    assert MetricsCalculator.calculate(r).max_drawdown == Decimal("0")


# --- MC-03：夏普 ---


def test_mc03_sharpe() -> None:
    curve = [make_equity_point(Decimal(x)) for x in (100, 110, 132)]
    r = make_result(Decimal("100"), Decimal("132"), curve, [])
    # returns 0.1 / 0.2 → mean 0.15, std 0.05 → sharpe 3
    assert MetricsCalculator.calculate(r).sharpe == Decimal("3")


def test_mc03_sharpe_zero_volatility() -> None:
    curve = [make_equity_point(Decimal("100")) for _ in range(3)]
    r = make_result(Decimal("100"), Decimal("100"), curve, [])
    assert MetricsCalculator.calculate(r).sharpe == Decimal("0")


# --- MC-04：胜率 ---


def test_mc04_win_rate() -> None:
    closed = [make_closed_trade(Decimal("10")) for _ in range(6)] + [
        make_closed_trade(Decimal("-5")) for _ in range(4)
    ]
    r = make_result(Decimal("100"), Decimal("100"), [make_equity_point(Decimal("100"))], closed)
    assert MetricsCalculator.calculate(r).win_rate == Decimal("0.6")


# --- MC-05：盈亏比 ---


def test_mc05_profit_factor_normal() -> None:
    closed = [
        make_closed_trade(Decimal("100")),
        make_closed_trade(Decimal("50")),
        make_closed_trade(Decimal("-30")),
    ]
    r = make_result(Decimal("100"), Decimal("100"), [make_equity_point(Decimal("100"))], closed)
    # 毛利 150 / 毛亏 30 = 5
    assert MetricsCalculator.calculate(r).profit_factor == Decimal("5")


def test_mc05_profit_factor_infinity() -> None:
    closed = [make_closed_trade(Decimal("100")), make_closed_trade(Decimal("50"))]
    r = make_result(Decimal("100"), Decimal("100"), [make_equity_point(Decimal("100"))], closed)
    # profit>0 & loss=0 → Infinity
    assert MetricsCalculator.calculate(r).profit_factor == Decimal("Infinity")


def test_mc05_profit_factor_zero() -> None:
    r = make_result(Decimal("100"), Decimal("100"), [make_equity_point(Decimal("100"))], [])
    assert MetricsCalculator.calculate(r).profit_factor == Decimal("0")


# --- MC-06：空结果全体 0 ---


def test_mc06_empty_result_all_zero() -> None:
    r = make_result(Decimal("1000"), Decimal("1000"), [make_equity_point(Decimal("1000"))], [])
    m = MetricsCalculator.calculate(r)
    assert m.total_return == Decimal("0")
    assert m.max_drawdown == Decimal("0")
    assert m.sharpe == Decimal("0")
    assert m.win_rate == Decimal("0")
    assert m.profit_factor == Decimal("0")
    assert m.avg_win == Decimal("0")
    assert m.avg_loss == Decimal("0")
    assert m.trade_count == 0


# --- MC-07：零波动（equity 恒定）---


def test_mc07_zero_volatility() -> None:
    curve = [make_equity_point(Decimal("100")) for _ in range(4)]
    r = make_result(Decimal("100"), Decimal("100"), curve, [])
    m = MetricsCalculator.calculate(r)
    assert m.sharpe == Decimal("0")
    assert m.total_return == Decimal("0")
    assert m.max_drawdown == Decimal("0")


# --- MC-08：确定性 ---


def test_mc08_deterministic() -> None:
    curve = [make_equity_point(Decimal(x)) for x in (100, 110, 132, 99)]
    closed = [
        make_closed_trade(Decimal("10")),
        make_closed_trade(Decimal("-4")),
        make_closed_trade(Decimal("7")),
    ]
    r = make_result(Decimal("100"), Decimal("99"), curve, closed)
    m1 = MetricsCalculator.calculate(r)
    m2 = MetricsCalculator.calculate(r)
    assert isinstance(m1, BacktestMetrics)
    assert m1 == m2


# --- MC-09：依赖隔离（AST 解析实际 import）---


def test_mc09_no_forbidden_dependencies() -> None:
    import xpr.use_cases.backtest.metrics as mod

    src_file = mod.__file__
    assert src_file is not None
    tree = ast.parse(pathlib.Path(src_file).read_text(encoding="utf-8"))

    forbidden_modules = {"xpr.adapters.okx", "aiohttp"}
    forbidden_classes = {"PositionLedger", "SimulationBroker"}
    forbidden_fragments = ("websocket",)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
            names: list[str] = []
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""]
            names = [a.name for a in node.names]
        else:
            continue
        for m in mods:
            assert m not in forbidden_modules, f"metrics.py 含禁用模块导入: {m}"
            assert not any(frag in m for frag in forbidden_fragments), (
                f"metrics.py 含禁用模块片段: {m}"
            )
        for nm in names:
            assert nm not in forbidden_classes, f"metrics.py 含禁用类依赖: {nm}"


# --- MC-11：DP-31 ClosedTrade 由 PositionLedger 产出（部分平仓 / 反手）---


def test_mc11_closed_trade_partial_and_full_close() -> None:
    ledger = PositionLedger(Decimal("10000"))
    # 开多 100 @100
    ledger.apply_fill(_fill(_SYM, OrderSide.BUY, Decimal("100"), Decimal("100"), Decimal("0"), ts=1))
    # 部分平仓 40 @110 → realized=(110-100)*40=400
    ledger.apply_fill(_fill(_SYM, OrderSide.SELL, Decimal("40"), Decimal("110"), Decimal("0"), ts=2))
    # 全平剩余 60 @120 → realized=(120-100)*60=1200
    ledger.apply_fill(_fill(_SYM, OrderSide.SELL, Decimal("60"), Decimal("120"), Decimal("0"), ts=3))

    closed = ledger.closed_trades()
    assert len(closed) == 2
    assert closed[0].side == PositionSide.LONG
    assert closed[0].quantity == Quantity(Decimal("40"))
    assert closed[0].realized_pnl == Decimal("400")
    assert closed[1].quantity == Quantity(Decimal("60"))
    assert closed[1].realized_pnl == Decimal("1200")
    # 仓位已清空
    assert ledger.get_position(_SYM) is None or not ledger.get_position(_SYM).is_open


def test_mc11_closed_trade_flip_single_entry() -> None:
    ledger = PositionLedger(Decimal("10000"))
    ledger.apply_fill(_fill(_SYM, OrderSide.BUY, Decimal("100"), Decimal("100"), Decimal("0"), ts=1))
    # 反手 SELL 150 @110：仅平仓 100（realized=1000），新开 SHORT 50
    ledger.apply_fill(_fill(_SYM, OrderSide.SELL, Decimal("150"), Decimal("110"), Decimal("0"), ts=2))

    closed = ledger.closed_trades()
    # OBS-10.6-01：反手仅平仓部分记一笔（qty=100，不是 150）
    assert len(closed) == 1
    assert closed[0].quantity == Quantity(Decimal("100"))
    assert closed[0].realized_pnl == Decimal("1000")
    assert closed[0].side == PositionSide.LONG
    # opened_at 追踪：新 SHORT 腿开仓时间 = 反手 fill 时间
    assert closed[0].opened_at == Timestamp(1)
    # 反手后持有 SHORT 50
    pos = ledger.get_position(_SYM)
    assert pos is not None and pos.side == PositionSide.SHORT
    assert pos.size == Quantity(Decimal("50"))
