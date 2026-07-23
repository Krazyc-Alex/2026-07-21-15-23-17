"""风控检查规则 — RiskCheckResult 与 RiskRule 抽象基类。

依据 ARCH-021（风控上下文）、PRD-037~048（12 道前置检查）、
RISK-020~050（检查链模式）。

风控规则是纯逻辑（无 IO 依赖），由用例层编排执行。
每个规则实现 check 方法，返回 RiskCheckResult。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum


class RiskCheckType(Enum):
    """风控检查类型。

    对应 PRD-037~048 的 12 道前置检查。

    Attributes:
        BALANCE_CHECK: 余额充足检查。
        MARGIN_CHECK: 保证金充足检查。
        POSITION_LIMIT: 持仓上限检查。
        DAILY_LOSS_LIMIT: 日亏损上限检查。
        DRAWDOWN_LIMIT: 回撤上限检查。
        FUNDING_RATE: 资金费率检查。
        SPREAD_CHECK: 价差检查。
        VOLATILITY_CHECK: 波动率检查。
        SLIPPAGE_CHECK: 滑点检查。
        API_HEALTH: API 健康检查。
        CONNECTION_CHECK: 连接状态检查。
        STRATEGY_STATE: 策略状态检查。
    """

    BALANCE_CHECK = "balance_check"
    MARGIN_CHECK = "margin_check"
    POSITION_LIMIT = "position_limit"
    DAILY_LOSS_LIMIT = "daily_loss_limit"
    DRAWDOWN_LIMIT = "drawdown_limit"
    FUNDING_RATE = "funding_rate"
    SPREAD_CHECK = "spread_check"
    VOLATILITY_CHECK = "volatility_check"
    SLIPPAGE_CHECK = "slippage_check"
    API_HEALTH = "api_health"
    CONNECTION_CHECK = "connection_check"
    STRATEGY_STATE = "strategy_state"


@dataclass(frozen=True)
class RiskCheckResult:
    """风控检查结果（不可变值对象）。

    Attributes:
        passed: 是否通过。
        check_type: 检查类型。
        check_id: 检查项 ID（用于日志和告警）。
        reason: 失败原因（通过时为空）。
        threshold: 检查阈值（用于日志）。
        actual: 实际值（用于日志）。
    """

    passed: bool
    check_type: RiskCheckType
    check_id: str
    reason: str = ""
    threshold: str = ""
    actual: str = ""

    @classmethod
    def pass_result(cls, check_type: RiskCheckType, check_id: str) -> RiskCheckResult:
        """创建通过结果。

        Args:
            check_type: 检查类型。
            check_id: 检查项 ID。

        Returns:
            通过的检查结果。
        """
        return cls(passed=True, check_type=check_type, check_id=check_id)

    @classmethod
    def fail_result(
        cls,
        check_type: RiskCheckType,
        check_id: str,
        reason: str,
        threshold: str = "",
        actual: str = "",
    ) -> RiskCheckResult:
        """创建失败结果。

        Args:
            check_type: 检查类型。
            check_id: 检查项 ID。
            reason: 失败原因。
            threshold: 检查阈值。
            actual: 实际值。

        Returns:
            失败的检查结果。
        """
        return cls(
            passed=False,
            check_type=check_type,
            check_id=check_id,
            reason=reason,
            threshold=threshold,
            actual=actual,
        )


class RiskRule(ABC):
    """风控检查规则抽象基类（纯逻辑）。

    所有风控规则继承此类，实现 check 方法。
    规则本身不持有状态，不执行 IO 操作。
    检查所需数据通过参数传入。

    依据 RISK-020：检查链模式，每个规则独立可测试。
    """

    @property
    @abstractmethod
    def check_id(self) -> str:
        """检查项唯一标识。"""

    @property
    @abstractmethod
    def check_type(self) -> RiskCheckType:
        """检查类型。"""

    @abstractmethod
    def check(self, **kwargs: object) -> RiskCheckResult:
        """执行风控检查。

        Args:
            **kwargs: 检查所需参数（由用例层注入）。

        Returns:
            检查结果。
        """
