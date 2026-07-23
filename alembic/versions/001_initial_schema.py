"""initial schema: candles (partitioned), orders, signals, positions

依据 DB-040~051（表设计规范）、DB-043~046（K 线 RANGE 分区）、
DB-049（订单 CHECK 约束）、DB-051（信号 JSONB）、DB-080~086（迁移规范）。

- candles 为按月 RANGE 分区的父表，open_time 为分区键且纳入主键（DB-044）。
  15m 与 1H 双周期共用本表，通过 interval 列区分。
- 初始创建当前月 + 未来 5 个月的月度分区（覆盖 DB-086「提前创建未来 3 个月分区」）。
- orders / signals / positions 为普通表，含对应索引与 CHECK 约束。

Revision ID: 001
Revises:
Create Date: 2026-07-23

"""

from __future__ import annotations

from datetime import date

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None

# K 线分区范围：当前月 + 未来 5 个月（覆盖 DB-086「提前创建未来 3 个月分区」）
_PARTITION_START_YEAR = 2026
_PARTITION_START_MONTH = 7
_PARTITION_MONTHS = 6


def _partition_bounds(year: int, month: int) -> tuple[str, str]:
    """返回某月的 [起始, 结束) ISO 日期边界。"""
    start = date(year, month, 1)
    nxt = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start.isoformat(), nxt.isoformat()


def _partition_name(year: int, month: int) -> str:
    """返回分区表名，如 candles_202607。"""
    return f"candles_{year}{month:02d}"


def _iter_partition_months() -> list[tuple[int, int]]:
    """生成分区覆盖的 (年, 月) 序列。"""
    months: list[tuple[int, int]] = []
    year, month = _PARTITION_START_YEAR, _PARTITION_START_MONTH
    for _ in range(_PARTITION_MONTHS):
        months.append((year, month))
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return months


def upgrade() -> None:
    # ============ candles 分区父表 ============
    op.create_table(
        "candles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("open_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("interval", sa.String(8), nullable=False),
        sa.Column("close_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("high_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("low_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("close_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("volume", sa.Numeric(20, 8), nullable=False),
        sa.Column("volume_quote", sa.Numeric(20, 8), nullable=False),
        sa.Column("confirm", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", "open_time"),
        postgresql_partition_by="RANGE (open_time)",
    )
    # BRIN 索引：时序数据范围查询高效（DB-065），创建于分区父表并下推到各分区
    op.create_index("brin_candles_open_time", "candles", ["open_time"], postgresql_using="brin")
    # 复合索引：symbol + open_time（分区裁剪 + 符号过滤，DB-065）
    op.create_index("idx_candles_symbol_time", "candles", ["symbol", "open_time"])

    # ============ 初始月度分区 ============
    for year, month in _iter_partition_months():
        name = _partition_name(year, month)
        start, nxt = _partition_bounds(year, month)
        op.execute(
            sa.text(
                f"CREATE TABLE {name} PARTITION OF candles FOR VALUES FROM ('{start}') TO ('{nxt}')"
            )
        )

    # ============ orders ============
    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("client_order_id", sa.String(64), nullable=False),
        sa.Column("exchange_order_id", sa.String(64), nullable=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("order_type", sa.String(16), nullable=False),
        sa.Column("size", sa.Numeric(20, 8), nullable=False),
        sa.Column("price", sa.Numeric(20, 8), nullable=True),
        sa.Column("filled_size", sa.Numeric(20, 8), nullable=False, server_default=sa.text("0")),
        sa.Column("avg_fill_price", sa.Numeric(20, 8), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("reduce_only", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("leverage", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("fee", sa.Numeric(20, 8), nullable=False, server_default=sa.text("0")),
        sa.Column("error_code", sa.String(32), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_order_id"),
        sa.CheckConstraint("side IN ('buy', 'sell')", name="ck_orders_side"),
        sa.CheckConstraint(
            "status IN ('pending', 'submitted', 'partial_fill', 'filled', 'cancelled', 'rejected')",
            name="ck_orders_status",
        ),
    )
    op.create_index("idx_orders_status", "orders", ["status"])
    op.create_index("idx_orders_symbol_time", "orders", ["symbol", "created_at"])
    # 部分唯一索引：仅对非空 exchange_order_id 保证唯一（DB-049 扩展）
    op.create_index(
        "udx_orders_exchange_order_id",
        "orders",
        ["exchange_order_id"],
        unique=True,
        postgresql_where=sa.text("exchange_order_id IS NOT NULL"),
    )

    # ============ signals ============
    op.create_table(
        "signals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("strength", sa.Numeric(5, 4), nullable=False),
        sa.Column("interval", sa.String(8), nullable=False),
        sa.Column("close_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("indicators", postgresql.JSON(), nullable=True),
        sa.Column("candle_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "direction IN ('long', 'short', 'neutral')", name="ck_signals_direction"
        ),
    )
    op.create_index("idx_signals_candle_time", "signals", ["candle_time"])
    op.create_index("idx_signals_symbol_direction", "signals", ["symbol", "direction"])

    # ============ positions ============
    op.create_table(
        "positions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("size", sa.Numeric(20, 8), nullable=False),
        sa.Column("entry_price", sa.Numeric(20, 8), nullable=False),
        sa.Column("margin", sa.Numeric(20, 8), nullable=False),
        sa.Column("leverage", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column(
            "unrealized_pnl",
            sa.Numeric(20, 8),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("liquidation_price", sa.Numeric(20, 8), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("side IN ('long', 'short', 'none', 'net')", name="ck_positions_side"),
    )
    op.create_index("idx_positions_symbol", "positions", ["symbol"])


def downgrade() -> None:
    # 删除顺序与创建相反：先普通表，再分区，最后父表
    op.drop_table("positions")
    op.drop_table("signals")
    op.drop_table("orders")
    for year, month in _iter_partition_months():
        op.execute(sa.text(f"DROP TABLE IF EXISTS {_partition_name(year, month)}"))
    op.drop_table("candles")
