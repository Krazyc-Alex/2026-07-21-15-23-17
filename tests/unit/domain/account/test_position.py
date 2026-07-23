"""仓位与方向测试 — position.py（P0-007 验收）。

验证 PositionSide 枚举映射 OKX、Position 实体属性。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.account.position import Position, PositionSide
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp


class TestPositionSide:
    """PositionSide 枚举测试（P0-007 验收）。"""

    def test_long_value(self) -> None:
        assert PositionSide.LONG.value == "long"

    def test_short_value(self) -> None:
        assert PositionSide.SHORT.value == "short"

    def test_net_value(self) -> None:
        assert PositionSide.NET.value == "net"

    def test_none_value(self) -> None:
        assert PositionSide.NONE.value == "none"

    def test_four_sides_exist(self) -> None:
        assert len(list(PositionSide)) == 4

    def test_is_long(self) -> None:
        assert PositionSide.LONG.is_long is True
        assert PositionSide.SHORT.is_long is False

    def test_is_short(self) -> None:
        assert PositionSide.SHORT.is_short is True
        assert PositionSide.LONG.is_short is False

    def test_has_position_long(self) -> None:
        assert PositionSide.LONG.has_position is True

    def test_has_position_short(self) -> None:
        assert PositionSide.SHORT.has_position is True

    def test_has_position_net_false(self) -> None:
        assert PositionSide.NET.has_position is False

    def test_has_position_none_false(self) -> None:
        assert PositionSide.NONE.has_position is False


class TestPosition:
    """Position 实体测试。"""

    def _make_position(
        self,
        side: PositionSide = PositionSide.LONG,
        size: Decimal = Decimal("10"),
        entry_price: Decimal = Decimal("0.5234"),
        margin: Decimal = Decimal("174.47"),
        leverage: int = 3,
    ) -> Position:
        return Position(
            symbol=Symbol("XRP-USDT-SWAP"),
            side=side,
            size=Quantity(size),
            entry_price=Price(entry_price),
            margin=margin,
            leverage=leverage,
            timestamp=Timestamp(1700000000000),
        )

    def test_is_open_long_with_size(self) -> None:
        pos = self._make_position(side=PositionSide.LONG, size=Decimal("10"))
        assert pos.is_open is True

    def test_is_open_zero_size(self) -> None:
        pos = self._make_position(side=PositionSide.LONG, size=Decimal("0"))
        assert pos.is_open is False

    def test_is_open_none_side(self) -> None:
        pos = self._make_position(side=PositionSide.NONE)
        assert pos.is_open is False

    def test_is_long(self) -> None:
        pos = self._make_position(side=PositionSide.LONG)
        assert pos.is_long is True
        assert pos.is_short is False

    def test_is_short(self) -> None:
        pos = self._make_position(side=PositionSide.SHORT)
        assert pos.is_short is True
        assert pos.is_long is False

    def test_notional_value(self) -> None:
        pos = self._make_position(size=Decimal("10"), entry_price=Decimal("0.5234"))
        # notional = size * contract_value(100) * entry_price
        # = 10 * 100 * 0.5234 = 523.4
        assert pos.notional_value == Decimal("523.4")

    def test_notional_value_zero_size(self) -> None:
        pos = self._make_position(size=Decimal("0"))
        assert pos.notional_value == Decimal("0")

    def test_margin_ratio(self) -> None:
        pos = self._make_position(margin=Decimal("174.47"))
        # margin_ratio = margin / notional
        # = 174.47 / 523.4 = 0.3333...
        ratio = pos.margin_ratio
        assert ratio > Decimal("0.33")
        assert ratio < Decimal("0.34")

    def test_margin_ratio_zero_notional(self) -> None:
        pos = self._make_position(size=Decimal("0"))
        assert pos.margin_ratio == Decimal("0")

    def test_default_unrealized_pnl_zero(self) -> None:
        pos = self._make_position()
        assert pos.unrealized_pnl == Decimal("0")

    def test_default_liquidation_price_none(self) -> None:
        pos = self._make_position()
        assert pos.liquidation_price is None
