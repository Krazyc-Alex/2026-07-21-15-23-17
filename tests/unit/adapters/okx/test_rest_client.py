"""OKXRestClient 测试（M5 Step 3，OKX-024/029/045/151/156，C7/C8）。

使用真实 aiohttp ClientSession + TestServer 验证签名/限频/重试/错误分类端到端逻辑；
网络异常分支使用最小假会话覆盖（OKX-151/156 重试与 OKXNetworkError 分类）。
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from dataclasses import replace
from decimal import Decimal

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from xpr.adapters.okx.errors import (
    OKXInsufficientBalanceError,
    OKXNetworkError,
    OKXServerError,
)
from xpr.adapters.okx.rate_limiter import TokenBucketRateLimiter
from xpr.adapters.okx.rest_client import OKXRestClient
from xpr.adapters.okx.signer import OKXSigner
from xpr.adapters.okx.time_sync import TimeSync
from xpr.domain.account.balance import AccountSummary, Balance
from xpr.domain.account.position import Position
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.market.orderbook import OrderBook
from xpr.domain.market.tick import Tick
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import (
    ClientOrderId,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionSide,
    TradeMode,
)
from xpr.domain.shared.result import Failure, Success
from xpr.domain.shared.types import ExchangeOrderId, Price, Quantity, Symbol
from xpr.infrastructure.config.secrets import EnvSecretProvider
from xpr.ports.account_port import AccountPort
from xpr.ports.market_data_port import MarketDataPort
from xpr.ports.order_port import OrderPort


def _build_client(session: aiohttp.ClientSession, base_url: str) -> OKXRestClient:
    signer = OKXSigner(
        EnvSecretProvider(
            {
                "XPR_OKX__API_KEY": "k",
                "XPR_OKX__API_SECRET": "s",
                "XPR_OKX__API_PASSPHRASE": "p",
            }
        )
    )
    return OKXRestClient(session, signer, TimeSync(), TokenBucketRateLimiter(), base_url=base_url)


@asynccontextmanager
async def _client_for(handler):  # type: ignore[no-untyped-def]
    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", handler)
    async with TestServer(app) as server, aiohttp.ClientSession() as session:
        yield _build_client(session, str(server.make_url("/")))


def _sample_request() -> OrderRequest:
    return OrderRequest(
        symbol=Symbol("XRP-USDT-SWAP"),
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        size=Quantity(Decimal("100")),
        price=Price(Decimal("0.5")),
        client_order_id=ClientOrderId("c1"),
        leverage=10,
        td_mode=TradeMode.CROSS,
        position_side=PositionSide.NET,
    )


def _ok_order_row(state: str = "live", ord_id: str = "o1") -> dict[str, str]:
    return {
        "clOrdId": "c1",
        "ordId": ord_id,
        "instId": "XRP-USDT-SWAP",
        "side": "buy",
        "ordType": "limit",
        "sz": "100",
        "px": "0.5",
        "state": state,
        "avgPx": "0.5",
        "accFillSz": "0",
        "lever": "10",
        "reduceOnly": "false",
        "uTime": "1700000000000",
    }


class TestOKXRestClientPorts:
    """端口实现与边界（AC1/AC2/C9/B15）。"""

    async def test_implements_order_and_account_not_marketdata(self) -> None:
        async with _client_for(_ok) as client:
            assert isinstance(client, OrderPort)
            assert isinstance(client, AccountPort)
            assert not isinstance(client, MarketDataPort)


class TestPlaceOrder:
    """下单（C8 Result[T, AdapterError] + 签名 + 重试）。"""

    async def test_success_builds_order_and_signed_body(self) -> None:
        captured: dict[str, str] = {}

        async def handler(request: web.Request) -> web.Response:
            captured["method"] = request.method
            captured["body"] = await request.text()
            return web.json_response(
                {"code": "0", "data": [{"clOrdId": "c1", "ordId": "o1", "sCode": "0", "sMsg": ""}]}
            )

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Success)
            order = result.value
            assert order.exchange_order_id == ExchangeOrderId("o1")
            assert order.status == OrderStatus.SUBMITTED
            assert order.client_order_id == ClientOrderId("c1")
            assert captured["method"] == "POST"
            body = captured["body"]
            assert '"instId":"XRP-USDT-SWAP"' in body
            assert '"ordType":"limit"' in body
            assert '"posSide":"net"' in body
            assert '"tdMode":"cross"' in body
            assert '"px":"0.5"' in body
            assert '"sz":"100"' in body
            assert '"clOrdId":"c1"' in body

    async def test_scode_error_mapped_to_adapter_error(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {"code": "0", "data": [{"clOrdId": "c1", "ordId": "", "sCode": "51020", "sMsg": "bal"}]}
            )

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Failure)
            assert isinstance(result.error, OKXInsufficientBalanceError)

    async def test_retry_on_http_429_then_success(self) -> None:
        state = {"n": 0}

        async def handler(request: web.Request) -> web.Response:
            state["n"] += 1
            if state["n"] == 1:
                return web.json_response({"code": "0", "data": []}, status=429)
            return web.json_response(
                {"code": "0", "data": [{"clOrdId": "c1", "ordId": "o1", "sCode": "0"}]}
            )

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Success)
            assert state["n"] == 2

    async def test_retry_on_rate_limit_business_code(self) -> None:
        state = {"n": 0}

        async def handler(request: web.Request) -> web.Response:
            state["n"] += 1
            if state["n"] == 1:
                return web.json_response({"code": "50011", "msg": "rate limit"})
            return web.json_response(
                {"code": "0", "data": [{"clOrdId": "c1", "ordId": "o1", "sCode": "0"}]}
            )

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Success)
            assert state["n"] == 2

    async def test_non_retryable_400_no_retry(self) -> None:
        state = {"n": 0}

        async def handler(request: web.Request) -> web.Response:
            state["n"] += 1
            return web.json_response({"code": "0", "data": []}, status=400)

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Failure)
            assert state["n"] == 1

    async def test_http_400_preserves_okx_code_and_msg(self) -> None:
        """4xx 信封内的 OKX 业务码/msg 必须透传（M12.4.3 可观测性修复）。"""

        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {"code": "51020", "msg": "insufficient balance", "data": []},
                status=400,
            )

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Failure)
            assert isinstance(result.error, OKXInsufficientBalanceError)
            assert result.error.okx_code == "51020"
            assert "51020" in result.reason
            assert "insufficient balance" in result.reason

    async def test_post_sends_json_content_type(self) -> None:
        """OKX V5 要求 JSON body 显式 application/json（50006，M12.4.3 实证）。"""
        seen: list[str] = []

        async def handler(request: web.Request) -> web.Response:
            seen.append(request.headers.get("Content-Type", ""))
            return web.json_response(
                {"code": "0", "data": [{"clOrdId": "c1", "ordId": "o1", "sCode": "0"}]}
            )

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Success)
            assert seen == ["application/json"]

    async def test_default_client_order_id_is_okx_safe(self) -> None:
        """OKX clOrdId 仅允许字母数字且 ≤32 位（51000，M12.4.3 实证）。"""
        captured: dict[str, str] = {}

        async def handler(request: web.Request) -> web.Response:
            body = json.loads(await request.text())
            cl_oid = body["clOrdId"]
            captured["clOrdId"] = cl_oid
            return web.json_response(
                {"code": "0", "data": [{"clOrdId": cl_oid, "ordId": "o1", "sCode": "0"}]}
            )

        req = replace(_sample_request(), client_order_id=None)
        async with _client_for(handler) as client:
            result = await client.place_order(req)
            assert isinstance(result, Success)
            cl_oid = captured["clOrdId"]
            assert cl_oid.isalnum()
            assert 1 <= len(cl_oid) <= 32

    async def test_business_error_preserves_data_scode(self) -> None:
        """顶层 code=1 时 data[].sCode/sMsg 必须保留（M12.4.3 实证缺口）。"""

        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "code": "1",
                    "msg": "All operations failed",
                    "data": [
                        {
                            "clOrdId": "c1",
                            "sCode": "51020",
                            "sMsg": "insufficient balance",
                        }
                    ],
                }
            )

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Failure)
            assert "51020" in result.reason
            assert "insufficient balance" in result.reason

    async def test_retry_exhaustion_returns_failure(self) -> None:
        state = {"n": 0}

        async def handler(request: web.Request) -> web.Response:
            state["n"] += 1
            return web.json_response({"code": "0", "data": []}, status=500)

        async with _client_for(handler) as client:
            result = await client.place_order(_sample_request())
            assert isinstance(result, Failure)
            assert isinstance(result.error, OKXServerError)
            assert state["n"] == 4


class _RaisingCtx:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    async def __aenter__(self) -> None:
        raise self._exc

    async def __aexit__(self, *args: object) -> bool:
        return False


class _RaisingSession:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc
        self.calls = 0

    def request(self, *args: object, **kwargs: object) -> _RaisingCtx:
        self.calls += 1
        return _RaisingCtx(self._exc)


class TestNetworkError:
    """网络异常 → OKXNetworkError，可重试（OKX-151）。"""

    async def test_network_error_retries_then_fails(self) -> None:
        session = _RaisingSession(aiohttp.ClientError("boom"))
        client = _build_client(session, "http://x")
        result = await client.place_order(_sample_request())
        assert isinstance(result, Failure)
        assert isinstance(result.error, OKXNetworkError)
        assert session.calls == 4


class TestOrderQueries:
    """订单查询端口。"""

    async def test_get_order_status(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response({"code": "0", "data": [_ok_order_row("live")]})

        async with _client_for(handler) as client:
            result = await client.get_order_status(ClientOrderId("c1"))
            assert isinstance(result, Success)
            assert isinstance(result.value, OrderStatus)

    async def test_get_order_parses_filled(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response({"code": "0", "data": [_ok_order_row("filled", "o1")]})

        async with _client_for(handler) as client:
            order = await client.get_order(ExchangeOrderId("o1"))
            assert isinstance(order, Order)
            assert order.exchange_order_id == ExchangeOrderId("o1")
            assert order.status == OrderStatus.FILLED

    async def test_get_order_returns_none_when_empty(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response({"code": "0", "data": []})

        async with _client_for(handler) as client:
            assert await client.get_order(ExchangeOrderId("missing")) is None

    async def test_cancel_order_fetches_full_order(self) -> None:
        calls: list[str] = []

        async def handler(request: web.Request) -> web.Response:
            calls.append(f"{request.method} {request.path}")
            if request.method == "POST" and request.path == "/api/v5/trade/cancel-order":
                return web.json_response({"code": "0", "data": [{"clOrdId": "c1", "ordId": "o1", "sCode": "0"}]})
            return web.json_response({"code": "0", "data": [_ok_order_row("canceled", "o1")]})

        async with _client_for(handler) as client:
            result = await client.cancel_order(ClientOrderId("c1"))
            assert isinstance(result, Success)
            assert result.value.status == OrderStatus.CANCELLED
            assert result.value.exchange_order_id == ExchangeOrderId("o1")
            assert "POST /api/v5/trade/cancel-order" in calls
            assert "/api/v5/trade/order" in calls[-1]

    async def test_get_active_orders(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "code": "0",
                    "data": [
                        _ok_order_row("live", "o1"),
                        _ok_order_row("partially_filled", "o2"),
                    ],
                }
            )

        async with _client_for(handler) as client:
            orders = await client.get_active_orders(Symbol("XRP-USDT-SWAP"))
            assert len(orders) == 2
            assert all(isinstance(o, Order) for o in orders)


class TestAccountQueries:
    """账户查询端口（裸返回，失败抛 OKXAdapterError）。"""

    async def test_get_balance_selects_quote_currency(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "code": "0",
                    "data": [
                        {
                            "details": [
                                {"ccy": "BTC", "bal": "0.1", "availBal": "0.1", "frozenBal": "0", "eq": "0.1", "uTime": "1700000000000"},
                                {"ccy": "USDT", "bal": "1000", "availBal": "900", "frozenBal": "100", "eq": "1000", "uTime": "1700000000000"},
                            ]
                        }
                    ],
                }
            )

        async with _client_for(handler) as client:
            bal = await client.get_balance()
            assert isinstance(bal, Balance)
            assert bal.currency == "USDT"
            assert bal.total == Decimal("1000")
            assert bal.available == Decimal("900")

    async def test_get_position(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "code": "0",
                    "data": [
                        {"instId": "XRP-USDT-SWAP", "pos": "2", "avgPx": "0.5", "lever": "10", "margin": "100", "upl": "5", "liqPx": "0.4", "posSide": "net"}
                    ],
                }
            )

        async with _client_for(handler) as client:
            pos = await client.get_position(Symbol("XRP-USDT-SWAP"))
            assert isinstance(pos, Position)
            assert pos.size == Quantity(Decimal("2"))
            assert pos.leverage == 10

    async def test_get_position_none(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response({"code": "0", "data": []})

        async with _client_for(handler) as client:
            assert await client.get_position(Symbol("XRP-USDT-SWAP")) is None

    async def test_get_all_positions(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "code": "0",
                    "data": [
                        {"instId": "XRP-USDT-SWAP", "pos": "2", "avgPx": "0.5", "lever": "10", "margin": "100", "upl": "5", "liqPx": "0.4", "posSide": "net"}
                    ],
                }
            )

        async with _client_for(handler) as client:
            positions = await client.get_all_positions()
            assert len(positions) == 1

    async def test_get_account_summary(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            if request.path == "/api/v5/account/balance":
                return web.json_response(
                    {"code": "0", "data": [{"details": [{"ccy": "USDT", "bal": "1000", "availBal": "900", "frozenBal": "100", "eq": "1000", "uTime": "1700000000000"}]}]}
                )
            if request.path == "/api/v5/account/positions":
                return web.json_response(
                    {"code": "0", "data": [{"instId": "XRP-USDT-SWAP", "pos": "2", "avgPx": "0.5", "lever": "10", "margin": "100", "upl": "5", "liqPx": "0.4", "posSide": "net"}]}
                )
            return web.json_response({"code": "0", "data": []})

        async with _client_for(handler) as client:
            summary = await client.get_account_summary()
            assert isinstance(summary, AccountSummary)
            assert summary.balance.currency == "USDT"
            assert summary.total_unrealized_pnl == Decimal("5")
            assert summary.total_margin_used == Decimal("100")

    async def test_set_leverage_body(self) -> None:
        captured: dict[str, str] = {}

        async def handler(request: web.Request) -> web.Response:
            captured["body"] = await request.text()
            return web.json_response({"code": "0", "data": [{"sCode": "0"}]})

        async with _client_for(handler) as client:
            await client.set_leverage(Symbol("XRP-USDT-SWAP"), 20)
            assert '"lever":"20"' in captured["body"]
            assert '"mgnMode":"cross"' in captured["body"]


class TestTimeAndMarketHelpers:
    """时间校准 + 行情助手方法（Step 4 委托，AC10-ADD）。"""

    async def test_sync_time_updates_offset(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response({"code": "0", "data": [{"ts": "1700000000000"}]})

        async with _client_for(handler) as client:
            await client.sync_time()
            assert isinstance(client._time_sync.offset_ms, int)

    async def test_fetch_historical_candles_filters_unclosed(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "code": "0",
                    "data": [
                        ["1700000000000", "0.5", "0.6", "0.4", "0.55", "100", "50", "50", "1"],
                        ["1700000060000", "0.55", "0.65", "0.5", "0.6", "80", "40", "40", "0"],
                    ],
                }
            )

        async with _client_for(handler) as client:
            candles = await client.fetch_historical_candles("XRP-USDT-SWAP", CandleInterval.M15, limit=10)
            assert len(candles) == 1
            assert isinstance(candles[0], Candle)

    async def test_get_orderbook(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {"code": "0", "data": [{"bids": [["0.5", "2"]], "asks": [["0.6", "1"]], "ts": "1700000000000"}]}
            )

        async with _client_for(handler) as client:
            book = await client.get_orderbook("XRP-USDT-SWAP", 10)
            assert isinstance(book, OrderBook)
            assert book.bids[0].price == Price(Decimal("0.5"))
            assert book.asks[0].price == Price(Decimal("0.6"))

    async def test_get_ticker(self) -> None:
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "code": "0",
                    "data": [
                        {
                            "instId": "XRP-USDT-SWAP",
                            "last": "0.55",
                            "lastSz": "10",
                            "bidPx": "0.54",
                            "askPx": "0.56",
                            "bidSz": "20",
                            "askSz": "15",
                            "ts": "1700000000000",
                        }
                    ],
                }
            )

        async with _client_for(handler) as client:
            tick = await client.get_ticker("XRP-USDT-SWAP")
            assert isinstance(tick, Tick)
            assert tick.last_price == Price(Decimal("0.55"))
            assert tick.bid_price == Price(Decimal("0.54"))
            assert tick.ask_price == Price(Decimal("0.56"))


async def _ok(request: web.Request) -> web.Response:
    return web.json_response({"code": "0", "data": []})
