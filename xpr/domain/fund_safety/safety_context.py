"""资金安全上下文 — 贯穿交易全生命周期的资金安全监控。

P1-3 优化项：独立资金安全上下文。
依据 PRD-190~199（资金安全测试场景）。

FundSafetyContext 是可变上下文对象，在交易全流程中维护安全状态。
用于：
    - 重复下单检测（active_orders）
    - 仓位失控检测（position_snapshot）
    - API 异常频率检测（api_call_count）

风控引擎（domain/risk/）关注交易前检查。
资金安全（domain/fund_safety/）关注交易后异常检测和防护。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from xpr.domain.shared.types import Symbol


@dataclass
class FundSafetyContext:
    """资金安全上下文。

    贯穿交易全生命周期的资金安全监控上下文。
    在每个交易步骤前后更新，由安全检查规则读取。

    Attributes:
        active_orders: 活跃订单 ID 集合（用于重复下单检测）。
        position_snapshot: 仓位快照（用于仓位失控检测）。
        api_call_count: API 调用计数（用于异常频率检测）。
        last_api_call_timestamp: 最后 API 调用时间戳。
        max_api_calls_per_minute: 每分钟最大 API 调用次数阈值。
    """

    active_orders: set[str] = field(default_factory=set)
    position_snapshot: dict[Symbol, object] = field(default_factory=dict)
    api_call_count: int = 0
    last_api_call_timestamp: int = 0
    max_api_calls_per_minute: int = 60

    def register_order(self, client_order_id: str) -> bool:
        """注册活跃订单，检测重复下单。

        Args:
            client_order_id: 客户端订单 ID。

        Returns:
            True 如果注册成功（非重复），False 如果已存在（重复下单）。
        """
        if client_order_id in self.active_orders:
            return False
        self.active_orders.add(client_order_id)
        return True

    def unregister_order(self, client_order_id: str) -> None:
        """注销活跃订单（订单终态后调用）。

        Args:
            client_order_id: 客户端订单 ID。
        """
        self.active_orders.discard(client_order_id)

    def record_api_call(self, timestamp: int) -> bool:
        """记录 API 调用，检测异常频率。

        Args:
            timestamp: 调用时间戳（Unix 毫秒）。

        Returns:
            True 如果频率正常，False 如果超过阈值。
        """
        if timestamp - self.last_api_call_timestamp < 60_000:
            self.api_call_count += 1
        else:
            self.api_call_count = 1
        self.last_api_call_timestamp = timestamp
        return self.api_call_count <= self.max_api_calls_per_minute

    def update_position_snapshot(self, symbol: Symbol, position: object) -> None:
        """更新仓位快照。

        Args:
            symbol: 交易对。
            position: 仓位信息。
        """
        self.position_snapshot[symbol] = position

    def reset(self) -> None:
        """重置上下文（用于测试或系统重启）。"""
        self.active_orders.clear()
        self.position_snapshot.clear()
        self.api_call_count = 0
        self.last_api_call_timestamp = 0
