"""订单异常测试 — exceptions.py。

验证 OrderError 异常层次、属性、继承关系。
"""

from __future__ import annotations

from xpr.domain.order.exceptions import (
    InvalidOrderRequestError,
    OrderError,
    OrderRejectedError,
    OrderStateTransitionError,
    OrderTimeoutError,
)


class TestOrderError:
    """OrderError 基类测试。"""

    def test_message_and_detail(self) -> None:
        err = OrderError("测试错误", detail="详细信息")
        assert err.message == "测试错误"
        assert err.detail == "详细信息"

    def test_default_detail_empty(self) -> None:
        err = OrderError("test")
        assert err.detail == ""

    def test_is_exception(self) -> None:
        err = OrderError("test")
        assert isinstance(err, Exception)


class TestInvalidOrderRequestError:
    """InvalidOrderRequestError 测试。"""

    def test_creation(self) -> None:
        err = InvalidOrderRequestError("数量必须为正")
        assert "下单请求参数无效" in err.message
        assert err.reason == "数量必须为正"

    def test_inherits_order_error(self) -> None:
        err = InvalidOrderRequestError("test")
        assert isinstance(err, OrderError)


class TestOrderStateTransitionError:
    """OrderStateTransitionError 测试。"""

    def test_creation(self) -> None:
        err = OrderStateTransitionError("filled", "submitted")
        assert "非法状态转换" in err.message
        assert err.from_status == "filled"
        assert err.to_status == "submitted"

    def test_inherits_order_error(self) -> None:
        err = OrderStateTransitionError("a", "b")
        assert isinstance(err, OrderError)


class TestOrderRejectedError:
    """OrderRejectedError 测试。"""

    def test_creation(self) -> None:
        err = OrderRejectedError("client-001", "余额不足")
        assert "订单被拒绝" in err.message
        assert err.client_order_id == "client-001"
        assert err.reject_reason == "余额不足"

    def test_inherits_order_error(self) -> None:
        err = OrderRejectedError("id", "reason")
        assert isinstance(err, OrderError)


class TestOrderTimeoutError:
    """OrderTimeoutError 测试。"""

    def test_creation(self) -> None:
        err = OrderTimeoutError("client-001", 5000)
        assert "订单超时" in err.message
        assert err.client_order_id == "client-001"
        assert err.timeout_ms == 5000

    def test_inherits_order_error(self) -> None:
        err = OrderTimeoutError("id", 1000)
        assert isinstance(err, OrderError)
