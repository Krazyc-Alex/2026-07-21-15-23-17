"""交易引擎配置 — 应用层配置值对象（M8, S8）。

TradingEngineConfig 承载引擎运行所需的交易/风控参数。它仅依赖 domain 类型
（MarginMode），不依赖 infrastructure.config（SystemConfig 由组合根在 PAPER/LIVE
下映射注入）。依据六边形架构：use_cases 层仅依赖 domain 与 ports（ADR-017）。
"""

from __future__ import annotations

from dataclasses import dataclass

from xpr.domain.order.value_objects import MarginMode

__all__ = ["TradingEngineConfig"]


@dataclass(frozen=True)
class TradingEngineConfig:
    """交易引擎运行配置（应用层）。

    由组合根从 SystemConfig 映射构造并注入 TradingEngine，使引擎不直接耦合
    Pydantic/infrastructure 配置模型。

    Attributes:
        leverage: 杠杆倍数（来自 TradingConfig.leverage）。
        margin_mode: 保证金模式（来自 TradingConfig.margin_mode，已映射为 domain 枚举）。
        max_position_size: 最大持仓量（来自 RiskConfig.max_position_size）。
    """

    leverage: int
    margin_mode: MarginMode
    max_position_size: int
