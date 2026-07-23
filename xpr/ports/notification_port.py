"""通知端口 — 系统通知的抽象接口。

依据 ARCH-051（通知端口定义）、ARCH-053（端口只依赖领域层）。
端口由适配器层实现（邮件/短信/Webhook/Telegram 等）。

M1 仅定义接口，具体实现在后续 Milestone 完成。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum

from xpr.domain.shared.types import Symbol


class NotificationLevel(Enum):
    """通知级别。

    Attributes:
        INFO: 信息通知（常规事件）。
        WARNING: 警告通知（需关注但不紧急）。
        CRITICAL: 紧急通知（需立即处理，如熔断触发）。
    """

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class NotificationPort(ABC):
    """通知端口抽象基类。

    定义系统通知的统一接口，由适配器层实现。
    用于风控告警、系统异常、交易通知等场景。

    依据 ARCH-051：通知端口是系统唯一的告警抽象边界。
    """

    @abstractmethod
    async def send_notification(
        self,
        title: str,
        message: str,
        level: NotificationLevel = NotificationLevel.INFO,
    ) -> None:
        """发送通知。

        Args:
            title: 通知标题。
            message: 通知内容。
            level: 通知级别（默认 INFO）。
        """

    @abstractmethod
    async def send_trade_notification(
        self,
        symbol: Symbol,
        action: str,
        details: str,
    ) -> None:
        """发送交易通知。

        Args:
            symbol: 交易对。
            action: 操作类型（如 "开多"、"平空"、"撤单"）。
            details: 详细信息。
        """

    @abstractmethod
    async def send_risk_alert(
        self,
        alert_type: str,
        message: str,
    ) -> None:
        """发送风控告警。

        风控告警始终以 CRITICAL 级别发送。

        Args:
            alert_type: 告警类型（如 "circuit_breaker"、"daily_loss_limit"）。
            message: 告警内容。
        """
