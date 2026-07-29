"""PositionLedger 单元测试（M10 Step 10.4）。

验证（DP-15/16/18 + OBS-10.4-01~04）：
- PL-01 开多 → LONG，保证金 = notional/lev，frozen↑，available=total-frozen
- PL-02 加仓同方向 → 均价重算，保证金累加
- PL-03 部分平仓 → realized 入 total，保证金按比例释放
- PL-04 全平 → 仓位 NONE/size 0，保证金全释放
- PL-05 反手 → 先平后开反向，realized 仅计平仓部分
- PL-06 每笔 fill 扣 fee → total 下降
- PL-07 mark_to_market → 开仓 unrealized_pnl 更新，equity=total+upnl
- PL-08 get_account_summary 聚合 total_margin_used / total_unrealized_pnl
- PL-09 同 fill 序列 → 终态逐字段相等（确定性）
- PL-10 trades() / equity_curve() 记录
- PL-11 未知 symbol → None；平仓后 side NONE
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.account.position import PositionSide
from xpr.domain.order.entities import Fill
from xpr.domain.order.value_objects import OrderSide
from xpr.domain.shared.types import (
    ExchangeOrderId,
    Price,
    Quantity,
    Symbol,
    Timestamp,
    TradeId,
)
from xpr.use_cases.backtest.position_ledger import PositionLedger


def make_fill(
    symbol: str,
    side: OrderSide,
    price: str,
    qty: str,
    fee: str = "0",
    ts: int = 1_700_000_000_000,
) -> Fill:
    return Fill(
        trade_id=TradeId(f"sim-{symbol}-{ts}"),
        order_id=ExchangeOrderId(f"sim-{symbol}"),
        symbol=Symbol(symbol),
        side=side,
        price=Price(Decimal(price)),
        quantity=Quantity(Decimal(qty)),
        fee=Decimal(fee),
        fee_currency="USDT",
        timestamp=Timestamp(ts),
    )


def test_pl01_open_long_position_and_margin() -> None:
    ledger = PositionLedger(Decimal("1000"), leverage=2)
    pos = ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    assert pos.side is PositionSide.LONG
    assert pos.size == Quantity(Decimal("100"))
    assert pos.entry_price == Price(Decimal("1.0"))
    assert pos.margin == Decimal("50")  # (1.0*100)/2
    bal = ledger.get_balance()
    assert bal.frozen == Decimal("50")
    assert bal.total == Decimal("1000")  # 无手续费
    assert bal.available == Decimal("950")


def test_pl02_add_to_long_updates_average_entry() -> None:
    ledger = PositionLedger(Decimal("1000"), leverage=2)
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    pos = ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "2.0", "100", ts=2))
    assert pos.size == Quantity(Decimal("200"))
    assert pos.entry_price == Price(Decimal("1.5"))  # (100+200)/200
    assert pos.margin == Decimal("150")  # (1.5*200)/2
    bal = ledger.get_balance()
    assert bal.frozen == Decimal("150")
    assert bal.available == Decimal("850")


def test_pl03_partial_close_realizes_pnl_and_releases_margin() -> None:
    ledger = PositionLedger(Decimal("1000"), leverage=2)
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "2.0", "100", ts=2))
    # long 200 @1.5, margin 150, frozen 150, total 1000, avail 850
    pos = ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.SELL, "2.0", "50", ts=3))
    assert pos.size == Quantity(Decimal("150"))
    assert pos.side is PositionSide.LONG
    # realized = (2.0-1.5)*50 = 25; total = 1000+25 = 1025
    bal = ledger.get_balance()
    assert bal.total == Decimal("1025")
    # 释放保证金 = 150 * 50/200 = 37.5; 新保证金 = 112.5
    assert pos.margin == Decimal("112.5")
    assert bal.frozen == Decimal("112.5")
    assert bal.available == Decimal("912.5")


def test_pl04_full_close_flattens_position() -> None:
    ledger = PositionLedger(Decimal("1000"), leverage=2)
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "2.0", "100", ts=2))
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.SELL, "2.0", "200", ts=3))
    pos = ledger.get_position(Symbol("XRP-USDT-SWAP"))
    assert pos is not None
    assert pos.side is PositionSide.NONE
    assert pos.size == Quantity(Decimal("0"))
    # realized = (2.0-1.5)*200 = 100; total = 1000+100 = 1100
    bal = ledger.get_balance()
    assert bal.total == Decimal("1100")
    assert bal.frozen == Decimal("0")


def test_pl05_flip_long_to_short() -> None:
    ledger = PositionLedger(Decimal("1000"), leverage=1)
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    # long 100 @1.0, margin 100, frozen 100, total 1000, avail 900
    pos = ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.SELL, "2.0", "150", ts=2))
    assert pos.side is PositionSide.SHORT
    assert pos.size == Quantity(Decimal("50"))
    assert pos.entry_price == Price(Decimal("2.0"))
    # realized = (2.0-1.0)*100 = 100; total=1000+100=1100
    # 剩余 50 空 @2.0: margin = 2.0*50/1 = 100; frozen=100; avail=1100-100=1000
    bal = ledger.get_balance()
    assert bal.total == Decimal("1100")
    assert bal.frozen == Decimal("100")
    assert bal.available == Decimal("1000")


def test_pl06_fee_deducted_from_balance() -> None:
    ledger = PositionLedger(Decimal("1000"), leverage=1)
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100", fee="5"))
    bal = ledger.get_balance()
    assert bal.total == Decimal("995")  # 1000 - 5
    assert bal.frozen == Decimal("100")  # (1.0*100)/1
    assert bal.available == Decimal("895")


def test_pl07_mark_to_market_updates_unrealized_and_equity() -> None:
    ledger = PositionLedger(Decimal("1000"), leverage=1)
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    # long 100 @1.0, margin 100, frozen 100, total 1000, avail 900
    ledger.mark_to_market(Price(Decimal("1.5")), Timestamp(2000))
    pos = ledger.get_position(Symbol("XRP-USDT-SWAP"))
    assert pos is not None
    assert pos.unrealized_pnl == Decimal("50")  # (1.5-1.0)*100
    bal = ledger.get_balance()
    assert bal.equity == Decimal("1050")  # total + upnl = 1000+50
    assert bal.available == Decimal("900")  # mark 不改变 available


def test_pl08_account_summary_aggregates() -> None:
    ledger = PositionLedger(Decimal("1000"), leverage=1)
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    ledger.apply_fill(make_fill("ETH-USDT-SWAP", OrderSide.BUY, "10.0", "10", ts=2))
    summary = ledger.get_account_summary()
    assert len(summary.positions) == 2
    assert summary.total_margin_used == Decimal("200")  # 100 + 100
    assert summary.total_unrealized_pnl == Decimal("0")


def _built_ledger() -> PositionLedger:
    ledger = PositionLedger(Decimal("1000"))
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.SELL, "2.0", "50", ts=2))
    return ledger


def test_pl09_determinism_same_fills_same_state() -> None:
    a = _built_ledger()
    b = _built_ledger()
    assert a.get_balance() == b.get_balance()
    assert a.get_account_summary().total_equity == b.get_account_summary().total_equity
    assert a.trades() == b.trades()


def test_pl10_trades_and_equity_curve_recorded() -> None:
    ledger = PositionLedger(Decimal("1000"))
    f = make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100")
    ledger.apply_fill(f)
    assert ledger.trades() == [f]
    curve = ledger.equity_curve()
    assert len(curve) >= 2  # 初始点 + 成交后快照
    assert curve[0].equity == Decimal("1000")


def test_pl11_unknown_symbol_returns_none_and_flat_after_close() -> None:
    ledger = PositionLedger(Decimal("1000"))
    assert ledger.get_position(Symbol("XRP-USDT-SWAP")) is None
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.BUY, "1.0", "100"))
    ledger.apply_fill(make_fill("XRP-USDT-SWAP", OrderSide.SELL, "1.0", "100", ts=2))
    pos = ledger.get_position(Symbol("XRP-USDT-SWAP"))
    assert pos is not None
    assert pos.side is PositionSide.NONE
