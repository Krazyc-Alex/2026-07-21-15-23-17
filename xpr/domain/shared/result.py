"""Result 类型 — 函数式错误处理。

使用 TypeAlias 显式声明联合类型，满足 mypy --strict（P0-003 修正）。
依据 AI-060（错误用 Result 返回，异常用于不可恢复场景）。

用法：
    def divide(a: Decimal, b: Decimal) -> Result[Decimal, str]:
        if b == 0:
            return Failure("DIV_BY_ZERO", "除数不能为零")
        return Success(a / b)

    result = divide(Decimal("10"), Decimal("2"))
    if isinstance(result, Success):
        print(result.value)  # 5
    else:
        print(result.reason)  # 错误原因
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeAlias, TypeVar

T = TypeVar("T")
E = TypeVar("E")


@dataclass(frozen=True)
class Success(Generic[T]):
    """成功结果。

    不可变值对象，携带成功返回的值。

    Attributes:
        value: 成功携带的值。
    """

    value: T


@dataclass(frozen=True)
class Failure(Generic[E]):
    """失败结果。

    不可变值对象，携带错误码和人类可读的失败原因。

    Attributes:
        error: 错误码（枚举值或字符串）。
        reason: 人类可读的失败原因。
    """

    error: E
    reason: str


# 显式 TypeAlias 声明，满足 mypy --strict（P0-003）
Result: TypeAlias = Success[T] | Failure[E]
"""函数式错误处理联合类型。

    Result[T, E] = Success[T] | Failure[E]

使用 isinstance(result, Success) 进行模式匹配。
"""
