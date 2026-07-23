"""Tick 值对象测试 — tick.py。

验证 Tick 快照属性：spread、mid_price、spread_ratio。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.market.tick import Tick
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp


class TestTick:
    """Tick 值对象测试。"""

    def _make_tick(
        self,
        bid: Decimal = Decimal("0.5230"),
        ask: Decimal = Decimal("0.5234"),
    ) -> Tick:
        return Tick(
            symbol=Symbol("XRP-USDT-SWAP"),
            last_price=Price(Decimal("0.5232")),
            last_quantity=Quantity(Decimal("10")),
            bid_price=Price(bid),
            ask_price=Price(ask),
            bid_quantity=Quantity(Decimal("100")),
            ask_quantity=Quantity(Decimal("80")),
            timestamp=Timestamp(1700000000000),
        )

    def test_spread(self) -> None:
        tick = self._make_tick()
        assert tick.spread == Decimal("0.0004")

    def test_mid_price(self) -> None:
        tick = self._make_tick(bid=Decimal("0.5230"), ask=Decimal("0.5234"))
        assert tick.mid_price == Decimal("0.5232")

    def test_spread_ratio(self) -> None:
        tick = self._make_tick(bid=Decimal("0.5230"), ask=Decimal("0.5234"))
        # spread_ratio = 0.0004 / 0.5232
        ratio = tick.spread_ratio
        assert ratio > Decimal("0")
        assert ratio < Decimal("0.001")

    def test_spread_ratio_zero_mid(self) -> None:
        tick = self._make_tick(bid=Decimal("0"), ask=Decimal("0"))
        assert tick.spread_ratio == Decimal("0")

    def test_is_frozen(self) -> None:
        tick = self._make_tick()
        try:
            tick.last_price = Price(Decimal("1"))  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass
