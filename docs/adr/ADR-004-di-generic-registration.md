# ADR-004: DI 容器 Generic 类型注册

- **状态**: Accepted
- **日期**: 2026-07-22
- **决策者**: XPR Team
- **规范依据**: P0-005 修正, ARCH-065 ~ ARCH-066

## 上下文

系统需要依赖注入容器来管理服务生命周期。M1 阶段的 DI 容器需要：

1. 类型安全的注册和解析（编译期检查，而非运行时字典查找）
2. 支持按类型注册（`DIContainer.register(MarketDataPort, OKXMarketAdapter)`）
3. 支持按字符串 key 注册（用于配置驱动的服务名）
4. resolve 返回值应具有正确的静态类型（而非 `Any`）

原始设计使用 `str` 作为 key、返回 `Any`，导致类型安全丧失。

## 决策

使用 `Type[T] | str` 作为注册 key，`resolve` 返回 `T`，采用 `Generic` + `TypeVar` 模式：

```python
T = TypeVar("T")

class DIContainer:
    def register(self, key: Type[T] | str, factory: Callable[[], T]) -> None: ...
    def resolve(self, key: Type[T] | str) -> T: ...
```

**ruff 配置**（pyproject.toml）：
```toml
ignore = [
    "UP046",  # Generic subclass -> type parameters (P0-005 explicitly requires Generic pattern)
]
```

**mypy 配置**（pyproject.toml）：
```toml
[[tool.mypy.overrides]]
module = "xpr.infrastructure.di.container"
disallow_any_explicit = false  # DI 容器内部需要 Any 做工厂存储
```

## 结果

**正面**：
- `container.resolve(MarketDataPort)` 返回 `MarketDataPort`，而非 `Any`
- 重复注册抛 `ValueError`，防止意外的服务覆盖
- `has()` 方法支持安全查询，不抛异常

**负面**：
- ruff UP046 规则被全局忽略（仅影响 Generic 子类模式）
- DI 容器内部使用 `Any` 存储工厂函数（AI-030 红线允许 DI 层使用 Any）
- 比 `type` 语句语法更冗长，但兼容性更好
