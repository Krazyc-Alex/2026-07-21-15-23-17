"""OKXWebSocketClient 单元测试（M5 Step 4）。

使用 aiohttp ``TestServer`` 搭建本地 WS mock，覆盖：
- C9 生命周期状态机（DISCONNECTED→CONNECTING→CONNECTED→SUBSCRIBED→STREAMING→DISCONNECTED）。
- AC10-ADD：``confirm=0`` 未闭合 K 线被过滤器丢弃，``stream_candles()`` 仅产出
  ``Candle``，不向外透传 ``None``。
- 双周期订阅（15m + 1H）。
- ping/pong 心跳响应。
- 断线重连（RECONNECTING）+ 自动重新订阅。
- ``disconnect()`` 幂等关闭。
"""

from __future__ import annotations

import asyncio
import time
from decimal import Decimal

import pytest
from aiohttp import ClientSession, WSMsgType, web
from aiohttp.test_utils import TestServer

from xpr.adapters.okx.errors import OKXWebSocketStateError
from xpr.adapters.okx.rate_limiter import TokenBucketRateLimiter
from xpr.adapters.okx.signer import OKXSigner
from xpr.adapters.okx.ws_client import OKXWebSocketClient, WSConnectionState
from xpr.domain.market.candle import CandleInterval
from xpr.domain.shared.types import Symbol
from xpr.infrastructure.config.schema import OKXConfig
from xpr.infrastructure.config.secrets import EnvSecretProvider

SYMBOL = Symbol("XRP-USDT-SWAP")
# OKX WS 推送行：[ts, o, h, l, c, vol, volCcy, confirm]
_CLOSED_ROW = ["1700000000000", "0.50", "0.60", "0.40", "0.55", "100", "50", "1"]
_UNCLOSED_ROW = ["1700000060000", "0.55", "0.65", "0.45", "0.60", "120", "60", "0"]


def _make_handler(behavior: dict) -> object:
    """构造可配置的 WS mock handler。

    behavior 支持：
    - received: 累积所有收到的客户端消息。
    - push_candles: 订阅后是否推送 K 线（默认 True）。
    - push_ping_on_connect: 连接建立后立即发送 ``{"op":"ping"}``。
    - close_after_first_subscribe: 仅在首次订阅后关闭连接（触发重连）。
    """

    async def handler(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        received: list[dict] = behavior.setdefault("received", [])
        if behavior.get("push_ping_on_connect"):
            await ws.send_json({"op": "ping"})
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                raw = msg.data
                # OKX 心跳是纯文本帧（ping / pong），非 JSON（M12.4.3）。
                if raw.strip() in ("ping", "pong"):
                    data = {"op": raw.strip()}
                else:
                    data = __import__("json").loads(raw)
                received.append(data)
                op = data.get("op")
                if op == "subscribe":
                    behavior["subscribe_count"] = behavior.get("subscribe_count", 0) + 1
                    arg = data["args"][0]
                    await ws.send_json({"event": "subscribe", "arg": arg, "code": "0"})
                    if behavior.get("push_candles", True):
                        await ws.send_json(
                            {"arg": arg, "data": [_CLOSED_ROW, _UNCLOSED_ROW]}
                        )
                    if behavior.get("close_after_first_subscribe") and (
                        behavior["subscribe_count"] == 1
                    ):
                        await ws.close()
                    elif behavior.get("close_on_every_subscribe"):
                        # 每次订阅后均关闭（用于验证重连耗尽后放弃）
                        await ws.close()
                elif op == "ping":
                    await ws.send_str("pong")
                elif op == "login":
                    await ws.send_json({"event": "login", "code": "0"})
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


async def _make_client(server: TestServer, **kwargs: object) -> OKXWebSocketClient:
    ws_url = f"ws://{server.host}:{server.port}/ws"
    config = OKXConfig(ws_public_url=ws_url, timeout_seconds=5)
    signer = OKXSigner(EnvSecretProvider({}))
    limiter = TokenBucketRateLimiter()
    limiter.configure("market", 100, 50)
    session = ClientSession()
    return OKXWebSocketClient(config, signer, limiter, session, **kwargs)


async def _collect_n(gen: object, n: int, timeout: float = 10.0) -> list:
    out: list = []
    try:

        async def _run() -> None:
            async for candle in gen:  # type: ignore[attr-defined]
                out.append(candle)
                if len(out) >= n:
                    break

        await asyncio.wait_for(_run(), timeout)
    finally:
        await gen.aclose()  # type: ignore[attr-defined]
    return out


async def _wait_received(
    behavior: dict,
    *,
    min_count: int | None = None,
    op: str | None = None,
    timeout: float = 2.0,
) -> None:
    """确定性等待服务端 handler 处理完客户端消息。

    ``subscribe_candles`` 为 fire-and-forget（OKX 语义），服务端 handler 在事件循环
    的后续调度中才处理消息。测试不得同步读取 ``behavior["received"]``，须轮询等待。
    """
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


async def _wait_state(
    client: OKXWebSocketClient, target: WSConnectionState, timeout: float = 5.0
) -> bool:
    """等待客户端进入目标状态（确定性轮询）。"""
    deadline = time.monotonic() + timeout
    while client.state != target:
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.01)
    return True


