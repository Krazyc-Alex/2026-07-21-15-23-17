"""SimulationBroker 单元测试（M10 Step 10.2.2）。

验证：
- AC-SB-01：OrderPort 五方法全部实现
- AC-SB-02：市价单 fill 价 = 当前回放价（slippage=0）
- AC-SB-03：未注入当前价 → Failure(AdapterError)，禁止 raise
- AC-SB-04：确定性（同输入 → 同 Order / Fill）
- AC-SB-05：broker 零 import xpr.use_cases（单独 grep 门禁）
- 附加：手续费计算、限价单触及/未触及、cancel、update_market 驱动挂起限价单
"""

from __future__ import annotations

from decimal import Decimal

from xpr.adapters.backtest._protocols import MatchingEngineProtocol
from xpr.adapters.backtest.simulation_broker import SimulationBroker
from xpr.domain.account.balance import AccountSummary, Balance
from xpr.domain.account.position import Position, PositionSide
from xpr.domain.order.entities import Fill
from xpr.domain.order.value_objects import (
    ClientOrderId,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
)
from xpr.domain.shared.result import Failure, Success
from xpr.domain.shared.types import (
    ExchangeOrderId,
    Price,
    Quantity,
    Symbol,
    Timestamp,
    TradeId,
)
from xpr.ports.errors import AdapterError
from xpr.ports.ledger_port import PositionLedgerPort


class FakeLedger(PositionLedgerPort):
    """最小 PositionLedgerPort 假实现，仅记录 apply_fill。"""

    def __init__(self) -> None:
        self.applied: list[Fill] = []

    def apply_fill(self, fill: Fill) -> Position:
        self.applied.append(fill)
        return Position(
            symbol=fill.symbol,
            side=PositionSide.NET,
            size=fill.quantity,
            entry_price=fill.price,
            margin=Decimal("0"),
            leverage=1,
        )

    def get_position(self, symbol: Symbol) -> Position | None:
        return None

    def get_all_positions(self) -> list[Position]:
        return []

    def get_balance(self) -> Balance:
        return Balance(currency="USDT", total=Decimal("0"), available=Decimal("0"), frozen=Decimal("0"))

    def get_account_summary(self) -> AccountSummary:
        return AccountSummary(
            balance=Balance(currency="USDT", total=Decimal("0"), available=Decimal("0"), frozen=Decimal("0")),
            positions=[],
        )


class FakeMatcher(MatchingEngineProtocol):
    """最小 MatchingEngineProtocol 假实现（DP-3 撮合语义）。"""

    def __init__(self) -> None:
        self._seq = 0

    def match(
        self,
        request: OrderRequest,
        current_price: Price,
        slippage: Decimal,
    ) -> list[Fill]:
        if request.order_type.is_market:
            price = Price(current_price + slippage) if request.side.is_buy else Price(current_price - slippage)
            return [self._make_fill(request, price)]
        if request.order_type is OrderType.LIMIT and request.price is not None:
            hit = (request.side.is_buy and current_price <= request.price) or (
                request.side.is_sell and current_price >= request.price
            )
            if hit:
                return [self._make_fill(request, request.price)]
        return []

    def _make_fill(self, request: OrderRequest, price: Price) -> Fill:
        self._seq += 1
        cid = request.client_order_id or ClientOrderId("anon")
        return Fill(
            trade_id=TradeId(f"sim-{cid}-{self._seq}"),
            order_id=ExchangeOrderId(f"sim-{cid}"),
            symbol=request.symbol,
            side=request.side,
            price=price,
            quantity=request.size,
            fee=Decimal("0"),
            fee_currency="",
            timestamp=Timestamp(0),
        )


SYMBOL = Symbol("XRP-USDT-SWAP")
TS = Timestamp(1_700_000_000_000)


def _broker() -> SimulationBroker:
    return SimulationBroker(ledger=FakeLedger(), matcher=FakeMatcher())


def _market_request(cid: str, side: OrderSide = OrderSide.BUY, size: str = "10") -> OrderRequest:
    return OrderRequest(
        symbol=SYMBOL,
        side=side,
        order_type=OrderType.MARKET,
        size=Quantity(Decimal(size)),
        price=None,
        client_order_id=ClientOrderId(cid),
    )


def _limit_request(cid: str, limit: str, side: OrderSide = OrderSide.BUY) -> OrderRequest:
    return OrderRequest(
        symbol=SYMBOL,
        side=side,
        order_type=OrderType.LIMIT,
        size=Quantity(Decimal("10")),
        price=Price(Decimal(limit)),
        client_order_id=ClientOrderId(cid),
    )


