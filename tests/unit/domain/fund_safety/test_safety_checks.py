"""资金安全检查规则测试 — safety_checks.py。

验证 SafetyCheckResult 工厂方法、SafetyCheckRule ABC。
"""

from __future__ import annotations

import pytest

from xpr.domain.fund_safety.safety_checks import SafetyCheckResult, SafetyCheckRule
from xpr.domain.fund_safety.safety_context import FundSafetyContext


class TestSafetyCheckResult:
    """SafetyCheckResult 值对象测试。"""

    def test_pass_result_factory(self) -> None:
        result = SafetyCheckResult.pass_result("check-001")
        assert result.passed is True
        assert result.check_id == "check-001"
        assert result.reason == ""

    def test_fail_result_factory(self) -> None:
        result = SafetyCheckResult.fail_result("check-001", "检测到重复下单")
        assert result.passed is False
        assert result.check_id == "check-001"
        assert result.reason == "检测到重复下单"

    def test_is_frozen(self) -> None:
        result = SafetyCheckResult.pass_result("test")
        try:
            result.passed = False  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass


class TestSafetyCheckRuleABC:
    """SafetyCheckRule 抽象基类测试。"""

    def test_cannot_instantiate_directly(self) -> None:
        with pytest.raises(TypeError):
            SafetyCheckRule()  # type: ignore[abstract]

    @pytest.mark.asyncio
    async def test_concrete_implementation_works(self) -> None:
        class AlwaysPassRule(SafetyCheckRule):
            @property
            def check_id(self) -> str:
                return "always-pass"

            async def check(self, context: FundSafetyContext) -> SafetyCheckResult:
                return SafetyCheckResult.pass_result(self.check_id)

        rule = AlwaysPassRule()
        ctx = FundSafetyContext()
        result = await rule.check(ctx)
        assert result.passed is True
        assert rule.check_id == "always-pass"
