"""Matching Engine — 回测撮合实现（M10 Step 10.3）。

ADR-020 DP-9：实现 MatchingEngineProtocol（结构化子类型）；SimulationBroker 依赖协议，
本类以 duck typing 满足，零前依赖即可编译/测试。仅依赖 stdlib + domain，
零 xpr.use_cases / xpr.ports / xpr.adapters.okx（E5 / AC-SB-05）。

依据 ADR-019 Decision 2 / DP-3：
- 市价单：以 current_price ± slippage 成交（slippage 默认 0）。
- 限价单：LIMIT BUY 当 current_price <= limit、LIMIT SELL 当 current_price >= limit
  以 limit 价成交；未触及返回空列表（挂起，由 broker 后续 update_market 检测）。
- 禁止 order book replay / depth matching / maker queue / partial fill。

DP-11：M10 标量价格接口下，限价触发用 close-crossing 代理（current_price = candle.close 由
       BacktestRunner 经 update_market 注入）；完整 candle high/low 触发属未来增强。
DP-12：BUY fill_price = close + slip；SELL fill_price = close - slip。
DP-13：仅产出 Fill 占位构造（trade_id/order_id 确定性派生，禁 uuid4/时钟）；
       fee/timestamp/fee_currency 由 SimulationBroker._apply_fills 覆写。
DP-14：POST_ONLY → LIMIT 语义；IOC/FOK → MARKET 语义；不抛异常、不建 order book。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.order.entities import Fill
from xpr.domain.order.value_objects import (
    ClientOrderId,
    OrderRequest,
    OrderSide,
    OrderType,
)
from xpr.domain.shared.types import (
    ExchangeOrderId,
    Price,
    Timestamp,
    TradeId,
)


class MatchingEngine:
    """回测撮合引擎 — MatchingEngineProtocol 的具体实现。

    职责限定：OrderRequest + current_price + slippage → list[Fill]。
    不管理账户/持仓/订单生命周期/手续费（由 broker 与 ledger 负责）。
    """

    def match(
        self,
        request: OrderRequest,
        current_price: Price,
        slippage: Decimal,
    ) -> list[Fill]:
        """撮合订单，返回成交列表（可能为空）。

        Args:
            request: 下单请求。
            current_price: 当前回放价（= candle.close，由 BacktestRunner 注入）。
            slippage: 滑点（Decimal，默认 0）。

        Returns:
            成交 Fill 列表；限价未触及返回空列表。
        """
        # DP-14：MARKET / IOC / FOK → 市价语义（立即成交）
        if request.order_type.is_market or request.order_type in (
            OrderType.IOC,
            OrderType.FOK,
        ):
            return self._match_market(request, current_price, slippage)

        # LIMIT / POST_ONLY → 限价语义（DP-14：POST_ONLY 按 LIMIT 回落）
        return self._match_limit(request, current_price)

    def _match_market(
        self,
        request: OrderRequest,
        current_price: Price,
        slippage: Decimal,
    ) -> list[Fill]:
        fill_price = self._market_fill_price(request.side, current_price, slippage)
        return [self._make_fill(request, fill_price)]

    def _match_limit(self, request: OrderRequest, current_price: Price) -> list[Fill]:
        # DP-11：限价触发用标量 current_price（close）作代理
        limit = request.price
        if limit is None:
            # 限价单缺价（防御性；broker 已 validate，正常不可达）→ 不成交
            return []
        crosses = (
            Decimal(current_price) <= Decimal(limit)
            if request.side.is_buy
            else Decimal(current_price) >= Decimal(limit)
        )
        if not crosses:
            return []
        return [self._make_fill(request, limit)]

    @staticmethod
    def _market_fill_price(
        side: OrderSide,
        current_price: Price,
        slippage: Decimal,
    ) -> Price:
        # DP-12：BUY close+slip；SELL close-slip
        base = Decimal(current_price)
        adj = slippage if side.is_buy else -slippage
        return Price(base + adj)

    @staticmethod
    def _make_fill(request: OrderRequest, fill_price: Price) -> Fill:
        # DP-13：确定性占位构造；fee/timestamp/fee_currency 由 broker 覆写
        client_order_id = request.client_order_id or ClientOrderId("backtest")
        return Fill(
            trade_id=TradeId(f"sim-{client_order_id}-0"),
            order_id=ExchangeOrderId(f"sim-{client_order_id}"),
            symbol=request.symbol,
            side=request.side,
            price=fill_price,
            quantity=request.size,
            fee=Decimal("0"),
            fee_currency="USDT",
            timestamp=Timestamp(0),
        )
