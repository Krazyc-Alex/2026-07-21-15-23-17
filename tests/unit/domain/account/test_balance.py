"""账户余额测试 — balance.py。

验证 Balance 和 AccountSummary 实体属性。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.account.balance import AccountSummary, Balance
from xpr.domain.account.position import Position, PositionSide
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp


class TestBalance:
    """Balance 实体测试。"""

    def _make_balance(
        self,
        total: Decimal = Decimal("10000"),
        available: Decimal = Decimal("8000"),
        frozen: Decimal = Decimal("2000"),
    ) -> Balance:
        return Balance(
            currency="USDT",
            total=total,
            available=available,
            frozen=frozen,
            equity=total,
            timestamp=Timestamp(1700000000000),
        )

    def test_has_sufficient_balance(self) -> None:
        balance = self._make_balance(available=Decimal("100"))
        assert balance.has_sufficient_balance is True

    def test_no_sufficient_balance(self) -> None:
        balance = self._make_balance(available=Decimal("0"))
        assert balance.has_sufficient_balance is False

    def test_can_cover_margin_true(self) -> None:
        balance = self._make_balance(available=Decimal("500"))
        assert balance.can_cover_margin(Decimal("500")) is True
        assert balance.can_cover_margin(Decimal("499")) is True

    def test_can_cover_margin_false(self) -> None:
        balance = self._make_balance(available=Decimal("500"))
        assert balance.can_cover_margin(Decimal("501")) is False

    def test_utilization_rate(self) -> None:
        balance = self._make_balance(total=Decimal("10000"), frozen=Decimal("2000"))
        assert balance.utilization_rate == Decimal("0.2")

    def test_utilization_rate_zero_total(self) -> None:
        balance = self._make_balance(
            total=Decimal("0"), available=Decimal("0"), frozen=Decimal("0")
        )
        assert balance.utilization_rate == Decimal("0")


class TestAccountSummary:
    """AccountSummary 实体测试。"""

    def _make_position(self, side: PositionSide = PositionSide.LONG) -> Position:
        return Position(
            symbol=Symbol("XRP-USDT-SWAP"),
            side=side,
            size=Quantity(Decimal("10")),
            entry_price=Price(Decimal("0.5234")),
            margin=Decimal("174.47"),
            leverage=3,
            timestamp=Timestamp(1700000000000),
        )

    def test_total_equity(self) -> None:
        balance = Balance(
            currency="USDT",
            total=Decimal("10000"),
            available=Decimal("8000"),
            frozen=Decimal("2000"),
            equity=Decimal("10500"),
            timestamp=Timestamp(0),
        )
        summary = AccountSummary(balance=balance, positions=[])
        assert summary.total_equity == Decimal("10500")

    def test_has_open_positions_true(self) -> None:
        balance = Balance(
            currency="USDT",
            total=Decimal("10000"),
            available=Decimal("8000"),
            frozen=Decimal("2000"),
            timestamp=Timestamp(0),
        )
        pos = self._make_position(PositionSide.LONG)
        summary = AccountSummary(balance=balance, positions=[pos])
        assert summary.has_open_positions is True

    def test_has_open_positions_false_empty(self) -> None:
        balance = Balance(
            currency="USDT",
            total=Decimal("10000"),
            available=Decimal("8000"),
            frozen=Decimal("2000"),
            timestamp=Timestamp(0),
        )
        summary = AccountSummary(balance=balance, positions=[])
        assert summary.has_open_positions is False

    def test_has_open_positions_false_none_side(self) -> None:
        balance = Balance(
            currency="USDT",
            total=Decimal("10000"),
            available=Decimal("8000"),
            frozen=Decimal("2000"),
            timestamp=Timestamp(0),
        )
        pos = self._make_position(PositionSide.NONE)
        summary = AccountSummary(balance=balance, positions=[pos])
        assert summary.has_open_positions is False
