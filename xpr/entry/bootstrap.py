"""系统启动器 — 应用入口，DI 容器组装。

依据 ARCH-064（入口层是唯一可注入具体实现的层）、ARCH-065~066（DI 容器）。
M1 阶段仅定义骨架，具体端口实现在后续 Milestone 中注入。
"""

from __future__ import annotations

from xpr.domain.shared.environment import RuntimeMode
from xpr.infrastructure.di.container import DIContainer


class ApplicationBootstrap:
    """系统启动器。

    负责根据运行模式组装 DI 容器，注入对应的端口实现。
    M1 阶段仅提供骨架，具体实现在后续 Milestone 中完成。

    依据 ARCH-064：入口层是唯一可以 import DI 容器并注入具体实现的层。
    依据 ARCH-066：运行模式 -> 具体实现映射在此定义。

    Attributes:
        mode: 运行模式。
        container: DI 容器实例。
    """

    def __init__(self, mode: RuntimeMode) -> None:
        """初始化启动器。

        Args:
            mode: 运行模式（BACKTEST/PAPER/LIVE）。
        """
        self._mode = mode
        self._container = DIContainer()
        self._container.register(RuntimeMode, mode)

    @property
    def mode(self) -> RuntimeMode:
        """运行模式。"""
        return self._mode

    @property
    def container(self) -> DIContainer:
        """DI 容器。"""
        return self._container

    def configure(self) -> None:
        """配置 DI 容器，注入端口实现。

        根据运行模式注入对应的适配器实现。
        M1 阶段此方法为空骨架，具体实现在后续 Milestone 中完成：
        - M2: 配置管理
        - M3: 日志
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

        M1 阶段仅清空 DI 容器。
        """
        self._container.clear()
