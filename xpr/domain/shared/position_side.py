"""持仓方向 — 共享内核枚举（Shared Kernel）。

P0-007 修正：PositionSide 使用 LONG/SHORT/NET/NONE 精确映射 OKX posSide 值。
依据 OKX-091（posSide=net 单向持仓）、OKX-099（posSide 固定 net）、
MASTER-023（单向持仓模式）。

该概念被 order / account / risk 等多个上下文共同引用，按 DDD Shared Kernel
原则（ADR-007）提升到 shared，避免 PositionSide 定义于 account 而 order 反向
依赖 account 的跨上下文耦合。
"""

from __future__ import annotations

from enum import Enum


class PositionSide(Enum):
    """仓位方向。

    OKX posSide 参数值映射：
    - net: 单向持仓模式标识（本系统固定使用，依据 OKX-099）
    - long: 多头持仓（双向模式，本系统不使用，但保留映射）
    - short: 空头持仓（双向模式，本系统不使用，但保留映射）
    - none: 无持仓

    本系统使用单向模式（net），posSide 参数固定为 NET。
    Position.side 字段反映实际持仓方向（LONG/SHORT/NONE），
    由持仓数量的正负值推导。

    Attributes:
        LONG: 多头持仓方向。
        SHORT: 空头持仓方向。
        NET: 单向模式标识（OKX posSide 参数值）。
        NONE: 无持仓。
    """

    LONG = "long"
    SHORT = "short"
    NET = "net"
    NONE = "none"

    @property
    def is_long(self) -> bool:
        """是否为多头方向。"""
        return self == PositionSide.LONG

    @property
    def is_short(self) -> bool:
        """是否为空头方向。"""
        return self == PositionSide.SHORT

    @property
    def has_position(self) -> bool:
        """是否有实际持仓（LONG 或 SHORT）。"""
        return self in (PositionSide.LONG, PositionSide.SHORT)
