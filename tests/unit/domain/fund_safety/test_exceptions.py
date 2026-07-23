"""资金安全异常测试 — exceptions.py。

验证 FundSafetyError 异常层次、属性、继承关系。
"""

from __future__ import annotations

from xpr.domain.fund_safety.exceptions import (
    APIAnomalyError,
    DuplicateOrderError,
    FundSafetyError,
    PositionOverflowError,
)


class TestFundSafetyError:
    """FundSafetyError 基类测试。"""

    def test_message_and_detail(self) -> None:
        err = FundSafetyError("测试错误", detail="详细信息")
        assert err.message == "测试错误"
        assert err.detail == "详细信息"

    def test_default_detail_empty(self) -> None:
        err = FundSafetyError("test")
        assert err.detail == ""

    def test_is_exception(self) -> None:
        err = FundSafetyError("test")
        assert isinstance(err, Exception)


class TestDuplicateOrderError:
    """DuplicateOrderError 测试。"""

    def test_creation(self) -> None:
        err = DuplicateOrderError("client-001")
        assert "重复下单" in err.message
        assert err.client_order_id == "client-001"

    def test_inherits_fund_safety_error(self) -> None:
        err = DuplicateOrderError("id")
        assert isinstance(err, FundSafetyError)


class TestPositionOverflowError:
    """PositionOverflowError 测试。"""

    def test_creation(self) -> None:
        err = PositionOverflowError("XRP-USDT-SWAP", "10", "50")
        assert "仓位失控" in err.message
        assert err.symbol == "XRP-USDT-SWAP"
        assert err.expected == "10"
        assert err.actual == "50"

    def test_inherits_fund_safety_error(self) -> None:
        err = PositionOverflowError("sym", "1", "2")
        assert isinstance(err, FundSafetyError)


class TestAPIAnomalyError:
    """APIAnomalyError 测试。"""

    def test_creation(self) -> None:
        err = APIAnomalyError("rate_limit_exceeded", detail="60 calls/min")
        assert "API 异常" in err.message
        assert err.anomaly_type == "rate_limit_exceeded"
        assert err.detail == "60 calls/min"

    def test_default_detail_empty(self) -> None:
        err = APIAnomalyError("unexpected_response")
        assert err.detail == ""

    def test_inherits_fund_safety_error(self) -> None:
        err = APIAnomalyError("test")
        assert isinstance(err, FundSafetyError)
