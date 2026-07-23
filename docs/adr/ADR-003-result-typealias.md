# ADR-003: Result 类型使用 TypeAlias

- **状态**: Accepted
- **日期**: 2026-07-22
- **决策者**: XPR Team
- **规范依据**: P0-003 修正, CODE-030

## 上下文

系统需要一种统一的类型来表达操作的成功/失败。Python 3.12 引入了 `type` 语句（PEP 695），但：

1. `type` 语句生成的类型别名在 mypy --strict 下行为不完全稳定
2. 项目要求 mypy --strict 零错误，且 ruff 的 UP040 规则会建议将 `TypeAlias` 替换为 `type` 语句
3. 需要一个明确的、可逆的决策来处理 ruff 规则与 mypy 要求的冲突

## 决策

使用 `TypeAlias` 显式声明 Result 联合类型，并在 ruff 中忽略 UP040 规则：

```python
from typing import Generic, TypeAlias, TypeVar

T = TypeVar("T")
E = TypeVar("E", bound=Exception)

Result: TypeAlias = Success[T] | Failure[E]
```

**ruff 配置**（pyproject.toml）：
```toml
ignore = [
    "UP040",  # TypeAlias -> type (P0-003 explicitly requires TypeAlias pattern)
]
```

## 结果

**正面**：
- mypy --strict 完全兼容，66 文件零错误
- 类型推断准确：`Result[str, OrderError]` 在 match/isinstance 后正确收窄
- 代码可读性高：`TypeAlias` 关键字明确表达了"这是一个类型别名"

**负面**：
- 未使用 Python 3.12 的 `type` 语法糖，代码略显冗长
- ruff UP040 规则被全局忽略（但仅影响 TypeAlias 模式，不影响其他 UP 规则）
- 未来 mypy 完全支持 `type` 语句后，可能需要 Supersede 本 ADR
