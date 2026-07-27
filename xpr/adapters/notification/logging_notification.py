"""日志通知适配器 — 最小实现（M8, C3）。

提供 NotificationPort 的受控 paper/dev 实现（仅记录日志，不发送外部告警）。
仅用于 paper/dev，不得进入 LIVE money path。依据 ADR-017 + M8 契约 C3。
"""

from __future__ import annotations

from xpr.domain.shared.types import Symbol
from xpr.infrastructure.logging import get_logger
from xpr.ports.notification_port import NotificationLevel, NotificationPort

__all__ = ["LoggingNotificationAdapter"]

_logger = get_logger(__name__)


class LoggingNotificationAdapter(NotificationPort):
    """最小通知适配器（日志，无外部通道）。

    paper/dev 下将交易/风控告警写入日志；LIVE 应使用真实告警通道实现。
    """

    async def send_notification(
        self,
        title: str,
        message: str,
        level: NotificationLevel = NotificationLevel.INFO,
    ) -> None:
        """发送通知（记录日志）。"""
        _logger.info("通知", title=title, level=level.value, message=message)

    async def send_trade_notification(
        self,
        symbol: Symbol,
        action: str,
        details: str,
    ) -> None:
        """发送交易通知（记录日志）。"""
        _logger.info("交易通知", symbol=str(symbol), action=action, details=details)

    async def send_risk_alert(
        self,
        alert_type: str,
        message: str,
    ) -> None:
        """发送风控告警（记录 warning 日志）。"""
        _logger.warning("风控告警", alert_type=alert_type, message=message)
