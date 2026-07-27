"""回测隔离集成测试 — 验证 ADR-016 Composition Gate。

仅验证 BACKTEST 模式不装配 OKX 适配器（无连接 / 无 ws / 无 private API /
无 aiohttp session），不依赖 OKX 网络或凭证。

标记：integration + fund_safety
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

import pytest

from xpr.domain.shared.environment import RuntimeMode
from xpr.entry.bootstrap import ApplicationBootstrap
from xpr.ports.account_port import AccountPort
from xpr.ports.market_data_port import MarketDataPort
from xpr.ports.order_port import OrderPort

_CONFIG_DIR = Path(__file__).resolve().parents[2] / "deploy" / "config"


@pytest.mark.integration
@pytest.mark.fund_safety
def test_backtest_skips_okx_composition(monkeypatch: pytest.MonkeyPatch) -> None:
    """BACKTEST 模式禁止装配 OKX 适配器（AC10）。"""
    # 数据库密码经环境变量注入（TDS-133，配置不含明文密码）
    monkeypatch.setenv("XPR_DATABASE__PASSWORD", "x")
    bs = ApplicationBootstrap("test", str(_CONFIG_DIR))
    assert bs.mode is RuntimeMode.BACKTEST

    with patch("xpr.entry.bootstrap.build_okx_adapters") as mock_build:
        asyncio.run(bs.start())
        # AC10：回测下 build_okx_adapters 绝不应被调用
        mock_build.assert_not_called()

    # AC10：三端口均未注册
    assert bs.container.has(OrderPort) is False
    assert bs.container.has(MarketDataPort) is False
    assert bs.container.has(AccountPort) is False

    # AC10：无 OKX 资源句柄（无 ws / 无 aiohttp session）
    assert bs._okx_ws is None
    assert bs._okx_session is None
