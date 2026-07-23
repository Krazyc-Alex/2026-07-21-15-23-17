"""XPR 测试全局配置 — pytest fixtures。

依据 CODE-120~123 测试规范。
提供全局共享的 fixture 和测试标记。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from xpr.domain.shared.types import (
    ClientOrderId,
    ExchangeOrderId,
    Price,
    Quantity,
    Symbol,
    Timestamp,
    TradeId,
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """根据测试文件路径自动标记 marker。

    tests/unit/       -> @pytest.mark.unit
    tests/integration/ -> @pytest.mark.integration
    tests/fund_safety/ -> @pytest.mark.fund_safety
    """
    for item in items:
        path = str(item.fspath).replace("\\", "/")
        if "/tests/unit/" in path:
            item.add_marker(pytest.mark.unit)
        elif "/tests/integration/" in path:
            item.add_marker(pytest.mark.integration)
        elif "/tests/fund_safety/" in path:
            item.add_marker(pytest.mark.fund_safety)


@pytest.fixture
def symbol() -> Symbol:
    """标准交易对。"""
    return Symbol("XRP-USDT-SWAP")


@pytest.fixture
def timestamp() -> Timestamp:
    """标准时间戳（Unix 毫秒）。"""
    return Timestamp(1700000000000)


@pytest.fixture
def price() -> Price:
    """标准价格。"""
    return Price(Decimal("0.5234"))


@pytest.fixture
def quantity() -> Quantity:
    """标准数量。"""
    return Quantity(Decimal("10"))


@pytest.fixture
def client_order_id() -> ClientOrderId:
    """客户端订单 ID。"""
    return ClientOrderId("xpr-test-001")


@pytest.fixture
def exchange_order_id() -> ExchangeOrderId:
    """交易所订单 ID。"""
    return ExchangeOrderId("OKX-12345678")


@pytest.fixture
def trade_id() -> TradeId:
    """成交 ID。"""
    return TradeId("trade-001")


@pytest.fixture
def market_event_data() -> dict[str, Any]:
    """行情事件测试数据。"""
    return {
        "symbol": Symbol("XRP-USDT-SWAP"),
        "timestamp": Timestamp(1700000000000),
    }
