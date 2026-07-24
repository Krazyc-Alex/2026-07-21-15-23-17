"""ORM 模型 ↔ 领域实体映射。

依据 DB-072（ORM 与领域实体分离）、DB-073（双向映射放 mappers.py）、
ARCH-060（领域层不知道 ORM 模型存在）。

本模块是适配器层内部的纯函数集合，负责：
    - 类型转换：unix 毫秒时间戳 ↔ UTC datetime
    - 枚举 ↔ 字符串（领域枚举 ↔ DB VARCHAR）
    - NewType 包装/解包（Symbol/Price/Quantity 等）

映射策略：
    - K 线与订单使用确定性 UUID5（基于自然幂等键 symbol+interval+open_time /
      client_order_id），使仓储 save 可通过主键 upsert 实现幂等写入（避免重复 K 线/订单）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from xpr.adapters.database.models import (
    CandleModel,
    OrderModel,
    PositionModel,
    SignalModel,
)
from xpr.domain.account.position import Position
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import (
    ClientOrderId,
    OrderSide,
    OrderStatus,
    OrderType,
)
from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import (
    ExchangeOrderId as ExchangeOrderIdType,
)
from xpr.domain.shared.types import (
    Interval,
    Price,
    Quantity,
    Symbol,
    Timestamp,
)
from xpr.domain.strategy.signal import Signal, SignalDirection

# 用于派生确定性 UUID 的命名空间
_UUID_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


def _ts_to_dt(ts: int) -> datetime:
    """Unix 毫秒时间戳 → UTC datetime。"""
    return datetime.fromtimestamp(ts / 1000, tz=UTC)


def _dt_to_ts(dt: datetime) -> int:
    """UTC datetime → Unix 毫秒时间戳。"""
    return int(dt.timestamp() * 1000)


# ---------------------------------------------------------------------------
# Candle
# ---------------------------------------------------------------------------


def candle_to_model(candle: Candle) -> CandleModel:
    """领域 Candle → ORM CandleModel（确定性主键，幂等写入）。"""
    open_ms = int(candle.open_time)
    deterministic_id = uuid.uuid5(
        _UUID_NAMESPACE,
        f"candle:{candle.symbol}:{candle.interval.value}:{open_ms}",
    )
    return CandleModel(
        id=deterministic_id,
        open_time=_ts_to_dt(open_ms),
        symbol=str(candle.symbol),
        interval=candle.interval.value,
        close_time=_ts_to_dt(int(candle.close_time)),
        open_price=candle.open_price,
        high_price=candle.high_price,
        low_price=candle.low_price,
        close_price=candle.close_price,
        volume=candle.volume,
        volume_quote=candle.volume_quote,
        confirm=True,
    )


def candle_from_model(model: CandleModel) -> Candle:
    """ORM CandleModel → 领域 Candle。"""
    return Candle(
        symbol=Symbol(model.symbol),
        interval=CandleInterval.from_string(model.interval),
        open_time=Timestamp(_dt_to_ts(model.open_time)),
        close_time=Timestamp(_dt_to_ts(model.close_time)),
        open_price=Price(model.open_price),
        high_price=Price(model.high_price),
        low_price=Price(model.low_price),
        close_price=Price(model.close_price),
        volume=Quantity(model.volume),
        volume_quote=model.volume_quote,
    )


# ---------------------------------------------------------------------------
# Order
# ---------------------------------------------------------------------------


def order_to_model(order: Order) -> OrderModel:
    """领域 Order → ORM OrderModel（client_order_id 确定性主键，幂等写入）。"""
    deterministic_id = uuid.uuid5(_UUID_NAMESPACE, f"order:{order.client_order_id}")
    return OrderModel(
        id=deterministic_id,
        client_order_id=order.client_order_id,
        exchange_order_id=order.exchange_order_id if order.exchange_order_id else None,
        symbol=str(order.symbol),
        side=order.side.value,
        order_type=order.order_type.value,
        size=order.size,
        price=order.price,
        filled_size=order.filled_size,
        avg_fill_price=order.average_price,
        status=order.status.value,
        reduce_only=order.reduce_only,
        leverage=order.leverage,
        error_code=None,
        error_message=None,
    )


def order_from_model(model: OrderModel) -> Order:
    """ORM OrderModel → 领域 Order。"""
    return Order(
        client_order_id=ClientOrderId(model.client_order_id),
        symbol=Symbol(model.symbol),
        side=OrderSide(model.side),
        order_type=OrderType(model.order_type),
        size=Quantity(model.size),
        price=Price(model.price) if model.price is not None else None,
        status=OrderStatus(model.status),
        exchange_order_id=ExchangeOrderIdType(model.exchange_order_id)
        if model.exchange_order_id
        else None,
        filled_size=Quantity(model.filled_size),
        average_price=Price(model.avg_fill_price) if model.avg_fill_price is not None else None,
        leverage=model.leverage,
        reduce_only=model.reduce_only,
        created_at=Timestamp(_dt_to_ts(model.created_at)),
        updated_at=Timestamp(_dt_to_ts(model.updated_at)),
    )


# ---------------------------------------------------------------------------
# Signal
# ---------------------------------------------------------------------------


def signal_to_model(signal: Signal) -> SignalModel:
    """领域 Signal → ORM SignalModel。"""
    return SignalModel(
        id=uuid.uuid4(),
        symbol=str(signal.symbol),
        direction=signal.direction.value,
        strength=signal.strength,
        interval=signal.interval,
        close_price=signal.close_price,
        reason=signal.reason,
        indicators=None,
        candle_time=_ts_to_dt(int(signal.timestamp)),
    )


def signal_from_model(model: SignalModel) -> Signal:
    """ORM SignalModel → 领域 Signal。"""
    return Signal(
        symbol=Symbol(model.symbol),
        direction=SignalDirection(model.direction),
        strength=model.strength,
        interval=Interval(model.interval),
        close_price=Price(model.close_price),
        timestamp=Timestamp(_dt_to_ts(model.candle_time)),
        reason=model.reason,
    )


# ---------------------------------------------------------------------------
# Position
# ---------------------------------------------------------------------------


def position_to_model(position: Position) -> PositionModel:
    """领域 Position → ORM PositionModel。"""
    return PositionModel(
        id=uuid.uuid4(),
        symbol=str(position.symbol),
        side=position.side.value,
        size=position.size,
        entry_price=position.entry_price,
        margin=position.margin,
        leverage=position.leverage,
        unrealized_pnl=position.unrealized_pnl,
        liquidation_price=position.liquidation_price,
        updated_at=_ts_to_dt(int(position.timestamp)),
    )


def position_from_model(model: PositionModel) -> Position:
    """ORM PositionModel → 领域 Position。"""
    updated_ms = _dt_to_ts(model.updated_at)
    return Position(
        symbol=Symbol(model.symbol),
        side=PositionSide(model.side),
        size=Quantity(model.size),
        entry_price=Price(model.entry_price),
        margin=model.margin,
        leverage=model.leverage,
        unrealized_pnl=model.unrealized_pnl,
        liquidation_price=Price(model.liquidation_price)
        if model.liquidation_price is not None
        else None,
        timestamp=Timestamp(updated_ms),
    )
