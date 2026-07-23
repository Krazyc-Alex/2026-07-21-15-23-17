"""M4 ORM 模型结构测试 — 表/主键/索引定义（依据 DB-040~051、DB-065~068）。"""

from __future__ import annotations

from sqlalchemy import Index

from xpr.adapters.database.models import (
    CandleModel,
    OrderModel,
    SignalModel,
)


class TestModelMetadata:
    """ORM 模型元数据断言。"""

    def test_all_tables_registered(self) -> None:
        """四张核心表均注册到 metadata。"""
        names = set(CandleModel.metadata.tables.keys())
        assert {"candles", "orders", "signals", "positions"} <= names

    def test_candle_partitioned_parent(self) -> None:
        """candles 为按月 RANGE 分区的父表（DB-043~046）。"""
        table = CandleModel.__table__
        assert table.kwargs.get("postgresql_partition_by") == "RANGE (open_time)"

    def test_candle_composite_primary_key(self) -> None:
        """candles 主键包含 id 与 open_time（DB-044）。"""
        pk = CandleModel.__table__.primary_key.columns
        assert "id" in pk
        assert "open_time" in pk

    def test_candle_indexes(self) -> None:
        """candles 含 BRIN 与复合索引（DB-065）。"""
        index_names = {idx.name for idx in CandleModel.__table__.indexes}
        assert "brin_candles_open_time" in index_names
        assert "idx_candles_symbol_time" in index_names
        brin = next(
            idx for idx in CandleModel.__table__.indexes if idx.name == "brin_candles_open_time"
        )
        assert isinstance(brin, Index)
        assert brin.dialect_options["postgresql"].get("using") == "brin"

    def test_order_check_constraints(self) -> None:
        """orders 含 side / status CHECK 约束（DB-049）。"""
        constraint_names = {c.name for c in OrderModel.__table__.constraints}
        assert "ck_orders_side" in constraint_names
        assert "ck_orders_status" in constraint_names

    def test_order_partial_unique_index(self) -> None:
        """orders 含 exchange_order_id 部分唯一索引（DB-049）。"""
        for idx in OrderModel.__table__.indexes:
            if idx.name == "udx_orders_exchange_order_id":
                assert idx.unique is True
                assert idx.dialect_options["postgresql"].get("where") is not None
                break
        else:
            raise AssertionError("udx_orders_exchange_order_id 缺失")

    def test_signal_json_indicators(self) -> None:
        """signals.indicators 为 JSON 列（DB-051）。"""
        col = SignalModel.__table__.c.indicators
        assert col.nullable is True

    def test_numeric_precision(self) -> None:
        """金额列使用 NUMERIC(20,8)（DB-050）。"""
        for col_name in ("open_price", "high_price", "close_price"):
            col = CandleModel.__table__.c[col_name]
            assert col.type.__class__.__name__ == "Numeric"
            assert col.type.precision == 20
            assert col.type.scale == 8
