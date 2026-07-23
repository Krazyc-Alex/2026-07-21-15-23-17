"""DI 容器测试 — container.py（P0-005 验收）。

验证类型注册、工厂注册、resolve、重复注册检测。
"""

from __future__ import annotations

import pytest

from xpr.infrastructure.di.container import DIContainer, ServiceNotFoundError


class TestDIContainerRegister:
    """register 方法测试（P0-005 验收）。"""

    def test_register_type_instance(self) -> None:
        # P0-005: container.register(Type, instance)
        container = DIContainer()

        class MyService:
            pass

        service = MyService()
        container.register(MyService, service)
        assert container.has(MyService) is True

    def test_register_string_alias(self) -> None:
        container = DIContainer()
        container.register("my-service", "value")
        assert container.has("my-service") is True

    def test_register_duplicate_raises(self) -> None:
        container = DIContainer()

        class MyService:
            pass

        container.register(MyService, MyService())
        with pytest.raises(ValueError, match="服务已注册"):
            container.register(MyService, MyService())

    def test_register_duplicate_factory_raises(self) -> None:
        container = DIContainer()

        class MyService:
            pass

        container.register(MyService, MyService())
        with pytest.raises(ValueError, match="服务已注册"):
            container.register_factory(MyService, MyService)


class TestDIContainerResolve:
    """resolve 方法测试。"""

    def test_resolve_returns_registered_instance(self) -> None:
        # P0-005: container.resolve(Type) -> T
        container = DIContainer()

        class MyService:
            pass

        service = MyService()
        container.register(MyService, service)
        resolved = container.resolve(MyService)
        assert resolved is service

    def test_resolve_string_alias(self) -> None:
        container = DIContainer()
        container.register("alias", 42)
        assert container.resolve("alias") == 42

    def test_resolve_unregistered_raises(self) -> None:
        container = DIContainer()

        class Missing:
            pass

        with pytest.raises(ServiceNotFoundError):
            container.resolve(Missing)

    def test_resolve_unregistered_string_raises(self) -> None:
        container = DIContainer()
        with pytest.raises(ServiceNotFoundError):
            container.resolve("missing")


class TestDIContainerFactory:
    """register_factory 方法测试。"""

    def test_factory_lazy_creation(self) -> None:
        container = DIContainer()
        created = False

        class MyService:
            pass

        def factory() -> MyService:
            nonlocal created
            created = True
            return MyService()

        container.register_factory(MyService, factory)
        assert created is False  # 未创建

        service = container.resolve(MyService)
        assert created is True
        assert isinstance(service, MyService)  # type: ignore[unreachable]

    def test_factory_caches_singleton(self) -> None:
        container = DIContainer()

        class MyService:
            pass

        call_count = 0

        def factory() -> MyService:
            nonlocal call_count
            call_count += 1
            return MyService()

        container.register_factory(MyService, factory)
        first = container.resolve(MyService)
        second = container.resolve(MyService)
        assert first is second
        assert call_count == 1

    def test_factory_resolved_moves_to_instances(self) -> None:
        container = DIContainer()

        class MyService:
            pass

        container.register_factory(MyService, MyService)
        container.resolve(MyService)
        # 工厂已被消费，不再存在
        assert container.has(MyService) is True  # 实例已缓存


class TestDIContainerHas:
    """has 方法测试。"""

    def test_has_registered_instance(self) -> None:
        container = DIContainer()
        container.register("key", "value")
        assert container.has("key") is True

    def test_has_registered_factory(self) -> None:
        container = DIContainer()
        container.register_factory("key", lambda: "value")
        assert container.has("key") is True

    def test_has_not_registered(self) -> None:
        container = DIContainer()
        assert container.has("missing") is False


class TestDIContainerClear:
    """clear 方法测试。"""

    def test_clear_removes_all(self) -> None:
        container = DIContainer()
        container.register("key1", "value1")
        container.register_factory("key2", lambda: "value2")

        container.clear()

        assert container.has("key1") is False
        assert container.has("key2") is False