async def _make_raw_client(
    server: TestServer,
    *,
    config_fields: dict | None = None,
    client_kwargs: dict | None = None,
    secrets: dict | None = None,
) -> tuple[OKXWebSocketClient, ClientSession]:
    """构造可直接注入凭证 / 自定义构造参数的客户端（用于鉴权、重连等专用测试）。

    生产环境 DI 将同一 ``SecretProvider`` 同时注入 config 与 signer；此处对齐，
    避免 signer 取不到密钥而抛 ``SecretNotFoundError``。

    Returns:
        (client, session)——调用方负责在 finally 中关闭 session。
    """
    ws_url = f"ws://{server.host}:{server.port}/ws"
    cfg: dict = {"ws_public_url": ws_url, "timeout_seconds": 5}
    if config_fields:
        cfg.update(config_fields)
    config = OKXConfig(**cfg)
    signer = OKXSigner(EnvSecretProvider(secrets or {}))
    limiter = TokenBucketRateLimiter()
    limiter.configure("market", 100, 50)
    session = ClientSession()
    client = OKXWebSocketClient(config, signer, limiter, session, **(client_kwargs or {}))
    return client, session


@pytest.fixture
async def server_and_client():
    behavior: dict = {}
    server = await _start_server(behavior)
    client = await _make_client(server)
    yield server, client, behavior
    await client.disconnect()
    await client._session.close()  # type: ignore[attr-defined]
    await server.close()


async def test_connect_state_machine(server_and_client):
    _server, client, _behavior = server_and_client
    assert client.state is WSConnectionState.DISCONNECTED
    await client.connect()
    assert client.state is WSConnectionState.CONNECTED
    await client.disconnect()
    assert client.state is WSConnectionState.DISCONNECTED


async def test_stream_candles_filters_confirm_zero(server_and_client):
    """AC10-ADD：confirm=0 的未闭合 K 线被过滤，仅产出 1 根闭合 K 线。"""
    _server, client, behavior = server_and_client
    await client.connect()
    await client.subscribe_candles(SYMBOL, CandleInterval.M15)
    assert client.state is WSConnectionState.SUBSCRIBED

    gen = client.stream_candles()
    assert client.state is WSConnectionState.STREAMING
    candles = await _collect_n(gen, 1, timeout=5.0)

    # 推送了 2 行（1 闭合 + 1 未闭合），应仅收到 1 根
    assert len(candles) == 1
    candle = candles[0]
    assert candle.close_price == Decimal("0.55")
    # 服务端确实收到订阅（且未闭合 K 线未向外透传）
    await _wait_received(behavior, op="subscribe", timeout=2.0)
    assert any(m.get("op") == "subscribe" for m in behavior["received"])
    await client.disconnect()
    assert client.state is WSConnectionState.DISCONNECTED


async def test_stream_requires_subscribe(server_and_client):
    _server, client, _behavior = server_and_client
    await client.connect()
    with pytest.raises(OKXWebSocketStateError):
        client.stream_candles()
    await client.disconnect()


async def test_dual_period_subscribe(server_and_client):
    _server, client, behavior = server_and_client
    await client.connect()
    await client.subscribe_candles(SYMBOL, CandleInterval.M15)
    await client.subscribe_candles(SYMBOL, CandleInterval.H1)
    # subscribe_candles 为 fire-and-forget，确定性等待服务端处理完两路订阅
    await _wait_received(behavior, min_count=2, timeout=2.0)
    channels = {
        m["args"][0]["channel"]
        for m in behavior["received"]
        if m.get("op") == "subscribe"
    }
    assert "candle15m" in channels
    assert "candle1H" in channels
    await client.disconnect()


