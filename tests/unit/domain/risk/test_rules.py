"""风控规则测试 — rules.py。

验证 RiskCheckType 枚举、RiskCheckResult 工厂方法、RiskRule ABC。
"""

from __future__ import annotations

import pytest

from xpr.domain.risk.rules import RiskCheckResult, RiskCheckType, RiskRule


class TestRiskCheckType:
    """RiskCheckType 枚举测试。"""

    def test_twelve_types_exist(self) -> None:
        assert len(list(RiskCheckType)) == 12

    def test_balance_check_value(self) -> None:
        assert RiskCheckType.BALANCE_CHECK.value == "balance_check"

    def test_margin_check_value(self) -> None:
        assert RiskCheckType.MARGIN_CHECK.value == "margin_check"

    def test_api_health_value(self) -> None:
        assert RiskCheckType.API_HEALTH.value == "api_health"


class TestRiskCheckResult:
    """RiskCheckResult 值对象测试。"""

    def test_pass_result_factory(self) -> None:
        result = RiskCheckResult.pass_result(
            RiskCheckType.BALANCE_CHECK,
            "balance-001",
        )
        assert result.passed is True
        assert result.check_type == RiskCheckType.BALANCE_CHECK
        assert result.check_id == "balance-001"
        assert result.reason == ""

    def test_fail_result_factory(self) -> None:
        result = RiskCheckResult.fail_result(
            RiskCheckType.MARGIN_CHECK,
            "margin-001",
            "保证金不足",
            threshold="1000",
            actual="500",
        )
        assert result.passed is False
        assert result.check_type == RiskCheckType.MARGIN_CHECK
        assert result.reason == "保证金不足"
        assert result.threshold == "1000"
        assert result.actual == "500"

    def test_is_frozen(self) -> None:
        result = RiskCheckResult.pass_result(RiskCheckType.BALANCE_CHECK, "test")
        try:
            result.passed = False  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass


class TestRiskRuleABC:
    """RiskRule 抽象基类测试。"""

    def test_cannot_instantiate_directly(self) -> None:
        with pytest.raises(TypeError):
            RiskRule()  # type: ignore[abstract]

    def test_concrete_implementation_works(self) -> None:
        class AlwaysPassRule(RiskRule):
            @property
            def check_id(self) -> str:
                return "always-pass"

            @property
            def check_type(self) -> RiskCheckType:
                return RiskCheckType.BALANCE_CHECK

            def check(self, **kwargs: object) -> RiskCheckResult:
                return RiskCheckResult.pass_result(self.check_type, self.check_id)

        rule = AlwaysPassRule()
        result = rule.check()
        assert result.passed is True
        assert rule.check_id == "always-pass"
        assert rule.check_type == RiskCheckType.BALANCE_CHECK
