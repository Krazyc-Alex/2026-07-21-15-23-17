"""共享类型定义测试 — types.py。

验证 NewType 声明、make_symbol 构造器。
"""

from __future__ import annotations

import pytest

from xpr.domain.shared.types import (
    Interval,
    Percentage,
    Price,
    Quantity,
    Symbol,
    Timestamp,
    make_symbol,
)


class TestMakeSymbol:
    """make_symbol 构造器测试。"""

    def test_make_symbol_default_swap(self) -> None:
        # Arrange
        base = "XRP"
        quote = "USDT"

        # Act
        result = make_symbol(base, quote)

        # Assert
        assert result == "XRP-USDT-SWAP"

    def test_make_symbol_custom_instrument_type(self) -> None:
        # Arrange
        base = "BTC"
        quote = "USDT"
        instrument_type = "SPOT"

        # Act
        result = make_symbol(base, quote, instrument_type)

        # Assert
        assert result == "BTC-USDT-SPOT"

    def test_make_symbol_empty_base_raises(self) -> None:
        # Arrange & Act & Assert
        with pytest.raises(ValueError, match="base 和 quote 不能为空"):
            make_symbol("", "USDT")

    def test_make_symbol_empty_quote_raises(self) -> None:
        # Arrange & Act & Assert
        with pytest.raises(ValueError, match="base 和 quote 不能为空"):
            make_symbol("XRP", "")


class TestNewTypes:
    """NewType 声明验证。"""

    def test_symbol_is_str(self) -> None:
        # Arrange & Act
        s = Symbol("XRP-USDT-SWAP")

        # Assert
        assert isinstance(s, str)
        assert s == "XRP-USDT-SWAP"

    def test_timestamp_is_int(self) -> None:
        # Arrange & Act
        ts = Timestamp(1700000000000)

        # Assert
        assert isinstance(ts, int)
        assert ts == 1700000000000

    def test_price_is_decimal(self) -> None:
        from decimal import Decimal

        # Arrange & Act
        p = Price(Decimal("0.5234"))

        # Assert
        assert isinstance(p, Decimal)

    def test_quantity_is_decimal(self) -> None:
        from decimal import Decimal

        # Arrange & Act
        q = Quantity(Decimal("10"))

        # Assert
        assert isinstance(q, Decimal)

    def test_percentage_is_decimal(self) -> None:
        from decimal import Decimal

        # Arrange & Act
        pct = Percentage(Decimal("5.0"))

        # Assert
        assert isinstance(pct, Decimal)

    def test_interval_is_str(self) -> None:
        # Arrange & Act
        interval = Interval("15m")

        # Assert
        assert isinstance(interval, str)
        assert interval == "15m"
