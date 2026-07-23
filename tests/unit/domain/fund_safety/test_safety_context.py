"""资金安全上下文测试 — safety_context.py（P1-3 验收）。

验证 FundSafetyContext 重复下单检测、API 频率检测、仓位快照。
"""

from __future__ import annotations

from xpr.domain.fund_safety.safety_context import FundSafetyContext
from xpr.domain.shared.types import Symbol


class TestFundSafetyContextOrders:
    """活跃订单管理测试。"""

    def test_register_order_success(self) -> None:
        ctx = FundSafetyContext()
        assert ctx.register_order("order-001") is True
        assert "order-001" in ctx.active_orders

    def test_register_order_duplicate(self) -> None:
        ctx = FundSafetyContext()
        ctx.register_order("order-001")
        assert ctx.register_order("order-001") is False

    def test_unregister_order(self) -> None:
        ctx = FundSafetyContext()
        ctx.register_order("order-001")
        ctx.unregister_order("order-001")
        assert "order-001" not in ctx.active_orders

    def test_unregister_nonexistent_order(self) -> None:
        ctx = FundSafetyContext()
        # 不抛异常
        ctx.unregister_order("nonexistent")


class TestFundSafetyContextAPICalls:
    """API 调用频率检测测试。"""

    def test_record_api_call_within_limit(self) -> None:
        ctx = FundSafetyContext(max_api_calls_per_minute=60)
        result = ctx.record_api_call(1700000000000)
        assert result is True
        assert ctx.api_call_count == 1

    def test_record_api_call_exceeds_limit(self) -> None:
        ctx = FundSafetyContext(max_api_calls_per_minute=2)
        ctx.record_api_call(1700000000000)
        ctx.record_api_call(1700000000001)
        result = ctx.record_api_call(1700000000002)
        assert result is False
        assert ctx.api_call_count == 3

    def test_record_api_call_resets_after_minute(self) -> None:
        ctx = FundSafetyContext(max_api_calls_per_minute=2)
        ctx.record_api_call(1700000000000)
        ctx.record_api_call(1700000000001)
        # 超过 1 分钟后重置
        result = ctx.record_api_call(1700000000000 + 61_000)
        assert result is True
        assert ctx.api_call_count == 1


class TestFundSafetyContextPosition:
    """仓位快照测试。"""

    def test_update_position_snapshot(self) -> None:
        ctx = FundSafetyContext()
        ctx.update_position_snapshot(Symbol("XRP-USDT-SWAP"), {"size": 10, "side": "long"})
        assert Symbol("XRP-USDT-SWAP") in ctx.position_snapshot
        position = ctx.position_snapshot[Symbol("XRP-USDT-SWAP")]
        assert isinstance(position, dict)
        assert position["size"] == 10


class TestFundSafetyContextReset:
    """reset 方法测试。"""

    def test_reset_clears_all(self) -> None:
        ctx = FundSafetyContext()
        ctx.register_order("order-001")
        ctx.record_api_call(1700000000000)
        ctx.update_position_snapshot(Symbol("XRP-USDT-SWAP"), {"size": 10})

        ctx.reset()

        assert len(ctx.active_orders) == 0
        assert len(ctx.position_snapshot) == 0
        assert ctx.api_call_count == 0
        assert ctx.last_api_call_timestamp == 0

    def test_default_max_api_calls(self) -> None:
        ctx = FundSafetyContext()
        assert ctx.max_api_calls_per_minute == 60
