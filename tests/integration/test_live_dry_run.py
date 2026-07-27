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
from xpr.infrastructure.config.exceptions import ConfigValidationError

_CONFIG_DIR = Path(__file__).resolve().parents[2] / "deploy" / "config"


@pytest.mark.integration
@pytest.mark.fund_safety
def test_live_dry_run_validates_and_returns_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    """LIVE dry-run 凭证齐全时校验通过，退出码 0，且不进入 start()。"""
    # 数据库密码经环境变量注入（TDS-133）
    monkeypatch.setenv("XPR_DATABASE__PASSWORD", "x")
    # OKX 凭证（loader 与 signer 统一读取 XPR_OKX__API_*，TECH-DEBT-008 修复后单一真相源）
    monkeypatch.setenv("XPR_OKX__API_KEY", "k")
    monkeypatch.setenv("XPR_OKX__API_SECRET", "s")
    monkeypatch.setenv("XPR_OKX__API_PASSPHRASE", "p")

    with patch.object(ApplicationBootstrap, "start") as mock_start:
        rc = run("live", str(_CONFIG_DIR), None, dry_run=True)

    assert rc == 0
    # AC11：干跑严禁进入 bootstrap.start() / 事件循环 / OKX
    mock_start.assert_not_called()


@pytest.mark.integration
@pytest.mark.fund_safety
def test_live_dry_run_missing_secret_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """LIVE dry-run 凭证缺失时触发 fund-safety 门（TECH-DEBT-008 统一命名后，配置加载即校验）。"""
    # 数据库密码需存在以便配置加载成功
    monkeypatch.setenv("XPR_DATABASE__PASSWORD", "x")
    # config 级 api_key 存在（loader 识别 XPR_OKX__API_*），但 api_secret / api_passphrase 缺失
    monkeypatch.setenv("XPR_OKX__API_KEY", "k")
    # 统一命名后 api_secret / api_passphrase 为 loader 与 signer 的单一真相源；缺失时配置加载
    # 即触发 fund-safety 门（ConfigValidationError），LIVE 干跑被拒、绝不进入 start()
    monkeypatch.delenv("XPR_OKX__API_SECRET", raising=False)
    monkeypatch.delenv("XPR_OKX__API_PASSPHRASE", raising=False)

    with pytest.raises(ConfigValidationError):
        run("live", str(_CONFIG_DIR), None, dry_run=True)
