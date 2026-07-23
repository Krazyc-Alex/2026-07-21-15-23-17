"""风控端口 — 风控参数查询与更新的抽象接口。

依据 ARCH-047（风控端口定义）、ARCH-053（端口只依赖领域层）。
端口由适配器层实现（Redis 风控参数存储）。

注意：风控规则本身在 domain/risk/ 中定义（纯逻辑），
此端口提供风控参数的读写能力（如阈值热更新）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal

from xpr.domain.risk.circuit_breaker import CircuitBreakerState
from xpr.domain.shared.types import Symbol


class RiskPort(ABC):
    """风控端口抽象基类。

    提供风控参数的读写和熔断器状态查询接口。
    风控规则（RiskRule）在领域层定义，参数通过此端口获取。

    依据 ARCH-047：风控端口提供风控参数的读写能力。
    依据 RISK-080：参数热更新通过 Redis PubSub。
    """

    @abstractmethod
    async def get_risk_parameter(self, key: str) -> Decimal | None:
        """查询风控参数。

        Args:
            key: 参数键名（如 "max_daily_loss"、"max_drawdown"）。

        Returns:
            参数值，不存在时返回 None。
        """

    @abstractmethod
    async def set_risk_parameter(self, key: str, value: Decimal) -> None:
        """更新风控参数（热更新）。

        Args:
            key: 参数键名。
            value: 参数值。
        """

    @abstractmethod
    async def get_circuit_breaker_state(self, symbol: Symbol | None = None) -> CircuitBreakerState:
        """查询熔断器状态。

        Args:
            symbol: 交易对（None 表示全局熔断器）。

        Returns:
            熔断器当前状态。
        """

    @abstractmethod
    async def reset_circuit_breaker(self, symbol: Symbol | None = None) -> None:
        """重置熔断器。

        将熔断器从 TRIPPED 状态重置到 RECOVERING。
        需冷却时间已过。

        Args:
            symbol: 交易对（None 表示全局熔断器）。
        """

    @abstractmethod
    async def trigger_emergency_stop(self, reason: str) -> None:
        """触发紧急停止。

        系统将平仓所有持仓并暂停交易。

        Args:
            reason: 紧急停止原因。
        """
