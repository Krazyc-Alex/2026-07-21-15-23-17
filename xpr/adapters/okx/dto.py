"""OKX ↔ XPR Domain DTO 映射层（M5 Step 2，MAP-001 Frozen）。

集中实现 OKX JSON 与领域类型之间的全部映射，是适配器层唯一的数据转换点（M-1）。
依据 MAP-001（Frozen）、OKX-062（集中映射）、OKX-182（全字段覆盖）、
M-2（枚举收敛）、M-3（Decimal 精度）、M-4（NewType 构造）、M-8（模式≠方向）、
M-9（未闭合 K 线不进信号）、C7（适配器异常边界）、C8（Result 错误类型）。

设计要点：
- 所有数值一律经 ``Decimal(str(...))`` 构造，禁止 ``float`` 承载金额（M-3）。
- ``Symbol`` / ``Price`` / ``Quantity`` / ``ClientOrderId`` / ``ExchangeOrderId``
  必须用对应 ``NewType`` 构造（M-4）。
- OKX 周期字符串（``candle15m`` / ``candle1H``）在映射内向 ``CandleInterval`` 枚举
  收敛，禁止裸字符串分支（M-2 / CDC-4）。
- 持仓方向由 ``pos`` 正负推导 → ``PositionSide.LONG/SHORT/NONE``；``posSide``（恒 ``net``）
  为账户模式标识，不参与方向映射（MAP-001 Issue 01 / M-8）。
- ``confirm=0`` 的未闭合 K 线在映射层被过滤（返回 ``None``，由调用方丢弃），
  禁止进入信号引擎（MAP-001 Issue 02 / M-9）。未闭合属正常业务分支（实时展示/缓存），
  非异常，不抛错、不打日志。
- 任何结构非法（缺字段 / 非法数字 / 未知枚举）一律抛 ``OKXInvalidResponseError``
  （C7），并将领域构造可能抛出的领域异常转换为适配器异常，绝不向应用层泄漏领域异常。
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from xpr.adapters.okx.errors import OKXInvalidResponseError
from xpr.domain.account.balance import Balance
from xpr.domain.account.position import Position
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.market.exceptions import InvalidCandleError, InvalidIntervalError
from xpr.domain.market.orderbook import OrderBook, OrderBookLevel
from xpr.domain.market.tick import Tick
from xpr.domain.order.entities import Fill, Order
from xpr.domain.order.value_objects import (
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
)
from xpr.domain.shared.constants import POSITION_MODE
from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import (
    ClientOrderId,
    ExchangeOrderId,
    Price,
    Quantity,
    Symbol,
    Timestamp,
    TradeId,
)
from xpr.infrastructure.logging import get_logger

_logger = get_logger(__name__)

# OKX WS / REST K 线频道前缀（OKX-050）。
_CANDLE_CHANNEL_PREFIX = "candle"


# === 数值 / 字段解析助手（集中处理 M-3 / M-4 / 异常边界 C7）===


def _require_str(data: dict[str, str], key: str) -> str:
    """取必填字符串字段，缺失或为空时抛适配器异常。"""
    value = data.get(key)
    if value is None or value == "":
        raise OKXInvalidResponseError(f"OKX 响应缺少必填字段：{key}")
    return value


def _parse_decimal(raw: str | None, *, field: str) -> Decimal:
    """将 OKX 字符串数值解析为 Decimal，非法时抛适配器异常（M-3）。"""
    if raw is None or raw == "":
        raise OKXInvalidResponseError(f"字段 {field} 缺失或为空，无法解析为 Decimal")
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        raise OKXInvalidResponseError(f"字段 {field} 不是合法数字：{raw!r}") from None


def _parse_optional_decimal(raw: str | None) -> Decimal | None:
    """解析可选 Decimal；空 / None 返回 None。"""
    if raw is None or raw == "":
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        raise OKXInvalidResponseError(f"字段值不是合法数字：{raw!r}") from None


def _parse_optional_price(raw: str | None) -> Price | None:
    """解析可选价格（Decimal → ``Price`` NewType）；空 / None 返回 None。"""
    dec = _parse_optional_decimal(raw)
    return Price(dec) if dec is not None else None


def _parse_timestamp(raw: str | None) -> Timestamp:
    """解析 Unix 毫秒时间戳；缺失返回 0（占位，由上层补齐）。"""
    if raw is None or raw == "":
        return Timestamp(0)
    try:
        return Timestamp(int(raw))
    except (ValueError, TypeError):
        raise OKXInvalidResponseError(f"非法时间戳：{raw!r}") from None


def _position_side_from_pos(pos: Decimal) -> PositionSide:
    """由持仓数量正负推导持仓方向（MAP-001 Issue 01 / M-8）。

    OKX ``pos`` 正 → LONG，负 → SHORT，零 → NONE。
    """
    if pos > 0:
        return PositionSide.LONG
    if pos < 0:
        return PositionSide.SHORT
    return PositionSide.NONE


# === 订单（OrderPort 映射，MAP-001 §2）===


def domain_order_to_okx_request(req: OrderRequest) -> dict[str, str]:
    """领域 ``OrderRequest`` → OKX 下单 POST body（MAP-001 §2.1）。

    Args:
        req: 下单请求值对象。

    Returns:
        OKX 下单接口所需的 body 字典（全部值为字符串，符合 MAP-001 约定）。

    Notes:
        - ``posSide`` 恒为 ``net``（单向持仓，OKX-099 / M-5 / M-8）。
        - ``clOrdId`` 透传；为空时由本函数生成 UUID 幂等键（与 ``Order.from_request``
          保持一致），调用方应从返回值读取以回填本地 ``Order``。
        - 市价单省略 ``px``（OKX-095）。
    """
    client_order_id = req.client_order_id or ClientOrderId(str(uuid.uuid4()))
    body: dict[str, str] = {
        "instId": str(req.symbol),
        "tdMode": req.td_mode.value,
        "posSide": POSITION_MODE,
        "side": req.side.value,
        "ordType": req.order_type.value,
        "sz": str(req.size),
        "clOrdId": str(client_order_id),
        "lever": str(req.leverage),
        "reduceOnly": "true" if req.reduce_only else "false",
    }
    if req.price is not None:
        body["px"] = str(req.price)
    return body


_ORDER_SIDE_MAP: dict[str, OrderSide] = {
    "buy": OrderSide.BUY,
    "sell": OrderSide.SELL,
}

_ORDER_TYPE_MAP: dict[str, OrderType] = {
    "limit": OrderType.LIMIT,
    "market": OrderType.MARKET,
    "post_only": OrderType.POST_ONLY,
    "fok": OrderType.FOK,
    "ioc": OrderType.IOC,
}

_ORDER_STATE_MAP: dict[str, OrderStatus] = {
    "live": OrderStatus.SUBMITTED,
    "partially_filled": OrderStatus.PARTIALLY_FILLED,
    "filled": OrderStatus.FILLED,
    "canceled": OrderStatus.CANCELLED,
    "mmp_canceled": OrderStatus.CANCELLED,
    "rejected": OrderStatus.REJECTED,
    "expired": OrderStatus.EXPIRED,
}


def okx_state_to_status(state: str) -> OrderStatus:
    """OKX 订单 ``state`` → 领域 ``OrderStatus``（MAP-001 §2.3）。

    Args:
        state: OKX 订单状态字符串（如 ``live`` / ``filled``）。

    Returns:
        对应的领域订单状态。

    Raises:
        OKXInvalidResponseError: 遇到未定义的订单状态。
    """
    try:
        return _ORDER_STATE_MAP[state]
    except KeyError:
        raise OKXInvalidResponseError(f"未定义的 OKX 订单状态：{state!r}") from None


def okx_order_to_domain(data: dict[str, str]) -> Order:
    """OKX 订单响应 / 状态推送 → 领域 ``Order``（MAP-001 §2.2）。

    Args:
        data: OKX 订单对象（字段均为字符串）。

    Returns:
        重建的订单实体。

    Raises:
        OKXInvalidResponseError: 缺必填字段、非法数字或未知枚举（C7）。
    """
    client_order_id = ClientOrderId(_require_str(data, "clOrdId"))
    exchange_order_id = ExchangeOrderId(_require_str(data, "ordId"))
    symbol = Symbol(_require_str(data, "instId"))

    side_raw = _require_str(data, "side")
    if side_raw not in _ORDER_SIDE_MAP:
        raise OKXInvalidResponseError(f"未定义的 OKX 订单方向：{side_raw!r}")
    side = _ORDER_SIDE_MAP[side_raw]

    ord_type_raw = _require_str(data, "ordType")
    if ord_type_raw not in _ORDER_TYPE_MAP:
        raise OKXInvalidResponseError(f"未定义的 OKX 订单类型：{ord_type_raw!r}")
    order_type = _ORDER_TYPE_MAP[ord_type_raw]

    size = Quantity(_parse_decimal(data.get("sz"), field="sz"))
    price = _parse_optional_price(data.get("px"))
    status = okx_state_to_status(_require_str(data, "state"))
    average_price = _parse_optional_price(data.get("avgPx"))
    filled_size = Quantity(_parse_decimal(data.get("accFillSz") or "0", field="accFillSz"))

    lever_raw = data.get("lever")
    leverage = int(lever_raw) if lever_raw not in (None, "") else 1

    reduce_only_raw = data.get("reduceOnly", "false")
    reduce_only = str(reduce_only_raw).lower() == "true"

    ts = _parse_timestamp(data.get("uTime") or data.get("cTime"))

    return Order(
        client_order_id=client_order_id,
        exchange_order_id=exchange_order_id,
        symbol=symbol,
        side=side,
        order_type=order_type,
        size=size,
        price=price,
        status=status,
        filled_size=filled_size,
        average_price=average_price,
        leverage=leverage,
        reduce_only=reduce_only,
        created_at=ts,
        updated_at=ts,
    )


def okx_ws_fill_to_domain(fill: dict[str, str]) -> Fill:
    """OKX ``fills`` 私有频道推送 → 领域 ``Fill``（M12.3.2-A / ADR-023）。

    OKX 成交推送字段（节选）：``tradeId`` / ``ordId`` / ``instId`` / ``side`` /
    ``fillPx`` / ``fillSz`` / ``fee`` / ``feeCcy`` / ``ts``。

    Args:
        fill: OKX 成交推送对象（字段均为字符串）。

    Returns:
        成交记录值对象（不可变）。

    Raises:
        OKXInvalidResponseError: 缺必填字段、非法数字或未知方向（C7）。

    Notes:
        D-01：``Fill`` 不含 ``client_order_id``，关联经 ``order_id``（``ExchangeOrderId``）
        在适配器 / 应用层完成，本函数不消费 ``clOrdId``。
    """
    trade_id = TradeId(_require_str(fill, "tradeId"))
    order_id = ExchangeOrderId(_require_str(fill, "ordId"))
    symbol = Symbol(_require_str(fill, "instId"))

    side_raw = _require_str(fill, "side")
    if side_raw not in _ORDER_SIDE_MAP:
        raise OKXInvalidResponseError(f"未定义的 OKX 成交方向：{side_raw!r}")
    side = _ORDER_SIDE_MAP[side_raw]

    price = Price(_parse_decimal(fill.get("fillPx"), field="fillPx"))
    quantity = Quantity(_parse_decimal(fill.get("fillSz"), field="fillSz"))
    fee = _parse_decimal(fill.get("fee"), field="fee")
    fee_currency = _require_str(fill, "feeCcy")
    timestamp = _parse_timestamp(fill.get("ts"))

    return Fill(
        trade_id=trade_id,
        order_id=order_id,
        symbol=symbol,
        side=side,
        price=price,
        quantity=quantity,
        fee=fee,
        fee_currency=fee_currency,
        timestamp=timestamp,
    )


# === 行情（MarketDataPort 映射，MAP-001 §3）===


def okx_candle_channel_to_interval(channel: str) -> CandleInterval:
    """OKX K 线频道（``candle15m`` / ``candle1H``）→ 领域 ``CandleInterval``（M-2）。

    Args:
        channel: OKX WS / REST 返回的频道名（如 ``candle15m``）。

    Returns:
        对应的周期枚举。

    Raises:
        OKXInvalidResponseError: 频道格式非法或周期不支持（C7，包裹领域异常）。
    """
    if not channel.startswith(_CANDLE_CHANNEL_PREFIX):
        raise OKXInvalidResponseError(f"非预期的 K 线频道：{channel!r}")
    bar = channel[len(_CANDLE_CHANNEL_PREFIX) :]
    try:
        return CandleInterval.from_string(bar)
    except InvalidIntervalError as exc:
        raise OKXInvalidResponseError(f"不支持的 K 线周期：{bar!r}") from exc


def okx_candle_to_domain(inst_id: str, channel: str, row: list[str]) -> Candle | None:
    """OKX K 线行 → 领域 ``Candle``（MAP-001 §3.1）。

    OKX K 线数组格式（REST 9 列 / WS 8 列，见下方逻辑）：
    ``[ts, o, h, l, c, vol, volCcy(, volCcyQuote), confirm]``。

    Args:
        inst_id: 交易对（``arg.instId``）。
        channel: K 线频道名（``arg.channel``）。
        row: 单根 K 线数据数组（全部字符串）。

    Returns:
        闭合 K 线值对象；未闭合（``confirm!=1``）返回 ``None``，由调用方过滤，
        禁止进入信号引擎（MAP-001 Issue 02 / M-9）。未闭合属正常业务分支，非异常。

    Raises:
        OKXInvalidResponseError: 字段非法、周期不支持或 OHLC 不变量违背
            （C7，包裹领域 ``InvalidCandleError``）。
    """
    # OKX 两种 K 线格式兼容（C9 WS 接入）：
    # - REST 9 列：[ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]
    # - WS   8 列：[ts, o, h, l, c, vol, volCcy, confirm]
    if len(row) == 8:
        confirm = row[7]
        volume_quote = row[6]
    elif len(row) >= 9:
        confirm = row[8]
        volume_quote = row[7]
    else:
        raise OKXInvalidResponseError(f"K 线数据列数不足，期望 8 或 ≥9，实际 {len(row)}")

    # Issue 02 / M-9：未闭合 K 线在映射层过滤，返回 None 由调用方丢弃，
    # 禁止进入信号引擎。未闭合属正常业务分支（实时展示/缓存），非异常、不打日志。
    if confirm != "1":
        return None

    interval = okx_candle_channel_to_interval(channel)
    open_time = _parse_timestamp(row[0])
    close_time = Timestamp(open_time + interval.milliseconds)

    try:
        return Candle(
            symbol=Symbol(inst_id),
            interval=interval,
            open_time=open_time,
            close_time=close_time,
            open_price=Price(_parse_decimal(row[1], field="open")),
            high_price=Price(_parse_decimal(row[2], field="high")),
            low_price=Price(_parse_decimal(row[3], field="low")),
            close_price=Price(_parse_decimal(row[4], field="close")),
            volume=Quantity(_parse_decimal(row[5], field="volume")),
            volume_quote=_parse_decimal(volume_quote, field="volume_quote"),
        )
    except InvalidCandleError as exc:
        raise OKXInvalidResponseError(f"K 线不变量违背：{exc.message}") from exc


def okx_tick_to_domain(symbol: str, data: dict[str, str]) -> Tick:
    """OKX ``tickers`` 频道 → 领域 ``Tick``（MAP-001 §3.2）。

    Args:
        symbol: 交易对。
        data: ticker 数据（字段为字符串）。

    Returns:
        最新成交价快照。
    """
    return Tick(
        symbol=Symbol(symbol),
        last_price=Price(_parse_decimal(data.get("last"), field="last")),
        last_quantity=Quantity(_parse_decimal(data.get("lastSz") or "0", field="lastSz")),
        bid_price=Price(_parse_decimal(data.get("bidPx") or "0", field="bidPx")),
        ask_price=Price(_parse_decimal(data.get("askPx") or "0", field="askPx")),
        bid_quantity=Quantity(_parse_decimal(data.get("bidSz") or "0", field="bidSz")),
        ask_quantity=Quantity(_parse_decimal(data.get("askSz") or "0", field="askSz")),
        timestamp=_parse_timestamp(data.get("ts")),
    )


def okx_orderbook_to_domain(
    symbol: str,
    bids: Sequence[Sequence[str]],
    asks: Sequence[Sequence[str]],
    ts: str | None,
) -> OrderBook:
    """OKX ``books`` 频道快照 → 领域 ``OrderBook``（MAP-001 §3.2）。

    Args:
        symbol: 交易对。
        bids: 买盘层级（每层 ``[px, sz, ...]``）。
        asks: 卖盘层级（每层 ``[px, sz, ...]``）。
        ts: 快照时间戳（Unix 毫秒字符串）。

    Returns:
        订单簿值对象。
    """

    def _levels(rows: Sequence[Sequence[str]]) -> list[OrderBookLevel]:
        levels: list[OrderBookLevel] = []
        for row in rows:
            if len(row) < 2:
                raise OKXInvalidResponseError(f"订单簿层级列数不足，期望 ≥2，实际 {len(row)}")
            levels.append(
                OrderBookLevel(
                    price=Price(_parse_decimal(row[0], field="px")),
                    quantity=Quantity(_parse_decimal(row[1], field="sz")),
                )
            )
        return levels

    return OrderBook(
        symbol=Symbol(symbol),
        bids=_levels(bids),
        asks=_levels(asks),
        timestamp=_parse_timestamp(ts),
    )


# === 账户（AccountPort 映射，MAP-001 §4）===


def okx_balance_to_domain(detail: dict[str, str]) -> Balance:
    """OKX ``GET /account/balance`` 单币种明细 → 领域 ``Balance``（MAP-001 §4.1）。

    Args:
        detail: 余额明细（``details[]``，字段为字符串）。

    Returns:
        账户余额。

    Raises:
        OKXInvalidResponseError: 缺必填字段或非法数字（C7）。
    """
    currency = _require_str(detail, "ccy")
    total = _parse_decimal(detail.get("bal"), field="bal")
    available = _parse_decimal(detail.get("availBal"), field="availBal")
    frozen = _parse_decimal(detail.get("frozenBal"), field="frozenBal")

    equity_raw = detail.get("eq")
    equity = _parse_decimal(equity_raw, field="eq") if equity_raw not in (None, "") else total

    # 一致性校验（MAP-001 §4.1）：total ≈ available + frozen，偏差记 WARNING。
    if abs((available + frozen) - total) > Decimal("1e-8"):
        _logger.warning(
            "okx 余额一致性偏差",
            currency=currency,
            total=str(total),
            available=str(available),
            frozen=str(frozen),
        )

    return Balance(
        currency=currency,
        total=total,
        available=available,
        frozen=frozen,
        equity=equity,
        timestamp=_parse_timestamp(detail.get("uTime") or detail.get("cTime")),
    )


def okx_position_to_domain(pos: dict[str, str]) -> Position:
    """OKX ``GET /account/positions`` 仓位 → 领域 ``Position``（MAP-001 §4.2）。

    Args:
        pos: 仓位对象（字段为字符串）。

    Returns:
        仓位实体。

    Raises:
        OKXInvalidResponseError: 缺必填字段或非法数字（C7）。
    """
    inst_id = _require_str(pos, "instId")
    pos_raw = _require_str(pos, "pos")
    pos_dec = _parse_decimal(pos_raw, field="pos")

    # Issue 01 / M-8：方向由 pos 正负推导；posSide 仅账户模式，不参与方向映射。
    side = _position_side_from_pos(pos_dec)
    size = Quantity(abs(pos_dec))

    entry_price = _parse_optional_price(pos.get("avgPx")) or Price(Decimal("0"))

    lever_raw = pos.get("lever")
    leverage = int(lever_raw) if lever_raw not in (None, "") else 1

    # 全仓（cross）模式不分配仓位级保证金，OKX 返回 ``margin=""``；逐仓才有值。
    # 该字段不参与风控判定（风控用账户级 MMR），缺失时按 0 兜底而非抛异常，
    # 否则 acctLv=2 合约模式下任何全仓仓位都会让整条 positions/WS 消息被丢弃
    # （M12.4.3 实证：私有 WS 连续 639 条 "字段 margin 缺失或为空"）。
    margin = _parse_optional_decimal(pos.get("margin")) or Decimal("0")
    unrealized_pnl = _parse_optional_decimal(pos.get("upl")) or Decimal("0")
    liquidation_price = _parse_optional_price(pos.get("liqPx"))

    # 单向模式预期 posSide == net；若偏离仅告警不阻断（模式≠方向，见 Issue 01）。
    pos_side = pos.get("posSide")
    if pos_side is not None and pos_side != POSITION_MODE:
        _logger.warning(
            "okx 仓位 posSide 非预期",
            inst_id=inst_id,
            pos_side=pos_side,
            expected=POSITION_MODE,
        )

    return Position(
        symbol=Symbol(inst_id),
        side=side,
        size=size,
        entry_price=entry_price,
        margin=margin,
        leverage=leverage,
        unrealized_pnl=unrealized_pnl,
        liquidation_price=liquidation_price,
        timestamp=_parse_timestamp(pos.get("uTime") or pos.get("cTime")),
    )
