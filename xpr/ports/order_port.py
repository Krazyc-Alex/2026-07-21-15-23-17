"""订单端口 — 交易订单操作的抽象接口。

依据 ARCH-040（订单端口定义）、ARCH-053（端口只依赖领域层）。
端口由适配器层实现（OKX REST 适配器 / 回测模拟撮合器）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import ClientOrderId, OrderRequest, OrderStatus
from xpr.domain.shared.result import Result
from xpr.domain.shared.types import ExchangeOrderId, Symbol
from xpr.ports.errors import AdapterError


class OrderPort(ABC):
    """订单端口抽象基类。

    定义订单操作的统一接口，由适配器层实现。
    实盘模式由 OKX REST 适配器实现，回测模式由模拟撮合器实现。

    依据 ARCH-040：订单端口是系统唯一的下单抽象边界。
    依据 STRAT-002：三模式统一接口（回测/模拟/实盘）。
    """

    @abstractmethod
    async def place_order(self, request: OrderRequest) -> Result[Order, AdapterError]:
        """提交订单到交易所。

        Args:
            request: 下单请求（含 OKX 永续合约参数）。

        Returns:
            成功返回 Order 实体（状态为 SUBMITTED），失败返回错误原因。
        """

    @abstractmethod
    async def cancel_order(self, client_order_id: ClientOrderId) -> Result[Order, AdapterError]:
        """撤销订单。

        Args:
            client_order_id: 客户端订单 ID。

        Returns:
            成功返回更新后的 Order（状态为 CANCELLED），失败返回错误原因。
        """

    @abstractmethod
    async def get_order_status(
        self,
        client_order_id: ClientOrderId,
    ) -> Result[OrderStatus, AdapterError]:
        """查询订单状态。

        Args:
            client_order_id: 客户端订单 ID。

        Returns:
            成功返回订单状态，失败返回错误原因。
        """

    @abstractmethod
    async def get_order(
        self,
        exchange_order_id: ExchangeOrderId,
    ) -> Order | None:
        """查询订单详情。

        Args:
            exchange_order_id: 交易所订单 ID。

        Returns:
            订单实体，不存在时返回 None。
        """

    @abstractmethod
    async def get_active_orders(self, symbol: Symbol) -> list[Order]:
        """查询活跃订单列表。

        Args:
            symbol: 交易对。

        Returns:
            活跃订单列表（状态为 SUBMITTED 或 PARTIALLY_FILLED）。
        """
