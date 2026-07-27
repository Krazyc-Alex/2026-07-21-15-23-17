"""内存风控适配器 — 最小实现（M8, C3）。

提供 RiskPort 的受控 paper/dev 实现：熔断状态恒为 NORMAL、风险参数查询返回 None。
仅用于 paper/dev，不得进入 LIVE money path（bootstrap 在 LIVE 下要求生产级实现）。
依据 ADR-017 + M8 契约 C3。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.risk.circuit_breaker import CircuitBreakerState
from xpr.domain.shared.types import Symbol
from xpr.ports.risk_port import RiskPort

__all__ = ["InMemoryRiskAdapter"]


class InMemoryRiskAdapter(RiskPort):
    """最小风控适配器（内存，无 IO）。

    熔断状态恒为 NORMAL（不主动阻断）；风险参数未配置时返回 None。
    紧急停止/重置为 no-op（paper/dev 安全，不影响 LIVE safety gate）。
    """

    async def get_risk_parameter(self, key: str) -> Decimal | None:
        """风险参数未配置，返回 None。"""
        return None

    async def set_risk_parameter(self, key: str, value: Decimal) -> None:
        """参数热更新（最小实现无持久化）。"""
        return None

    async def get_circuit_breaker_state(self, symbol: Symbol | None = None) -> CircuitBreakerState:
        """熔断状态恒为 NORMAL（paper/dev 不主动阻断）。"""
        return CircuitBreakerState.NORMAL

    async def reset_circuit_breaker(self, symbol: Symbol | None = None) -> None:
        """重置熔断（no-op）。"""
        return None

    async def trigger_emergency_stop(self, reason: str) -> None:
        """触发紧急停止（no-op，仅记录由调用方负责）。"""
        return None
