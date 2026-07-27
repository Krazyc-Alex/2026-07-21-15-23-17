"""Docker 基础设施集成测试 — 验证 compose 拓扑与 smoke profile 隔离。

仅验证 compose 文件结构与 profiles 隔离：
- 默认 ``docker compose up`` 仅启动 postgres + redis（不污染开发拓扑）
- ``--profile smoke`` 额外包含 xpr-smoke（配置加载冒烟）

真实执行（构建镜像并运行 ConfigLoader 冒烟）仅在 XPR_RUN_DOCKER=1 时执行，
避免默认测试依赖 Docker 守护进程 / 镜像构建。

标记：integration
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

_COMPOSE_FILE = (
    Path(__file__).resolve().parents[2] / "deploy" / "docker" / "docker-compose.dev.yml"
)


def _compose_services(*extra_args: str) -> list[str]:
    out = subprocess.run(
        ["docker", "compose", "-f", str(_COMPOSE_FILE), *extra_args, "config", "--services"],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.split()


@pytest.mark.integration
@pytest.mark.skipif(os.environ.get("XPR_RUN_DOCKER") != "1", reason="requires XPR_RUN_DOCKER=1")
def test_default_up_excludes_smoke() -> None:
    """默认 services 不含 xpr-smoke（profiles 隔离，不污染默认拓扑）。"""
    services = _compose_services()
    assert "xpr-smoke" not in services
    assert "postgres" in services
    assert "redis" in services


@pytest.mark.integration
@pytest.mark.skipif(os.environ.get("XPR_RUN_DOCKER") != "1", reason="requires XPR_RUN_DOCKER=1")
def test_smoke_profile_includes_xpr_smoke() -> None:
    """--profile smoke 包含 xpr-smoke 验证目标。"""
    services = _compose_services("--profile", "smoke")
    assert "xpr-smoke" in services


@pytest.mark.integration
@pytest.mark.skipif(os.environ.get("XPR_RUN_DOCKER") != "1", reason="requires XPR_RUN_DOCKER=1")
def test_smoke_service_runs_config_load() -> None:
    """真实执行 smoke：构建镜像并运行 ConfigLoader 冒烟（退出 0）。"""
    subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(_COMPOSE_FILE),
            "--profile",
            "smoke",
            "up",
            "--build",
            "--abort-on-container-exit",
            "xpr-smoke",
        ],
        check=True,
    )
