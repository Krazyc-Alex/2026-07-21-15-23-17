"""SQLAlchemy ORM 模型定义。

依据 MASTER-033（SQLAlchemy 2.0 async 风格）、DB-070（DeclarativeBase + Mapped 风格）、
DB-071（禁止 1.x Column 旧风格）、DB-040~051（表设计规范）。
ORM 模型是适配器层的持久化表示，与领域实体分离（映射见 mappers.py，依据 DB-072~073）。

设计说明：
    - K 线表为按月 RANGE 分区的父表（依据 DB-043~046），`open_time` 为分区键且纳入主键（DB-044）。
      为支持 15m 与 1H 双周期，使用单一 `candles` 分区父表 + `interval` 列（比规范示例的
      `candles_15m` 更具通用性，分区命名 `candles_202601` 等由迁移脚本维护，依据 DB-023/045）。
    - 所有金额/价格列使用 NUMERIC(20,8)（依据 DB-050），禁止 FLOAT。
    - 主键使用 UUID（依据 DB-042）。
    - 所有时间戳使用 TIMESTAMPTZ（依据 DB-041）。
    - 索引在模型 metadata 中声明（依据 DB-065~068），由 Alembic 迁移生成。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """ORM 基类。

    所有模型共享同一 metadata，作为 Alembic autogenerate 的元数据来源。
    """


class CandleModel(Base):
    """K 线 ORM 模型（按月 RANGE 分区的父表）。

    依据 DB-043~047：按 open_time 月度分区，open_time 纳入主键，confirm 标记闭合状态。
    15m 与 1H 周期共用本表，通过 interval 列区分。
    """

    __tablename__ = "candles"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    open_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    interval: Mapped[str] = mapped_column(String(8), nullable=False)
    close_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    open_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    high_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    low_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    close_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    volume_quote: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    confirm: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        # BRIN 索引：时序数据体积小、范围查询高效（DB-065）
        Index("brin_candles_open_time", "open_time", postgresql_using="brin"),
        # 复合索引：按 symbol + open_time 过滤（分区裁剪 + 符号过滤，DB-065）
        Index("idx_candles_symbol_time", "symbol", "open_time"),
        {"postgresql_partition_by": "RANGE (open_time)"},
    )


class OrderModel(Base):
    """订单 ORM 模型。

    依据 DB-049（状态 CHECK 约束与状态机一致）、DB-050（金额 NUMERIC(20,8)）。
    字段与领域 Order 实体一一对应（映射见 mappers.py）。
    """

    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    client_order_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    exchange_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    order_type: Mapped[str] = mapped_column(String(16), nullable=False)
    size: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    filled_size: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    avg_fill_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reduce_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    leverage: Mapped[int] = mapped_column(nullable=False, default=1)
    fee: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=Decimal("0"))
    error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    filled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_orders_status", "status"),
        Index("idx_orders_symbol_time", "symbol", "created_at"),
        # 部分唯一索引：仅对非空 exchange_order_id 保证唯一（DB-049 扩展）
        Index(
            "udx_orders_exchange_order_id",
            "exchange_order_id",
            unique=True,
            postgresql_where=(exchange_order_id.isnot(None)),
        ),
        CheckConstraint("side IN ('buy', 'sell')", name="ck_orders_side"),
        CheckConstraint(
            "status IN ('pending', 'submitted', 'partial_fill', 'filled', 'cancelled', 'rejected')",
            name="ck_orders_status",
        ),
    )


class SignalModel(Base):
    """信号 ORM 模型。

    依据 DB-051（indicators 用 JSONB 存储指标快照）。
    当前字段与领域 Signal 值对象一一对应（单一周期），双周期聚合信号在 M10/M11 扩展。
    """

    __tablename__ = "signals"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    strength: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    interval: Mapped[str] = mapped_column(String(8), nullable=False)
    close_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    indicators: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    candle_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_signals_candle_time", "candle_time"),
        Index("idx_signals_symbol_direction", "symbol", "direction"),
        CheckConstraint("direction IN ('long', 'short', 'neutral')", name="ck_signals_direction"),
    )


class PositionModel(Base):
    """仓位快照 ORM 模型。

    依据 DB-017（仓位快照 PG 持久化 + Redis 实时缓存）。
    字段与领域 Position 实体对应（映射见 mappers.py）。
    """

    __tablename__ = "positions"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    size: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    margin: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    leverage: Mapped[int] = mapped_column(nullable=False, default=1)
    unrealized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    liquidation_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_positions_symbol", "symbol"),
        CheckConstraint("side IN ('long', 'short', 'none', 'net')", name="ck_positions_side"),
    )
