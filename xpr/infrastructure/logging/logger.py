"""StructuredLogger — 支持结构化字段的标准日志包装器。

依据 CODE-081（日志必须用结构化字段 key=value，禁止 f-string 拼接）。
包装标准 logging.Logger，接受 **kwargs 作为结构化字段，
内部通过 extra={"_structured": kwargs} 传递给 formatter。

用法::

    logger = get_logger(__name__)
    logger.info("订单提交成功", order_id="123", symbol="XRP-USDT-SWAP", side="buy")
    logger.error("API 调用失败", endpoint="/api/v5/order", status=500, retry_count=3)

领域层（domain/）可直接使用标准 logging.getLogger(__name__)，
formatter 会自动提取 extra= 中的字段。
StructuredLogger 供用例层和基础设施层使用，提供更简洁的 API。
"""

from __future__ import annotations

import logging
from typing import Any


class StructuredLogger:
    """结构化日志记录器，包装标准 logging.Logger。

    支持 **kwargs 作为结构化字段，避免 f-string 拼接（CODE-081）。
    kwargs 通过 extra={"_structured": kwargs} 传递给底层 logger，
    由 StructuredJSONFormatter / ConsoleFormatter 提取并格式化。

    Attributes:
        _logger: 被包装的标准 logging.Logger。
    """

    def __init__(self, logger: logging.Logger) -> None:
        """初始化 StructuredLogger。

        Args:
            logger: 被包装的标准 logging.Logger。
        """
        self._logger = logger

    @property
    def name(self) -> str:
        """logger 名称。"""
        return self._logger.name

    @property
    def level(self) -> int:
        """日志级别。"""
        return self._logger.level

    def set_level(self, level: int | str) -> None:
        """设置日志级别。

        Args:
            level: 日志级别（int 或 str）。
        """
        self._logger.setLevel(level)

    def is_enabled_for(self, level: int) -> bool:
        """检查指定级别是否启用。

        Args:
            level: 日志级别。

        Returns:
            True 如果指定级别的日志会被输出。
        """
        return self._logger.isEnabledFor(level)

    def debug(self, msg: str, **kwargs: Any) -> None:
        """记录 DEBUG 级别日志。

        依据 CODE-082：DEBUG 用于调试细节（指标中间值、状态机转换）。

        Args:
            msg: 日志消息。
            **kwargs: 结构化字段（key=value）。
        """
        if self._logger.isEnabledFor(logging.DEBUG):
            self._logger.debug(msg, extra={"_structured": kwargs})

    def info(self, msg: str, **kwargs: Any) -> None:
        """记录 INFO 级别日志。

        依据 CODE-083：INFO 用于正常业务流程（下单/成交/配置加载）。

        Args:
            msg: 日志消息。
            **kwargs: 结构化字段（key=value）。
        """
        if self._logger.isEnabledFor(logging.INFO):
            self._logger.info(msg, extra={"_structured": kwargs})

    def warning(self, msg: str, **kwargs: Any) -> None:
        """记录 WARNING 级别日志。

        依据 CODE-084：WARNING 用于异常但可恢复（风控拒绝、WS 重连）。

        Args:
            msg: 日志消息。
            **kwargs: 结构化字段（key=value）。
        """
        if self._logger.isEnabledFor(logging.WARNING):
            self._logger.warning(msg, extra={"_structured": kwargs})

    def error(self, msg: str, **kwargs: Any) -> None:
        """记录 ERROR 级别日志。

        依据 CODE-085：ERROR 用于异常需关注（API 失败、对账偏差）。

        Args:
            msg: 日志消息。
            **kwargs: 结构化字段（key=value）。
        """
        if self._logger.isEnabledFor(logging.ERROR):
            self._logger.error(msg, extra={"_structured": kwargs})

    def critical(self, msg: str, **kwargs: Any) -> None:
        """记录 CRITICAL 级别日志。

        依据 CODE-086：CRITICAL 用于资金安全/系统不可用（熔断、紧急停止）。

        Args:
            msg: 日志消息。
            **kwargs: 结构化字段（key=value）。
        """
        if self._logger.isEnabledFor(logging.CRITICAL):
            self._logger.critical(msg, extra={"_structured": kwargs})

    def exception(self, msg: str, **kwargs: Any) -> None:
        """记录 ERROR 级别日志，附带异常堆栈。

        必须在 except 块内调用，自动使用 sys.exc_info() 获取异常信息。

        Args:
            msg: 日志消息。
            **kwargs: 结构化字段（key=value）。
        """
        if self._logger.isEnabledFor(logging.ERROR):
            self._logger.error(msg, exc_info=True, extra={"_structured": kwargs})

    def log(self, level: int, msg: str, **kwargs: Any) -> None:
        """记录指定级别的日志。

        Args:
            level: 日志级别（logging.DEBUG 等）。
            msg: 日志消息。
            **kwargs: 结构化字段（key=value）。
        """
        if self._logger.isEnabledFor(level):
            self._logger.log(level, msg, extra={"_structured": kwargs})


def get_logger(name: str) -> StructuredLogger:
    """获取 StructuredLogger 实例。

    工厂函数，按名称获取或创建 logger。
    用法::

        logger = get_logger(__name__)
        logger.info("配置加载完成", env="development", version="1.0.0")

    Args:
        name: logger 名称，通常传 __name__。

    Returns:
        StructuredLogger 实例。
    """
    return StructuredLogger(logging.getLogger(name))
