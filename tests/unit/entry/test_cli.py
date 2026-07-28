"""CLI 入口与运行模式解析测试（Step 6 / M6）。

覆盖：
- 运行模式解析器（默认 paper / live / backtest→test / 未知报错，AC1/AC2）
- main() 旋钮接线（XPR_RUNTIME_MODE → environment，AC1/AC2）
- Paper Safety Gate（paper/live 缺凭证启动失败，AC3）
- SecretProvider 由组合根创建并注入工厂（AC6）
- 跨平台信号处理器（Unix add_signal_handler / Windows signal.signal 回退，AC7）
- 生命周期 _serve_until_stop（configure + start + shutdown_async 无泄漏，C9）
"""

from __future__ import annotations

import asyncio
import os
import signal
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from xpr.domain.shared.environment import RuntimeMode
from xpr.entry.bootstrap import ApplicationBootstrap
from xpr.entry.cli import (
    _serve_until_stop,
    install_signal_handlers,
    main,
    resolve_runtime_mode,
)
from xpr.infrastructure.config.exceptions import ConfigValidationError, SecretNotFoundError
from xpr.infrastructure.config.secrets import SecretProvider
from xpr.ports.order_port import OrderPort


@pytest.fixture
def env_file_no_okx(tmp_path: Path) -> Path:
    """含数据库密码但缺失 OKX 凭证的 .env（用于 Paper Safety Gate 测试）。"""
    path = tmp_path / ".env"
    path.write_text("XPR_DATABASE__PASSWORD=testpass123\n", encoding="utf-8")
    return path


class TestResolveRuntimeMode:
    """运行模式解析器测试（AC1/AC2）。"""

    def test_default_none_maps_to_paper(self) -> None:
        """未设置旋钮 → paper（失败安全默认，ADR-015）。"""
        assert resolve_runtime_mode(None) == "paper"

    def test_default_empty_maps_to_paper(self) -> None:
        """空串 → paper。"""
        assert resolve_runtime_mode("") == "paper"

    def test_paper_maps_to_paper(self) -> None:
        assert resolve_runtime_mode("paper") == "paper"

    def test_live_maps_to_live(self) -> None:
        assert resolve_runtime_mode("live") == "live"

    def test_backtest_maps_to_test(self) -> None:
        """backtest → test 环境（无 OKX 连接）。"""
        assert resolve_runtime_mode("backtest") == "test"

    def test_case_insensitive(self) -> None:
        assert resolve_runtime_mode("PAPER") == "paper"
        assert resolve_runtime_mode("Live") == "live"

    def test_unknown_mode_raises(self) -> None:
        with pytest.raises(ValueError, match="未知运行模式"):
            resolve_runtime_mode("staging")


