"""订单簿值对象测试 — orderbook.py。

验证 OrderBook 深度数据属性。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.market.orderbook import OrderBook, OrderBookLevel
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp


class TestOrderBook:
    """OrderBook 值对象测试。"""

    def _make_orderbook(self) -> OrderBook:
        bids = [
            OrderBookLevel(price=Price(Decimal("0.5230")), quantity=Quantity(Decimal("100"))),
            OrderBookLevel(price=Price(Decimal("0.5229")), quantity=Quantity(Decimal("200"))),
        ]
        asks = [
            OrderBookLevel(price=Price(Decimal("0.5234")), quantity=Quantity(Decimal("80"))),
            OrderBookLevel(price=Price(Decimal("0.5235")), quantity=Quantity(Decimal("120"))),
        ]
        return OrderBook(
            symbol=Symbol("XRP-USDT-SWAP"),
            bids=bids,
            asks=asks,
            timestamp=Timestamp(1700000000000),
        )

    def test_best_bid(self) -> None:
        ob = self._make_orderbook()
        assert ob.best_bid is not None
        assert ob.best_bid.price == Decimal("0.5230")

    def test_best_ask(self) -> None:
        ob = self._make_orderbook()
        assert ob.best_ask is not None
        assert ob.best_ask.price == Decimal("0.5234")

    def test_spread(self) -> None:
        ob = self._make_orderbook()
        assert ob.spread == Decimal("0.0004")

    def test_mid_price(self) -> None:
        ob = self._make_orderbook()
        assert ob.mid_price == Decimal("0.5232")

    def test_cumulative_bid_volume(self) -> None:
        ob = self._make_orderbook()
        assert ob.cumulative_bid_volume(10) == Decimal("300")

    def test_cumulative_ask_volume(self) -> None:
        ob = self._make_orderbook()
        assert ob.cumulative_ask_volume(10) == Decimal("200")

    def test_bid_ask_volume_ratio(self) -> None:
        ob = self._make_orderbook()
        # 300 / 200 = 1.5
        assert ob.bid_ask_volume_ratio == Decimal("1.5")

    def test_empty_bids_spread_zero(self) -> None:
        ob = OrderBook(
            symbol=Symbol("XRP-USDT-SWAP"),
            bids=[],
            asks=[],
            timestamp=Timestamp(0),
        )
        assert ob.spread == Decimal("0")
        assert ob.mid_price == Decimal("0")
        assert ob.best_bid is None
        assert ob.best_ask is None

    def test_bid_ask_volume_ratio_zero_ask(self) -> None:
        ob = OrderBook(
            symbol=Symbol("XRP-USDT-SWAP"),
            bids=[OrderBookLevel(price=Price(Decimal("0.5")), quantity=Quantity(Decimal("100")))],
            asks=[],
            timestamp=Timestamp(0),
        )
        assert ob.bid_ask_volume_ratio == Decimal("0")

    def test_is_frozen(self) -> None:
        ob = self._make_orderbook()
        try:
            ob.bids = []  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass
