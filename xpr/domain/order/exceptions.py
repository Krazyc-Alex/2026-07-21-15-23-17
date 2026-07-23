"""订单异常层次 — OrderError 及子类。

依据 AI-031（异常有层次）、AI-060（异常用于不可恢复场景）。
异常层次：
    OrderError (base)
    ├── InvalidOrderRequestError   — 下单请求参数无效
    ├── OrderStateTransitionError  — 非法状态转换
    ├── OrderRejectedError         — 交易所拒绝
    └── OrderTimeoutError          — 订单超时
"""

from __future__ import annotations


class OrderError(Exception):
    """订单异常基类。

    所有订单相关异常的根。捕获此异常可处理所有订单层错误。
    """

    def __init__(self, message: str, *, detail: str = "") -> None:
        """初始化订单异常。

        Args:
            message: 异常摘要信息。
            detail: 详细信息（可选，用于日志记录）。
        """
        super().__init__(message)
        self._message = message
        self._detail = detail

    @property
    def message(self) -> str:
        """异常摘要信息。"""
        return self._message

    @property
    def detail(self) -> str:
        """异常详细信息。"""
        return self._detail


class InvalidOrderRequestError(OrderError):
    """下单请求参数无效异常。

    OrderRequest.validate() 失败时抛出。
    """

    def __init__(self, reason: str) -> None:
        """初始化下单请求无效异常。

        Args:
            reason: 无效原因。
        """
        super().__init__(
            f"下单请求参数无效：{reason}",
            detail=f"reason={reason}",
        )
        self.reason = reason


class OrderStateTransitionError(OrderError):
    """非法状态转换异常。

    订单状态机尝试非法转换时抛出。
    """

    def __init__(self, from_status: str, to_status: str) -> None:
        """初始化状态转换异常。

        Args:
            from_status: 当前状态。
            to_status: 目标状态。
        """
        super().__init__(
            f"非法状态转换：{from_status} -> {to_status}",
            detail=f"from={from_status}, to={to_status}",
        )
        self.from_status = from_status
        self.to_status = to_status


class OrderRejectedError(OrderError):
    """交易所拒绝订单异常。

    OKX 返回订单拒绝时抛出。
    """

    def __init__(self, client_order_id: str, reject_reason: str) -> None:
        """初始化订单拒绝异常。

        Args:
            client_order_id: 客户端订单 ID。
            reject_reason: 拒绝原因。
        """
        super().__init__(
            f"订单被拒绝：{reject_reason}",
            detail=f"client_order_id={client_order_id}, reject_reason={reject_reason}",
        )
        self.client_order_id = client_order_id
        self.reject_reason = reject_reason


class OrderTimeoutError(OrderError):
    """订单超时异常。

    订单提交后超时未收到响应时抛出。
    """

    def __init__(self, client_order_id: str, timeout_ms: int) -> None:
        """初始化订单超时异常。

        Args:
            client_order_id: 客户端订单 ID。
            timeout_ms: 超时阈值（毫秒）。
        """
        super().__init__(
            f"订单超时：{client_order_id}（{timeout_ms}ms）",
            detail=f"client_order_id={client_order_id}, timeout_ms={timeout_ms}",
        )
        self.client_order_id = client_order_id
        self.timeout_ms = timeout_ms
