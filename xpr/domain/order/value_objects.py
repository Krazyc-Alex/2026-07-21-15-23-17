"""订单值对象 — OrderRequest 及相关枚举。

P0-006 修正：OrderRequest 增加 OKX 永续合约必需字段：
    leverage / margin_mode / td_mode / position_side

依据 PRD-028（OKX 永续参数）、OKX-091（posSide=net）、OKX-099（单向持仓）、TDS-085。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from xpr.domain.order.exceptions import InvalidOrderRequestError
from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import ClientOrderId, Price, Quantity, Symbol

__all__ = [
    "ClientOrderId",
    "MarginMode",
    "OrderRequest",
    "OrderSide",
    "OrderStatus",
    "OrderType",
    "PositionSide",
    "Price",
    "Quantity",
    "Symbol",
    "TimeInForce",
    "TradeMode",
]


class OrderSide(Enum):
    """订单方向。

    OKX side 参数值映射：
    - buy: 买入（开多 / 平空）
    - sell: 卖出（开空 / 平多）

    Attributes:
        BUY: 买入。
        SELL: 卖出。
    """

    BUY = "buy"
    SELL = "sell"

    @property
    def is_buy(self) -> bool:
        """是否为买入。"""
        return self == OrderSide.BUY

    @property
    def is_sell(self) -> bool:
        """是否为卖出。"""
        return self == OrderSide.SELL

    @property
    def opposite(self) -> OrderSide:
        """返回反方向。"""
        return OrderSide.SELL if self == OrderSide.BUY else OrderSide.BUY


class OrderType(Enum):
    """订单类型。

    OKX ordType 参数值映射。

    Attributes:
        LIMIT: 限价单（需指定 price）。
        MARKET: 市价单（不指定 price，按对手价成交）。
        POST_ONLY: 只做maker单（限价，若会立即成交则取消）。
        FOK: Fill or Kill（全部成交或取消）。
        IOC: Immediate or Cancel（立即成交剩余取消）。
    """

    LIMIT = "limit"
    MARKET = "market"
    POST_ONLY = "post_only"
    FOK = "fok"
    IOC = "ioc"

    @property
    def requires_price(self) -> bool:
        """是否需要指定价格。"""
        return self in (OrderType.LIMIT, OrderType.POST_ONLY, OrderType.FOK, OrderType.IOC)

    @property
    def is_market(self) -> bool:
        """是否为市价单。"""
        return self == OrderType.MARKET


class TimeInForce(Enum):
    """订单有效期。

    OKX tgtCcx 参数值映射。

    Attributes:
        GTC: Good Till Cancelled（撤单前有效）。
        IOC: Immediate or Cancel（立即成交剩余取消）。
        FOK: Fill or Kill（全部成交或取消）。
        GTX: 只做maker单。
    """

    GTC = "gtc"
    IOC = "ioc"
    FOK = "fok"
    GTX = "gtx"


class MarginMode(Enum):
    """保证金模式（OKX tdMode 映射）。

    Attributes:
        CROSS: 全仓（共享保证金）。
        ISOLATED: 逐仓（独立保证金）。
    """

    CROSS = "cross"
    ISOLATED = "isolated"


class TradeMode(Enum):
    """交易模式（OKX tdMode 完整映射）。

    与 MarginMode 对应，但包含现货模式（本系统不使用）。

    Attributes:
        CROSS: 全仓。
        ISOLATED: 逐仓。
        CASH: 现货（本系统不使用，仅完整映射）。
    """

    CROSS = "cross"
    ISOLATED = "isolated"
    CASH = "cash"

    @classmethod
    def from_margin_mode(cls, mode: MarginMode) -> TradeMode:
        """从保证金模式构造交易模式。

        Args:
            mode: 保证金模式。

        Returns:
            对应的交易模式。
        """
        mapping = {
            MarginMode.CROSS: TradeMode.CROSS,
            MarginMode.ISOLATED: TradeMode.ISOLATED,
        }
        return mapping[mode]


class OrderStatus(Enum):
    """订单状态。

    依据 OKX 订单状态映射和 ARCH-020（订单上下文状态机）。

    Attributes:
        PENDING: 待提交（系统内部状态，尚未发送到交易所）。
        SUBMITTED: 已提交交易所。
        PARTIALLY_FILLED: 部分成交。
        FILLED: 完全成交。
        CANCELLED: 已撤单。
        REJECTED: 已拒绝。
        EXPIRED: 已过期。
    """

    PENDING = "pending"
    SUBMITTED = "submitted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"

    @property
    def is_terminal(self) -> bool:
        """是否为终态（不可再变更）。

        FILLED / CANCELLED / REJECTED / EXPIRED 为终态。
        """
        return self in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
        )

    @property
    def is_active(self) -> bool:
        """是否为活跃状态（可能继续成交或被撤单）。"""
        return self in (OrderStatus.SUBMITTED, OrderStatus.PARTIALLY_FILLED)

    @property
    def is_filled(self) -> bool:
        """是否已完全成交。"""
        return self == OrderStatus.FILLED

    @property
    def is_cancelled(self) -> bool:
        """是否已撤单。"""
        return self == OrderStatus.CANCELLED


@dataclass(frozen=True)
class OrderRequest:
    """下单请求（值对象，不可变）。

    包含 OKX 永续合约下单所需的全部参数。
    P0-006 修正：新增 leverage / margin_mode / td_mode / position_side 字段。

    Attributes:
        symbol: 交易对（如 "XRP-USDT-SWAP"）。
        side: 买卖方向（buy/sell）。
        order_type: 限价/市价。
        size: 数量（合约张数）。
        price: 价格（限价单必填，市价单忽略）。
        time_in_force: 有效期。
        reduce_only: 是否只减仓（平仓时 True，开仓时 False）。
        client_order_id: 客户端订单 ID（幂等键）。
        leverage: 杠杆倍数（1-100）。
        margin_mode: 保证金模式（全仓/逐仓）。
        td_mode: 交易模式（OKX tdMode，与 margin_mode 对应）。
        position_side: 持仓方向（单向模式固定 NET，依据 OKX-099）。
    """

    symbol: Symbol
    side: OrderSide
    order_type: OrderType
    size: Quantity
    price: Price | None = None
    time_in_force: TimeInForce = TimeInForce.GTC
    reduce_only: bool = False
    client_order_id: ClientOrderId | None = None
    leverage: int = 1
    margin_mode: MarginMode = MarginMode.CROSS
    td_mode: TradeMode = TradeMode.CROSS
    position_side: PositionSide = PositionSide.NET

    def validate(self) -> None:
        """验证下单请求参数完整性。

        Raises:
            InvalidOrderRequestError: 参数不合法。
        """
        if self.size <= 0:
            raise InvalidOrderRequestError(f"下单数量必须为正数：{self.size}")

        if self.leverage < 1 or self.leverage > 100:
            raise InvalidOrderRequestError(f"杠杆倍数必须在 1-100 范围内：{self.leverage}")

        if self.order_type.requires_price and self.price is None:
            raise InvalidOrderRequestError(f"{self.order_type.value} 订单必须指定价格")

        if self.order_type.is_market and self.price is not None:
            raise InvalidOrderRequestError("市价单不应指定价格")

        if self.reduce_only and self.position_side != PositionSide.NET:
            raise InvalidOrderRequestError("单向模式下 reduceOnly 时 position_side 必须为 NET")

    @property
    def is_open_order(self) -> bool:
        """是否为开仓单（非 reduce_only）。"""
        return not self.reduce_only

    @property
    def is_close_order(self) -> bool:
        """是否为平仓单（reduce_only=True）。"""
        return self.reduce_only
