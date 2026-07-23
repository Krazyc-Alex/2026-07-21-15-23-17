"""系统启动器 — 应用入口，DI 容器组装。

依据 ARCH-064（入口层是唯一可注入具体实现的层）、ARCH-065~066（DI 容器）。
M2 阶段集成配置加载（ConfigLoader），M3 阶段集成日志系统（LoggingConfigurator），
后续 Milestone 逐步注入端口实现。
"""

from __future__ import annotations

from pathlib import Path

from xpr.domain.shared.environment import RuntimeMode
from xpr.infrastructure.config import ConfigLoader, SystemConfig
from xpr.infrastructure.di.container import DIContainer
from xpr.infrastructure.logging import LoggingConfigurator

# 环境名称 → 运行模式映射
_ENVIRONMENT_MODE_MAP: dict[str, RuntimeMode] = {
    "development": RuntimeMode.BACKTEST,
    "test": RuntimeMode.BACKTEST,
    "paper": RuntimeMode.PAPER,
    "live": RuntimeMode.LIVE,
}


def _environment_to_mode(environment: str) -> RuntimeMode:
    """将环境名称转换为运行模式。

    Args:
        environment: 环境名称（development/test/paper/live）。

    Returns:
        对应的 RuntimeMode。

    Raises:
        ValueError: 未知环境名称。
    """
    if environment not in _ENVIRONMENT_MODE_MAP:
        raise ValueError(f"未知环境: {environment}，支持: development/test/paper/live")
    return _ENVIRONMENT_MODE_MAP[environment]


class ApplicationBootstrap:
    """系统启动器。

    负责加载配置、组装 DI 容器、注入对应的端口实现。
    M2 阶段实现配置加载和 DI 注册，端口实现在后续 Milestone 中注入。

    依据 ARCH-064：入口层是唯一可以 import DI 容器并注入具体实现的层。
    依据 ARCH-066：运行模式 -> 具体实现映射在此定义。
    依据 TDS-042：启动序列的第一步是加载配置（ConfigLoader）。

    Attributes:
        environment: 运行环境名称。
        mode: 运行模式。
        config: 系统配置。
        container: DI 容器实例。
    """

    def __init__(
        self,
        environment: str,
        config_dir: str | Path,
        env_file: str | Path | None = None,
    ) -> None:
        """初始化启动器。

        加载配置并注册到 DI 容器。配置加载依据 TDS-130 优先级链：
        default.yaml < {environment}.yaml < .env < 环境变量。
        M3 阶段在配置加载后初始化日志系统（LoggingConfigurator），
        依据 TDS-190~193（日志架构与异步日志）。

        Args:
            environment: 运行环境（development/test/paper/live）。
            config_dir: YAML 配置文件目录。
            env_file: .env 文件路径，None 表示不加载 .env。

        Raises:
            ValueError: 未知环境名称。
            ConfigError: 配置加载或校验失败。
        """
        self._environment = environment
        self._mode = _environment_to_mode(environment)
        self._config_loader = ConfigLoader(config_dir, env_file)
        self._config = self._config_loader.load(environment)
        self._container = DIContainer()
        self._container.register(RuntimeMode, self._mode)
        self._container.register(SystemConfig, self._config)

        # 依据 TDS-190~193：初始化日志系统
        LoggingConfigurator.configure(self._config.logging)

    @property
    def environment(self) -> str:
        """运行环境名称。"""
        return self._environment

    @property
    def mode(self) -> RuntimeMode:
        """运行模式。"""
        return self._mode

    @property
    def config(self) -> SystemConfig:
        """系统配置。"""
        return self._config

    @property
    def container(self) -> DIContainer:
        """DI 容器。"""
        return self._container

    def configure(self) -> None:
        """配置 DI 容器，注入端口实现。

        根据运行模式注入对应的适配器实现。
        M3 阶段日志系统已在 __init__ 中初始化，端口实现在后续 Milestone 中注入：
        - M4: 数据库/Redis
        - M5: OKX 适配器
        - M12: 回测适配器
        """

    def get_service(self, service_type: type) -> object | None:
        """获取已注册的服务。

        Args:
            service_type: 服务类型。

        Returns:
            服务实例，未注册时返回 None。
        """
        if self._container.has(service_type):
            return self._container.resolve(service_type)
        return None

    def shutdown(self) -> None:
        """关闭系统，释放资源。

        M3 阶段关闭日志系统（QueueListener 停止 + handler 清理）。
        后续 Milestone 会添加连接关闭逻辑。
        """
        LoggingConfigurator.shutdown()
        self._container.clear()
