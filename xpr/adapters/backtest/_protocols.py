"""本地协议 — 解耦 SimulationBroker 与 MatchingEngine 的前依赖（M10 DP-9）。

ADR-020 Decision 3：MatchingEngineProtocol 以结构化子类型（Protocol）声明撮合协作契约，
10.3 MatchingEngine 以 duck typing 满足；broker 依赖协议而非具体类，零前依赖即可
编译/测试（10.2 早于 10.3 实现）。

协议仅依赖 domain 类型（OrderRequest / Price / Fill / Decimal），不依赖 use_cases / entry，
满足 import-linter「Adapters 禁 use_cases」。

撮合语义（沿用 ADR-019 Decision 2 / DP-3）：
- 市价单：以 current_price ± slippage 成交（slippage 默认 0）。
- 限价单：Long 当 candle.low <= limit、Short 当 candle.high >= limit 以 limit 价成交；
  未触及返回空列表（挂起，由 update_market 后续每根检测）。
- 禁止 order book replay / depth matching / maker queue / partial fill。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol

from xpr.domain.order.entities import Fill
from xpr.domain.order.value_objects import OrderRequest
from xpr.domain.shared.types import Price


class MatchingEngineProtocol(Protocol):
    """撮合引擎协议（结构化子类型）。

    将 OrderRequest 在给定当前回放价与滑点下撮合成若干 Fill。市价单立即成交；
    限价单触及成交，未触及返回空列表。
    """

    def match(
        self,
        request: OrderRequest,
        current_price: Price,
        slippage: Decimal,
    ) -> list[Fill]:
        """撮合订单，返回成交列表（可能为空）。"""
        ...
