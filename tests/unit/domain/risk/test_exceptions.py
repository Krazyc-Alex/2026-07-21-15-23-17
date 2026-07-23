"""风控异常测试 — exceptions.py。

验证 RiskError 异常层次、属性、继承关系。
"""

from __future__ import annotations

from xpr.domain.risk.exceptions import (
    CircuitBreakerTrippedError,
    EmergencyStopError,
    RiskCheckFailedError,
    RiskError,
)


class TestRiskError:
    """RiskError 基类测试。"""

    def test_message_and_detail(self) -> None:
        err = RiskError("测试错误", detail="详细信息")
        assert err.message == "测试错误"
        assert err.detail == "详细信息"

    def test_default_detail_empty(self) -> None:
        err = RiskError("test")
        assert err.detail == ""

    def test_is_exception(self) -> None:
        err = RiskError("test")
        assert isinstance(err, Exception)


class TestRiskCheckFailedError:
    """RiskCheckFailedError 测试。"""

    def test_creation(self) -> None:
        err = RiskCheckFailedError("balance-001", "余额不足")
        assert "风控检查未通过" in err.message
        assert err.check_id == "balance-001"
        assert err.reason == "余额不足"

    def test_inherits_risk_error(self) -> None:
        err = RiskCheckFailedError("id", "reason")
        assert isinstance(err, RiskError)


class TestCircuitBreakerTrippedError:
    """CircuitBreakerTrippedError 测试。"""

    def test_creation(self) -> None:
        err = CircuitBreakerTrippedError("日亏损超限")
        assert "熔断器触发" in err.message
        assert err.trigger_reason == "日亏损超限"

    def test_inherits_risk_error(self) -> None:
        err = CircuitBreakerTrippedError("reason")
        assert isinstance(err, RiskError)


class TestEmergencyStopError:
    """EmergencyStopError 测试。"""

    def test_creation(self) -> None:
        err = EmergencyStopError("手动触发")
        assert "紧急停止" in err.message
        assert err.reason == "手动触发"

    def test_inherits_risk_error(self) -> None:
        err = EmergencyStopError("reason")
        assert isinstance(err, RiskError)
