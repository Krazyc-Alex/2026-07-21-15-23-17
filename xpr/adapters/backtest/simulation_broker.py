"""Simulation Broker — 回测执行层 OrderPort 模拟撮合实现（M10 Step 10.2）。

ADR-020 Simulation Broker Boundary：
- 仅实现 OrderPort，不持有应用层状态（账户/持仓/权益由 PositionLedger 真相源承载）。
- 当前回放价由 BacktestRunner 经 update_market() 注入（DP-8）；broker 不直接依赖
  MarketDataPort / Candle。
- 撮合经 MatchingEngineProtocol 注入（DP-9）；持仓写入经 PositionLedgerPort（DP-10）。

依据 ADR-019 / ADR-018：TradingEngine 零修改即经此端口下单；风控轴（RiskGate 等）
在 M8 上游闭环生效，broker 不旁路。

禁止：import xpr.use_cases / xpr.adapters.okx / aiohttp / websocket（E5 / AC-SB-05）。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from xpr.adapters.backtest._protocols import MatchingEngineProtocol
from xpr.domain.order.entities import Fill, Order
from xpr.domain.order.exceptions import InvalidOrderRequestError
from xpr.domain.order.state_machine import OrderStateMachine
from xpr.domain.order.value_objects import ClientOrderId, OrderRequest, OrderStatus
from xpr.domain.shared.result import Failure, Result, Success
from xpr.domain.shared.types import ExchangeOrderId, Price, Symbol, Timestamp
from xpr.ports.errors import AdapterError
from xpr.ports.ledger_port import PositionLedgerPort
from xpr.ports.order_port import OrderPort


class SimulationBroker(OrderPort):
    """回测模拟撮合经纪商 — OrderPort 的 backtest 实现。

    职责限定：Order → Match(Fill) → PositionLedgerPort.apply_fill → Result[Order]。
    不管理账户/持仓/权益状态（状态真相源在 PositionLedger）。
    """

    _FEE_CURRENCY: Final[str] = "USDT"

    def __init__(
        self,
        ledger: PositionLedgerPort,
        matcher: MatchingEngineProtocol,
        *,
        fee_rate: Decimal = Decimal("0.0005"),
        slippage: Decimal = Decimal("0"),
    ) -> None:
        self._ledger = ledger
        self._matcher = matcher
        self._fee_rate = fee_rate
        self._slippage = slippage
        self._state_machine = OrderStateMachine()
        self._current_price: Price | None = None
        self._current_ts: Timestamp | None = None
        self._orders: dict[ClientOrderId, Order] = {}
        self._orders_by_exchange: dict[ExchangeOrderId, Order] = {}
        self._requests: dict[ClientOrderId, OrderRequest] = {}

    # --- DP-8: 当前回放价注入 ---

    def update_market(self, price: Price, timestamp: Timestamp) -> None:
        """由 BacktestRunner 每根 K 线注入当前回放价与事件时间戳。

        fill.timestamp 统一取注入的 candle.close_time；禁止 datetime.now()/time.time()。
        注入后顺带检测挂起的限价单是否触及成交（DP-3）。
        """
        self._current_price = price
        self._current_ts = timestamp
        self._match_active_limits()

    # --- OrderPort 实现 ---

    async def place_order(self, request: OrderRequest) -> Result[Order, AdapterError]:
        current_price = self._current_price
        current_ts = self._current_ts
        if current_price is None or current_ts is None:
            return Failure(
                AdapterError("market price unavailable"),
                "回测撮合需要当前回放价；请先经 update_market 注入",
            )
        try:
            request.validate()
        except InvalidOrderRequestError as exc:
            return Failure(AdapterError(str(exc)), "下单请求校验失败")

        order = Order.from_request(request)
        order.exchange_order_id = ExchangeOrderId(f"sim-{order.client_order_id}")
        order.created_at = current_ts
        order.updated_at = current_ts
        # PENDING -> SUBMITTED（状态机合法转换）
        self._state_machine.transition(order, OrderStatus.SUBMITTED)

        self._orders[order.client_order_id] = order
        if order.exchange_order_id is not None:
            self._orders_by_exchange[order.exchange_order_id] = order
        self._requests[order.client_order_id] = request

        fills = self._matcher.match(request, current_price, self._slippage)
        if fills:
            self._apply_fills(order, fills, current_ts)
        return Success(order)

    async def cancel_order(self, client_order_id: ClientOrderId) -> Result[Order, AdapterError]:
        order = self._orders.get(client_order_id)
        if order is None:
            return Failure(AdapterError("order not found"), f"未知 client_order_id: {client_order_id}")
        if order.status.is_terminal:
            return Failure(AdapterError("order not cancellable"), f"订单已终态: {order.status.value}")
        self._state_machine.transition(order, OrderStatus.CANCELLED)
        return Success(order)

    async def get_order_status(self, client_order_id: ClientOrderId) -> Result[OrderStatus, AdapterError]:
        order = self._orders.get(client_order_id)
        if order is None:
            return Failure(AdapterError("order not found"), f"未知 client_order_id: {client_order_id}")
        return Success(order.status)

    async def get_order(self, exchange_order_id: ExchangeOrderId) -> Order | None:
        return self._orders_by_exchange.get(exchange_order_id)

    async def get_active_orders(self, symbol: Symbol) -> list[Order]:
        return [o for o in self._orders.values() if o.symbol == symbol and o.status.is_active]

    # --- 内部撮合 / 记账 ---

    def _match_active_limits(self) -> None:
        """update_market 时检测挂起的限价单是否触及成交（DP-3）。"""
        current_price = self._current_price
        current_ts = self._current_ts
        if current_price is None or current_ts is None:
            return
        for client_order_id, request in list(self._requests.items()):
            order = self._orders.get(client_order_id)
            if order is None or not order.status.is_active:
                continue
            if request.order_type.is_market:
                continue  # 市价单已在 place_order 即时成交
            fills = self._matcher.match(request, current_price, self._slippage)
            if fills:
                self._apply_fills(order, fills, current_ts)

    def _apply_fills(self, order: Order, fills: list[Fill], ts: Timestamp) -> None:
        for fill in fills:
            # DP-8: fill 时间戳统一为 candle close_time（由注入价的时间戳决定）
            fill.timestamp = ts
            fill.fee = fill.notional_value * self._fee_rate
            fill.fee_currency = self._FEE_CURRENCY
            self._ledger.apply_fill(fill)
            order.add_fill(fill)
        # SUBMITTED -> FILLED（市价/限价全量成交，DP-3 禁止 partial fill）
        if not order.status.is_terminal:
            self._state_machine.transition(order, OrderStatus.FILLED)
