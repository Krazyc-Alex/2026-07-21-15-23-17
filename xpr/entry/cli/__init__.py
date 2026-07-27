"""CLI 入口 — 系统启动组合根（entry layer）。

依据 ARCH-064（入口层是唯一可 import 具体实现并装配的层）、ADR-005（RuntimeMode）、
ADR-015（运行模式外部解析 + Paper 失败安全默认）。

职责边界（ARCH-064）：
- 解析唯一外部旋钮 ``XPR_RUNTIME_MODE``（entry 层唯一允许的 ``os.getenv``，保留变量）。
- 映射为环境名（paper / live / test）。
- 构造 ``ApplicationBootstrap``，驱动 ``configure()`` / ``await start()`` / 优雅关闭。
- 注册跨平台信号处理器，触发 C9 生命周期关闭。

不负责：交易逻辑 / 策略 / 订单 / 行情 / 风险（留作后续契约）。
密钥一律经 ``SecretProvider`` 获取，entry 层不读 ``XPR_OKX__*``（AC5）。

注：本模块填充原 M15 预留的 ``xpr/entry/cli`` 包（原 stub：「CLI 入口 — 命令行交互」）。
进程启动器（``xpr run``）是 CLI 的最天然根入口；M15 的命令行交互能力可在本包内扩展。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import signal
from pathlib import Path

from xpr.entry.bootstrap import ApplicationBootstrap

# 仓库内默认配置目录（deploy/config）；可被 --config-dir 覆盖
_DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[3] / "deploy" / "config"

# 外部模式旋钮名（保留变量，见 loader._RESERVED_ENV_VARS；非密钥，AC5 例外）
_RUNTIME_MODE_ENV = "XPR_RUNTIME_MODE"

# 外部模式 → 环境名 映射（集中管理，避免散落；未来可扩展 sandbox / research）
_RUNTIME_MODE_MAPPING: dict[str, str] = {
    "paper": "paper",
    "live": "live",
    "backtest": "test",
}

# 失败安全默认：未设置时永远 paper（绝不 live），依据 ADR-015
_DEFAULT_RUNTIME_MODE = "paper"


def resolve_runtime_mode(raw: str | None) -> str:
    """将外部模式旋钮解析为环境名。

    这是 ``XPR_RUNTIME_MODE`` 唯一外部旋钮的解析入口（ADR-015）。

    Args:
        raw: ``XPR_RUNTIME_MODE`` 原始值（可能为 ``None`` / 空串）。

    Returns:
        environment 名称：``paper`` / ``live`` / ``test``。

    Raises:
        ValueError: 未知模式值（非 paper/live/backtest）。
    """
    if raw is None or raw.strip() == "":
        return _RUNTIME_MODE_MAPPING[_DEFAULT_RUNTIME_MODE]
    normalized = raw.strip().lower()
    if normalized not in _RUNTIME_MODE_MAPPING:
        raise ValueError(
            f"未知运行模式: {raw!r}，支持: "
            f"{', '.join(sorted(_RUNTIME_MODE_MAPPING))}"
        )
    return _RUNTIME_MODE_MAPPING[normalized]


async def _serve_until_stop(
    bootstrap: ApplicationBootstrap,
    stop_event: asyncio.Event,
) -> None:
    """运行主循环直至收到停止信号，然后优雅关闭（C9 生命周期）。

    configure / start 在循环内执行（aiohttp 需活跃事件循环，M5）；
    收到停止信号后 ``finally`` 统一释放资源。
    """
    try:
        bootstrap.configure()
        await bootstrap.start()
        await stop_event.wait()
    finally:
        await bootstrap.shutdown_async()


def install_signal_handlers(
    loop: asyncio.AbstractEventLoop,
    stop_event: asyncio.Event,
) -> None:
    """注册跨平台优雅关闭信号处理器。

    Unix：``loop.add_signal_handler(SIGINT / SIGTERM)``。
    Windows：``add_signal_handler`` 不可用，回退 ``signal.signal(SIGINT)``
    （CTRL_C_EVENT），经 ``call_soon_threadsafe`` 安全触发停止。

    Args:
        loop: 运行中的事件循环。
        stop_event: 用于通知主循环停止的事件。
    """
    def _request_stop() -> None:
        loop.call_soon_threadsafe(stop_event.set)

    try:
        loop.add_signal_handler(signal.SIGINT, _request_stop)
        loop.add_signal_handler(signal.SIGTERM, _request_stop)
    except (NotImplementedError, ValueError, RuntimeError):
        # Windows：add_signal_handler 未实现 / 不支持，回退 signal.signal
        signal.signal(signal.SIGINT, lambda *_args: _request_stop())


def build_arg_parser() -> argparse.ArgumentParser:
    """构造命令行参数解析器。"""
    parser = argparse.ArgumentParser(
        prog="xpr",
        description="XPR 量化交易系统启动器",
    )
    parser.add_argument(
        "--config-dir",
        type=str,
        default=str(_DEFAULT_CONFIG_DIR),
        help="YAML 配置目录（默认: 仓库 deploy/config）",
    )
    parser.add_argument(
        "--env-file",
        type=str,
        default=None,
        help=".env 文件路径（默认: 不加载 .env，依赖系统环境变量）",
    )
    return parser


def run(
    environment: str,
    config_dir: str | Path,
    env_file: str | Path | None = None,
) -> int:
    """启动并运行系统直至收到停止信号（核心可测试入口）。

    Args:
        environment: 环境名（paper / live / test / development）。
        config_dir: YAML 配置目录。
        env_file: .env 路径，None 表示不加载。

    Returns:
        进程退出码（0 = 正常）。
    """
    bootstrap = ApplicationBootstrap(environment, config_dir, env_file)
    stop_event: asyncio.Event = asyncio.Event()
    loop = asyncio.new_event_loop()
    try:
        install_signal_handlers(loop, stop_event)
        loop.run_until_complete(_serve_until_stop(bootstrap, stop_event))
    finally:
        loop.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    """命令行入口（程序 main 函数）。

    解析参数与唯一外部旋钮 ``XPR_RUNTIME_MODE``，委派 ``run()``。

    Returns:
        进程退出码。
    """
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    # entry 层唯一允许的 os.getenv：读取保留的运行模式旋钮（非密钥，AC5 例外）
    raw_mode = os.getenv(_RUNTIME_MODE_ENV)
    environment = resolve_runtime_mode(raw_mode)
    return run(environment, args.config_dir, args.env_file)


if __name__ == "__main__":
    raise SystemExit(main())
