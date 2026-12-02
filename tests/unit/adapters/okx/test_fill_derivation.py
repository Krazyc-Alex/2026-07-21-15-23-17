"""``OrderFillDeriver`` 单元测试（ADR-024）。

覆盖 ADR-024 Decision 2/3/4/5：
- ``accFillSz`` 单调差分还原单笔 / 多笔成交；
- 重复推送、乱序推送、终态后推送均不产生成交（INV-FILL-02 / INV-FILL-03）；
- 手续费按累计差分（INV-FILL-04）；
- 聚合推送（增量 ≠ ``fillSz``）改用 ``avgPx``；
- ``trade_id`` 为确定性合成值（Decision 3）。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from xpr.adapters.okx.errors import OKXInvalidResponseError
from xpr.adapters.okx.fill_derivation import OrderFillDeriver
from xpr.domain.order.value_objects import OrderSide
from xpr.domain.shared.types import ExchangeOrderId, Symbol, TradeId

_ORD_ID = "4151311613582585857"


def _row(
    *,
    acc: str,
    state: str = "partially_filled",
    fill_sz: str | None = None,
    fill_px: str = "0.9376",
    avg_px: str = "0.9376",
    fee: str = "0",
    reduce_only: str = "false",
    ord_id: str = _ORD_ID,
    side: str = "buy",
) -> dict[str, str]:
    """构造一行 ``orders`` 推送（字段与 OKX 实测报文一致）。"""
    return {
        "ordId": ord_id,
        "clOrdId": "xprpaperm1",
        "instId": "XRP-USDT-SWAP",
        "side": side,
        "ordType": "market",
        "sz": "1",
        "state": state,
        "fillSz": fill_sz if fill_sz is not None else acc,
        "fillPx": fill_px,
        "avgPx": avg_px,
        "accFillSz": acc,
        "fee": fee,
        "feeCcy": "USDT",
        "reduceOnly": reduce_only,
        "uTime": "1796216152637",
    }


@pytest.mark.unit
class TestOrderFillDeriver:
    """成交派生（ADR-024）。"""

    def test_live_then_filled_emits_single_fill(self) -> None:
        """空仓推送不发射；转 filled 时发射一笔完整成交。"""
        deriver = OrderFillDeriver()

        assert deriver.derive([_row(acc="0", state="live", fee="0")]) == []

        emitted = deriver.derive(
            [_row(acc="1", state="filled", fee="-0.04688")]
        )
        assert len(emitted) == 1
        fill, reduce_only = emitted[0]
        assert fill.quantity == Decimal("1")
        assert fill.price == Decimal("0.9376")
        assert fill.fee == Decimal("-0.04688")
        assert fill.symbol == Symbol("XRP-USDT-SWAP")
        assert fill.side is OrderSide.BUY
        assert reduce_only is False
        assert fill.order_id == ExchangeOrderId(_ORD_ID)

    def test_duplicate_push_is_idempotent(self) -> None:
        """INV-FILL-02：同一累计量重推不产生第二笔成交。"""
        deriver = OrderFillDeriver()
        row = _row(acc="1", state="filled", fee="-0.04688")

        assert len(deriver.derive([row])) == 1
        assert deriver.derive([row]) == []
        assert deriver.derive([row]) == []

    def test_regressed_acc_emits_nothing(self) -> None:
        """INV-FILL-02：乱序（累计量回退）推送不产生成交。"""
        deriver = OrderFillDeriver()
        assert len(deriver.derive([_row(acc="3")])) == 1

        assert deriver.derive([_row(acc="1")]) == []

    def test_partial_fills_emit_progressive_deltas(self) -> None:
        """两次部分成交 → 两笔成交，数量为增量，手续费为差分。"""
        deriver = OrderFillDeriver()

        first = deriver.derive([_row(acc="1", fill_px="0.90", avg_px="0.90", fee="-0.01")])
        second = deriver.derive([_row(acc="3", fill_px="0.94", avg_px="0.93", fee="-0.05")])

        assert first[0][0].quantity == Decimal("1")
        assert first[0][0].fee == Decimal("-0.01")
        assert second[0][0].quantity == Decimal("2")
        # 累计手续费 -0.05 减去已发射的 -0.01，本次为 -0.04。
        assert second[0][0].fee == Decimal("-0.04")

    def test_terminal_order_stops_emitting(self) -> None:
        """INV-FILL-03：终态（filled/canceled）之后一律不发射。"""
        deriver = OrderFillDeriver()
        assert len(deriver.derive([_row(acc="1", state="filled")])) == 1

        # 终态后即使累计量继续增长也不得再发射。
        assert deriver.derive([_row(acc="2", state="filled")]) == []

    def test_canceled_with_residual_acc_emits_then_seals(self) -> None:
        """部分成交后撤单：先发射增量，随后封盘。"""
        deriver = OrderFillDeriver()
        assert len(deriver.derive([_row(acc="1", state="canceled")])) == 1

        assert deriver.derive([_row(acc="1", state="canceled")]) == []

    def test_aggregated_push_uses_average_price(self) -> None:
        """增量 ≠ fillSz（一次推送聚合多笔）→ 用订单级均价，而非最后一笔价。"""
        deriver = OrderFillDeriver()

        emitted = deriver.derive(
            [_row(acc="5", fill_sz="1", fill_px="0.99", avg_px="0.94")]
        )
        assert len(emitted) == 1
        assert emitted[0][0].quantity == Decimal("5")
        assert emitted[0][0].price == Decimal("0.94")

    def test_missing_price_raises(self) -> None:
        """fillPx 与 avgPx 皆空 → 抛适配器异常，不静默产生零价成交。"""
        deriver = OrderFillDeriver()

        with pytest.raises(OKXInvalidResponseError, match="缺少可用价格"):
            deriver.derive([_row(acc="1", fill_px="", avg_px="")])

    def test_reduce_only_is_propagated(self) -> None:
        """B-INVARIANT-03：reduceOnly 必须透传给应用层。"""
        deriver = OrderFillDeriver()

        emitted = deriver.derive(
            [_row(acc="1", state="filled", reduce_only="true", side="sell")]
        )
        assert emitted[0][1] is True
        assert emitted[0][0].side is OrderSide.SELL

    def test_trade_id_is_deterministic(self) -> None:
        """Decision 3：(订单, 累计成交量) 稳定映射到同一合成 ID。"""
        deriver = OrderFillDeriver()

        emitted = deriver.derive([_row(acc="2", state="filled")])
        assert emitted[0][0].trade_id == TradeId(f"{_ORD_ID}@2")

    def test_orders_are_independent(self) -> None:
        """不同订单的游标互不干扰。"""
        deriver = OrderFillDeriver()

        emitted = deriver.derive(
            [_row(acc="1", ord_id="A"), _row(acc="2", ord_id="B")]
        )
        assert [f.order_id for f, _ in emitted] == [
            ExchangeOrderId("A"),
            ExchangeOrderId("B"),
        ]
        # A 的游标为 1，再推 A 的 acc=2 只发射 1 的增量。
        follow_up = deriver.derive([_row(acc="2", ord_id="A")])
        assert follow_up[0][0].quantity == Decimal("1")
