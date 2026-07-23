"""风控异常层次 — RiskError 及子类。

依据 AI-031（异常有层次）、RISK- 规范。
异常层次：
    RiskError (base)
    ├── RiskCheckFailedError     — 风控检查未通过
    ├── CircuitBreakerTrippedError — 熔断器触发
    └── EmergencyStopError       — 紧急停止
"""

from __future__ import annotations


class RiskError(Exception):
    """风控异常基类。

    所有风控相关异常的根。
    """

    def __init__(self, message: str, *, detail: str = "") -> None:
        """初始化风控异常。

        Args:
            message: 异常摘要信息。
            detail: 详细信息（可选，用于日志记录）。
        """
        super().__init__(message)
        self._message = message
        self._detail = detail

    @property
    def message(self) -> str:
        """异常摘要信息。"""
        return self._message

    @property
    def detail(self) -> str:
        """异常详细信息。"""
        return self._detail


class RiskCheckFailedError(RiskError):
    """风控检查未通过异常。

    前置检查链中某项检查未通过时抛出。
    """

    def __init__(self, check_id: str, reason: str) -> None:
        """初始化风控检查失败异常。

        Args:
            check_id: 检查项 ID。
            reason: 失败原因。
        """
        super().__init__(
            f"风控检查未通过：{check_id} — {reason}",
            detail=f"check_id={check_id}, reason={reason}",
        )
        self.check_id = check_id
        self.reason = reason


class CircuitBreakerTrippedError(RiskError):
    """熔断器触发异常。

    熔断器从 NORMAL 切换到 TRIPPED 状态时抛出。
    """

    def __init__(self, trigger_reason: str) -> None:
        """初始化熔断器触发异常。

        Args:
            trigger_reason: 触发原因。
        """
        super().__init__(
            f"熔断器触发：{trigger_reason}",
            detail=f"trigger_reason={trigger_reason}",
        )
        self.trigger_reason = trigger_reason


class EmergencyStopError(RiskError):
    """紧急停止异常。

    系统执行紧急停止（3 秒内平仓所有持仓）时抛出。
    """

    def __init__(self, reason: str) -> None:
        """初始化紧急停止异常。

        Args:
            reason: 紧急停止原因。
        """
        super().__init__(
            f"紧急停止：{reason}",
            detail=f"reason={reason}",
        )
        self.reason = reason
