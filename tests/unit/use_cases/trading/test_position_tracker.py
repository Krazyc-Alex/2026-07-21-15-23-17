"""PositionTracker 单元测试（M8, S3）。

覆盖持仓生命周期状态机与基于 AccountPort 真相源的投影对账（C2）。
"""

from __future__ import annotations

from xpr.domain.shared.types import Symbol
from xpr.use_cases.trading.position_tracker import PositionLifecycle, PositionTracker

from .factories import SYMBOL, make_position


def test_default_state_is_flat_and_no_projection() -> None:
    pt = PositionTracker()
    assert pt.get_state(SYMBOL) == PositionLifecycle.FLAT
    assert pt.get_projection(SYMBOL) is None


def test_open_lifecycle() -> None:
    pt = PositionTracker()
    pt.on_order_placed(SYMBOL, reduce_only=False)
    assert pt.get_state(SYMBOL) == PositionLifecycle.OPENING
    pt.on_fill_confirmed(SYMBOL, reduce_only=False)
    assert pt.get_state(SYMBOL) == PositionLifecycle.OPEN


def test_close_lifecycle() -> None:
    pt = PositionTracker()
    pt.on_order_placed(SYMBOL, reduce_only=True)
    assert pt.get_state(SYMBOL) == PositionLifecycle.CLOSING
    pt.on_fill_confirmed(SYMBOL, reduce_only=True)
    assert pt.get_state(SYMBOL) == PositionLifecycle.FLAT


def test_reconcile_position_open() -> None:
    pt = PositionTracker()
    pos = make_position(open_=True)
    pt.reconcile_position(SYMBOL, pos)
    assert pt.get_state(SYMBOL) == PositionLifecycle.OPEN
    assert pt.get_projection(SYMBOL) is pos


def test_reconcile_position_none_becomes_flat() -> None:
    pt = PositionTracker()
    pt.reconcile_position(SYMBOL, None)
    assert pt.get_state(SYMBOL) == PositionLifecycle.FLAT
    assert pt.get_projection(SYMBOL) is None


def test_reconcile_position_closed_size_zero() -> None:
    pt = PositionTracker()
    closed = make_position(open_=False)  # size 0, side NONE
    pt.reconcile_position(SYMBOL, closed)
    assert pt.get_state(SYMBOL) == PositionLifecycle.FLAT
    assert pt.get_projection(SYMBOL) is None


def test_reconcile_clears_unseen_positions() -> None:
    pt = PositionTracker()
    other = Symbol("BTC-USDT-SWAP")
    pt.reconcile([make_position(open_=True), make_position(symbol=other, open_=True)])
    assert pt.get_state(SYMBOL) == PositionLifecycle.OPEN
    assert pt.get_state(other) == PositionLifecycle.OPEN

    # 真相源仅剩 SYMBOL：other 应被清为 FLAT
    pt.reconcile([make_position(open_=True)])
    assert pt.get_state(SYMBOL) == PositionLifecycle.OPEN
    assert pt.get_state(other) == PositionLifecycle.FLAT
    assert pt.get_projection(other) is None
