"""Result 类型测试 — result.py（P0-003 验收）。

验证 TypeAlias 声明、Success/Failure 不可变性、模式匹配。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.shared.result import Failure, Result, Success


class TestSuccess:
    """Success 结果测试。"""

    def test_success_holds_value(self) -> None:
        # Arrange & Act
        result = Success(Decimal("42"))

        # Assert
        assert result.value == Decimal("42")

    def test_success_is_frozen(self) -> None:
        # Arrange
        result = Success(Decimal("42"))

        # Act & Assert
        try:
            result.value = Decimal("99")  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass

    def test_success_equality(self) -> None:
        # Arrange & Act
        a = Success(Decimal("42"))
        b = Success(Decimal("42"))
        c = Success(Decimal("99"))

        # Assert
        assert a == b
        assert a != c


class TestFailure:
    """Failure 结果测试。"""

    def test_failure_holds_error_and_reason(self) -> None:
        # Arrange & Act
        result = Failure("DIV_BY_ZERO", "除数不能为零")

        # Assert
        assert result.error == "DIV_BY_ZERO"
        assert result.reason == "除数不能为零"

    def test_failure_is_frozen(self) -> None:
        # Arrange
        result = Failure("ERR", "原因")

        # Act & Assert
        try:
            result.error = "OTHER"  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass

    def test_failure_equality(self) -> None:
        # Arrange & Act
        a = Failure("ERR", "原因")
        b = Failure("ERR", "原因")
        c = Failure("OTHER", "原因")

        # Assert
        assert a == b
        assert a != c


class TestResultTypeAlias:
    """Result TypeAlias 测试（P0-003 验收）。"""

    def test_result_can_be_success(self) -> None:
        # Arrange
        def divide(a: Decimal, b: Decimal) -> Result[Decimal, str]:
            if b == 0:
                return Failure("DIV_BY_ZERO", "除数不能为零")
            return Success(a / b)

        # Act
        result = divide(Decimal("10"), Decimal("2"))

        # Assert
        assert isinstance(result, Success)
        assert result.value == Decimal("5")

    def test_result_can_be_failure(self) -> None:
        # Arrange
        def divide(a: Decimal, b: Decimal) -> Result[Decimal, str]:
            if b == 0:
                return Failure("DIV_BY_ZERO", "除数不能为零")
            return Success(a / b)

        # Act
        result = divide(Decimal("10"), Decimal("0"))

        # Assert
        assert isinstance(result, Failure)
        assert result.error == "DIV_BY_ZERO"

    def test_result_pattern_matching(self) -> None:
        # Arrange
        def safe_parse(value: str) -> Result[int, str]:
            try:
                return Success(int(value))
            except ValueError:
                return Failure("PARSE_ERROR", f"无法解析: {value}")

        # Act & Assert
        ok = safe_parse("42")
        assert isinstance(ok, Success)
        assert ok.value == 42

        err = safe_parse("abc")
        assert isinstance(err, Failure)
        assert err.error == "PARSE_ERROR"

    def test_result_type_alias_exists(self) -> None:
        # Assert — P0-003: Result is a TypeAlias
        from typing import get_type_hints

        # Verify Result is usable as annotation
        def sample() -> Result[int, str]:
            return Success(1)

        hints = get_type_hints(sample)
        assert "return" in hints
