"""OKX 适配器工厂测试（M5 Step 5）。"""

from __future__ import annotations

import aiohttp

from xpr.adapters.okx.factory import OKXAdapters, build_okx_adapters
from xpr.adapters.okx.ws_client import OKXWebSocketClient
from xpr.domain.shared.environment import RuntimeMode
from xpr.infrastructure.config.schema import OKXConfig
from xpr.infrastructure.config.secrets import EnvSecretProvider
from xpr.ports.account_port import AccountPort
from xpr.ports.market_data_port import MarketDataPort
from xpr.ports.order_port import OrderPort


async def test_returns_okx_adapters_bundle() -> None:
    """工厂返回 OKXAdapters 组合根结果。"""
    adapters = build_okx_adapters(OKXConfig(), EnvSecretProvider({}), RuntimeMode.PAPER)
    assert isinstance(adapters, OKXAdapters)
    await adapters.session.close()


async def test_port_types() -> None:
    """返回的句柄类型正确（三端口 + ws + session）。"""
    adapters = build_okx_adapters(OKXConfig(), EnvSecretProvider({}), RuntimeMode.PAPER)
    try:
        assert isinstance(adapters.order, OrderPort)
        assert isinstance(adapters.market, MarketDataPort)
        assert isinstance(adapters.account, AccountPort)
        assert isinstance(adapters.ws, OKXWebSocketClient)
        assert isinstance(adapters.session, aiohttp.ClientSession)
    finally:
        await adapters.session.close()


async def test_order_and_account_share_rest_client() -> None:
    """OKXRestClient 同时实现 OrderPort 与 AccountPort（C9/B15）。"""
    adapters = build_okx_adapters(OKXConfig(), EnvSecretProvider({}), RuntimeMode.PAPER)
    try:
        assert adapters.order is adapters.account
        assert adapters.order is not adapters.market
    finally:
        await adapters.session.close()


async def test_simulated_derived_from_mode() -> None:
    """simulated 标志由运行模式派生：LIVE→0（实盘），其余→1（模拟盘）。"""
    live = build_okx_adapters(OKXConfig(), EnvSecretProvider({}), RuntimeMode.LIVE)
    paper = build_okx_adapters(OKXConfig(), EnvSecretProvider({}), RuntimeMode.PAPER)
    backtest = build_okx_adapters(OKXConfig(), EnvSecretProvider({}), RuntimeMode.BACKTEST)
    try:
        assert live.ws._config.simulated == 0
        assert paper.ws._config.simulated == 1
        assert backtest.ws._config.simulated == 1
    finally:
        await live.session.close()
        await paper.session.close()
        await backtest.session.close()


async def test_input_config_not_mutated() -> None:
    """派生 simulated 使用 model_copy，不污染调用方传入的 OKXConfig。"""
    cfg = OKXConfig(simulated=1)
    adapters = build_okx_adapters(cfg, EnvSecretProvider({}), RuntimeMode.LIVE)
    try:
        assert cfg.simulated == 1
        assert adapters.ws._config.simulated == 0
    finally:
        await adapters.session.close()


async def test_paper_derives_demo_ws_host() -> None:
    """模拟盘 WS 必须纠正到 wspap.okx.com（M12.4.3 Demo 登录根因）。"""
    cfg = OKXConfig(
        ws_public_url="wss://ws.okx.com:8443/ws/v5/public?brokerId=okxpaper",
        ws_private_url="wss://ws.okx.com:8443/ws/v5/private?brokerId=okxpaper",
    )
    paper = build_okx_adapters(cfg, EnvSecretProvider({}), RuntimeMode.PAPER)
    live = build_okx_adapters(cfg, EnvSecretProvider({}), RuntimeMode.LIVE)
    try:
        assert paper.ws._config.ws_public_url.startswith("wss://wspap.okx.com:8443/")
        assert paper.private_ws._config.ws_private_url.startswith(
            "wss://wspap.okx.com:8443/"
        )
        assert live.ws._config.ws_public_url.startswith("wss://ws.okx.com:8443/")
        assert live.private_ws._config.ws_private_url.startswith("wss://ws.okx.com:8443/")
        assert cfg.ws_private_url.startswith("wss://ws.okx.com:8443/")
    finally:
        await paper.session.close()
        await live.session.close()


async def test_default_instrument_id_is_xrp() -> None:
    """缺省交易标的为 XRP-USDT-SWAP 永续（单一标的约束）。"""
    adapters = build_okx_adapters(OKXConfig(), EnvSecretProvider({}), RuntimeMode.PAPER)
    try:
        assert str(adapters.ws._instrument_id) == "XRP-USDT-SWAP"
        assert str(adapters.order._instrument_id) == "XRP-USDT-SWAP"
    finally:
        await adapters.session.close()
