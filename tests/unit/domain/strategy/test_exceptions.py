"""策略异常测试 — exceptions.py。

验证 StrategyError 异常层次、属性、继承关系。
"""

from __future__ import annotations

from xpr.domain.strategy.exceptions import (
    InvalidSignalError,
    InvalidStrategyStateError,
    SizingError,
    StrategyError,
)


class TestStrategyError:
    """StrategyError 基类测试。"""

    def test_message_and_detail(self) -> None:
        err = StrategyError("测试错误", detail="详细信息")
        assert err.message == "测试错误"
        assert err.detail == "详细信息"

    def test_default_detail_empty(self) -> None:
        err = StrategyError("test")
        assert err.detail == ""

    def test_is_exception(self) -> None:
        err = StrategyError("test")
        assert isinstance(err, Exception)


class TestInvalidSignalError:
    """InvalidSignalError 测试。"""

    def test_creation(self) -> None:
        err = InvalidSignalError("强度超出范围")
        assert "无效信号" in err.message
        assert err.reason == "强度超出范围"

    def test_inherits_strategy_error(self) -> None:
        err = InvalidSignalError("test")
        assert isinstance(err, StrategyError)


class TestInvalidStrategyStateError:
    """InvalidStrategyStateError 测试。"""

    def test_creation(self) -> None:
        err = InvalidStrategyStateError("wait_signal", "managing")
        assert "非法策略状态转换" in err.message
        assert err.from_state == "wait_signal"
        assert err.to_state == "managing"

    def test_inherits_strategy_error(self) -> None:
        err = InvalidStrategyStateError("a", "b")
        assert isinstance(err, StrategyError)


class TestSizingError:
    """SizingError 测试。"""

    def test_creation(self) -> None:
        err = SizingError("余额不足无法计算仓位")
        assert "仓位计算错误" in err.message
        assert err.reason == "余额不足无法计算仓位"

    def test_inherits_strategy_error(self) -> None:
        err = SizingError("test")
        assert isinstance(err, StrategyError)
