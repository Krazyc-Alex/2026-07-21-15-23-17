"""M12.3.2-B Fill Execution Flow 时序集成测试（ADR-023 Decision 5 / B-INVARIANT-02~07）。

验证真实成交确认管道：private WS fill → FillReceived → update_from_fill（三态）
→ 仅实际生命周期跃迁时 emit PositionOpened/PositionClosed；place_order 成功不再
乐观触发（B-INVARIANT-04/05）；partial fill 不重复 emit 生命周期事件（B-INVARIANT-07）。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.order.entities import Fill
from xpr.domain.order.value_objects import OrderSide
from xpr.domain.shared.result import Success
from xpr.domain.shared.types import (
    ExchangeOrderId,
    Price,
    Quantity,
    Timestamp,
    TradeId,
)
from xpr.use_cases.trading.events import (
    FillReceived,
    PositionClosed,
    PositionOpened,
)
from xpr.use_cases.trading.position_tracker import (
    PositionTracker,
    PositionTransitionKind,
)

from .factories import SYMBOL, build_harness, make_order, make_signal


def _make_fill(side: OrderSide, qty: str, trade_id: str = "t1") -> Fill:
    """构造合成 Fill（domain 值对象，不含 reduce_only 字段，B-INVARIANT-01）。"""
    return Fill(
        trade_id=TradeId(trade_id),
        order_id=ExchangeOrderId("ord-1"),
        symbol=SYMBOL,
        side=side,
        price=Price(Decimal("0.5")),
        quantity=Quantity(Decimal(qty)),
        fee=Decimal("0"),
        fee_currency="USDT",
        timestamp=Timestamp(1700000000000),
    )


def _emitted_events(harness) -> list:
    return [c.args[0] for c in harness.event_store.append_event.call_args_list]


def _emitted_types(harness) -> list[str]:
    return [type(c.args[0]).__name__ for c in harness.event_store.append_event.call_args_list]


async def test_process_fill_opening_first_fill_opens_position() -> None:
    """opening + 首笔 fill → opened → PositionOpened（每笔 fill 一个 FillReceived）。"""
    h = build_harness()
    await h.engine.start()
    # 模拟订单已提交（on_order_placed 设置 OPENING 生命周期）
    h.engine._position_tracker.on_order_placed(SYMBOL, reduce_only=False)
    await h.engine._process_fill(_make_fill(OrderSide.BUY, "5"), reduce_only=False)

    events = _emitted_events(h)
    fills = [e for e in events if isinstance(e, FillReceived)]
    opens = [e for e in events if isinstance(e, PositionOpened)]
    closes = [e for e in events if isinstance(e, PositionClosed)]
    assert len(fills) == 1
    assert fills[0].reduce_only is False
    assert fills[0].fill == _make_fill(OrderSide.BUY, "5")
    assert len(opens) == 1
    assert opens[0].side == "long"
    assert opens[0].symbol == SYMBOL
    assert len(closes) == 0
    assert h.position_tracker.get_state(SYMBOL).value == "open"


async def test_process_fill_opening_partial_fills_no_duplicate_open() -> None:
    """opening + 后续 partial fill → none → 不重复 PositionOpened（B-INVARIANT-07）。"""
    h = build_harness()
    await h.engine.start()
    h.engine._position_tracker.on_order_placed(SYMBOL, reduce_only=False)
    await h.engine._process_fill(_make_fill(OrderSide.BUY, "3", "t1"), reduce_only=False)
    await h.engine._process_fill(_make_fill(OrderSide.BUY, "2", "t2"), reduce_only=False)

    events = _emitted_events(h)
    fills = [e for e in events if isinstance(e, FillReceived)]
    opens = [e for e in events if isinstance(e, PositionOpened)]
    # 每笔 fill 一个 FillReceived；仅首次实际跃迁 emit 一次 PositionOpened。
    assert len(fills) == 2
    assert len(opens) == 1
    assert h.position_tracker.get_state(SYMBOL).value == "open"


async def test_process_fill_closing_fill_closes_position() -> None:
    """closing + 平仓 fill → closed → PositionClosed（B-INVARIANT-07）。"""
    h = build_harness()
    await h.engine.start()
    h.engine._position_tracker.on_order_placed(SYMBOL, reduce_only=True)
    await h.engine._process_fill(_make_fill(OrderSide.SELL, "5"), reduce_only=True)

    events = _emitted_events(h)
    fills = [e for e in events if isinstance(e, FillReceived)]
    closes = [e for e in events if isinstance(e, PositionClosed)]
    opens = [e for e in events if isinstance(e, PositionOpened)]
    assert len(fills) == 1
    assert fills[0].reduce_only is True
    assert len(closes) == 1
    assert closes[0].symbol == SYMBOL
    assert len(opens) == 0
    assert h.position_tracker.get_state(SYMBOL).value == "flat"


async def test_update_from_fill_transition_kinds() -> None:
    """update_from_fill 三态返回契约（opened/closed/none，非退化 bool，B-INVARIANT-07）。"""
    pt = PositionTracker()
    pt.on_order_placed(SYMBOL, reduce_only=False)
    t1 = pt.update_from_fill(_make_fill(OrderSide.BUY, "5"), reduce_only=False)
    assert t1.kind is PositionTransitionKind.OPENED
    # 已 OPEN 的后续 partial fill：无生命周期跃迁 → none
    t2 = pt.update_from_fill(_make_fill(OrderSide.BUY, "2", "t2"), reduce_only=False)
    assert t2.kind is PositionTransitionKind.NONE
    # 平仓 fill：OPEN → FLAT → closed
    pt.on_order_placed(SYMBOL, reduce_only=True)
    t3 = pt.update_from_fill(_make_fill(OrderSide.SELL, "5", "t3"), reduce_only=True)
    assert t3.kind is PositionTransitionKind.CLOSED


async def test_place_order_success_no_fill_no_position_event() -> None:
    """place_order 成功但无真实 fill：不得 emit PositionOpened/Closed/FillReceived。"""
    h = build_harness()
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())
    types = _emitted_types(h)
    assert "OrderPlaced" in types
    assert "FillReceived" not in types
    assert "PositionOpened" not in types
    assert "PositionClosed" not in types
