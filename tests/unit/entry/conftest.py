"""Entry 层测试 fixtures — 共享配置 fixtures。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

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
