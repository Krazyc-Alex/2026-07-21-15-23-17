"""ApplicationBootstrap 测试。

验证配置加载、DI 容器组装、环境模式映射、日志系统集成（M3），
M4 数据库引擎 / 会话工厂 / Redis 客户端的装配与释放，
以及 M5 OKX 三端口适配器注册与 C9 生命周期关闭。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from xpr.adapters.okx.market_data import OKXMarketDataAdapter
from xpr.adapters.okx.ws_client import WSConnectionState
from xpr.domain.shared.environment import RuntimeMode
from xpr.entry.bootstrap import ApplicationBootstrap, _environment_to_mode
from xpr.infrastructure.config import SystemConfig
from xpr.infrastructure.di.container import DIContainer
from xpr.infrastructure.logging.configurator import LoggingConfigurator
from xpr.ports.account_port import AccountPort
from xpr.ports.market_data_port import MarketDataPort
from xpr.ports.order_port import OrderPort
from xpr.use_cases.strategy.runner import StrategyRunner
from xpr.use_cases.trading.engine import TradingEngine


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

    def test_start_registers_okx_ports(
        self, config_dir: Path, env_file: Path, network_isolated_okx: None
    ) -> None:
        """start 注册 OKX 三端口适配器（M5，C9 组合根）与 M9 策略闭环。

        start 为异步方法，必须在运行中的事件循环内调用；shutdown 为同步外部
        API（依据 M3 契约），应在循环外调用。故整段逻辑放在单一 asyncio.run 内，
        避免跨事件循环 close 真实 aiohttp 会话。
        """

        async def _run() -> None:
            bootstrap = ApplicationBootstrap("paper", config_dir, env_file)
            bootstrap.configure()
            await bootstrap.start()

            order = bootstrap.container.resolve(OrderPort)
            market = bootstrap.container.resolve(MarketDataPort)
            account = bootstrap.container.resolve(AccountPort)

            assert isinstance(order, OrderPort)
            assert isinstance(market, MarketDataPort)
            assert isinstance(account, AccountPort)
            # 行情端口是组合 rest + ws 的 OKXMarketDataAdapter（C9）。
            assert isinstance(market, OKXMarketDataAdapter)

            # M9（9.6）：TradingEngine 与 StrategyRunner 随 PAPER 模式注册到 DI。
            assert bootstrap.container.has(TradingEngine) is True
            assert bootstrap.container.has(StrategyRunner) is True

            # 在循环内释放真实 aiohttp 会话（对应 shutdown 的异步部分）。
            await bootstrap.shutdown_async()
            assert bootstrap.container.has(OrderPort) is False
            assert bootstrap.container.has(StrategyRunner) is False

        asyncio.run(_run())

    def test_start_is_idempotent(
        self, config_dir: Path, env_file: Path, network_isolated_okx: None
    ) -> None:
        """start 幂等：重复调用不重复创建资源（依据 ARCH-066 单例）。"""

        async def _run() -> None:
            bootstrap = ApplicationBootstrap("paper", config_dir, env_file)
            bootstrap.configure()
            await bootstrap.start()
            order_first = bootstrap.container.resolve(OrderPort)
            runner_first = bootstrap.container.resolve(StrategyRunner)
            await bootstrap.start()
            order_second = bootstrap.container.resolve(OrderPort)
            runner_second = bootstrap.container.resolve(StrategyRunner)
            assert order_first is order_second
            assert runner_first is runner_second
            await bootstrap.shutdown_async()

        asyncio.run(_run())

    async def test_dispose_disconnects_connected_ws(self, config_dir: Path, env_file: Path) -> None:
        """_dispose_resources 对已连接的 ws 调用 disconnect 并关闭会话（C9）。"""
        bootstrap = ApplicationBootstrap("paper", config_dir, env_file)
        mock_ws = AsyncMock()
        mock_ws.state = WSConnectionState.STREAMING
        mock_session = AsyncMock()
        bootstrap._okx_ws = mock_ws
        bootstrap._okx_session = mock_session

        await bootstrap._dispose_resources()

        mock_ws.disconnect.assert_awaited_once()
        mock_session.close.assert_awaited_once()
        assert bootstrap._okx_ws is None
        assert bootstrap._okx_session is None

    async def test_dispose_skips_disconnect_when_disconnected(
        self, config_dir: Path, env_file: Path
    ) -> None:
        """_dispose_resources 对未连接的 ws 跳过 disconnect（避免跨循环 await）。"""
        bootstrap = ApplicationBootstrap("paper", config_dir, env_file)
        mock_ws = AsyncMock()
        mock_ws.state = WSConnectionState.DISCONNECTED
        mock_session = AsyncMock()
        bootstrap._okx_ws = mock_ws
        bootstrap._okx_session = mock_session

        await bootstrap._dispose_resources()

        mock_ws.disconnect.assert_not_awaited()
        mock_session.close.assert_awaited_once()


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
