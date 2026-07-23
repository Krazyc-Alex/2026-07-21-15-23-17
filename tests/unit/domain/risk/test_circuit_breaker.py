"""熔断器测试 — circuit_breaker.py。

验证 CircuitBreakerState 枚举、CircuitBreaker 状态机。
"""

from __future__ import annotations

from xpr.domain.risk.circuit_breaker import CircuitBreaker, CircuitBreakerState
from xpr.domain.shared.types import Timestamp


class TestCircuitBreakerState:
    """CircuitBreakerState 枚举测试。"""

    def test_four_states_exist(self) -> None:
        assert len(list(CircuitBreakerState)) == 4

    def test_normal_allows_trading(self) -> None:
        assert CircuitBreakerState.NORMAL.allows_trading is True

    def test_tripped_not_allows_trading(self) -> None:
        assert CircuitBreakerState.TRIPPED.allows_trading is False

    def test_normal_allows_closing(self) -> None:
        assert CircuitBreakerState.NORMAL.allows_closing is True

    def test_tripped_allows_closing(self) -> None:
        assert CircuitBreakerState.TRIPPED.allows_closing is True

    def test_emergency_not_allows_closing(self) -> None:
        assert CircuitBreakerState.EMERGENCY_STOP.allows_closing is False

    def test_emergency_is_emergency(self) -> None:
        assert CircuitBreakerState.EMERGENCY_STOP.is_emergency is True

    def test_normal_not_emergency(self) -> None:
        assert CircuitBreakerState.NORMAL.is_emergency is False


class TestCircuitBreaker:
    """CircuitBreaker 实体测试。"""

    def test_default_state_normal(self) -> None:
        cb = CircuitBreaker()
        assert cb.state == CircuitBreakerState.NORMAL
        assert cb.is_normal is True
        assert cb.is_tripped is False

    def test_trip_from_normal(self) -> None:
        cb = CircuitBreaker()
        cb.trip("日亏损超限", Timestamp(1700000000000))
        assert cb.state == CircuitBreakerState.TRIPPED
        assert cb.is_tripped is True
        assert cb.trip_reason == "日亏损超限"
        assert cb.trip_count == 1

    def test_trip_from_recovering(self) -> None:
        cb = CircuitBreaker(state=CircuitBreakerState.RECOVERING)
        cb.trip("回撤超限", Timestamp(1700000000000))
        assert cb.state == CircuitBreakerState.TRIPPED
        assert cb.trip_count == 1

    def test_trip_from_emergency_ignored(self) -> None:
        cb = CircuitBreaker(state=CircuitBreakerState.EMERGENCY_STOP, trip_count=1)
        cb.trip("另一个触发", Timestamp(1700000000000))
        assert cb.state == CircuitBreakerState.EMERGENCY_STOP
        assert cb.trip_count == 1  # 未增加

    def test_emergency_stop_from_normal(self) -> None:
        cb = CircuitBreaker()
        cb.emergency_stop("手动紧急停止", Timestamp(1700000000000))
        assert cb.state == CircuitBreakerState.EMERGENCY_STOP
        assert cb.trip_reason == "手动紧急停止"
        assert cb.trip_count == 1

    def test_emergency_stop_from_tripped(self) -> None:
        cb = CircuitBreaker(state=CircuitBreakerState.TRIPPED, trip_count=2)
        cb.emergency_stop("升级紧急", Timestamp(1700000000000))
        assert cb.state == CircuitBreakerState.EMERGENCY_STOP
        assert cb.trip_count == 3

    def test_reset_after_cooldown(self) -> None:
        cb = CircuitBreaker(cooldown_ms=300_000)
        cb.trip("测试", Timestamp(1700000000000))
        # 冷却时间已过
        cb.reset(Timestamp(1700000000000 + 400_000))
        assert cb.state == CircuitBreakerState.RECOVERING
        assert cb.trip_reason == ""

    def test_reset_before_cooldown_ignored(self) -> None:
        cb = CircuitBreaker(cooldown_ms=300_000)
        cb.trip("测试", Timestamp(1700000000000))
        # 冷却时间未过
        cb.reset(Timestamp(1700000000000 + 100_000))
        assert cb.state == CircuitBreakerState.TRIPPED

    def test_reset_from_normal_ignored(self) -> None:
        cb = CircuitBreaker()
        cb.reset(Timestamp(1700000000000))
        assert cb.state == CircuitBreakerState.NORMAL

    def test_confirm_recovered_from_recovering(self) -> None:
        cb = CircuitBreaker(state=CircuitBreakerState.RECOVERING)
        cb.confirm_recovered()
        assert cb.state == CircuitBreakerState.NORMAL

    def test_confirm_recovered_from_normal_ignored(self) -> None:
        cb = CircuitBreaker(state=CircuitBreakerState.NORMAL)
        cb.confirm_recovered()
        assert cb.state == CircuitBreakerState.NORMAL
