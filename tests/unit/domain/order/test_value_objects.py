"""订单值对象测试 — value_objects.py（P0-006 验收）。

验证 OrderRequest 永续合约字段、枚举属性、validate 方法。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from xpr.domain.account.position import PositionSide
from xpr.domain.order.exceptions import InvalidOrderRequestError
from xpr.domain.order.value_objects import (
    MarginMode,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    TradeMode,
)
from xpr.domain.shared.types import ClientOrderId, Price, Quantity, Symbol


class TestOrderSide:
    """OrderSide 枚举测试。"""

    def test_buy_is_buy(self) -> None:
        assert OrderSide.BUY.is_buy is True

    def test_sell_is_sell(self) -> None:
        assert OrderSide.SELL.is_sell is True

    def test_opposite(self) -> None:
        assert OrderSide.BUY.opposite == OrderSide.SELL
        assert OrderSide.SELL.opposite == OrderSide.BUY


class TestOrderType:
    """OrderType 枚举测试。"""

    def test_limit_requires_price(self) -> None:
        assert OrderType.LIMIT.requires_price is True

    def test_market_not_requires_price(self) -> None:
        assert OrderType.MARKET.requires_price is False

    def test_market_is_market(self) -> None:
        assert OrderType.MARKET.is_market is True

    def test_limit_not_market(self) -> None:
        assert OrderType.LIMIT.is_market is False


class TestOrderStatus:
    """OrderStatus 枚举测试。"""

    def test_filled_is_terminal(self) -> None:
        assert OrderStatus.FILLED.is_terminal is True

    def test_cancelled_is_terminal(self) -> None:
        assert OrderStatus.CANCELLED.is_terminal is True

    def test_rejected_is_terminal(self) -> None:
        assert OrderStatus.REJECTED.is_terminal is True

    def test_expired_is_terminal(self) -> None:
        assert OrderStatus.EXPIRED.is_terminal is True

    def test_pending_not_terminal(self) -> None:
        assert OrderStatus.PENDING.is_terminal is False

    def test_submitted_is_active(self) -> None:
        assert OrderStatus.SUBMITTED.is_active is True

    def test_partially_filled_is_active(self) -> None:
        assert OrderStatus.PARTIALLY_FILLED.is_active is True

    def test_filled_is_filled(self) -> None:
        assert OrderStatus.FILLED.is_filled is True

    def test_cancelled_is_cancelled(self) -> None:
        assert OrderStatus.CANCELLED.is_cancelled is True


class TestMarginMode:
    """MarginMode 枚举测试。"""

    def test_cross_value(self) -> None:
        assert MarginMode.CROSS.value == "cross"

    def test_isolated_value(self) -> None:
        assert MarginMode.ISOLATED.value == "isolated"


class TestTradeMode:
    """TradeMode 枚举测试。"""

    def test_from_margin_mode_cross(self) -> None:
        assert TradeMode.from_margin_mode(MarginMode.CROSS) == TradeMode.CROSS

    def test_from_margin_mode_isolated(self) -> None:
        assert TradeMode.from_margin_mode(MarginMode.ISOLATED) == TradeMode.ISOLATED


class TestOrderRequest:
    """OrderRequest 值对象测试（P0-006 验收）。"""

    def _make_request(self, **overrides: object) -> OrderRequest:
        defaults: dict[str, object] = {
            "symbol": Symbol("XRP-USDT-SWAP"),
            "side": OrderSide.BUY,
            "order_type": OrderType.LIMIT,
            "size": Quantity(Decimal("10")),
            "price": Price(Decimal("0.5234")),
        }
        defaults.update(overrides)
        return OrderRequest(**defaults)  # type: ignore[arg-type]

    def test_order_request_has_leverage_field(self) -> None:
        # P0-006: leverage 字段存在
        req = self._make_request(leverage=5)
        assert req.leverage == 5

    def test_order_request_has_margin_mode_field(self) -> None:
        # P0-006: margin_mode 字段存在
        req = self._make_request(margin_mode=MarginMode.ISOLATED)
        assert req.margin_mode == MarginMode.ISOLATED

    def test_order_request_has_td_mode_field(self) -> None:
        # P0-006: td_mode 字段存在
        req = self._make_request(td_mode=TradeMode.ISOLATED)
        assert req.td_mode == TradeMode.ISOLATED

    def test_order_request_has_position_side_field(self) -> None:
        # P0-006: position_side 字段存在
        req = self._make_request()
        assert req.position_side == PositionSide.NET

    def test_order_request_default_leverage(self) -> None:
        req = self._make_request()
        assert req.leverage == 1

    def test_order_request_default_margin_mode(self) -> None:
        req = self._make_request()
        assert req.margin_mode == MarginMode.CROSS

    def test_order_request_is_frozen(self) -> None:
        req = self._make_request()
        try:
            req.leverage = 10  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass

    def test_validate_passes_valid_request(self) -> None:
        req = self._make_request()
        req.validate()  # 不抛异常

    def test_validate_fails_zero_size(self) -> None:
        req = self._make_request(size=Quantity(Decimal("0")))
        with pytest.raises(InvalidOrderRequestError, match="下单数量必须为正数"):
            req.validate()

    def test_validate_fails_negative_size(self) -> None:
        req = self._make_request(size=Quantity(Decimal("-1")))
        with pytest.raises(InvalidOrderRequestError, match="下单数量必须为正数"):
            req.validate()

    def test_validate_fails_leverage_too_high(self) -> None:
        req = self._make_request(leverage=101)
        with pytest.raises(InvalidOrderRequestError, match="杠杆倍数"):
            req.validate()

    def test_validate_fails_leverage_too_low(self) -> None:
        req = self._make_request(leverage=0)
        with pytest.raises(InvalidOrderRequestError, match="杠杆倍数"):
            req.validate()

    def test_validate_fails_limit_without_price(self) -> None:
        req = self._make_request(price=None)
        with pytest.raises(InvalidOrderRequestError, match="必须指定价格"):
            req.validate()

    def test_validate_fails_market_with_price(self) -> None:
        req = self._make_request(order_type=OrderType.MARKET, price=None)
        req.validate()  # market without price is valid

    def test_validate_fails_market_with_price_set(self) -> None:
        req = self._make_request(order_type=OrderType.MARKET, price=Price(Decimal("0.5")))
        with pytest.raises(InvalidOrderRequestError, match="市价单不应指定价格"):
            req.validate()

    def test_is_open_order(self) -> None:
        req = self._make_request(reduce_only=False)
        assert req.is_open_order is True
        assert req.is_close_order is False

    def test_is_close_order(self) -> None:
        req = self._make_request(reduce_only=True)
        assert req.is_close_order is True
        assert req.is_open_order is False

    def test_order_request_with_client_order_id(self) -> None:
        req = self._make_request(client_order_id=ClientOrderId("test-001"))
        assert req.client_order_id == "test-001"
