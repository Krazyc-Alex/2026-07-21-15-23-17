"""MatchingEngine 单元测试（M10 Step 10.3，ME-01~10）。

覆盖：市价 BUY/SELL 成交、滑点方向、限价 close-crossing 触及/未触及、
确定性、无随机 ID、零 OKX/use_cases 依赖。
"""

from __future__ import annotations

import inspect
from decimal import Decimal

from xpr.adapters.backtest.matching_engine import MatchingEngine
from xpr.domain.order.value_objects import (
    ClientOrderId,
    OrderRequest,
    OrderSide,
    OrderType,
)
from xpr.domain.shared.types import ExchangeOrderId, Price, Quantity, Symbol, TradeId

SYMBOL = Symbol("XRP-USDT-SWAP")


def _request(
    side: OrderSide,
    order_type: OrderType,
    *,
    size: Decimal = Decimal("1"),
    price: Price | None = None,
    cid: str = "c1",
) -> OrderRequest:
    return OrderRequest(
        symbol=SYMBOL,
        side=side,
        order_type=order_type,
        size=Quantity(size),
        price=price,
        client_order_id=ClientOrderId(cid),
    )


def _engine() -> MatchingEngine:
    return MatchingEngine()


# --- ME-01 / ME-02：市价 BUY / SELL 成交（fill 价 = close） ---


def test_me01_market_buy_fills_at_close() -> None:
    engine = _engine()
    fills = engine.match(_request(OrderSide.BUY, OrderType.MARKET), Price(Decimal("1.0")), Decimal("0"))
    assert len(fills) == 1
    assert fills[0].side is OrderSide.BUY
    assert fills[0].price == Price(Decimal("1.0"))
    assert fills[0].quantity == Quantity(Decimal("1"))


def test_me02_market_sell_fills_at_close() -> None:
    engine = _engine()
    fills = engine.match(_request(OrderSide.SELL, OrderType.MARKET), Price(Decimal("1.0")), Decimal("0"))
    assert len(fills) == 1
    assert fills[0].side is OrderSide.SELL
    assert fills[0].price == Price(Decimal("1.0"))


# --- ME-03 / ME-04：滑点方向 ---


def test_me03_buy_slippage_adds() -> None:
    engine = _engine()
    fills = engine.match(_request(OrderSide.BUY, OrderType.MARKET), Price(Decimal("1.0")), Decimal("0.01"))
    assert fills[0].price == Price(Decimal("1.01"))


def test_me04_sell_slippage_subtracts() -> None:
    engine = _engine()
    fills = engine.match(_request(OrderSide.SELL, OrderType.MARKET), Price(Decimal("1.0")), Decimal("0.01"))
    assert fills[0].price == Price(Decimal("0.99"))


# --- ME-05 / ME-06：限价 close-crossing 触及成交 ---


def test_me05_limit_buy_crossing_fills_at_limit() -> None:
    engine = _engine()
    # current_price 1.0 <= limit 1.0（含等号）→ 触及
    fills = engine.match(
        _request(OrderSide.BUY, OrderType.LIMIT, price=Price(Decimal("1.0"))),
        Price(Decimal("1.0")),
        Decimal("0"),
    )
    assert len(fills) == 1
    assert fills[0].price == Price(Decimal("1.0"))

    # current_price 0.9 < limit 1.0 → 触及
    fills_low = engine.match(
        _request(OrderSide.BUY, OrderType.LIMIT, price=Price(Decimal("1.0"))),
        Price(Decimal("0.9")),
        Decimal("0"),
    )
    assert len(fills_low) == 1
    assert fills_low[0].price == Price(Decimal("1.0"))


def test_me06_limit_sell_crossing_fills_at_limit() -> None:
    engine = _engine()
    # current_price 1.0 >= limit 1.0（含等号）→ 触及
    fills = engine.match(
        _request(OrderSide.SELL, OrderType.LIMIT, price=Price(Decimal("1.0"))),
        Price(Decimal("1.0")),
        Decimal("0"),
    )
    assert len(fills) == 1
    assert fills[0].price == Price(Decimal("1.0"))

    # current_price 1.1 > limit 1.0 → 触及
    fills_high = engine.match(
        _request(OrderSide.SELL, OrderType.LIMIT, price=Price(Decimal("1.0"))),
        Price(Decimal("1.1")),
        Decimal("0"),
    )
    assert len(fills_high) == 1
    assert fills_high[0].price == Price(Decimal("1.0"))


# --- ME-07：限价未触发返回空 ---


def test_me07_limit_not_crossing_returns_empty() -> None:
    engine = _engine()
    # BUY limit 1.0，current 1.1（> limit，不触及）
    assert (
        engine.match(
            _request(OrderSide.BUY, OrderType.LIMIT, price=Price(Decimal("1.0"))),
            Price(Decimal("1.1")),
            Decimal("0"),
        )
        == []
    )
    # SELL limit 1.0，current 0.9（< limit，不触及）
    assert (
        engine.match(
            _request(OrderSide.SELL, OrderType.LIMIT, price=Price(Decimal("1.0"))),
            Price(Decimal("0.9")),
            Decimal("0"),
        )
        == []
    )


# --- ME-08：确定性（同输入 → 同 Fill） ---


def test_me08_deterministic_same_input_same_fill() -> None:
    engine = _engine()
    req = _request(OrderSide.BUY, OrderType.MARKET, cid="deterministic")
    first = engine.match(req, Price(Decimal("2.5")), Decimal("0"))
    second = engine.match(req, Price(Decimal("2.5")), Decimal("0"))
    assert first == second
    assert [f.trade_id for f in first] == [TradeId("sim-deterministic-0")]


# --- ME-09：无随机 ID ---


def test_me09_no_random_id() -> None:
    engine = _engine()
    fills = engine.match(_request(OrderSide.BUY, OrderType.MARKET, cid="cid-x"), Price(Decimal("1.0")), Decimal("0"))
    assert fills[0].trade_id == TradeId("sim-cid-x-0")
    assert fills[0].order_id == ExchangeOrderId("sim-cid-x")
    # 不含 uuid 形态（8-4-4-4-12 十六进制）
    assert __import__("re").fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
        str(fills[0].trade_id),
    ) is None


# --- ME-10：零 OKX / use_cases 依赖 ---


def test_me10_no_forbidden_imports() -> None:
    import ast

    import xpr.adapters.backtest.matching_engine as me_mod

    # 仅扫描真实 import 语句（docstring 中允许的说明文字不计入依赖）
    tree = ast.parse(inspect.getsource(me_mod))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(n.name for n in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.append(node.module or "")
    joined = " ".join(imports)
    assert "xpr.use_cases" not in joined
    assert "xpr.adapters.okx" not in joined
    assert "aiohttp" not in joined
    assert "websocket" not in joined