async def test_sb01_place_order_fills_market_order() -> None:
    broker = _broker()
    broker.update_market(Price(Decimal("1.0")), TS)
    result = await broker.place_order(_market_request("c1"))
    assert isinstance(result, Success)
    order = result.value
    assert order.status is OrderStatus.FILLED
    assert order.exchange_order_id == ExchangeOrderId("sim-c1")
    assert len(order.fills) == 1
    assert order.fills[0].price == Price(Decimal("1.0"))


async def test_sb02_fill_price_equals_current_price_with_zero_slippage() -> None:
    broker = _broker()
    broker.update_market(Price(Decimal("1.0")), TS)
    result = await broker.place_order(_market_request("c2"))
    assert isinstance(result, Success)
    fill = result.value.fills[0]
    assert fill.price == Price(Decimal("1.0"))
    # 滑点默认 0：买入价不加不减
    assert fill.price == Price(Decimal("1.0"))


async def test_sb03_no_market_price_returns_failure_not_raise() -> None:
    broker = _broker()  # 未调用 update_market
    result = await broker.place_order(_market_request("c3"))
    assert isinstance(result, Failure)
    assert isinstance(result.error, AdapterError)
    assert result.reason


async def test_sb04_determinism_same_input_same_order() -> None:
    broker_a = _broker()
    broker_b = _broker()
    broker_a.update_market(Price(Decimal("1.0")), TS)
    broker_b.update_market(Price(Decimal("1.0")), TS)
    req = _market_request("c4")
    ra = await broker_a.place_order(req)
    rb = await broker_b.place_order(req)
    assert isinstance(ra, Success) and isinstance(rb, Success)
    assert ra.value == rb.value
    assert ra.value.fills == rb.value.fills
    assert ra.value.exchange_order_id == rb.value.exchange_order_id


async def test_sb05_fee_computed_as_notional_times_fee_rate() -> None:
    broker = SimulationBroker(ledger=FakeLedger(), matcher=FakeMatcher(), fee_rate=Decimal("0.0005"))
    broker.update_market(Price(Decimal("2.0")), TS)
    result = await broker.place_order(_market_request("c5", size="10"))
    assert isinstance(result, Success)
    fill = result.value.fills[0]
    expected_fee = (Decimal("2.0") * Decimal("10")) * Decimal("0.0005")
    assert fill.fee == expected_fee
    assert fill.fee_currency == "USDT"
    # fill.timestamp 统一为注入的 candle close_time
    assert fill.timestamp == TS


async def test_sb06_limit_order_fills_when_hit_else_pending() -> None:
    broker = _broker()
    broker.update_market(Price(Decimal("0.9")), TS)
    # 限价买 1.0，当前价 0.9 <= 1.0 → 触及成交
    hit = await broker.place_order(_limit_request("c6", "1.0", OrderSide.BUY))
    assert isinstance(hit, Success)
    assert hit.value.status is OrderStatus.FILLED
    assert hit.value.fills[0].price == Price(Decimal("1.0"))

    broker2 = _broker()
    broker2.update_market(Price(Decimal("1.1")), TS)
    # 限价买 1.0，当前价 1.1 > 1.0 → 未触及，挂起 SUBMITTED
    pending = await broker2.place_order(_limit_request("c7", "1.0", OrderSide.BUY))
    assert isinstance(pending, Success)
    assert pending.value.status is OrderStatus.SUBMITTED

    # 后续 update_market 价格回落至 0.9 → 触发成交
    broker2.update_market(Price(Decimal("0.9")), TS)
    assert pending.value.status is OrderStatus.FILLED


async def test_sb07_cancel_active_order_then_terminal_fails() -> None:
    broker = _broker()
    broker.update_market(Price(Decimal("1.1")), TS)
    pending = await broker.place_order(_limit_request("c8", "1.0", OrderSide.BUY))
    assert isinstance(pending, Success)

    cancelled = await broker.cancel_order(ClientOrderId("c8"))
    assert isinstance(cancelled, Success)
    assert cancelled.value.status is OrderStatus.CANCELLED

    again = await broker.cancel_order(ClientOrderId("c8"))
    assert isinstance(again, Failure)


async def test_sb08_query_methods() -> None:
    broker = _broker()
    broker.update_market(Price(Decimal("1.0")), TS)
    placed = await broker.place_order(_market_request("c9"))
    assert isinstance(placed, Success)
    cid = ClientOrderId("c9")

    status = await broker.get_order_status(cid)
    assert isinstance(status, Success)
    assert status.value is OrderStatus.FILLED

    by_exchange = await broker.get_order(ExchangeOrderId("sim-c9"))
    assert by_exchange is not None
    assert by_exchange.client_order_id == cid

    active = await broker.get_active_orders(SYMBOL)
    # 市价单已 FILLED（终态），不在活跃列表
    assert all(not o.status.is_active for o in active)
