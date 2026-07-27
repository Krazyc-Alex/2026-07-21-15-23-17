"""风控门 — 应用层风控编排（M8, S4）。

RiskGate 编排既有纯逻辑 RiskRule 链 + CircuitBreaker（经 RiskPort）+ FundSafetyContext，
构建 RiskEvaluationContext 注入规则。返回 Result[None, RiskCheckResult]
（C1：未来可扩展为 Result[RiskDecision, RiskCheckResult]，不属 M8）。
依据 ADR-017。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.fund_safety.safety_context import FundSafetyContext
from xpr.domain.order.value_objects import OrderSide
from xpr.domain.risk.rules import RiskCheckResult, RiskCheckType, RiskRule
from xpr.domain.shared.result import Failure, Result, Success
from xpr.domain.shared.types import Price, Quantity, Symbol
from xpr.ports.risk_port import RiskPort
from xpr.use_cases.trading.order_intent import OrderIntent

__all__ = ["RiskEvaluationContext", "RiskGate", "CIRCUIT_BREAKER_CHECK_ID"]

# 熔断阻断的 check_id 稳定标识（供引擎识别并触发紧急停止，不依赖 reason 字符串匹配）
CIRCUIT_BREAKER_CHECK_ID = "circuit_breaker_not_normal"


@dataclass
class RiskEvaluationContext:
    """风控评估上下文（应用层）。

    由 AccountPort 余额/持仓 + RiskPort 参数 + OrderIntent 组装，注入规则
    ``check(**kwargs)``。所有字段为规则提供可读上下文（规则属 domain，纯逻辑）。
    """

    symbol: Symbol
    side: OrderSide
    size: Quantity
    price: Price | None
    leverage: int
    available_balance: Decimal
    current_position_size: Decimal
    unrealized_pnl: Decimal
    max_position_size: Decimal
    max_leverage: int

    def as_kwargs(self) -> dict[str, object]:
        """导出为规则 ``check`` 的 kwargs。"""
        return {
            "symbol": self.symbol,
            "side": self.side,
            "size": self.size,
            "price": self.price,
            "leverage": self.leverage,
            "available_balance": self.available_balance,
            "current_position_size": self.current_position_size,
            "unrealized_pnl": self.unrealized_pnl,
            "max_position_size": self.max_position_size,
            "max_leverage": self.max_leverage,
        }


class RiskGate:
    """风控门（应用层）。

    编排熔断状态 + 重复下单检测 + 规则链。任一失败即阻断下单。
    不持有策略/信号语义，仅消费既有 domain 纯逻辑（RiskRule / CircuitBreaker）。
    """

    def __init__(
        self,
        risk: RiskPort,
        fund_safety: FundSafetyContext,
        rules: Sequence[RiskRule],
    ) -> None:
        """初始化风控门。

        Args:
            risk: 风控端口（熔断状态 / 风险参数查询）。
            fund_safety: 资金安全上下文（重复下单 / 频率检测）。
            rules: 风控规则链（M8 可为空，具体阈值规则延后）。
        """
        self._risk = risk
        self._fund_safety = fund_safety
        self._rules = rules

    async def evaluate(
        self, intent: OrderIntent, ctx: RiskEvaluationContext
    ) -> Result[None, RiskCheckResult]:
        """评估订单意图是否通过风控。

        Args:
            intent: 订单意图（含 client_order_id 供重复检测）。
            ctx: 风控评估上下文。

        Returns:
            ``Success(None)`` 表示通过；``Failure(RiskCheckResult)`` 表示阻断及原因。
        """
        # 1) 熔断优先：非 NORMAL 禁止开仓
        state = await self._risk.get_circuit_breaker_state(intent.symbol)
        if not state.allows_trading:
            rc = RiskCheckResult.fail_result(
                RiskCheckType.STRATEGY_STATE,
                CIRCUIT_BREAKER_CHECK_ID,
                f"熔断状态={state.value}，禁止开仓",
            )
            return Failure(rc, rc.reason)
        # 2) 重复下单检测（FundSafetyContext 全局单例）
        if not self._fund_safety.register_order(intent.client_order_id):
            rc = RiskCheckResult.fail_result(
                RiskCheckType.STRATEGY_STATE,
                "duplicate_order",
                "client_order_id 重复",
            )
            return Failure(rc, rc.reason)
        # 3) 运行既有 RiskRule 链（纯逻辑，数据来自 ctx）
        for rule in self._rules:
            result = rule.check(**ctx.as_kwargs())
            if not result.passed:
                self._fund_safety.unregister_order(intent.client_order_id)
                return Failure(result, result.reason)
        return Success(None)
