"""K 线值对象测试 — candle.py。

验证 CandleInterval 枚举、Candle 值对象属性。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.market.exceptions import InvalidCandleError, InvalidIntervalError
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp


class TestCandleInterval:
    """CandleInterval 枚举测试。"""

    def test_m15_value(self) -> None:
        assert CandleInterval.M15.value == "15m"

    def test_h1_value(self) -> None:
        assert CandleInterval.H1.value == "1H"

    def test_milliseconds_m15(self) -> None:
        assert CandleInterval.M15.milliseconds == 900_000

    def test_milliseconds_h1(self) -> None:
        assert CandleInterval.H1.milliseconds == 3_600_000

    def test_from_string_valid(self) -> None:
        assert CandleInterval.from_string("15m") == CandleInterval.M15
        assert CandleInterval.from_string("1H") == CandleInterval.H1

    def test_from_string_invalid(self) -> None:
        with pytest.raises(InvalidIntervalError, match="不支持的 K 线周期"):
            CandleInterval.from_string("2m")

    def test_from_string_invalid_carries_interval(self) -> None:
        with pytest.raises(InvalidIntervalError) as exc_info:
            CandleInterval.from_string("2m")
        assert exc_info.value.interval == "2m"


class TestCandle:
    """Candle 值对象测试。"""

    def _make_candle(
        self,
        open_price: Decimal = Decimal("0.5200"),
        close_price: Decimal = Decimal("0.5300"),
        high_price: Decimal = Decimal("0.5350"),
        low_price: Decimal = Decimal("0.5150"),
    ) -> Candle:
        return Candle(
            symbol=Symbol("XRP-USDT-SWAP"),
            interval=CandleInterval.M15,
            open_time=Timestamp(1700000000000),
            close_time=Timestamp(1700000900000),
            open_price=Price(open_price),
            high_price=Price(high_price),
            low_price=Price(low_price),
            close_price=Price(close_price),
            volume=Quantity(Decimal("1000")),
            volume_quote=Decimal("523.4"),
        )

    def test_body_size(self) -> None:
        candle = self._make_candle(open_price=Decimal("0.52"), close_price=Decimal("0.53"))
        assert candle.body_size == Decimal("0.01")

    def test_range_size(self) -> None:
        candle = self._make_candle(high_price=Decimal("0.535"), low_price=Decimal("0.515"))
        assert candle.range_size == Decimal("0.020")

    def test_is_bullish(self) -> None:
        candle = self._make_candle(open_price=Decimal("0.52"), close_price=Decimal("0.53"))
        assert candle.is_bullish is True

    def test_is_bearish(self) -> None:
        candle = self._make_candle(open_price=Decimal("0.53"), close_price=Decimal("0.52"))
        assert candle.is_bearish is True

    def test_upper_shadow(self) -> None:
        candle = self._make_candle(
            open_price=Decimal("0.52"),
            close_price=Decimal("0.53"),
            high_price=Decimal("0.535"),
        )
        assert candle.upper_shadow == Decimal("0.005")

    def test_lower_shadow(self) -> None:
        candle = self._make_candle(
            open_price=Decimal("0.52"),
            close_price=Decimal("0.53"),
            low_price=Decimal("0.515"),
        )
        assert candle.lower_shadow == Decimal("0.005")

    def test_to_interval_string(self) -> None:
        candle = self._make_candle()
        assert candle.to_interval_string() == "15m"

    def test_is_frozen(self) -> None:
        candle = self._make_candle()
        try:
            candle.volume = Quantity(Decimal("999"))  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass


class TestCandleInvariants:
    """Candle 不变量校验测试（M-2）。"""

    def _build(
        self,
        *,
        open_price: str = "0.52",
        high_price: str = "0.535",
        low_price: str = "0.515",
        close_price: str = "0.53",
        open_time: int = 1700000000000,
        close_time: int = 1700000900000,
        volume: str = "1000",
        volume_quote: str = "523.4",
    ) -> Candle:
        return Candle(
            symbol=Symbol("XRP-USDT-SWAP"),
            interval=CandleInterval.M15,
            open_time=Timestamp(open_time),
            close_time=Timestamp(close_time),
            open_price=Price(Decimal(open_price)),
            high_price=Price(Decimal(high_price)),
            low_price=Price(Decimal(low_price)),
            close_price=Price(Decimal(close_price)),
            volume=Quantity(Decimal(volume)),
            volume_quote=Decimal(volume_quote),
        )

    def test_valid_candle_ok(self) -> None:
        # 合法 K 线不抛异常
        self._build()

    def test_high_below_low_rejected(self) -> None:
        with pytest.raises(InvalidCandleError, match="high < low"):
            self._build(
                high_price="0.51", low_price="0.52", open_price="0.515", close_price="0.515"
            )

    def test_high_below_body_rejected(self) -> None:
        with pytest.raises(InvalidCandleError, match=r"high < max\(open, close\)"):
            self._build(open_price="0.52", close_price="0.54", high_price="0.53")

    def test_low_above_body_rejected(self) -> None:
        with pytest.raises(InvalidCandleError, match=r"low > min\(open, close\)"):
            self._build(open_price="0.52", close_price="0.53", low_price="0.525")

    def test_close_time_not_after_open_time_rejected(self) -> None:
        with pytest.raises(InvalidCandleError, match="close_time <= open_time"):
            self._build(open_time=1700000900000, close_time=1700000000000)

    def test_negative_volume_rejected(self) -> None:
        with pytest.raises(InvalidCandleError, match="volume < 0"):
            self._build(volume="-1")

    def test_negative_volume_quote_rejected(self) -> None:
        with pytest.raises(InvalidCandleError, match="volume_quote < 0"):
            self._build(volume_quote="-1")