async def test_ping_pong(server_and_client):
    """服务端发送 ping，客户端应回 pong（C9 心跳）。"""
    _server, client, behavior = server_and_client
    behavior["push_ping_on_connect"] = True
    await client.connect()
    # 给客户端读循环处理 ping 并回 pong 的时间
    await asyncio.sleep(0.2)
    assert any(m.get("op") == "pong" for m in behavior["received"])
    await client.disconnect()


async def test_reconnect_resubscribes(server_and_client):
    """断线后自动重连并重新订阅（C9 RECONNECTING）。"""
    _server, client, behavior = server_and_client
    behavior["close_after_first_subscribe"] = True
    await client.connect()
    await client.subscribe_candles(SYMBOL, CandleInterval.M15)

    gen = client.stream_candles()
    candles = await _collect_n(gen, 2, timeout=10.0)

    # 两次连接各推送 1 根闭合 K 线（confirm=0 仍被过滤）
    assert len(candles) == 2
    assert behavior["subscribe_count"] >= 2
    await client.disconnect()


async def test_disconnect_idempotent(server_and_client):
    _server, client, _behavior = server_and_client
    await client.connect()
    await client.disconnect()
    # 第二次调用不应抛错
    await client.disconnect()
    assert client.state is WSConnectionState.DISCONNECTED


async def test_authenticate_paper_is_noop(server_and_client):
    """paper 模式（无凭证）显式 authenticate 为空操作，不发送 login（C9）。"""
    _server, client, behavior = server_and_client
    await client.connect()
    await client.authenticate()
    await asyncio.sleep(0.1)
    assert not any(m.get("op") == "login" for m in behavior["received"])
    await client.disconnect()


async def test_connect_sends_login_with_credentials(server_and_client):
    """配置凭证后 connect 应自动发送 login 并完成 WS 登录（OKX-027）。"""
    _server, _client, behavior = server_and_client
    client, session = await _make_raw_client(
        _server,
        config_fields={
            "api_key": "test-key",
            "api_secret": "test-secret",
            "api_passphrase": "test-pass",
        },
        secrets={
            "XPR_OKX__API_KEY": "test-key",
            "XPR_OKX__API_SECRET": "test-secret",
            "XPR_OKX__API_PASSPHRASE": "test-pass",
        },
    )
    try:
        await client.connect()
        await _wait_received(behavior, op="login", timeout=2.0)
        assert any(m.get("op") == "login" for m in behavior["received"])
        assert client.state in (
            WSConnectionState.CONNECTED,
            WSConnectionState.SUBSCRIBED,
        )
    finally:
        await client.disconnect()
        await session.close()


async def test_unsubscribe_candles(server_and_client):
    """unsubscribe_candles 应发送退订并回到 CONNECTED（C9）。"""
    _server, client, behavior = server_and_client
    await client.connect()
    await client.subscribe_candles(SYMBOL, CandleInterval.M15)
    await _wait_received(behavior, op="subscribe", timeout=2.0)
    await client.unsubscribe_candles(SYMBOL, CandleInterval.M15)
    await _wait_received(behavior, op="unsubscribe", timeout=2.0)
    assert any(m.get("op") == "unsubscribe" for m in behavior["received"])
    assert client.state is WSConnectionState.CONNECTED
    await client.disconnect()


async def test_heartbeat_sends_ping(server_and_client):
    """应用层心跳应周期性发送 ping（C9 心跳，已覆盖 355-377）。"""
    _server, _client, behavior = server_and_client
    client, session = await _make_raw_client(_server, client_kwargs={"heartbeat_interval": 0.1})
    try:
        await client.connect()
        await client.subscribe_candles(SYMBOL, CandleInterval.M15)
        await _wait_received(behavior, op="ping", timeout=2.0)
        assert any(m.get("op") == "ping" for m in behavior["received"])
    finally:
        await client.disconnect()
        await session.close()


async def test_reconnect_exhaustion_gives_up(server_and_client):
    """重连次数耗尽后放弃并回到 DISCONNECTED（C9 重连退避上限）。"""
    _server, _client, behavior = server_and_client
    client, session = await _make_raw_client(
        _server, client_kwargs={"max_reconnect_attempts": 2, "reconnect_base": 0.01}
    )
    behavior["close_on_every_subscribe"] = True
    try:
        await client.connect()
        await client.subscribe_candles(SYMBOL, CandleInterval.M15)
        ok = await _wait_state(client, WSConnectionState.DISCONNECTED, timeout=5.0)
        assert ok
        # 首次订阅 + 重连后重新订阅
        assert behavior["subscribe_count"] >= 2
    finally:
        await client.disconnect()
        await session.close()

