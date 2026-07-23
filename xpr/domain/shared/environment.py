"""运行模式与环境标识 — 三模式统一接口的核心枚举。

依据 STRAT-002（三模式统一）、PRD-068（模拟盘）、PRD-080（回测）、
ARCH-066（DI 容器按运行模式注入端口实现）。

三模式说明：
    BACKTEST — 回测模式：事件驱动引擎，无真实 IO，历史数据回放
    PAPER    — 模拟盘模式：OKX 模拟环境，真实行情模拟下单
    LIVE     — 实盘模式：OKX 实盘，真实资金（需 CONFIRM_LIVE 确认）

运行模式由 DI 容器注入的端口实现决定，领域层不直接判断模式。
"""

from __future__ import annotations

from enum import Enum


class RuntimeMode(Enum):
    """系统运行模式。

    三模式统一接口确保策略代码在回测/模拟/实盘下行为一致。
    运行模式由入口层（entry/bootstrap.py）设定，通过 DI 容器注入对应端口实现。

    Attributes:
        BACKTEST: 回测模式（事件驱动引擎，无真实 IO）。
        PAPER: 模拟盘模式（OKX 模拟环境，真实行情模拟下单）。
        LIVE: 实盘模式（OKX 实盘，真实资金，需 CONFIRM_LIVE 环境变量确认）。
    """

    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"

    @property
    def is_live(self) -> bool:
        """是否为实盘模式。

        实盘模式涉及真实资金，所有操作需额外安全检查。
        """
        return self == RuntimeMode.LIVE

    @property
    def is_backtest(self) -> bool:
        """是否为回测模式。"""
        return self == RuntimeMode.BACKTEST

    @property
    def is_paper(self) -> bool:
        """是否为模拟盘模式。"""
        return self == RuntimeMode.PAPER

    @property
    def involves_real_api(self) -> bool:
        """是否涉及真实 API 调用。

        模拟盘和实盘都需要连接 OKX API，回测不需要。
        """
        return self in (RuntimeMode.PAPER, RuntimeMode.LIVE)
