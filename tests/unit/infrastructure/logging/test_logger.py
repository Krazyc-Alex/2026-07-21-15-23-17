"""StructuredLogger 单元测试。

测试 xpr.infrastructure.logging.logger 中的：
- StructuredLogger 包装器
- get_logger 工厂函数
- **kwargs 到 _structured 的转换
- 日志级别控制
"""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import MagicMock

import pytest

from xpr.infrastructure.logging.logger import StructuredLogger, get_logger


class TestGetLogger:
    """get_logger 工厂函数测试。"""

    def test_returns_structured_logger(self) -> None:
        """get_logger 返回 StructuredLogger 实例。"""
        logger = get_logger("test.module")
        assert isinstance(logger, StructuredLogger)

    def test_name_matches(self) -> None:
        """logger 名称匹配传入参数。"""
        logger = get_logger("my.test.module")
        assert logger.name == "my.test.module"

    def test_same_name_returns_wrapper_same_logger(self) -> None:
        """相同名称返回的包装器包装同一个底层 logger。"""
        logger1 = get_logger("test.same")
        logger2 = get_logger("test.same")
        # 底层 logging.Logger 是同一个实例
        assert logger1._logger is logger2._logger


class TestStructuredLoggerMethods:
    """StructuredLogger 各级别日志方法测试。"""

    @pytest.fixture
    def mock_logger(self) -> MagicMock:
        """创建 mock logging.Logger。"""
        mock = MagicMock(spec=logging.Logger)
        mock.isEnabledFor.return_value = True
        mock.name = "test.mock"
        mock.level = logging.INFO
        return mock

    @pytest.fixture
    def structured_logger(self, mock_logger: MagicMock) -> StructuredLogger:
        """创建包装 mock logger 的 StructuredLogger。"""
        return StructuredLogger(mock_logger)

    def test_debug_calls_underlying_debug(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """debug 方法调用底层 logger.debug。"""
        structured_logger.debug("debug msg", key="value")
        mock_logger.debug.assert_called_once_with(
            "debug msg", extra={"_structured": {"key": "value"}}
        )

    def test_info_calls_underlying_info(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """info 方法调用底层 logger.info。"""
        structured_logger.info("info msg", key="value")
        mock_logger.info.assert_called_once_with(
            "info msg", extra={"_structured": {"key": "value"}}
        )

    def test_warning_calls_underlying_warning(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """warning 方法调用底层 logger.warning。"""
        structured_logger.warning("warning msg", key="value")
        mock_logger.warning.assert_called_once_with(
            "warning msg", extra={"_structured": {"key": "value"}}
        )

    def test_error_calls_underlying_error(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """error 方法调用底层 logger.error。"""
        structured_logger.error("error msg", key="value")
        mock_logger.error.assert_called_once_with(
            "error msg", extra={"_structured": {"key": "value"}}
        )

    def test_critical_calls_underlying_critical(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """critical 方法调用底层 logger.critical。"""
        structured_logger.critical("critical msg", key="value")
        mock_logger.critical.assert_called_once_with(
            "critical msg", extra={"_structured": {"key": "value"}}
        )

    def test_exception_calls_with_exc_info(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """exception 方法带 exc_info=True 调用。"""
        structured_logger.exception("exception msg", key="value")
        mock_logger.error.assert_called_once_with(
            "exception msg", exc_info=True, extra={"_structured": {"key": "value"}}
        )

    def test_log_method_calls_underlying_log(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """log 方法调用底层 logger.log。"""
        structured_logger.log(logging.WARNING, "log msg", key="value")
        mock_logger.log.assert_called_once_with(
            logging.WARNING, "log msg", extra={"_structured": {"key": "value"}}
        )

    def test_no_kwargs_passes_empty_dict(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """无 kwargs 时 _structured 为空字典。"""
        structured_logger.info("no kwargs")
        mock_logger.info.assert_called_once_with("no kwargs", extra={"_structured": {}})

    def test_multiple_kwargs(
        self, structured_logger: StructuredLogger, mock_logger: MagicMock
    ) -> None:
        """多个 kwargs 全部传入 _structured。"""
        structured_logger.info(
            "multi",
            order_id="123",
            symbol="XRP-USDT-SWAP",
            side="buy",
            size=10,
            price=0.5234,
        )
        _, kwargs = mock_logger.info.call_args
        structured_data: dict[str, Any] = kwargs["extra"]["_structured"]
        assert structured_data["order_id"] == "123"
        assert structured_data["symbol"] == "XRP-USDT-SWAP"
        assert structured_data["side"] == "buy"
        assert structured_data["size"] == 10
        assert structured_data["price"] == 0.5234


class TestStructuredLoggerLevelControl:
    """StructuredLogger 日志级别控制测试。"""

    def test_is_enabled_for(self) -> None:
        """is_enabled_for 正确反映底层 logger 级别。"""
        real_logger = logging.getLogger("test.enabled")
        real_logger.setLevel(logging.WARNING)
        wrapper = StructuredLogger(real_logger)

        assert wrapper.is_enabled_for(logging.WARNING) is True
        assert wrapper.is_enabled_for(logging.ERROR) is True
        assert wrapper.is_enabled_for(logging.DEBUG) is False

    def test_set_level(self) -> None:
        """set_level 正确设置底层 logger 级别。"""
        real_logger = logging.getLogger("test.setlevel")
        wrapper = StructuredLogger(real_logger)

        wrapper.set_level(logging.DEBUG)
        assert real_logger.level == logging.DEBUG
        assert wrapper.level == logging.DEBUG

    def test_set_level_by_string(self) -> None:
        """set_level 接受字符串级别。"""
        real_logger = logging.getLogger("test.setlevel_str")
        wrapper = StructuredLogger(real_logger)

        wrapper.set_level("ERROR")
        assert real_logger.level == logging.ERROR

    def test_skipped_when_not_enabled(self) -> None:
        """日志级别未达到时不调用底层 logger。"""
        mock_logger = MagicMock(spec=logging.Logger)
        mock_logger.isEnabledFor.return_value = False
        wrapper = StructuredLogger(mock_logger)

        wrapper.info("should skip", key="value")
        mock_logger.info.assert_not_called()
        mock_logger.debug.assert_not_called()

    def test_level_property(self) -> None:
        """level 属性返回底层 logger 级别。"""
        real_logger = logging.getLogger("test.level_prop")
        real_logger.setLevel(logging.ERROR)
        wrapper = StructuredLogger(real_logger)
        assert wrapper.level == logging.ERROR


class TestStructuredLoggerIntegration:
    """StructuredLogger 与 formatter 的集成测试。"""

    def test_structured_logger_with_json_formatter(self) -> None:
        """StructuredLogger + JSON formatter 输出正确的 JSON。"""
        import json

        from xpr.infrastructure.logging.formatter import StructuredJSONFormatter

        # 创建独立的 logger 避免影响全局状态
        test_logger = logging.getLogger("test.integration.json")
        test_logger.handlers.clear()
        test_logger.setLevel(logging.DEBUG)

        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJSONFormatter())
        test_logger.addHandler(handler)

        # 捕获输出
        import io

        capture = io.StringIO()
        handler.stream = capture

        wrapper = StructuredLogger(test_logger)
        wrapper.info(
            "订单提交成功",
            order_id="ORD-001",
            symbol="XRP-USDT-SWAP",
            side="buy",
            size=10,
        )

        output = capture.getvalue().strip()
        data = json.loads(output)
        assert data["message"] == "订单提交成功"
        assert data["order_id"] == "ORD-001"
        assert data["symbol"] == "XRP-USDT-SWAP"
        assert data["side"] == "buy"
        assert data["size"] == 10

        # 清理
        test_logger.handlers.clear()
