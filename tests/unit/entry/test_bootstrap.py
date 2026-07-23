"""ApplicationBootstrap 测试。

验证配置加载、DI 容器组装、环境模式映射、日志系统集成（M3），
以及 M4 数据库引擎 / 会话工厂 / Redis 客户端的装配与释放。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from xpr.domain.shared.environment import RuntimeMode
from xpr.entry.bootstrap import ApplicationBootstrap, _environment_to_mode
from xpr.infrastructure.config import SystemConfig
from xpr.infrastructure.di.container import DIContainer
from xpr.infrastructure.logging.configurator import LoggingConfigurator


class TestEnvironmentToMode:
    """_environment_to_mode 函数测试。"""

    def test_development_maps_to_backtest(self) -> None:
        """development → BACKTEST。"""
        assert _environment_to_mode("development") == RuntimeMode.BACKTEST

    def test_test_maps_to_backtest(self) -> None:
        """test → BACKTEST。"""
        assert _environment_to_mode("test") == RuntimeMode.BACKTEST

    def test_paper_maps_to_paper(self) -> None:
        """paper → PAPER。"""
        assert _environment_to_mode("paper") == RuntimeMode.PAPER

    def test_live_maps_to_live(self) -> None:
        """live → LIVE。"""
        assert _environment_to_mode("live") == RuntimeMode.LIVE

    def test_unknown_environment_raises(self) -> None:
        """未知环境名抛出 ValueError。"""
        with pytest.raises(ValueError, match="未知环境"):
            _environment_to_mode("staging")


class TestApplicationBootstrap:
    """ApplicationBootstrap 测试。"""

    def test_init_development(self, config_dir: Path, env_file: Path) -> None:
        """初始化 development 环境启动器。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        assert bootstrap.environment == "development"
        assert bootstrap.mode == RuntimeMode.BACKTEST
        assert isinstance(bootstrap.config, SystemConfig)
        assert isinstance(bootstrap.container, DIContainer)

    def test_init_paper(self, config_dir: Path, env_file: Path) -> None:
        """初始化 paper 环境启动器。"""
        bootstrap = ApplicationBootstrap("paper", config_dir, env_file)
        assert bootstrap.environment == "paper"
        assert bootstrap.mode == RuntimeMode.PAPER
        assert bootstrap.config.okx.has_credentials() is True

    def test_init_live(self, config_dir: Path, env_file: Path) -> None:
        """初始化 live 环境启动器。"""
        bootstrap = ApplicationBootstrap("live", config_dir, env_file)
        assert bootstrap.environment == "live"
        assert bootstrap.mode == RuntimeMode.LIVE

    def test_init_unknown_environment_raises(self, config_dir: Path, env_file: Path) -> None:
        """未知环境名抛出 ValueError。"""
        with pytest.raises(ValueError, match="未知环境"):
            ApplicationBootstrap("staging", config_dir, env_file)

    def test_container_has_runtime_mode(self, config_dir: Path, env_file: Path) -> None:
        """DI 容器注册了 RuntimeMode。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        mode = bootstrap.container.resolve(RuntimeMode)
        assert mode == RuntimeMode.BACKTEST

    def test_container_has_system_config(self, config_dir: Path, env_file: Path) -> None:
        """DI 容器注册了 SystemConfig。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        config = bootstrap.container.resolve(SystemConfig)
        assert isinstance(config, SystemConfig)
        assert config.environment == "development"

    def test_get_service_registered(self, config_dir: Path, env_file: Path) -> None:
        """get_service 返回已注册的服务。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        service = bootstrap.get_service(SystemConfig)
        assert service is not None
        assert isinstance(service, SystemConfig)

    def test_get_service_not_registered(self, config_dir: Path, env_file: Path) -> None:
        """get_service 返回 None 如果服务未注册。"""

        class UnregisteredService:
            pass

        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        assert bootstrap.get_service(UnregisteredService) is None

    def test_shutdown_clears_container(self, config_dir: Path, env_file: Path) -> None:
        """shutdown 清空 DI 容器。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        assert bootstrap.container.has(SystemConfig) is True
        bootstrap.shutdown()
        assert bootstrap.container.has(SystemConfig) is False

    def test_configure_wires_database_and_redis(self, config_dir: Path, env_file: Path) -> None:
        """configure 装配数据库引擎、会话工厂与 Redis 客户端并注册到 DI（M4）。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        bootstrap.configure()

        engine = bootstrap.container.resolve("async_engine")
        session_factory = bootstrap.container.resolve("session_factory")
        redis = bootstrap.container.resolve("redis")

        assert isinstance(engine, AsyncEngine)
        assert isinstance(session_factory, async_sessionmaker)
        assert isinstance(redis, Redis)

        # shutdown 释放资源（引擎/Redis 均为延迟创建，无需真实服务）
        bootstrap.shutdown()
        assert bootstrap.container.has("async_engine") is False

    def test_configure_is_idempotent(self, config_dir: Path, env_file: Path) -> None:
        """configure 幂等：重复调用不重复创建资源（依据 ARCH-066 单例）。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        bootstrap.configure()
        engine_first = bootstrap.container.resolve("async_engine")
        bootstrap.configure()
        engine_second = bootstrap.container.resolve("async_engine")
        assert engine_first is engine_second
        bootstrap.shutdown()


class TestBootstrapLoggingIntegration:
    """ApplicationBootstrap 与 LoggingConfigurator 集成测试（M3）。"""

    def test_init_configures_logging(self, config_dir: Path, env_file: Path) -> None:
        """__init__ 后日志系统已配置。"""
        ApplicationBootstrap("development", config_dir, env_file)
        assert LoggingConfigurator.is_configured() is True

    def test_shutdown_stops_logging(self, config_dir: Path, env_file: Path) -> None:
        """shutdown 后日志系统已关闭。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        assert LoggingConfigurator.is_configured() is True

        bootstrap.shutdown()
        assert LoggingConfigurator.is_configured() is False

    def test_shutdown_clears_container_and_logging(self, config_dir: Path, env_file: Path) -> None:
        """shutdown 同时清理 DI 容器和日志系统。"""
        bootstrap = ApplicationBootstrap("development", config_dir, env_file)
        assert bootstrap.container.has(SystemConfig) is True
        assert LoggingConfigurator.is_configured() is True

        bootstrap.shutdown()
        assert bootstrap.container.has(SystemConfig) is False
        assert LoggingConfigurator.is_configured() is False
