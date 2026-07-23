"""资金安全检查规则 — SafetyCheckResult 与 SafetyCheckRule 抽象基类。

P1-3 优化项：独立资金安全上下文。
M1 仅定义接口，具体实现在 M9/M14 中完成。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from xpr.domain.fund_safety.safety_context import FundSafetyContext


@dataclass(frozen=True)
class SafetyCheckResult:
    """资金安全检查结果（不可变值对象）。

    Attributes:
        passed: 是否通过。
        check_id: 检查项标识。
        reason: 失败原因（通过时为空）。
    """

    passed: bool
    check_id: str
    reason: str = ""

    @classmethod
    def pass_result(cls, check_id: str) -> SafetyCheckResult:
        """创建通过结果。

        Args:
            check_id: 检查项标识。

        Returns:
            通过的检查结果。
        """
        return cls(passed=True, check_id=check_id)

    @classmethod
    def fail_result(cls, check_id: str, reason: str) -> SafetyCheckResult:
        """创建失败结果。

        Args:
            check_id: 检查项标识。
            reason: 失败原因。

        Returns:
            失败的检查结果。
        """
        return cls(passed=False, check_id=check_id, reason=reason)


class SafetyCheckRule(ABC):
    """资金安全检查规则抽象基类。

    M1 仅定义接口。具体实现在 M9/M14 中完成。

    与风控规则（RiskRule）的区别：
    - RiskRule 关注交易前检查（余额/保证金/回撤等）
    - SafetyCheckRule 关注交易后异常检测（重复下单/仓位失控/API异常）
    """

    @property
    @abstractmethod
    def check_id(self) -> str:
        """检查项唯一标识。"""

    @abstractmethod
    async def check(self, context: FundSafetyContext) -> SafetyCheckResult:
        """执行资金安全检查。

        Args:
            context: 资金安全上下文。

        Returns:
            检查结果。
        """
