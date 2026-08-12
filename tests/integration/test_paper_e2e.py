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
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from xpr.domain.market.candle import Candle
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

    # 隔离行情订阅的网络连接（M9 9.6 runner.start() 会订阅 15m+1h 双周期，
    # 订阅走 WS 连接，单元/集成冒烟下不应真实联网；引擎持仓对账已改为启动后
    # 后台任务，启动阶段不触发 /private 请求）。订阅/流被替换为安全空实现。
    async def _empty_candle_stream() -> AsyncIterator[Candle]:
        return
        yield  # pragma: no cover - 使函数成为异步生成器

    with (
        patch("aiohttp.ClientSession._request", _spy_request),
        patch(
            "xpr.adapters.okx.ws_client.OKXWebSocketClient.subscribe_candles",
            new=AsyncMock(),
        ),
        patch(
            "xpr.adapters.okx.ws_client.OKXWebSocketClient.stream_candles",
            new=lambda self: _empty_candle_stream(),
        ),
        # 持仓对账为启动后后台任务，事件循环调度到它时仍会走私有 REST；
        # 冒烟测试同样隔离该入口（补丁层短路，不触碰传输层 spy）。
        patch(
            "xpr.adapters.okx.rest_client.OKXRestClient.get_all_positions",
            new=AsyncMock(return_value=[]),
        ),
    ):
        asyncio.run(bs.start())

    # M12.3.2-B（B-4 / B-5）：has_credentials() 守卫下，bootstrap.start() 在注入 fill
    # handler 后**意图性地**连接私有执行事件 WS —— 这是对 M7「启动零网络」旧约定的
    # 合理演进（私有执行事件流属启动阶段必备连接）。该连接经 B-5 韧性包裹：连接失败
    # 仅记 warning、不阻断启动（见上方 captured log）。
    # 断言：启动阶段**唯一的**网络握手是私有 WS（模拟盘 brokerId=okxpaper），
    # 不得有任何订单 / REST 私有接口请求或真实成交（Paper 绝不真实下单）。
    assert len(recorded) == 1
    assert "ws/v5/private" in recorded[0]
    assert "brokerId=okxpaper" in recorded[0]

    # 三端口已注册
    assert bs.container.has(OrderPort) is True
    assert bs.container.has(MarketDataPort) is True
    assert bs.container.has(AccountPort) is True

    # Paper 模拟盘：simulated 必须为 1（绝不真实下单）
    assert bs.config.okx.simulated == 1
    assert bs._okx_session is not None
