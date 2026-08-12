"""Entry 层测试 fixtures — 共享配置 fixtures。"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from xpr.domain.market.candle import Candle
from xpr.infrastructure.logging.configurator import LoggingConfigurator

# 默认 YAML 配置内容（与 config conftest 一致）
_DEFAULT_YAML = """
environment: development
app_name: xpr

trading:
  symbol: "XRP-USDT-SWAP"
  position_mode: "net"
  leverage: 3
  margin_mode: "cross"

okx:
  simulated: 1
  rest_url: "https://www.okx.com"
  ws_public_url: "wss://ws.okx.com:8443/ws/v5/public"
  ws_private_url: "wss://ws.okx.com:8443/ws/v5/private"
  timeout_seconds: 10

database:
  host: "localhost"
  port: 5432
  name: "xpr"
  user: "xpr"
  pool_size: 10
  max_overflow: 20
  echo: false

redis:
  host: "localhost"
  port: 6379
  db: 0
  maxmemory: "256mb"

risk:
  max_position_size: 100
  max_daily_loss_pct: 5.0
  max_drawdown_pct: 15.0
  circuit_breaker_threshold: 3

logging:
  level: "INFO"
  format: "json"
  file_path: null
  max_file_size_mb: 100
  backup_count: 5

dashboard:
  enabled: false
  host: "0.0.0.0"
  port: 8080

monitoring:
  enabled: false
  metrics_interval_seconds: 5
  notification_channels: []
"""

_DEVELOPMENT_YAML = """
environment: development
okx:
  simulated: 1
logging:
  level: "DEBUG"
  format: "console"
database:
  pool_size: 5
  max_overflow: 10
  echo: true
"""

_PAPER_YAML = """
environment: paper
okx:
  simulated: 1
  ws_public_url: "wss://ws.okx.com:8443/ws/v5/public?brokerId=okxpaper"
  ws_private_url: "wss://ws.okx.com:8443/ws/v5/private?brokerId=okxpaper"
risk:
  max_position_size: 50
  max_daily_loss_pct: 3.0
  max_drawdown_pct: 10.0
  circuit_breaker_threshold: 3
"""

_LIVE_YAML = """
environment: live
okx:
  simulated: 0
risk:
  max_position_size: 20
  max_daily_loss_pct: 2.0
  max_drawdown_pct: 10.0
  circuit_breaker_threshold: 2
monitoring:
  enabled: true
  notification_channels:
    - "telegram"
    - "email"
"""


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    """创建包含所有环境 YAML 文件的临时配置目录。"""
    (tmp_path / "default.yaml").write_text(_DEFAULT_YAML, encoding="utf-8")
    (tmp_path / "development.yaml").write_text(_DEVELOPMENT_YAML, encoding="utf-8")
    (tmp_path / "paper.yaml").write_text(_PAPER_YAML, encoding="utf-8")
    (tmp_path / "live.yaml").write_text(_LIVE_YAML, encoding="utf-8")
    return tmp_path


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    """创建包含必填密钥的临时 .env 文件。"""
    env_path = tmp_path / ".env"
    env_path.write_text(
        "XPR_DATABASE__PASSWORD=testpass123\n"
        "XPR_OKX__API_KEY=testkey123\n"
        "XPR_OKX__API_SECRET=testsecret123\n"
        "XPR_OKX__API_PASSPHRASE=testpassphrase123\n",
        encoding="utf-8",
    )
    return env_path


@pytest.fixture(autouse=True)
def restore_env() -> object:
    """保存并恢复 XPR_ 前缀的环境变量，防止测试间泄漏。"""
    original_xpr_vars = {k: v for k, v in os.environ.items() if k.startswith("XPR_")}
    for key in list(os.environ.keys()):
        if key.startswith("XPR_"):
            del os.environ[key]
    yield
    for key in list(os.environ.keys()):
        if key.startswith("XPR_"):
            del os.environ[key]
    for key, value in original_xpr_vars.items():
        os.environ[key] = value


@pytest.fixture(autouse=True)
def restore_logging() -> object:
    """每个测试后重置日志系统，防止 ApplicationBootstrap 配置的日志状态泄漏。"""
    yield
    LoggingConfigurator.reset()


async def _empty_candle_stream() -> AsyncIterator[Candle]:
    """空 K 线异步流（隔离 runner.start() 的真实 WS 流，避免测试联网）。"""
    return
    yield  # pragma: no cover - 使函数成为异步生成器


@pytest.fixture
def network_isolated_okx():
    """隔离 OKX 网络：将行情订阅 / 流 / 持仓对账替换为安全空实现。

    M9 9.6 后 ``bootstrap.start()`` 会调用 ``engine.start()``（持仓对账，已改为
    启动后后台任务）与 ``runner.start()``（订阅 15m+1h 双周期行情，走 WS 连接）。
    单元/冒烟测试不应真实联网，故将这两处网络入口替换为 no-op / 空流；真实
    OKX 适配器仍被构造（用于验证端口注册与 DI 注入），仅网络调用被拦截。
    """
    with (
        patch(
            "xpr.adapters.okx.ws_client.OKXWebSocketClient.subscribe_candles",
            new=AsyncMock(),
        ),
        patch(
            "xpr.adapters.okx.ws_client.OKXWebSocketClient.stream_candles",
            new=lambda self: _empty_candle_stream(),
        ),
        patch(
            "xpr.adapters.okx.rest_client.OKXRestClient.get_all_positions",
            new=AsyncMock(return_value=[]),
        ),
        # M12.3.2-B（B-5）：隔离私有执行事件 WS 的网络连接/订阅，避免 bootstrap.start()
        # 在 has_credentials() 为 True 的 paper 配置下真实联网；真实适配器仍被构造与注入。
        patch(
            "xpr.adapters.okx.private_ws.OKXPrivateWebSocketClient.connect",
            new=AsyncMock(),
        ),
        patch(
            "xpr.adapters.okx.private_ws.OKXPrivateWebSocketClient.subscribe_execution_events",
            new=AsyncMock(),
        ),
    ):
        yield