class TestMainWiring:
    """main() 旋钮接线测试（AC1/AC2）。"""

    def test_main_default_paper(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """无 XPR_RUNTIME_MODE → run(environment='paper')。"""
        monkeypatch.delenv("XPR_RUNTIME_MODE", raising=False)
        captured: dict[str, str] = {}
        def _fake_run(env: str, _c: str, _f: object = None, *, dry_run: bool = False) -> int:
            captured["env"] = env
            return 0

        monkeypatch.setattr("xpr.entry.cli.run", _fake_run)
        assert main([]) == 0
        assert captured["env"] == "paper"

    def test_main_live(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("XPR_RUNTIME_MODE", "live")
        captured: dict[str, str] = {}
        def _fake_run(env: str, _c: str, _f: object = None, *, dry_run: bool = False) -> int:
            captured["env"] = env
            return 0

        monkeypatch.setattr("xpr.entry.cli.run", _fake_run)
        assert main([]) == 0
        assert captured["env"] == "live"

    def test_main_backtest(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("XPR_RUNTIME_MODE", "backtest")
        captured: dict[str, str] = {}
        def _fake_run(env: str, _c: str, _f: object = None, *, dry_run: bool = False) -> int:
            captured["env"] = env
            return 0

        monkeypatch.setattr("xpr.entry.cli.run", _fake_run)
        assert main([]) == 0
        assert captured["env"] == "test"


class TestModeToBootstrap:
    """解析结果 → RuntimeMode（AC1/AC2 链路闭环）。"""

    def test_paper_mode(self, config_dir: Path, env_file: Path) -> None:
        bootstrap = ApplicationBootstrap("paper", config_dir, env_file)
        assert bootstrap.mode == RuntimeMode.PAPER

    def test_live_mode(self, config_dir: Path, env_file: Path) -> None:
        bootstrap = ApplicationBootstrap("live", config_dir, env_file)
        assert bootstrap.mode == RuntimeMode.LIVE

    def test_backtest_mode(self, config_dir: Path, env_file: Path) -> None:
        bootstrap = ApplicationBootstrap("test", config_dir, env_file)
        assert bootstrap.mode == RuntimeMode.BACKTEST


class TestPaperSafetyGate:
    """Paper Safety Gate（AC3）。"""

    def test_paper_requires_credentials(
        self, config_dir: Path, env_file_no_okx: Path
    ) -> None:
        """paper 环境缺失 OKX 凭证 → 启动失败。"""
        with pytest.raises(ConfigValidationError, match="凭证"):
            ApplicationBootstrap("paper", config_dir, env_file_no_okx)

    def test_live_requires_credentials(
        self, config_dir: Path, env_file_no_okx: Path
    ) -> None:
        """live 环境缺失 OKX 凭证 → 启动失败。"""
        with pytest.raises(ConfigValidationError, match="凭证"):
            ApplicationBootstrap("live", config_dir, env_file_no_okx)


class TestSecretProviderInjection:
    """SecretProvider 由组合根创建并注入工厂（AC6）。"""

    @pytest.mark.usefixtures("network_isolated_okx")
    def test_composition_root_creates_and_injects_secret_provider(
        self, config_dir: Path, env_file: Path
    ) -> None:
        """ApplicationBootstrap.start() 内部实例化 EnvSecretProvider 并注入签名器。"""
        captured: dict[str, SecretProvider] = {}

        class _RecordingProvider(SecretProvider):
            def __init__(self) -> None:
                self.calls: list[str] = []

            def get_secret(self, key: str) -> str:
                self.calls.append(key)
                value = os.environ.get(key, "")
                if value == "":
                    raise SecretNotFoundError(key)
                return value

            def has_secret(self, key: str) -> bool:
                return os.environ.get(key, "") != ""

        def _factory() -> _RecordingProvider:
            instance = _RecordingProvider()
            captured["provider"] = instance
            return instance

        with patch("xpr.entry.bootstrap.EnvSecretProvider", side_effect=_factory):

            async def _run() -> None:
                bootstrap = ApplicationBootstrap("paper", config_dir, env_file)
                bootstrap.configure()
                await bootstrap.start()
                rest = bootstrap.container.resolve(OrderPort)
                # 组合根创建的 provider 实例 == rest 签名器持有的 provider
                assert rest._signer._secrets is captured["provider"]
                await bootstrap.shutdown_async()
                bootstrap.container.clear()

            asyncio.run(_run())

        # 验证组合根确实创建了 SecretProvider（非硬编码 / 非 entry 直接读）
        assert captured["provider"] is not None


class TestSignalHandlers:
    """跨平台信号处理器（AC7）。"""

    def test_unix_registers_both_signals(self) -> None:
        """Unix：add_signal_handler 注册 SIGINT + SIGTERM。"""
        loop = MagicMock()
        stop = asyncio.Event()
        install_signal_handlers(loop, stop)
        assert loop.add_signal_handler.call_count == 2
        registered = {c.args[0] for c in loop.add_signal_handler.call_args_list}
        assert signal.SIGINT in registered
        assert signal.SIGTERM in registered

    def test_windows_fallback_uses_signal_signal(self) -> None:
        """Windows：add_signal_handler 不可用 → 回退 signal.signal(SIGINT)。"""
        loop = MagicMock()
        loop.add_signal_handler.side_effect = ValueError("not supported")
        stop = asyncio.Event()
        with patch("signal.signal") as mock_signal:
            install_signal_handlers(loop, stop)
            mock_signal.assert_called_once()
            assert mock_signal.call_args.args[0] == signal.SIGINT


class TestServeLifecycle:
    """_serve_until_stop 生命周期（configure + start + shutdown_async，C9）。"""

    @pytest.mark.usefixtures("network_isolated_okx")
    def test_serve_until_stop_releases_resources(
        self, config_dir: Path, env_file: Path
    ) -> None:
        """收到停止信号后优雅关闭并清空 DI 容器（无资源泄漏）。"""

        async def _drive() -> None:
            bootstrap = ApplicationBootstrap("paper", config_dir, env_file)
            stop = asyncio.Event()
            task = asyncio.create_task(_serve_until_stop(bootstrap, stop))
            await asyncio.sleep(0)  # 让 configure/start 执行
            assert bootstrap.container.has(OrderPort) is True
            stop.set()
            await task
            assert bootstrap.container.has(OrderPort) is False

        asyncio.run(_drive())
