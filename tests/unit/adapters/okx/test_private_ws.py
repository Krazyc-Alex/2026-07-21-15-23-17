"""OKXPrivateWebSocketClient 单元测试（M12.3.2-A / ADR-023）。

使用 aiohttp ``TestServer`` 搭建本地 WS mock，覆盖：
- C9 生命周期状态机（DISCONNECTED→CONNECTING→CONNECTED→SUBSCRIBED→DISCONNECTED）。
- 私有频道登录（含凭证时发送 ``{"op":"login"}``）。
- ``orders`` / ``fills`` / ``positions`` 订阅发送。
- Step 5：DTO 解析分发（orders→Order / fills→Fill / positions→Position）。
- Step 6：回调契约隔离 —— 每频道只触发对应注入回调，且不承载 public ``Queue[Candle]``。
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from aiohttp import ClientSession, WSMsgType, web
from aiohttp.test_utils import TestServer

from xpr.adapters.okx.dto import okx_ws_fill_to_domain
from xpr.adapters.okx.errors import OKXAuthenticationError
from xpr.adapters.okx.private_ws import OKXPrivateWebSocketClient
from xpr.adapters.okx.rate_limiter import TokenBucketRateLimiter
from xpr.adapters.okx.signer import OKXSigner
from xpr.adapters.okx.ws_client import WSConnectionState
from xpr.domain.account.position import Position
from xpr.domain.order.entities import Fill, Order
from xpr.domain.order.value_objects import OrderSide
from xpr.domain.shared.types import ExchangeOrderId, Symbol, TradeId
from xpr.infrastructure.config.schema import OKXConfig
from xpr.infrastructure.config.secrets import EnvSecretProvider

# 与 test_dto 相同的样本，验证私有客户端经 DTO 解析后产出一致领域对象。
_SAMPLE_ORDER: dict[str, str] = {
    "clOrdId": "xpr-001",
    "ordId": "12345",
    "instId": "XRP-USDT-SWAP",
    "side": "buy",
    "ordType": "limit",
    "sz": "10",
    "px": "0.5000",
    "state": "live",
    "avgPx": "",
    "accFillSz": "0",
    "lever": "3",
    "reduceOnly": "false",
    "uTime": "1600000000000",
    "cTime": "1600000000000",
}
_SAMPLE_FILL: dict[str, str] = {
    "tradeId": "t-1001",
    "ordId": "ord-555",
    "instId": "XRP-USDT-SWAP",
    "side": "buy",
    "fillPx": "0.5120",
    "fillSz": "5",
    "fee": "-0.00256",
    "feeCcy": "USDT",
    "ts": "1700000001000",
}
_SAMPLE_FILL_REDUCE: dict[str, str] = {
    "tradeId": "t-1002",
    "ordId": "ord-556",
    "instId": "XRP-USDT-SWAP",
    "side": "sell",
    "fillPx": "0.5180",
    "fillSz": "5",
    "fee": "-0.00258",
    "feeCcy": "USDT",
    "ts": "1700000002000",
    "reduceOnly": "true",
}
_SAMPLE_POSITION: dict[str, str] = {
    "instId": "XRP-USDT-SWAP",
    "pos": "10",
    "avgPx": "0.50",
    "lever": "3",
    "margin": "1.5",
    "upl": "0.2",
    "liqPx": "",
    "uTime": "1600000000000",
    "cTime": "1600000000000",
}

_SAMPLE_BY_CHANNEL = {
    "orders": [_SAMPLE_ORDER],
    "fills": [_SAMPLE_FILL],
    "positions": [_SAMPLE_POSITION],
}


def _make_handler(behavior: dict) -> object:
    """构造可配置的私有 WS mock handler。

    - received: 累积所有收到的客户端消息。
    - push_sample: ``{channel: [rows]}``，订阅该频道后立即推送样本数据（用于分发测试）。
    - push_ping_on_connect: 连接建立后立即发送 ``{"op":"ping"}``。
    """

    async def handler(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        received: list[dict] = behavior.setdefault("received", [])
        if behavior.get("push_ping_on_connect"):
            await ws.send_json({"op": "ping"})
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                data = json.loads(msg.data)
                received.append(data)
                op = data.get("op")
                if op == "subscribe":
                    arg = data["args"][0]
                    channel = arg["channel"]
                    await ws.send_json({"event": "subscribe", "arg": arg, "code": "0"})
                    sample = behavior.get("push_sample", {}).get(channel)
                    if sample is not None:
                        await ws.send_json({"arg": arg, "data": sample})
                elif op == "ping":
                    await ws.send_json({"op": "pong"})
                elif op == "login":
                    delay = behavior.get("login_delay", 0.0)
                    if delay:
                        await asyncio.sleep(delay)
                    await ws.send_json(
                        {
                            "event": "login",
                            "code": behavior.get("login_code", "0"),
                            "msg": behavior.get("login_msg", ""),
                        }
                    )
            elif msg.type == WSMsgType.CLOSE:
                break
        return ws

    return handler


async def _start_server(behavior: dict) -> TestServer:
    app = web.Application()
    app.router.add_get("/ws", _make_handler(behavior))
    server = TestServer(app)
    await server.start_server()
    return server


async def _make_client(server: TestServer, **kwargs: object) -> OKXPrivateWebSocketClient:
    ws_url = f"ws://{server.host}:{server.port}/ws"
    config = OKXConfig(ws_private_url=ws_url, timeout_seconds=5)
    signer = OKXSigner(EnvSecretProvider({}))
    limiter = TokenBucketRateLimiter()
    limiter.configure("private", 100, 50)
    session = ClientSession()
    return OKXPrivateWebSocketClient(config, signer, limiter, session, **kwargs)


async def _make_credentialed_client(
    server: TestServer,
) -> tuple[OKXPrivateWebSocketClient, ClientSession]:
    """构造注入了凭证的私有客户端（用于登录路径测试）。"""
    ws_url = f"ws://{server.host}:{server.port}/ws"
    config = OKXConfig(
        ws_private_url=ws_url,
        timeout_seconds=5,
        api_key="k",
        api_secret="s",
        api_passphrase="p",
    )
    signer = OKXSigner(
        EnvSecretProvider(
            {
                "XPR_OKX__API_KEY": "k",
                "XPR_OKX__API_SECRET": "s",
                "XPR_OKX__API_PASSPHRASE": "p",
            }
        )
    )
    limiter = TokenBucketRateLimiter()
    limiter.configure("private", 100, 50)
    session = ClientSession()
    client = OKXPrivateWebSocketClient(config, signer, limiter, session)
    return client, session


async def _wait_received(
    behavior: dict,
    *,
    min_count: int | None = None,
    op: str | None = None,
    timeout: float = 2.0,
) -> None:
    """确定性等待服务端 handler 处理完客户端消息。"""
    deadline = time.monotonic() + timeout
    while True:
        received = behavior.get("received", [])
        ok = True
        if min_count is not None and len(received) < min_count:
            ok = False
        if op is not None and not any(m.get("op") == op for m in received):
            ok = False
        if ok:
            return
        if time.monotonic() >= deadline:
            return
        await asyncio.sleep(0.01)


async def _wait_until(predicate: object, timeout: float = 2.0) -> bool:
    """确定性等待谓词为真（用于回调记录器非空）。"""
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.01)
    return True


@pytest.fixture
async def server_and_client():
    behavior: dict = {}
    server = await _start_server(behavior)
    client = await _make_client(server)
    yield server, client, behavior
    await client.disconnect()
    await client._session.close()  # type: ignore[attr-defined]
    await server.close()


@pytest.mark.unit
class TestPrivateWsLifecycle:
    """C9 生命周期状态机与登录。"""

    async def test_connect_state_machine(self, server_and_client) -> None:
        _server, client, _behavior = server_and_client
        assert client.state is WSConnectionState.DISCONNECTED
        await client.connect()
        assert client.state in (
            WSConnectionState.CONNECTED,
            WSConnectionState.SUBSCRIBED,
        )

    async def test_disconnect_idempotent(self, server_and_client) -> None:
        _server, client, _behavior = server_and_client
        await client.connect()
        await client.disconnect()
        assert client.state is WSConnectionState.DISCONNECTED
        # 重复断开不应抛错
        await client.disconnect()
        assert client.state is WSConnectionState.DISCONNECTED

    async def test_subscribe_sends_subscribe_op(self, server_and_client) -> None:
        _server, client, behavior = server_and_client
        await client.connect()
        await client.subscribe("orders")
        await _wait_received(behavior, op="subscribe", timeout=2.0)
        subs = [m for m in behavior["received"] if m.get("op") == "subscribe"]
        assert subs, "应发送 subscribe 消息"
        assert subs[0]["args"][0]["channel"] == "orders"

    async def test_login_sent_with_credentials(self, server_and_client) -> None:
        _server, _client, behavior = server_and_client
        client, session = await _make_credentialed_client(_server)
        try:
            await client.connect()
            await _wait_received(behavior, op="login", timeout=2.0)
            logins = [m for m in behavior["received"] if m.get("op") == "login"]
            assert logins, "含凭证时应发送 login 消息"
            assert client.state in (
                WSConnectionState.CONNECTED,
                WSConnectionState.SUBSCRIBED,
            )
        finally:
            await client.disconnect()
            await session.close()

    async def test_connect_waits_for_login_ack(self, server_and_client) -> None:
        """含凭证时 connect 必须等 login ack，不得与订阅竞态（M12.4.3）。"""
        _server, _client, behavior = server_and_client
        behavior["login_delay"] = 0.3
        client, session = await _make_credentialed_client(_server)
        try:
            started = time.monotonic()
            await client.connect()
            assert time.monotonic() - started >= 0.25
        finally:
            await client.disconnect()
            await session.close()

    async def test_login_failure_blocks_subscribe(self, server_and_client) -> None:
        """login 失败必须阻断私有频道订阅并上抛认证错误（避免 60011）。"""
        _server, _client, behavior = server_and_client
        behavior["login_code"] = "50111"
        behavior["login_msg"] = "invalid api key"
        client, session = await _make_credentialed_client(_server)
        try:
            with pytest.raises(OKXAuthenticationError) as exc_info:
                await client.connect()
            assert "50111" in str(exc_info.value)
            assert not any(m.get("op") == "subscribe" for m in behavior["received"])
        finally:
            await client.disconnect()
            await session.close()


@pytest.mark.unit
class TestPrivateWsDispatch:
    """Step 5/6：私有频道数据 → 领域对象 → 注入回调（不接 PositionTracker）。"""

    async def test_orders_dispatch_to_on_order_update(self, server_and_client) -> None:
        _server, client, behavior = server_and_client
        store: list[Order] = []
        client._on_order_update = lambda o: store.append(o)  # type: ignore[attr-defined]
        behavior["push_sample"] = {"orders": _SAMPLE_BY_CHANNEL["orders"]}
        await client.connect()
        await client.subscribe("orders")
        assert await _wait_until(lambda: len(store) >= 1)
        assert len(store) == 1
        assert isinstance(store[0], Order)
        assert store[0].exchange_order_id == ExchangeOrderId("12345")

    async def test_fills_dispatch_to_on_fill(self, server_and_client) -> None:
        _server, client, behavior = server_and_client
        # B 阶段 on_fill 签名为 (Fill, reduce_only)，必须传入二元组。
        store: list[tuple[Fill, bool]] = []
        client._on_fill = lambda f, ro: store.append((f, ro))  # type: ignore[attr-defined]
        behavior["push_sample"] = {"fills": _SAMPLE_BY_CHANNEL["fills"]}
        await client.connect()
        await client.subscribe("fills")
        assert await _wait_until(lambda: len(store) >= 1)
        assert len(store) == 1
        fill, reduce_only = store[0]
        assert isinstance(fill, Fill)
        assert store[0][1] is False  # _SAMPLE_FILL 无 reduceOnly 字段
        assert fill.trade_id == TradeId("t-1001")
        assert fill.order_id == ExchangeOrderId("ord-555")
        assert fill.side is OrderSide.BUY
        # 与 dto 单测路径一致：同一 okx_ws_fill_to_domain
        assert fill == okx_ws_fill_to_domain(_SAMPLE_FILL)

    async def test_fills_dispatch_preserves_reduce_only(self, server_and_client) -> None:
        """B-INVARIANT-03：OKX raw fill 的 reduceOnly 不得经 adapter 边界丢失。"""
        _server, client, behavior = server_and_client
        store: list[tuple[Fill, bool]] = []
        client._on_fill = lambda f, ro: store.append((f, ro))  # type: ignore[attr-defined]
        behavior["push_sample"] = {"fills": [_SAMPLE_FILL_REDUCE]}
        await client.connect()
        await client.subscribe("fills")
        assert await _wait_until(lambda: len(store) >= 1)
        assert len(store) == 1
        fill, reduce_only = store[0]
        assert isinstance(fill, Fill)
        assert reduce_only is True  # reduceOnly: "true" 已解析透传
        assert fill.side is OrderSide.SELL

    async def test_positions_dispatch_to_on_position_update(self, server_and_client) -> None:
        _server, client, behavior = server_and_client
        store: list[Position] = []
        client._on_position_update = lambda p: store.append(p)  # type: ignore[attr-defined]
        behavior["push_sample"] = {"positions": _SAMPLE_BY_CHANNEL["positions"]}
        await client.connect()
        await client.subscribe("positions")
        assert await _wait_until(lambda: len(store) >= 1)
        assert len(store) == 1
        assert isinstance(store[0], Position)
        assert store[0].symbol == Symbol("XRP-USDT-SWAP")


@pytest.mark.unit
class TestPrivateWsContractIsolation:
    """Step 6：回调契约隔离 —— 单一职责，不承载 public 行情队列。"""

    async def test_no_public_candle_queue(self, server_and_client) -> None:
        _server, client, _behavior = server_and_client
        # 私有客户端不得暴露 public 行情流接口（单一职责，ADR-023 Decision 1）。
        assert not hasattr(client, "stream_candles")
        assert not hasattr(client, "_queue")

    async def test_each_channel_routes_to_own_callback_only(self, server_and_client) -> None:
        _server, client, behavior = server_and_client
        orders: list[Order] = []
        fills: list[Fill] = []
        positions: list[Position] = []
        client._on_order_update = lambda o: orders.append(o)  # type: ignore[attr-defined]
        client._on_fill = lambda f, ro: fills.append(f)  # type: ignore[attr-defined]
        client._on_position_update = lambda p: positions.append(p)  # type: ignore[attr-defined]
        # 仅订阅 fills，验证只触发 on_fill，orders/positions 回调不动。
        behavior["push_sample"] = {"fills": _SAMPLE_BY_CHANNEL["fills"]}
        await client.connect()
        await client.subscribe("fills")
        assert await _wait_until(lambda: len(fills) >= 1)
        assert len(fills) == 1
        assert len(orders) == 0
        assert len(positions) == 0

    async def test_set_fill_handler_injects_single_handler(self, server_and_client) -> None:
        """B-3 / B-INVARIANT-08：单一 fill handler 注入，且不反向引用 engine。"""
        _server, client, behavior = server_and_client
        store: list[tuple[Fill, bool]] = []
        client.set_fill_handler(lambda f, ro: store.append((f, ro)))
        assert not hasattr(client, "engine")  # 不得直接持有 TradingEngine（边界隔离）
        behavior["push_sample"] = {"fills": _SAMPLE_BY_CHANNEL["fills"]}
        await client.connect()
        await client.subscribe("fills")
        assert await _wait_until(lambda: len(store) >= 1)
        assert len(store) == 1
        assert isinstance(store[0][0], Fill)
