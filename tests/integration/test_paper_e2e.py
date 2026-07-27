"""模拟盘端到端冒烟测试 — 验证 Paper 模式装配并注册三端口。

验证点（M7 复核 #4）：
- 三端口注册成功
- mode == PAPER、okx.simulated == 1（模拟盘，绝不真实下单）
- 启动阶段不发起任何网络请求（含 /private/ 私有接口）

不依赖真实 OKX 凭证（start() 构造阶段不读密钥、不联网）。

标记：integration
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
def test_paper_e2e_registers_ports_and_simulated(monkeypatch: pytest.MonkeyPatch) -> None:
    """Paper 模式端到端装配：三端口注册 + simulated=1 + 启动无网络。"""
    # 数据库密码经环境变量注入（TDS-133，配置不含明文密码）
    monkeypatch.setenv("XPR_DATABASE__PASSWORD", "x")
    # paper 环境需完整 OKX 凭证（config 级，loader 识别 XPR_OKX__API_*）
    monkeypatch.setenv("XPR_OKX__API_KEY", "k")
    monkeypatch.setenv("XPR_OKX__API_SECRET", "s")
    monkeypatch.setenv("XPR_OKX__API_PASSPHRASE", "p")
    bs = ApplicationBootstrap("paper", str(_CONFIG_DIR))
    assert bs.mode is RuntimeMode.PAPER

    # 记录传输层请求路径：断言启动阶段无任何网络请求（含 /private/）
    recorded: list[str] = []

    async def _spy_request(_self: object, _method: str, url: object, **_kw: object) -> object:
        recorded.append(str(url))
        raise AssertionError(f"启动阶段不应发起网络请求: {url}")

    with patch("aiohttp.ClientSession._request", _spy_request):
        asyncio.run(bs.start())

    # AC：启动阶段无网络请求（无 /private/、无订单）
    assert recorded == []

    # 三端口已注册
    assert bs.container.has(OrderPort) is True
    assert bs.container.has(MarketDataPort) is True
    assert bs.container.has(AccountPort) is True

    # Paper 模拟盘：simulated 必须为 1（绝不真实下单）
    assert bs.config.okx.simulated == 1
    assert bs._okx_session is not None
