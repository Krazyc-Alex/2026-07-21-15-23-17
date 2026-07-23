"""依赖注入容器。

根据运行模式注入对应的端口实现（ARCH-065、ARCH-066）。
支持类型注册（Type-based registration）和字符串注册（string-based alias）。

P0-005 修正：key 类型从 str 改为 Type[T] | str，resolve 返回 T，
重复注册抛 ValueError。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")


class ServiceNotFoundError(KeyError):
    """请求的服务未注册。

    当 resolve 一个未注册的 key 时抛出。
    继承 KeyError 以保持与 dict 语义一致。
    """


class DIContainer:
    """依赖注入容器。

    支持:
    - 类型注册（register[T] -> resolve[T]）
    - 工厂注册（register_factory[T] -> 延迟创建）
    - 单例缓存

    推荐使用类型注册方式:
        container.register(MarketDataPort, OKXMarketAdapter())
        adapter = container.resolve(MarketDataPort)

    也兼容字符串别名:
        container.register("market", OKXMarketAdapter())
        adapter = container.resolve("market")

    依据 ARCH-065：DI 容器是依赖注入的唯一实现位置。
    依据 ARCH-066：运行模式 -> 具体实现的映射在此定义。
    """

    def __init__(self) -> None:
        """初始化空的 DI 容器。"""
        self._instances: dict[Any, Any] = {}
        self._factories: dict[Any, Callable[[], Any]] = {}

    def register(self, key: type[T] | str, instance: T) -> None:
        """注册单例实例。

        Args:
            key: 服务标识（类型或字符串别名）。
            instance: 实例对象。

        Raises:
            ValueError: key 已注册。
        """
        if key in self._instances or key in self._factories:
            raise ValueError(f"服务已注册: {key}")
        self._instances[key] = instance

    def register_factory(self, key: type[T] | str, factory: Callable[[], T]) -> None:
        """注册工厂函数（延迟创建单例）。

        首次 resolve 时调用工厂创建实例并缓存。

        Args:
            key: 服务标识（类型或字符串别名）。
            factory: 工厂函数，返回实例。

        Raises:
            ValueError: key 已注册。
        """
        if key in self._instances or key in self._factories:
            raise ValueError(f"服务已注册: {key}")
        self._factories[key] = factory

    def resolve(self, key: type[T] | str) -> T:
        """解析服务。

        优先返回已缓存的单例实例。
        若有工厂且未创建，调用工厂创建并缓存。
        若未注册，抛出 ServiceNotFoundError。

        Args:
            key: 服务标识（类型或字符串别名）。

        Returns:
            服务实例。

        Raises:
            ServiceNotFoundError: 服务未注册。
        """
        if key in self._instances:
            return self._instances[key]  # type: ignore[no-any-return]
        if key in self._factories:
            instance = self._factories[key]()
            self._instances[key] = instance
            del self._factories[key]
            return instance  # type: ignore[no-any-return]
        raise ServiceNotFoundError(f"服务未注册: {key}")

    def has(self, key: type[T] | str) -> bool:
        """检查服务是否已注册。

        Args:
            key: 服务标识。

        Returns:
            True 如果服务已注册（实例或工厂）。
        """
        return key in self._instances or key in self._factories

    def clear(self) -> None:
        """清空所有注册（用于测试）。"""
        self._instances.clear()
        self._factories.clear()
