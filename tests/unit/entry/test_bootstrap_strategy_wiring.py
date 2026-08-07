"""M9 Step 9.6 Bootstrap 接线 AC 验收（AC-BS-01~05）。

验证组合根在 PAPER/LIVE 装配 TradingEngine + StrategyRunner，BACKTEST 两者皆缺，
StrategyRunner 经构造注入（不内部创建端口），以及关闭生命周期顺序
runner.stop() -> engine.stop()（AC-BS-04）。

网络入口（WS 订阅 / 持仓对账 REST）由 ``network_isolated_okx`` fixture 隔离，
真实 OKX 适配器仍被构造以验证端口注册与 DI 注入。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

import pytest

from xpr.domain.shared.types import Symbol
from xpr.entry.bootstrap import ApplicationBootstrap, LiveSafetyGateError
from xpr.ports.market_data_port import MarketDataPort
from xpr.use_cases.strategy.runner import StrategyRunner
from xpr.use_cases.trading.engine import TradingEngine


class TestBootstrapStrategyRuntimeMode:
    """AC-BS-01：运行模式 → 策略闭环装配边界。"""

    def test_paper_registers_engine_and_runner(
        self, config_dir: Path, env_file: Path, network_isolated_okx: None
    ) -> None:
        """PAPER：TradingEngine + StrategyRunner 均已注册。"""

        async def _run() -> None:
            bs = ApplicationBootstrap("paper", config_dir, env_file)
            bs.configure()
            await bs.start()
            assert bs.container.has(TradingEngine) is True
            assert bs.container.has(StrategyRunner) is True
            await bs.shutdown_async()

        asyncio.run(_run())

    def test_live_startup_rejected_by_safety_gate(
        self, config_dir: Path, env_file: Path, network_isolated_okx: None
    ) -> None:
        """LIVE：以最小内存占位适配器进入真实资金路径被 C3 安全门禁拒绝（ADR-022 P0-1）。"""

        async def _run() -> None:
            bs = ApplicationBootstrap("live", config_dir, env_file)
            bs.configure()
            with pytest.raises(LiveSafetyGateError):
                await bs.start()
            # 门禁在 OKX 装配前触发，须清理 configure() 创建的 DB/Redis 资源。
            await bs.shutdown_async()

        asyncio.run(_run())

    def test_backtest_has_neither_engine_nor_runner(self, config_dir: Path, env_file: Path) -> None:
        """BACKTEST（development）：TradingEngine 与 StrategyRunner 均不应注册（ADR-016）。"""

        async def _run() -> None:
            bs = ApplicationBootstrap("development", config_dir, env_file)
            bs.configure()
            await bs.start()
            assert bs.container.has(TradingEngine) is False
            assert bs.container.has(StrategyRunner) is False
            await bs.shutdown_async()

        asyncio.run(_run())


class TestBootstrapStrategyDI:
    """AC-BS-02：StrategyRunner 必须经由构造注入端口，不得内部创建。"""

    def test_runner_injected_via_constructor(
        self, config_dir: Path, env_file: Path, network_isolated_okx: None
    ) -> None:
        """runner 持有容器注入的同一行情端口与引擎实例，symbol 由配置映射。"""

        async def _run() -> None:
            bs = ApplicationBootstrap("paper", config_dir, env_file)
            bs.configure()
            await bs.start()
            runner = bs.container.resolve(StrategyRunner)
            engine = bs.container.resolve(TradingEngine)
            market = bs.container.resolve(MarketDataPort)

            # 注入验证：runner 内部持有的 market/engine 与容器中注册的为同一对象
            assert runner._market is market
            assert runner._engine is engine
            # StrategyConfig 由 SystemConfig.trading.symbol 映射，执行无关
            assert runner._config.symbol == Symbol("XRP-USDT-SWAP")
            await bs.shutdown_async()

        asyncio.run(_run())


class TestBootstrapStrategyLifecycle:
    """AC-BS-04：关闭生命周期顺序 runner.stop() -> engine.stop()。"""

    def test_shutdown_stops_runner_before_engine(
        self, config_dir: Path, env_file: Path, network_isolated_okx: None
    ) -> None:
        """shutdown_async 必须按逆序先停 runner 再停 engine。"""
        calls: list[str] = []

        async def _run() -> None:
            bs = ApplicationBootstrap("paper", config_dir, env_file)
            bs.configure()
            await bs.start()
            runner = bs.container.resolve(StrategyRunner)
            engine = bs.container.resolve(TradingEngine)
            real_runner_stop = runner.stop
            real_engine_stop = engine.stop

            async def _rec_runner_stop() -> None:
                calls.append("runner")
                await real_runner_stop()

            async def _rec_engine_stop() -> None:
                calls.append("engine")
                await real_engine_stop()

            with (
                patch.object(runner, "stop", _rec_runner_stop),
                patch.object(engine, "stop", _rec_engine_stop),
            ):
                await bs.shutdown_async()

        asyncio.run(_run())
        assert calls == ["runner", "engine"]
