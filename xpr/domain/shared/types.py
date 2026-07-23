"""共享类型定义 — 领域层基础类型别名。

所有类型使用 NewType 或 TypeAlias 声明，确保类型安全且不引入外部依赖。
依据 ARCH-011（领域层零外部依赖）、AI-024（完整类型提示）。

类型列表：
    Symbol       — 交易对标识（如 "XRP-USDT-SWAP"）
    Timestamp    — Unix 毫秒时间戳
    Price        — 价格（Decimal 子类型）
    Quantity     — 数量（合约张数）
    OrderId      — 订单 ID
    ClientOrderId — 客户端订单 ID（幂等键）
    ExchangeOrderId — 交易所订单 ID
    TradeId      — 成交 ID
    Interval     — K 线周期字符串
    Percentage   — 百分比值（0-100）
"""

from __future__ import annotations

from decimal import Decimal
from typing import NewType

# --- 标识类型 ---

Symbol = NewType("Symbol", str)
"""交易对标识。格式：{BASE}-{QUOTE}-{SWAP}（如 "XRP-USDT-SWAP"）。"""

Timestamp = NewType("Timestamp", int)
"""Unix 毫秒时间戳。OKX API 统一使用毫秒精度。"""

OrderId = NewType("OrderId", str)
"""系统内部订单 ID。"""

ClientOrderId = NewType("ClientOrderId", str)
"""客户端订单 ID（OKX clOrdId）。用于幂等控制，防止重复下单。"""

ExchangeOrderId = NewType("ExchangeOrderId", str)
"""交易所返回的订单 ID（OKX ordId）。"""

TradeId = NewType("TradeId", str)
"""成交记录 ID。"""

Interval = NewType("Interval", str)
"""K 线周期。OKX bar 参数值（如 "15m"、"1H"、"4H"、"1D"）。"""

# --- 数值类型 ---

Price = NewType("Price", Decimal)
"""价格。使用 Decimal 确保精度，避免浮点误差。"""

Quantity = NewType("Quantity", Decimal)
"""数量（合约张数）。OKX 永续合约以张为单位。"""

Percentage = NewType("Percentage", Decimal)
"""百分比值。范围 0-100，如 5.0 表示 5%。"""

# --- 便捷构造器 ---


def make_symbol(base: str, quote: str, instrument_type: str = "SWAP") -> Symbol:
    """构造交易对标识。

    Args:
        base: 基础币种（如 "XRP"）。
        quote: 计价币种（如 "USDT"）。
        instrument_type: 合约类型（默认 "SWAP" 永续）。

    Returns:
        交易对 Symbol（如 "XRP-USDT-SWAP"）。

    Raises:
        ValueError: base 或 quote 为空。
    """
    if not base or not quote:
        raise ValueError("base 和 quote 不能为空")
    return Symbol(f"{base}-{quote}-{instrument_type}")
