"""日志上下文管理模块单元测试。

测试 xpr.infrastructure.logging.context 中的：
- get_trace_id / set_trace_id
- get_log_context
- generate_trace_id
- log_context 上下文管理器
- bind_context / reset_log_context
"""

from __future__ import annotations

import re

import pytest

from xpr.infrastructure.logging.context import (
    bind_context,
    generate_trace_id,
    get_log_context,
    get_trace_id,
    log_context,
    reset_log_context,
    set_trace_id,
)


class TestGetSetTraceId:
    """trace_id 获取与设置测试。"""

    def test_default_trace_id_is_none(self) -> None:
        """默认 trace_id 为 None。"""
        assert get_trace_id() is None

    def test_set_and_get_trace_id(self) -> None:
        """设置后可获取 trace_id。"""
        set_trace_id("test-trace-123")
        assert get_trace_id() == "test-trace-123"

    def test_set_trace_id_to_none(self) -> None:
        """设置 trace_id 为 None。"""
        set_trace_id("temp-id")
        set_trace_id(None)
        assert get_trace_id() is None


class TestGetLogContext:
    """日志上下文字段获取测试。"""

    def test_default_log_context_empty(self) -> None:
        """默认上下文为空字典。"""
        ctx = get_log_context()
        assert ctx == {}

    def test_log_context_returns_copy(self) -> None:
        """get_log_context 返回副本，修改不影响原始。"""
        with log_context(order_id="123"):
            ctx = get_log_context()
            ctx["order_id"] = "modified"
            # 原始上下文不受影响
            assert get_log_context()["order_id"] == "123"


class TestGenerateTraceId:
    """trace_id 生成测试。"""

    def test_generate_unique_ids(self) -> None:
        """两次生成产生不同的 ID。"""
        id1 = generate_trace_id()
        id2 = generate_trace_id()
        assert id1 != id2

    def test_generate_trace_id_format(self) -> None:
        """trace_id 为 32 字符十六进制字符串。"""
        tid = generate_trace_id()
        assert len(tid) == 32
        assert re.match(r"^[0-9a-f]{32}$", tid) is not None

    def test_generate_trace_id_is_str(self) -> None:
        """trace_id 为字符串类型。"""
        tid = generate_trace_id()
        assert isinstance(tid, str)


class TestLogContext:
    """log_context 上下文管理器测试。"""

    def test_auto_generate_trace_id(self) -> None:
        """未提供 trace_id 时自动生成。"""
        with log_context() as ctx:
            tid = get_trace_id()
            assert tid is not None
            assert len(tid) == 32
            assert ctx["trace_id"] == tid

    def test_provided_trace_id(self) -> None:
        """提供 trace_id 时使用提供的值。"""
        with log_context(trace_id="custom-trace-id") as ctx:
            assert get_trace_id() == "custom-trace-id"
            assert ctx["trace_id"] == "custom-trace-id"

    def test_context_fields(self) -> None:
        """额外字段通过 kwargs 注入。"""
        with log_context(order_id="ORD-001", request_id="REQ-001") as ctx:
            assert ctx["order_id"] == "ORD-001"
            assert ctx["request_id"] == "REQ-001"
            # get_log_context 也包含这些字段
            log_ctx = get_log_context()
            assert log_ctx["order_id"] == "ORD-001"
            assert log_ctx["request_id"] == "REQ-001"

    def test_trace_id_restored_after_exit(self) -> None:
        """退出后 trace_id 恢复为之前的值。"""
        set_trace_id("outer-id")
        with log_context(trace_id="inner-id"):
            assert get_trace_id() == "inner-id"
        assert get_trace_id() == "outer-id"

    def test_fields_restored_after_exit(self) -> None:
        """退出后上下文字段恢复。"""
        with log_context(outer_field="outer"):
            with log_context(inner_field="inner"):
                ctx = get_log_context()
                assert ctx["outer_field"] == "outer"
                assert ctx["inner_field"] == "inner"
            # 内层退出后，内层字段消失
            ctx = get_log_context()
            assert ctx["outer_field"] == "outer"
            assert "inner_field" not in ctx

    def test_nested_contexts(self) -> None:
        """嵌套上下文管理器正确工作。"""
        with log_context(trace_id="level-1", field_a="a") as ctx1:
            assert ctx1["trace_id"] == "level-1"
            assert ctx1["field_a"] == "a"

            with log_context(trace_id="level-2", field_b="b") as ctx2:
                assert ctx2["trace_id"] == "level-2"
                assert ctx2["field_a"] == "a"  # 继承外层
                assert ctx2["field_b"] == "b"

            # 恢复到 level-1
            assert get_trace_id() == "level-1"

    def test_inner_overrides_outer_field(self) -> None:
        """内层上下文覆盖外层同名字段。"""
        with log_context(order_id="outer"):
            assert get_log_context()["order_id"] == "outer"
            with log_context(order_id="inner"):
                assert get_log_context()["order_id"] == "inner"
            assert get_log_context()["order_id"] == "outer"

    def test_exception_still_restores_context(self) -> None:
        """异常情况下上下文仍正确恢复。"""
        set_trace_id("before")
        with (
            pytest.raises(ValueError, match="test error"),
            log_context(trace_id="during"),
        ):
            raise ValueError("test error")
        assert get_trace_id() == "before"

    def test_yields_dict_contains_trace_id(self) -> None:
        """yield 的字典包含 trace_id。"""
        with log_context(trace_id="yield-test", key="value") as ctx:
            assert "trace_id" in ctx
            assert ctx["trace_id"] == "yield-test"
            assert ctx["key"] == "value"


class TestBindResetContext:
    """bind_context / reset_log_context 测试。"""

    def test_bind_context_adds_fields(self) -> None:
        """bind_context 添加字段到当前上下文。"""
        token = bind_context(service="okx", version="1.0")
        try:
            ctx = get_log_context()
            assert ctx["service"] == "okx"
            assert ctx["version"] == "1.0"
        finally:
            reset_log_context(token)

    def test_reset_log_context_restores(self) -> None:
        """reset_log_context 恢复到之前状态。"""
        token = bind_context(temp_field="temp")
        reset_log_context(token)
        ctx = get_log_context()
        assert "temp_field" not in ctx

    def test_bind_context_merges(self) -> None:
        """bind_context 合并而非替换现有字段。"""
        token1 = bind_context(field_a="a")
        try:
            token2 = bind_context(field_b="b")
            try:
                ctx = get_log_context()
                assert ctx["field_a"] == "a"
                assert ctx["field_b"] == "b"
            finally:
                reset_log_context(token2)
        finally:
            reset_log_context(token1)
