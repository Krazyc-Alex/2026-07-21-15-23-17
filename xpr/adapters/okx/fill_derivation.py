"""``orders`` 频道成交派生（ADR-024）。

ADR-023 原以 ``fills`` 私有频道为成交事实来源。M12.4.3 §24 探针实证该频道在 Demo
环境被服务端按**账户属性**拒绝（``64003``，根因 ``feeTier=null``），且与报文参数无关
——六种 ``instType`` 变体返回同一错误。成交事实因此改由 ``orders`` 频道的状态推送派生。

派生的可行性依据（§24.3 实测原文）：``orders`` 在 ``state=filled`` 的推送中携带
``fillPx`` / ``fillSz`` / ``avgPx`` / ``accFillSz`` / ``fee`` / ``feeCcy`` /
``reduceOnly`` —— 构造 ``Fill`` 所需字段齐备。

核心是 ``accFillSz``（订单累计成交量）的**单调差分**：每笔成交 = 累计量相对上一次观测
的增量。该性质同时给出幂等与去重（INV-FILL-02）：重复或乱序推送只会得到非正增量。

本模块为纯计算，不做 I/O、不持有连接，便于完整单测覆盖。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from xpr.adapters.okx.dto import (
    _ORDER_SIDE_MAP,
    _parse_optional_decimal,
    _parse_timestamp,
    _require_str,
)
from xpr.adapters.okx.errors import OKXInvalidResponseError
from xpr.domain.order.entities import Fill
from xpr.domain.order.value_objects import OrderSide, Price, Quantity
from xpr.domain.shared.types import ExchangeOrderId, Symbol, TradeId

#: 订单终态：进入后不再产生任何成交（INV-FILL-03）。
_TERMINAL_STATES = frozenset({"filled", "canceled"})


@dataclass
class _OrderFillState:
    """单个订单的派生游标。

    Attributes:
        last_acc_fill_sz: 已发射的累计成交量（下一笔成交的起点）。
        last_fee: 已发射的累计手续费（用于差分）。
        terminal: 是否已进入终态（终态后一律不再发射）。
    """

    last_acc_fill_sz: Decimal
    last_fee: Decimal
    terminal: bool = False


class OrderFillDeriver:
    """从 ``orders`` 频道推送派生成交（ADR-024 Decision 2）。

    一个实例对应一条 WS 连接的生命周期；重连**不重置**内部游标——重连期间若订单
    继续成交，增量应继续被计入（``orders`` 是纯变更流、无快照回放，Decision 4）。

    Example:
        >>> deriver = OrderFillDeriver()
        >>> rows = [{"ordId": "1", "accFillSz": "1", "fillSz": "1", "fillPx": "0.5",
        ...          "avgPx": "0.5", "fee": "-0.01", "feeCcy": "USDT", "instId":
        ...          "XRP-USDT-SWAP", "side": "buy", "state": "filled",
        ...          "uTime": "1700000000000", "reduceOnly": "false"}]
        >>> len(deriver.derive(rows))
        1
    """

    def __init__(self) -> None:
        """初始化空游标表。"""
        self._states: dict[str, _OrderFillState] = {}

    def derive(self, rows: list[dict[str, str]]) -> list[tuple[Fill, bool]]:
        """将一批 ``orders`` 推送行派生为成交列表。

        Args:
            rows: ``orders`` 频道的 ``data`` 数组。

        Returns:
            ``(Fill, reduce_only)`` 列表，按行序排列；无成交时为空列表。
            与 ``FillReceived`` 所需的二元组一致（ADR-023 Decision 3）。

        Raises:
            OKXInvalidResponseError: 缺必填字段、非法数字、未知方向，或成交增量无法
                确定价格（``fillPx`` / ``avgPx`` 皆空）。
        """
        emitted: list[tuple[Fill, bool]] = []
        for row in rows:
            fill = self._derive_row(row)
            if fill is not None:
                emitted.append(fill)
        return emitted

    def _derive_row(self, row: dict[str, str]) -> tuple[Fill, bool] | None:
        """派生单行；无增量或已终态时返回 ``None``。"""
        order_id_raw = _require_str(row, "ordId")
        state = self._states.get(order_id_raw)
        if state is not None and state.terminal:
            # INV-FILL-03：终态订单不再发射（即使收到重推/异常增量）。
            return None

        acc = _parse_optional_decimal(row.get("accFillSz")) or Decimal("0")
        prev = state.last_acc_fill_sz if state is not None else Decimal("0")
        delta = acc - prev
        if delta <= 0:
            # INV-FILL-02：重复推送或乱序推送，无新增成交。
            return None

        last_fee = state.last_fee if state is not None else Decimal("0")
        cumulative_fee = _parse_optional_decimal(row.get("fee")) or Decimal("0")
        fill = self._build_fill(
            row,
            order_id_raw,
            acc=acc,
            quantity=delta,
            # INV-FILL-04：累计手续费差分，OKX 手续费为负值，故差分亦为负。
            fee=cumulative_fee - last_fee,
        )

        self._states[order_id_raw] = _OrderFillState(
            last_acc_fill_sz=acc,
            last_fee=cumulative_fee,
            terminal=_require_str(row, "state") in _TERMINAL_STATES,
        )
        return fill, str(row.get("reduceOnly", "false")).lower() == "true"

    def _build_fill(
        self,
        row: dict[str, str],
        order_id_raw: str,
        *,
        acc: Decimal,
        quantity: Decimal,
        fee: Decimal,
    ) -> Fill:
        """构造单笔成交（数量与手续费为本次增量，由调用方算好）。"""
        side_raw = _require_str(row, "side")
        side: OrderSide | None = _ORDER_SIDE_MAP.get(side_raw)
        if side is None:
            raise OKXInvalidResponseError(f"未定义的 OKX 订单方向：{side_raw!r}")

        return Fill(
            # ADR-024 Decision 3：(订单, 累计成交量) 的确定性合成 ID。
            # orders 推送不含 tradeId，而 Fill 必填该字段且 domain 冻结。
            trade_id=TradeId(f"{order_id_raw}@{acc}"),
            order_id=ExchangeOrderId(order_id_raw),
            symbol=Symbol(_require_str(row, "instId")),
            side=side,
            price=self._resolve_price(row, quantity),
            quantity=Quantity(quantity),
            fee=fee,
            fee_currency=_require_str(row, "feeCcy"),
            timestamp=_parse_timestamp(
                row.get("uTime") or row.get("fillTime") or row.get("cTime")
            ),
        )

    def _resolve_price(self, row: dict[str, str], delta: Decimal) -> Price:
        """确定本笔成交的单价（ADR-024 Decision 2）。

        单笔推送时 ``delta == fillSz``，``fillPx`` 是精确成交价；一次推送聚合多笔时
        ``fillPx`` 只是最后一笔的价，用它会算错该批成交的名义价值，此时订单级均价
        ``avgPx`` 是唯一可得的聚合价。
        """
        fill_px = _parse_optional_decimal(row.get("fillPx"))
        fill_sz = _parse_optional_decimal(row.get("fillSz"))
        if fill_px is not None and fill_px > 0 and fill_sz == delta:
            return Price(fill_px)
        avg_px = _parse_optional_decimal(row.get("avgPx"))
        if avg_px is not None and avg_px > 0:
            return Price(avg_px)
        if fill_px is not None and fill_px > 0:
            return Price(fill_px)
        raise OKXInvalidResponseError(
            "订单成交推送缺少可用价格（fillPx 与 avgPx 均为空）："
            f"ordId={row.get('ordId')!r}"
        )
