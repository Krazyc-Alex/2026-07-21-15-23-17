"""结构化日志 Formatter 单元测试。

测试 xpr.infrastructure.logging.formatter 中的：
- StructuredJSONFormatter（JSON 格式输出）
- ConsoleFormatter（人类可读格式输出）
- 敏感字段自动脱敏（CODE-090/091）
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

from xpr.infrastructure.logging.context import log_context, set_trace_id
from xpr.infrastructure.logging.formatter import ConsoleFormatter, StructuredJSONFormatter


def _make_record(
    level: int = logging.INFO,
    msg: str = "test message",
    name: str = "test.module",
    extra: dict[str, Any] | None = None,
    exc_info: Any = None,
) -> logging.LogRecord:
    """创建测试用 LogRecord。

    Args:
        level: 日志级别。
        msg: 日志消息。
        name: logger 名称。
        extra: 额外字段。
        exc_info: 异常信息三元组。

    Returns:
        构造的 LogRecord。
    """
    record = logging.LogRecord(
        name=name,
        level=level,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=None,
        exc_info=exc_info,
    )
    if extra:
        for key, value in extra.items():
            setattr(record, key, value)
    return record


class TestStructuredJSONFormatter:
    """StructuredJSONFormatter 测试。"""

    def test_basic_json_fields(self) -> None:
        """JSON 输出包含所有必需字段（CODE-080）。"""
        formatter = StructuredJSONFormatter()
        record = _make_record(msg="hello world", name="test.module")
        output = formatter.format(record)
        data = json.loads(output)

        assert "timestamp" in data
        assert data["level"] == "INFO"
        assert data["logger"] == "test.module"
        assert "module" in data
        assert data["message"] == "hello world"
        assert "trace_id" in data

    def test_timestamp_iso8601_format(self) -> None:
        """时间戳为 ISO 8601 格式。"""
        formatter = StructuredJSONFormatter()
        record = _make_record()
        output = formatter.format(record)
        data = json.loads(output)

        # ISO 8601 格式: YYYY-MM-DDTHH:MM:SS.ffffffZ
        timestamp = data["timestamp"]
        assert timestamp.endswith("Z")
        assert "T" in timestamp

    def test_trace_id_from_context(self) -> None:
        """trace_id 从 ContextVar 获取（TDS-191）。"""
        formatter = StructuredJSONFormatter()
        record = _make_record()
        set_trace_id("trace-abc-123")
        output = formatter.format(record)
        data = json.loads(output)
        assert data["trace_id"] == "trace-abc-123"

    def test_trace_id_none_when_not_set(self) -> None:
        """未设置 trace_id 时输出 None。"""
        formatter = StructuredJSONFormatter()
        record = _make_record()
        output = formatter.format(record)
        data = json.loads(output)
        assert data["trace_id"] is None

    def test_context_fields_merged(self) -> None:
        """上下文字段合并到 JSON 输出。"""
        formatter = StructuredJSONFormatter()
        record = _make_record()
        with log_context(order_id="ORD-001", symbol="XRP-USDT-SWAP"):
            output = formatter.format(record)
            data = json.loads(output)
            assert data["order_id"] == "ORD-001"
            assert data["symbol"] == "XRP-USDT-SWAP"

    def test_extra_fields_extracted(self) -> None:
        """标准 logging 的 extra= 字段被提取到 JSON。"""
        formatter = StructuredJSONFormatter()
        record = _make_record(extra={"custom_field": "custom_value"})
        output = formatter.format(record)
        data = json.loads(output)
        assert data["custom_field"] == "custom_value"

    def test_structured_fields_extracted(self) -> None:
        """StructuredLogger 的 _structured 字段被提取。"""
        formatter = StructuredJSONFormatter()
        record = _make_record(extra={"_structured": {"key1": "val1", "key2": 42}})
        output = formatter.format(record)
        data = json.loads(output)
        assert data["key1"] == "val1"
        assert data["key2"] == 42

    def test_structured_overrides_context(self) -> None:
        """StructuredLogger 字段覆盖同名的上下文字段。"""
        formatter = StructuredJSONFormatter()
        record = _make_record(extra={"_structured": {"order_id": "from_structured"}})
        with log_context(order_id="from_context"):
            output = formatter.format(record)
            data = json.loads(output)
            assert data["order_id"] == "from_structured"

    def test_sensitive_field_masking(self) -> None:
        """敏感字段自动脱敏（CODE-090/091）。"""
        formatter = StructuredJSONFormatter()
        long_secret = "sk-abcdefghijklmnopqrstuvwxyz1234567890"
        record = _make_record(
            extra={
                "_structured": {
                    "api_key": long_secret,
                    "api_secret": long_secret,
                    "passphrase": long_secret,
                    "sign": long_secret,
                    "token": long_secret,
                }
            }
        )
        output = formatter.format(record)
        data = json.loads(output)

        # 脱敏规则：前 4 + *** + 后 4
        expected = f"{long_secret[:4]}***{long_secret[-4:]}"
        assert data["api_key"] == expected
        assert data["api_secret"] == expected
        assert data["passphrase"] == expected
        assert data["sign"] == expected
        assert data["token"] == expected

    def test_short_secret_fully_masked(self) -> None:
        """短密钥（<=8 字符）完全替换为 ***。"""
        formatter = StructuredJSONFormatter()
        record = _make_record(extra={"_structured": {"api_key": "short"}})
        output = formatter.format(record)
        data = json.loads(output)
        assert data["api_key"] == "***"

    def test_non_sensitive_fields_not_masked(self) -> None:
        """非敏感字段不被脱敏。"""
        formatter = StructuredJSONFormatter()
        record = _make_record(
            extra={"_structured": {"order_id": "ORD-123", "symbol": "XRP-USDT-SWAP"}}
        )
        output = formatter.format(record)
        data = json.loads(output)
        assert data["order_id"] == "ORD-123"
        assert data["symbol"] == "XRP-USDT-SWAP"

    def test_exception_info_included(self) -> None:
        """异常信息包含在 JSON 输出中。"""
        formatter = StructuredJSONFormatter()
        try:
            raise ValueError("test exception")
        except ValueError:
            exc_info = sys.exc_info()
        record = _make_record(exc_info=exc_info)
        output = formatter.format(record)
        data = json.loads(output)
        assert "exception" in data
        assert "ValueError" in data["exception"]
        assert "test exception" in data["exception"]

    def test_valid_json_output(self) -> None:
        """输出是有效的 JSON。"""
        formatter = StructuredJSONFormatter()
        record = _make_record(
            msg='message with "quotes" and unicode: 日本語',
            extra={"_structured": {"key": "value"}},
        )
        output = formatter.format(record)
        # 不应抛出 JSONDecodeError
        data = json.loads(output)
        assert data["message"] == 'message with "quotes" and unicode: 日本語'

    def test_custom_date_format(self) -> None:
        """自定义时间戳格式。"""
        formatter = StructuredJSONFormatter(date_format="%Y-%m-%d")
        record = _make_record()
        output = formatter.format(record)
        data = json.loads(output)
        # 只包含日期部分
        assert len(data["timestamp"]) == 10

    def test_level_names(self) -> None:
        """不同级别正确输出。"""
        formatter = StructuredJSONFormatter()
        for level_name, level_num in [
            ("DEBUG", logging.DEBUG),
            ("INFO", logging.INFO),
            ("WARNING", logging.WARNING),
            ("ERROR", logging.ERROR),
            ("CRITICAL", logging.CRITICAL),
        ]:
            record = _make_record(level=level_num)
            output = formatter.format(record)
            data = json.loads(output)
            assert data["level"] == level_name

    def test_nested_dict_sensitive_masking(self) -> None:
        """嵌套字典中的敏感字段也被脱敏。"""
        formatter = StructuredJSONFormatter()
        record = _make_record(
            extra={
                "_structured": {"config": {"api_key": "sk-abcdef1234567890", "other": "visible"}}
            }
        )
        output = formatter.format(record)
        data = json.loads(output)
        assert data["config"]["api_key"] == "sk-a***7890"
        assert data["config"]["other"] == "visible"


class TestConsoleFormatter:
    """ConsoleFormatter 测试。"""

    def test_basic_format(self) -> None:
        """基本格式包含时间和消息。"""
        formatter = ConsoleFormatter(use_color=False)
        record = _make_record(msg="hello console", name="test.module")
        output = formatter.format(record)
        assert "hello console" in output
        assert "INFO" in output
        assert "test.module" in output

    def test_trace_id_in_output(self) -> None:
        """trace_id 出现在输出中（前 8 字符）。"""
        formatter = ConsoleFormatter(use_color=False)
        record = _make_record()
        set_trace_id("abcdef1234567890")
        output = formatter.format(record)
        assert "abcdef12" in output

    def test_trace_id_dash_when_not_set(self) -> None:
        """未设置 trace_id 时显示 '-'。"""
        formatter = ConsoleFormatter(use_color=False)
        record = _make_record()
        output = formatter.format(record)
        assert "[-]" in output

    def test_context_fields_as_key_value(self) -> None:
        """上下文字段以 key=value 格式显示。"""
        formatter = ConsoleFormatter(use_color=False)
        record = _make_record()
        with log_context(order_id="ORD-001"):
            output = formatter.format(record)
            assert "order_id=ORD-001" in output

    def test_sensitive_field_masking(self) -> None:
        """敏感字段在控制台格式中也脱敏。"""
        formatter = ConsoleFormatter(use_color=False)
        long_secret = "sk-abcdefghijklmnopqrstuvwxyz1234567890"
        record = _make_record(extra={"_structured": {"api_key": long_secret}})
        output = formatter.format(record)
        expected = f"{long_secret[:4]}***{long_secret[-4:]}"
        assert f"api_key={expected}" in output
        assert long_secret not in output

    def test_color_codes_when_enabled(self) -> None:
        """启用颜色时输出包含 ANSI 转义码。"""
        formatter = ConsoleFormatter(use_color=True)
        record = _make_record(level=logging.ERROR)
        output = formatter.format(record)
        # ANSI red color code
        assert "\033[31m" in output
        assert "\033[0m" in output

    def test_no_color_codes_when_disabled(self) -> None:
        """禁用颜色时输出不含 ANSI 转义码。"""
        formatter = ConsoleFormatter(use_color=False)
        record = _make_record(level=logging.ERROR)
        output = formatter.format(record)
        assert "\033[" not in output

    def test_exception_in_output(self) -> None:
        """异常信息包含在控制台输出中。"""
        formatter = ConsoleFormatter(use_color=False)
        try:
            raise RuntimeError("console error")
        except RuntimeError:
            exc_info = sys.exc_info()
        record = _make_record(exc_info=exc_info)
        output = formatter.format(record)
        assert "RuntimeError" in output
        assert "console error" in output

    def test_extra_fields_in_output(self) -> None:
        """extra 字段以 key=value 格式显示。"""
        formatter = ConsoleFormatter(use_color=False)
        record = _make_record(extra={"custom_field": "custom_value"})
        output = formatter.format(record)
        assert "custom_field=custom_value" in output

    def test_structured_fields_in_output(self) -> None:
        """StructuredLogger 的 _structured 字段以 key=value 显示。"""
        formatter = ConsoleFormatter(use_color=False)
        record = _make_record(extra={"_structured": {"key1": "val1", "key2": 42}})
        output = formatter.format(record)
        assert "key1=val1" in output
        assert "key2=42" in output
