"""OKX DTO 映射层测试（MAP-001 / OKX-062 / OKX-182，AC4）。

覆盖每个 OKX 响应字段的映射与边界条件：
- 订单请求 / 响应双向映射
- 订单状态机映射（含异常 state）
- K 线映射（含 confirm=0 过滤、周期收敛、OHLC 不变量）
- Tick / OrderBook 映射
- 余额一致性
- 仓位方向由 pos 正负推导（Issue 01）、posSide 模式不参与方向（M-8）
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from xpr.adapters.okx.dto import (
    domain_order_to_okx_request,
    okx_balance_to_domain,
    okx_candle_channel_to_interval,
    okx_candle_to_domain,
    okx_order_to_domain,
    okx_orderbook_to_domain,
    okx_position_to_domain,
    okx_state_to_status,
    okx_tick_to_domain,
    okx_ws_fill_to_domain,
)
from xpr.adapters.okx.errors import OKXInvalidResponseError
from xpr.domain.market.candle import CandleInterval
from xpr.domain.order.value_objects import (
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    TradeMode,
)
from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import (
    ClientOrderId,
    ExchangeOrderId,
    Price,
    Quantity,
    Symbol,
    Timestamp,
    TradeId,
)


@pytest.mark.unit
class TestDomainOrderToOkxRequest:
    """下单请求 → OKX body（MAP-001 §2.1）。"""

    def _request(
        self, *, reduce_only: bool = False, client_order_id: ClientOrderId | None = None
    ) -> OrderRequest:
        resolved_cl = client_order_id if client_order_id is not None else ClientOrderId("xpr-001")
        return OrderRequest(
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            size=Quantity(Decimal("10")),
            price=Price(Decimal("0.5")),
            leverage=3,
            reduce_only=reduce_only,
            client_order_id=resolved_cl,
            td_mode=TradeMode.CROSS,
        )

    def test_all_fields_mapped(self) -> None:
        body = domain_order_to_okx_request(self._request())
        assert body["instId"] == "XRP-USDT-SWAP"
        assert body["tdMode"] == "cross"
        assert body["posSide"] == "net"
        assert body["side"] == "buy"
        assert body["ordType"] == "limit"
        assert body["sz"] == "10"
        assert body["clOrdId"] == "xpr-001"
        assert body["lever"] == "3"
        assert body["reduceOnly"] == "false"
        assert body["px"] == "0.5"

    def test_market_order_omits_px(self) -> None:
        req = OrderRequest(
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            size=Quantity(Decimal("10")),
            price=None,
            leverage=3,
            client_order_id=ClientOrderId("xpr-001"),
            td_mode=TradeMode.CROSS,
        )
        body = domain_order_to_okx_request(req)
        assert "px" not in body
        assert body["ordType"] == "market"

    def test_reduce_only_true(self) -> None:
        req = self._request(reduce_only=True)
        assert domain_order_to_okx_request(req)["reduceOnly"] == "true"

    def test_missing_client_order_id_generated(self) -> None:
        body = domain_order_to_okx_request(self._request(client_order_id=None))
        assert body["clOrdId"]  # 非空 UUID 幂等键
        assert len(body["clOrdId"]) > 0


@pytest.mark.unit
class TestOkxStateToStatus:
    """订单状态映射（MAP-001 §2.3）。"""

    @pytest.mark.parametrize(
        ("state", "expected"),
        [
            ("live", OrderStatus.SUBMITTED),
            ("partially_filled", OrderStatus.PARTIALLY_FILLED),
            ("filled", OrderStatus.FILLED),
            ("canceled", OrderStatus.CANCELLED),
            ("mmp_canceled", OrderStatus.CANCELLED),
            ("rejected", OrderStatus.REJECTED),
            ("expired", OrderStatus.EXPIRED),
        ],
    )
    def test_known_states(self, state: str, expected: OrderStatus) -> None:
        assert okx_state_to_status(state) is expected

    def test_unknown_state_raises(self) -> None:
        with pytest.raises(OKXInvalidResponseError):
            okx_state_to_status("bogus")


@pytest.mark.unit
class TestOkxWsFillToDomain:
    """OKX ``fills`` 私有频道推送 → Fill（M12.3.2-A / ADR-023）。"""

    def _okx_fill(self) -> dict[str, str]:
        return {
            "tradeId": "t-1001",
            "ordId": "ord-555",
            "instId": "XRP-USDT-SWAP",
            "side": "buy",
            "fillPx": "0.5120",
            "fillSz": "5",
            "fee": "-0.00256",
            "feeCcy": "USDT",
            "ts": "1700000001000",
        }

    def test_full_mapping(self) -> None:
        fill = okx_ws_fill_to_domain(self._okx_fill())
        assert fill.trade_id == TradeId("t-1001")
        assert fill.order_id == ExchangeOrderId("ord-555")
        assert fill.symbol == Symbol("XRP-USDT-SWAP")
        assert fill.side is OrderSide.BUY
        assert fill.price == Price(Decimal("0.5120"))
        assert fill.quantity == Quantity(Decimal("5"))
        assert fill.fee == Decimal("-0.00256")
        assert fill.fee_currency == "USDT"
        assert fill.timestamp == Timestamp(1700000001000)

    def test_sell_mapping(self) -> None:
        data = self._okx_fill()
        data["side"] = "sell"
        fill = okx_ws_fill_to_domain(data)
        assert fill.side is OrderSide.SELL

    def test_missing_required_field_raises(self) -> None:
        data = self._okx_fill()
        del data["ordId"]
        with pytest.raises(OKXInvalidResponseError):
            okx_ws_fill_to_domain(data)

    def test_unknown_side_raises(self) -> None:
        data = self._okx_fill()
        data["side"] = "lateral"
        with pytest.raises(OKXInvalidResponseError):
            okx_ws_fill_to_domain(data)


@pytest.mark.unit
class TestOkxOrderToDomain:
    """OKX 订单响应 → Order（MAP-001 §2.2）。"""

    def _okx_order(self) -> dict[str, str]:
        return {
            "clOrdId": "xpr-001",
            "ordId": "12345",
            "instId": "XRP-USDT-SWAP",
            "side": "buy",
            "ordType": "limit",
            "sz": "10",
            "px": "0.5000",
            "state": "live",
            "avgPx": "",
            "accFillSz": "0",
            "lever": "3",
            "reduceOnly": "false",
            "uTime": "1600000000000",
            "cTime": "1600000000000",
        }

    def test_full_mapping(self) -> None:
        order = okx_order_to_domain(self._okx_order())
        assert order.client_order_id == ClientOrderId("xpr-001")
        assert order.exchange_order_id is not None
        assert str(order.exchange_order_id) == "12345"
        assert order.side is OrderSide.BUY
        assert order.order_type is OrderType.LIMIT
        assert order.size == Quantity(Decimal("10"))
        assert order.price == Price(Decimal("0.5000"))
        assert order.status is OrderStatus.SUBMITTED
        assert order.filled_size == Quantity(Decimal("0"))
        assert order.average_price is None
        assert order.leverage == 3
        assert order.reduce_only is False

    def test_sell_and_market_and_partial(self) -> None:
        data = self._okx_order()
        data["side"] = "sell"
        data["ordType"] = "market"
        data["state"] = "partially_filled"
        data["avgPx"] = "0.51"
        data["accFillSz"] = "4"
        order = okx_order_to_domain(data)
        assert order.side is OrderSide.SELL
        assert order.order_type is OrderType.MARKET
        assert order.status is OrderStatus.PARTIALLY_FILLED
        assert order.average_price == Price(Decimal("0.51"))
        assert order.filled_size == Quantity(Decimal("4"))

    def test_missing_required_field_raises(self) -> None:
        data = self._okx_order()
        del data["ordId"]
        with pytest.raises(OKXInvalidResponseError):
            okx_order_to_domain(data)

    def test_invalid_decimal_raises(self) -> None:
        data = self._okx_order()
        data["sz"] = "not-a-number"
        with pytest.raises(OKXInvalidResponseError):
            okx_order_to_domain(data)

    def test_unknown_side_raises(self) -> None:
        data = self._okx_order()
        data["side"] = "sideways"
        with pytest.raises(OKXInvalidResponseError):
            okx_order_to_domain(data)


@pytest.mark.unit
class TestOkxCandleMapping:
    """K 线映射（MAP-001 §3.1，M-2，Issue 02 / M-9）。"""

    def _row(self, *, confirm: str = "1", high: str = "0.6", low: str = "0.4") -> list[str]:
        return [
            "1600000000000",  # ts
            "0.5",  # open
            high,  # high
            low,  # low
            "0.55",  # close
            "100",  # vol
            "50",  # volCcy
            "55",  # volCcyQuote
            confirm,  # confirm
        ]

    def test_channel_to_interval(self) -> None:
        assert okx_candle_channel_to_interval("candle15m") is CandleInterval.M15
        assert okx_candle_channel_to_interval("candle1H") is CandleInterval.H1

    def test_closed_candle_full_mapping(self) -> None:
        candle = okx_candle_to_domain("XRP-USDT-SWAP", "candle15m", self._row())
        assert candle.symbol == Symbol("XRP-USDT-SWAP")
        assert candle.interval is CandleInterval.M15
        assert candle.open_time == 1_600_000_000_000
        assert candle.close_time == 1_600_000_000_000 + 900_000
        assert candle.open_price == Price(Decimal("0.5"))
        assert candle.high_price == Price(Decimal("0.6"))
        assert candle.low_price == Price(Decimal("0.4"))
        assert candle.close_price == Price(Decimal("0.55"))
        assert candle.volume == Quantity(Decimal("100"))
        assert candle.volume_quote == Decimal("55")

    def test_unclosed_candle_returns_none(self) -> None:
        # Issue 02 / M-9：confirm=0 返回 None（正常业务分支，非异常，不抛错）。
        assert (
            okx_candle_to_domain("XRP-USDT-SWAP", "candle15m", self._row(confirm="0"))
            is None
        )

    def test_invalid_channel_prefix_raises(self) -> None:
        with pytest.raises(OKXInvalidResponseError):
            okx_candle_to_domain("XRP-USDT-SWAP", "trades", self._row())

    def test_unsupported_interval_raises(self) -> None:
        with pytest.raises(OKXInvalidResponseError):
            okx_candle_to_domain("XRP-USDT-SWAP", "candle2m", self._row())

    def test_ohlc_invariant_violation_raises(self) -> None:
        # high < low → InvalidCandleError 被包裹为 OKXInvalidResponseError（C7）。
        with pytest.raises(OKXInvalidResponseError):
            okx_candle_to_domain("XRP-USDT-SWAP", "candle15m", self._row(high="0.3", low="0.6"))

    def test_short_row_raises(self) -> None:
        with pytest.raises(OKXInvalidResponseError):
            okx_candle_to_domain("XRP-USDT-SWAP", "candle15m", ["1", "2"])


@pytest.mark.unit
class TestOkxTickAndOrderBook:
    """Tick / OrderBook 映射（MAP-001 §3.2）。"""

    def test_tick_mapping(self) -> None:
        tick = okx_tick_to_domain(
            "XRP-USDT-SWAP",
            {
                "last": "0.55",
                "lastSz": "5",
                "bidPx": "0.54",
                "askPx": "0.56",
                "bidSz": "10",
                "askSz": "12",
                "ts": "1600000000000",
            },
        )
        assert tick.last_price == Price(Decimal("0.55"))
        assert tick.bid_price == Price(Decimal("0.54"))
        assert tick.ask_price == Price(Decimal("0.56"))
        assert tick.spread == Decimal("0.02")

    def test_orderbook_mapping(self) -> None:
        book = okx_orderbook_to_domain(
            "XRP-USDT-SWAP",
            bids=[["0.54", "10"], ["0.53", "20"]],
            asks=[["0.56", "12"], ["0.57", "8"]],
            ts="1600000000000",
        )
        assert book.best_bid is not None and book.best_bid.price == Price(Decimal("0.54"))
        assert book.best_ask is not None and book.best_ask.price == Price(Decimal("0.56"))
        assert book.spread == Decimal("0.02")

    def test_orderbook_short_level_raises(self) -> None:
        with pytest.raises(OKXInvalidResponseError):
            okx_orderbook_to_domain("XRP-USDT-SWAP", bids=[["0.54"]], asks=[], ts=None)


@pytest.mark.unit
class TestOkxBalanceToDomain:
    """余额映射（MAP-001 §4.1）。"""

    def test_full_mapping(self) -> None:
        balance = okx_balance_to_domain(
            {
                "ccy": "USDT",
                "bal": "100",
                "availBal": "80",
                "frozenBal": "20",
                "eq": "100",
                "uTime": "1600000000000",
            }
        )
        assert balance.currency == "USDT"
        assert balance.total == Decimal("100")
        assert balance.available == Decimal("80")
        assert balance.frozen == Decimal("20")
        assert balance.equity == Decimal("100")

    def test_consistency_mismatch_does_not_raise(self) -> None:
        # 偏差仅 WARNING，不阻断（MAP-001 §4.1）。
        balance = okx_balance_to_domain(
            {
                "ccy": "USDT",
                "bal": "100",
                "availBal": "80",
                "frozenBal": "10",
                "uTime": "1600000000000",
            }
        )
        assert balance.total == Decimal("100")


@pytest.mark.unit
class TestOkxPositionToDomain:
    """仓位映射（MAP-001 §4.2，Issue 01 / M-8）。"""

    def _pos(self, *, pos: str = "100", liq_px: str = "0.3") -> dict[str, str]:
        return {
            "instId": "XRP-USDT-SWAP",
            "posSide": "net",
            "pos": pos,
            "avgPx": "0.5",
            "lever": "3",
            "margin": "10",
            "upl": "2",
            "liqPx": liq_px,
            "uTime": "1600000000000",
        }

    def test_long_direction_from_positive_pos(self) -> None:
        position = okx_position_to_domain(self._pos(pos="100"))
        assert position.side is PositionSide.LONG
        assert position.size == Quantity(Decimal("100"))
        assert position.entry_price == Price(Decimal("0.5"))
        assert position.liquidation_price == Price(Decimal("0.3"))

    def test_short_direction_from_negative_pos(self) -> None:
        position = okx_position_to_domain(self._pos(pos="-50"))
        assert position.side is PositionSide.SHORT
        assert position.size == Quantity(Decimal("50"))

    def test_flat_position_is_none(self) -> None:
        position = okx_position_to_domain(self._pos(pos="0"))
        assert position.side is PositionSide.NONE
        assert position.size == Quantity(Decimal("0"))

    def test_empty_liq_px_maps_to_none(self) -> None:
        position = okx_position_to_domain(self._pos(liq_px=""))
        assert position.liquidation_price is None

    def test_posside_ignored_for_direction(self) -> None:
        # posSide 仅账户模式，不参与方向推导；方向仍由 pos 决定。
        data = self._pos(pos="100")
        data["posSide"] = "net"
        position = okx_position_to_domain(data)
        assert position.side is PositionSide.LONG
