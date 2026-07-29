"""SimulationAccount 单元测试（M10 Step 10.4）。

验证（DP-17 + OBS-10.4-05）：
- ACC-01：实现 AccountPort 5 async 方法，委托 PositionLedgerPort
- ACC-02：零状态（无 _balance / _positions）
- ACC-03：set_leverage 为 accept-no-op（端口未暴露该方法）
"""

from __future__ import annotations

from decimal import Decimal

from xpr.adapters.backtest.simulation_account import SimulationAccount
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


def _ledger() -> PositionLedger:
    ledger = PositionLedger(Decimal("1000"))
    ledger.apply_fill(
        Fill(
            trade_id=TradeId("sim-1"),
            order_id=ExchangeOrderId("sim-x"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            price=Price(Decimal("1.0")),
            quantity=Quantity(Decimal("100")),
            fee=Decimal("0"),
            fee_currency="USDT",
            timestamp=Timestamp(1_700_000_000_000),
        )
    )
    return ledger


async def test_acc01_delegates_all_queries_to_ledger() -> None:
    account = SimulationAccount(_ledger())
    bal = await account.get_balance()
    assert bal.total == Decimal("1000")
    pos = await account.get_position(Symbol("XRP-USDT-SWAP"))
    assert pos is not None and pos.side is PositionSide.LONG
    all_pos = await account.get_all_positions()
    assert len(all_pos) == 1
    summary = await account.get_account_summary()
    assert summary.balance.total == Decimal("1000")


async def test_acc02_holds_no_account_state() -> None:
    account = SimulationAccount(_ledger())
    await account.get_balance()
    assert not hasattr(account, "_balance")
    assert not hasattr(account, "_positions")


async def test_acc03_set_leverage_is_accept_noop() -> None:
    account = SimulationAccount(_ledger())
    await account.set_leverage(Symbol("XRP-USDT-SWAP"), 5)  # 不报错（accept-no-op）
    # 委托关系保持：set_leverage 后查询仍正常（OBS-10.4-05）
    assert (await account.get_balance()).total == Decimal("1000")
