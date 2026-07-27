"""Live 安全干跑集成测试 — 验证 M7 dry-run 隔离（AC11）。

验证点（M7 复核 #4）：
- ``xpr run --dry-run`` 仅校验凭证与风控配置，退出码 0
- 凭证缺失时抛 SecretNotFoundError（fund-safety 门，非零退出）
- 绝不进入 ``ApplicationBootstrap.start()``（无事件循环 / 无 OKX 连接）

标记：integration + fund_safety
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from xpr.entry.bootstrap import ApplicationBootstrap
from xpr.entry.cli import run
from xpr.infrastructure.config.exceptions import SecretNotFoundError

_CONFIG_DIR = Path(__file__).resolve().parents[2] / "deploy" / "config"


@pytest.mark.integration
@pytest.mark.fund_safety
def test_live_dry_run_validates_and_returns_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    """LIVE dry-run 凭证齐全时校验通过，退出码 0，且不进入 start()。"""
    # 数据库密码经环境变量注入（TDS-133）
    monkeypatch.setenv("XPR_DATABASE__PASSWORD", "x")
    # config 级凭证（loader 识别 XPR_OKX__API_*）
    monkeypatch.setenv("XPR_OKX__API_KEY", "k")  # 同时被 signer 读取
    monkeypatch.setenv("XPR_OKX__API_SECRET", "s")
    monkeypatch.setenv("XPR_OKX__API_PASSPHRASE", "p")
    # signer 级凭证（签名器实际读取 XPR_OKX__SECRET_KEY / XPR_OKX__PASSPHRASE）
    monkeypatch.setenv("XPR_OKX__SECRET_KEY", "sk")
    monkeypatch.setenv("XPR_OKX__PASSPHRASE", "sp")

    with patch.object(ApplicationBootstrap, "start") as mock_start:
        rc = run("live", str(_CONFIG_DIR), None, dry_run=True)

    assert rc == 0
    # AC11：干跑严禁进入 bootstrap.start() / 事件循环 / OKX
    mock_start.assert_not_called()


@pytest.mark.integration
@pytest.mark.fund_safety
def test_live_dry_run_missing_secret_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """LIVE dry-run 凭证缺失时抛 SecretNotFoundError（fund-safety 门）。"""
    # 数据库密码需存在以便配置加载成功
    monkeypatch.setenv("XPR_DATABASE__PASSWORD", "x")
    # config 级凭证齐全（loader 识别 XPR_OKX__API_*，配置校验通过）
    monkeypatch.setenv("XPR_OKX__API_KEY", "k")
    monkeypatch.setenv("XPR_OKX__API_SECRET", "s")
    monkeypatch.setenv("XPR_OKX__API_PASSPHRASE", "p")
    # 移除 signer 级凭证（签名器实际读取），触发 fund-safety 门
    monkeypatch.delenv("XPR_OKX__SECRET_KEY", raising=False)
    monkeypatch.delenv("XPR_OKX__PASSPHRASE", raising=False)

    with pytest.raises(SecretNotFoundError):
        run("live", str(_CONFIG_DIR), None, dry_run=True)
