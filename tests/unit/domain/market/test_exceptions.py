"""行情异常测试 — exceptions.py。

验证 MarketDataError 异常层次、属性、继承关系。
"""

from __future__ import annotations

from xpr.domain.market.exceptions import (
    CandleFormatError,
    InvalidCandleError,
    InvalidIntervalError,
    MarketDataError,
    MarketDataTimeoutError,
)


class TestMarketDataError:
    """MarketDataError 基类测试。"""

    def test_message_and_detail(self) -> None:
        err = MarketDataError("测试错误", detail="详细信息")
        assert err.message == "测试错误"
        assert err.detail == "详细信息"

    def test_default_detail_empty(self) -> None:
        err = MarketDataError("test")
        assert err.detail == ""

    def test_is_exception(self) -> None:
        err = MarketDataError("test")
        assert isinstance(err, Exception)


class TestCandleFormatError:
    """CandleFormatError 测试。"""

    def test_creation(self) -> None:
        err = CandleFormatError("bad,data,here")
        assert "K 线数据格式错误" in err.message
        assert err.raw_data == "bad,data,here"

    def test_inherits_market_data_error(self) -> None:
        err = CandleFormatError("data")
        assert isinstance(err, MarketDataError)


class TestInvalidCandleError:
    """InvalidCandleError 测试（M-2）。"""

    def test_creation(self) -> None:
        err = InvalidCandleError("high < low", detail="high=1, low=2")
        assert "K 线不变量违背" in err.message
        assert err.reason == "high < low"
        assert err.detail == "high=1, low=2"

    def test_default_detail_empty(self) -> None:
        err = InvalidCandleError("volume < 0")
        assert err.detail == ""

    def test_inherits_market_data_error(self) -> None:
        err = InvalidCandleError("bad")
        assert isinstance(err, MarketDataError)


class TestInvalidIntervalError:
    """InvalidIntervalError 测试。"""

    def test_creation(self) -> None:
        err = InvalidIntervalError("2m")
        assert "不支持的 K 线周期" in err.message
        assert err.interval == "2m"

    def test_inherits_market_data_error(self) -> None:
        err = InvalidIntervalError("3m")
        assert isinstance(err, MarketDataError)


class TestMarketDataTimeoutError:
    """MarketDataTimeoutError 测试。"""

    def test_creation(self) -> None:
        err = MarketDataTimeoutError("fetch_candles", 5000)
        assert "行情数据超时" in err.message
        assert err.operation == "fetch_candles"
        assert err.timeout_ms == 5000

    def test_inherits_market_data_error(self) -> None:
        err = MarketDataTimeoutError("op", 1000)
        assert isinstance(err, MarketDataError)
