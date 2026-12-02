"""OKX WebSocket 客户端（M5 Step 4，C9 生命周期状态机）。

依据 OKX-012~072（WS 行情引擎）、OKX-160~177（断线重连 / 对账）、C9（生命周期冻结）。

设计要点：
- 显式生命周期状态机 ``WSConnectionState``（6 态：DISCONNECTED / CONNECTING /
  CONNECTED / SUBSCRIBED / STREAMING / RECONNECTING），禁止"只暴露 stream_candles
  无状态控制"（C9）。
- **单一生命周期任务** ``_lifecycle`` 拥有连接建立、读循环、断线重连；``disconnect()``
  幂等关闭，由 ``ApplicationBootstrap.shutdown()`` 统一调用（C9）。
- 复用 Step 1 基础设施：``OKXSigner.sign_login``（私有频道登录 OKX-027）、
  ``TokenBucketRateLimiter``（订阅 / 登录消息限频）、``error_codes`` 分类体系。
- 仅依赖 ``aiohttp.ClientSession.ws_connect``（与 REST 同一 HTTP 栈，不引入新依赖）。
- **AC10-ADD**：``stream_candles()`` 严格产出 ``AsyncIterator[Candle]``；``confirm=0``
  的未闭合 K 线由 ``okx_candle_to_domain`` 返回 ``None``，仅在本层（读循环）过滤，
  **禁止 ``Candle | None`` / ``AsyncIterator[Candle | None]`` 跨越端口边界**（C9）。
- 心跳：应用层每 ``heartbeat_interval`` 发送**纯文本** ``ping``（非 JSON，发
  ``{"op":"ping"}`` 会被 OKX 拒为 60012 Illegal request，M12.4.3 实证），对端回纯文本
  ``pong``；``heartbeat_timeout`` 内无消息则判定僵死并重连。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator
from enum import Enum
from typing import Any

import aiohttp
from aiohttp import ClientWebSocketResponse, WSMsgType

from xpr.adapters.okx.dto import okx_candle_to_domain
from xpr.adapters.okx.errors import (
    OKXAdapterError,
    OKXAuthenticationError,
    OKXNetworkError,
    OKXWebSocketError,
    OKXWebSocketStateError,
)
from xpr.adapters.okx.rate_limiter import TokenBucketRateLimiter
from xpr.adapters.okx.signer import OKXSigner
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.shared.types import Symbol
from xpr.infrastructure.config.schema import OKXConfig

_log = logging.getLogger(__name__)

# 应用层心跳参数（秒）。
_DEFAULT_HEARTBEAT_INTERVAL = 25.0
_DEFAULT_HEARTBEAT_TIMEOUT = 30.0
# 流式生成器轮询间隔（秒）：保证 disconnect 后及时退出，且生产环境开销可忽略。
_STREAM_POLL = 0.25
# 重连退避上限（秒）。
_RECONNECT_CAP = 30.0


class WSConnectionState(Enum):
    """WebSocket 连接生命周期状态（C9，6 态）。

    - DISCONNECTED：初始 / 已关闭。
    - CONNECTING：正在建立连接。
    - CONNECTED：连接已建立（未订阅）。
    - SUBSCRIBED：已订阅至少一路 K 线。
    - STREAMING：K 线推送流已开启（stream_candles 消费中）。
    - RECONNECTING：断线后指数退避重连中。
    """

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    SUBSCRIBED = "subscribed"
    STREAMING = "streaming"
    RECONNECTING = "reconnecting"


class OKXWebSocketClient:
    """OKX WS 引擎（OKX-012~072 / 160~177）。

    实现 ``MarketDataPort`` 所需的流式行情获取，并显式管理连接生命周期（C9）。
    历史 / 快照类请求委托给 ``OKXRestClient``（见 ``OKXMarketDataAdapter``）。
    """

    def __init__(
        self,
        config: OKXConfig,
        signer: OKXSigner,
        rate_limiter: TokenBucketRateLimiter,
        session: aiohttp.ClientSession,
        *,
        instrument_id: Symbol | None = None,
        heartbeat_interval: float = _DEFAULT_HEARTBEAT_INTERVAL,
        heartbeat_timeout: float = _DEFAULT_HEARTBEAT_TIMEOUT,
        max_reconnect_attempts: int = 5,
        reconnect_base: float = 1.0,
        connect_timeout: float = 10.0,
    ) -> None:
        """初始化 WS 客户端。

        Args:
            config: OKX 配置（含 ``ws_public_url`` / ``ws_private_url`` / 凭证）。
            signer: HMAC 签名器（WS 登录用 ``sign_login``）。
            rate_limiter: 令牌桶限频器（订阅 / 登录消息）。
            session: aiohttp 会话（与 REST 共用或独立均可）。
            instrument_id: 默认交易对，缺省 ``XRP-USDT-SWAP``。
            heartbeat_interval: 应用层 ping 发送间隔（秒）。
            heartbeat_timeout: 无消息判僵死阈值（秒）。
            max_reconnect_attempts: 最大重连次数。
            reconnect_base: 重连指数退避基数（秒）。
            connect_timeout: 等待首连建立的超时（秒）。
        """
        self._config = config
        self._signer = signer
        self._rate_limiter = rate_limiter
        self._session = session
        self._instrument_id = instrument_id or Symbol("XRP-USDT-SWAP")

        self._heartbeat_interval = heartbeat_interval
        self._heartbeat_timeout = heartbeat_timeout
        self._max_reconnect_attempts = max_reconnect_attempts
        self._reconnect_base = reconnect_base
        self._connect_timeout = connect_timeout

        self._state = WSConnectionState.DISCONNECTED
        self._ws: ClientWebSocketResponse | None = None
        self._subscriptions: set[tuple[Symbol, CandleInterval]] = set()
        self._queue: asyncio.Queue[Candle] = asyncio.Queue()
        self._latest_tick: Any | None = None

        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._connected_event = asyncio.Event()
        self._connect_failed_event = asyncio.Event()
        self._lifecycle_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._last_recv = 0.0
        self._reconnect_attempts = 0

    # ------------------------------------------------------------------ #
    # 公共 API（C9 生命周期 + MarketDataPort 流式契约）
    # ------------------------------------------------------------------ #
    @property
    def state(self) -> WSConnectionState:
        """当前连接状态。"""
        return self._state

    async def connect(self) -> None:
        """建立连接并启动生命周期任务。

        阻塞至首次连接建立（CONNECTED 及以上）或失败（DISCONNECTED）。
        """
        async with self._lock:
            if self._state != WSConnectionState.DISCONNECTED:
                return
            self._stop_event.clear()
            self._reconnect_attempts = 0
            self._connected_event.clear()
            self._connect_failed_event.clear()
            self._lifecycle_task = asyncio.create_task(self._lifecycle())
        connected = asyncio.create_task(self._connected_event.wait())
        failed = asyncio.create_task(self._connect_failed_event.wait())
        done, _ = await asyncio.wait(
            {connected, failed},
            timeout=self._connect_timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in (connected, failed):
            if task not in done and not task.done():
                task.cancel()
        if self._connected_event.is_set():
            return
        raise OKXNetworkError("WS 连接建立失败")

    async def authenticate(self) -> None:
        """私有频道登录（OKX-027）。

        无凭证（paper 模式未配置 key）时为空操作——公有行情无需登录。
        """
        await self._ensure_connected()
        if not self._config.has_credentials():
            return
        await self._authenticate_raw()

    async def subscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        """订阅 K 线推送（OKX-056，双周期 15m + 1H 由调用方多次调用）。"""
        await self._ensure_connected()
        await self._rate_limiter.acquire("market")
        await self._subscribe_raw(symbol, interval)
        self._subscriptions.add((symbol, interval))
        if self._state in (WSConnectionState.CONNECTED,):
            self._set_state(WSConnectionState.SUBSCRIBED)

    async def unsubscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None:
        """取消订阅 K 线推送。"""
        await self._ensure_connected()
        await self._rate_limiter.acquire("market")
        channel = f"candle{interval.value}"
        arg = {"channel": channel, "instId": str(symbol)}
        await self._send({"op": "unsubscribe", "args": [arg]})
        self._subscriptions.discard((symbol, interval))
        if not self._subscriptions and self._state == WSConnectionState.SUBSCRIBED:
            self._set_state(WSConnectionState.CONNECTED)

    def stream_candles(self) -> AsyncIterator[Candle]:
        """获取 K 线推送流（AC10-ADD：仅 ``AsyncIterator[Candle]``）。

        需先 ``subscribe_candles``。``confirm=0`` 的未闭合 K 线已在读循环内被
        ``okx_candle_to_domain`` 过滤（返回 ``None`` 不入队），本生成器只产出闭合 K 线。

        Returns:
            K 线异步流。
        """

        if self._state not in (
            WSConnectionState.SUBSCRIBED,
            WSConnectionState.STREAMING,
        ):
            raise OKXWebSocketStateError("stream_candles 需先 subscribe_candles")
        # 状态机显式切到 STREAMING（C9：流已开启），随调用立即生效，
        # 不依赖生成器首次迭代，保证公开契约可预测（也便于调用方断言）。
        self._set_state(WSConnectionState.STREAMING)

        async def gen() -> AsyncGenerator[Candle, None]:
            while not self._stop_event.is_set():
                try:
                    candle = await asyncio.wait_for(
                        self._queue.get(), timeout=_STREAM_POLL
                    )
                except TimeoutError:
                    if self._stop_event.is_set():
                        break
                    continue
                yield candle

        return gen()

    async def disconnect(self) -> None:
        """幂等关闭连接并停止所有任务（C9：由 bootstrap.shutdown 统一调用）。"""
        async with self._lock:
            if (
                self._state == WSConnectionState.DISCONNECTED
                and self._lifecycle_task is None
            ):
                return
            self._stop_event.set()
            lifecycle = self._lifecycle_task
            if lifecycle is not None:
                lifecycle.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await lifecycle
            if self._heartbeat_task is not None:
                self._heartbeat_task.cancel()
            await self._close_current()
            self._lifecycle_task = None
            self._heartbeat_task = None
            self._subscriptions.clear()
            while not self._queue.empty():
                self._queue.get_nowait()
            self._set_state(WSConnectionState.DISCONNECTED)

    # ------------------------------------------------------------------ #
    # 生命周期（单一 supervisor 任务）
    # ------------------------------------------------------------------ #
    async def _lifecycle(self) -> None:
        """连接生命周期主管：建立 → 读循环 → 断线重连（指数退避）。"""
        attempt = 0
        while not self._stop_event.is_set():
            try:
                await self._open_once()
            except (TimeoutError, OKXAdapterError, OSError) as exc:
                if self._stop_event.is_set():
                    break
                _log.warning("WS 连接失败（第 %d 次）: %s", attempt + 1, exc)
            if self._stop_event.is_set():
                break
            # 读循环（内联），连接断开或停止时返回
            try:
                await self._read_loop()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 读循环异常已记录
                if not self._stop_event.is_set():
                    _log.warning("WS 读循环异常: %s", exc)
            await self._close_current()
            if self._stop_event.is_set():
                break
            attempt += 1
            if attempt >= self._max_reconnect_attempts:
                _log.error("WS 重连次数超限（%d），放弃", self._max_reconnect_attempts)
                self._connect_failed_event.set()
                self._set_state(WSConnectionState.DISCONNECTED)
                break
            backoff = min(_RECONNECT_CAP, self._reconnect_base * (2 ** (attempt - 1)))
            _log.info("WS 重连退避 %.1fs", backoff)
            try:
                await asyncio.sleep(backoff)
            except asyncio.CancelledError:
                break
        self._set_state(WSConnectionState.DISCONNECTED)

    async def _open_once(self) -> None:
        """建立单次连接、登录、恢复订阅，并启动心跳任务。"""
        self._set_state(WSConnectionState.CONNECTING)
        try:
            ws = await self._session.ws_connect(
                self._config.ws_public_url, autoping=False
            )
        except (TimeoutError, OSError) as exc:
            self._set_state(WSConnectionState.DISCONNECTED)
            raise OKXNetworkError(
                f"WS 连接失败: {self._config.ws_public_url}"
            ) from exc
        self._ws = ws
        self._set_state(WSConnectionState.CONNECTED)
        self._last_recv = time.monotonic()
        if self._config.has_credentials():
            await self._authenticate_raw()
        # 恢复既有订阅（重连场景）
        for sym, iv in list(self._subscriptions):
            await self._subscribe_raw(sym, iv)
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        if self._subscriptions:
            self._set_state(WSConnectionState.SUBSCRIBED)

    async def _read_loop(self) -> None:
        """读取消息直到连接关闭或停止。"""
        ws = self._ws
        if ws is None:
            return
        async for msg in ws:
            if self._stop_event.is_set():
                break
            try:
                await self._handle_message(msg)
            except Exception as exc:  # noqa: BLE001 - 单条消息异常不中断连接
                if not self._stop_event.is_set():
                    _log.warning("WS 单条消息处理异常（已跳过）: %s", exc)
        if not self._stop_event.is_set():
            raise ConnectionError("WS 连接被对端关闭")

    async def _close_current(self) -> None:
        """关闭当前连接与心跳任务（不重置 stop_event）。"""
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None
        ws = self._ws
        if ws is not None and not ws.closed:
            with contextlib.suppress(Exception):
                await ws.close()
        self._ws = None

    # ------------------------------------------------------------------ #
    # 心跳
    # ------------------------------------------------------------------ #
    async def _heartbeat_loop(self) -> None:
        """应用层心跳：定时 ping，超时僵死则关闭连接触发重连。"""
        while not self._stop_event.is_set():
            try:
                await asyncio.sleep(self._heartbeat_interval)
            except asyncio.CancelledError:
                break
            if self._stop_event.is_set():
                break
            ws = self._ws
            if ws is not None and not ws.closed:
                with contextlib.suppress(Exception):
                    # OKX 心跳协议是**纯文本** ``ping`` / ``pong``，不是 JSON。
                    await self._send_text("ping")
            # 僵死检测
            if (
                self._heartbeat_timeout > 0
                and time.monotonic() - self._last_recv > self._heartbeat_timeout
            ):
                _log.warning("WS 心跳超时，判定僵死")
                await self._close_current()
                break

    # ------------------------------------------------------------------ #
    # 消息处理
    # ------------------------------------------------------------------ #
    async def _handle_message(self, msg: aiohttp.WSMessage) -> None:
        if msg.type == WSMsgType.TEXT:
            self._last_recv = time.monotonic()
            await self._handle_text(msg.data)
        elif msg.type == WSMsgType.ERROR:
            exc = self._ws.exception() if self._ws is not None else None
            raise OKXWebSocketError(f"WS 协议错误: {exc}")
        elif msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED):
            if not self._stop_event.is_set():
                raise ConnectionError("WS 连接被对端关闭")

    async def _handle_text(self, data: str) -> None:
        # OKX 心跳是纯文本帧：``ping`` / ``pong``。必须先于 JSON 解析处理，
        # 否则 json.loads 会对 "pong" 抛「消息非 JSON」（M12.4.3）。
        text = data.strip()
        if text == "pong":
            return
        if text == "ping":
            await self._send_text("pong")
            return
        try:
            payload = json.loads(data)
        except json.JSONDecodeError as exc:
            raise OKXWebSocketError(f"WS 消息非 JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise OKXWebSocketError("WS 消息非对象")
        op = payload.get("op")
        if op == "ping":
            await self._send({"op": "pong"})
            return
        if op == "pong":
            return
        if "event" in payload:
            self._handle_event(payload)
            return
        if "data" in payload and "arg" in payload:
            self._handle_data(payload)
            return
        _log.debug("WS 未识别消息: %s", payload)

    def _handle_event(self, payload: dict[str, Any]) -> None:
        event = payload.get("event")
        code = payload.get("code")
        if event == "error":
            raise OKXWebSocketError(
                f"WS 事件错误 {code}: {payload.get('msg', '')}"
            )
        if event == "login":
            if code != "0":
                raise OKXAuthenticationError(
                    f"WS 登录失败 {code}: {payload.get('msg', '')}"
                )
            return
        _log.debug("WS 事件 %s code=%s", event, code)

    def _handle_data(self, payload: dict[str, Any]) -> None:
        arg = payload.get("arg", {})
        channel = arg.get("channel", "") if isinstance(arg, dict) else ""
        inst_id = arg.get("instId", "") if isinstance(arg, dict) else ""
        if channel.startswith("candle"):
            for row in payload.get("data", []):
                candle = okx_candle_to_domain(inst_id, channel, row)
                if candle is not None:  # AC10-ADD：None 在适配器内丢弃，不入队不外露
                    self._queue.put_nowait(candle)

    # ------------------------------------------------------------------ #
    # 发送 / 订阅原语
    # ------------------------------------------------------------------ #
    async def _send(self, obj: dict[str, Any]) -> None:
        ws = self._ws
        if ws is None or ws.closed:
            raise OKXWebSocketStateError("WS 未连接，无法发送")
        # 紧凑分隔符对齐 OKX 官方示例（``{"op":"subscribe","args":[...]}``）。
        await ws.send_str(json.dumps(obj, separators=(",", ":")))

    async def _send_text(self, text: str) -> None:
        """发送纯文本帧（OKX 心跳 ``ping`` / ``pong`` 专用）。"""
        ws = self._ws
        if ws is None or ws.closed:
            raise OKXWebSocketStateError("WS 未连接，无法发送")
        await ws.send_str(text)

    async def _authenticate_raw(self) -> None:
        timestamp = str(int(time.time()))
        params = self._signer.sign_login(timestamp)
        await self._send({"op": "login", "args": [params]})

    async def _subscribe_raw(self, symbol: Symbol, interval: CandleInterval) -> None:
        channel = f"candle{interval.value}"
        arg = {"channel": channel, "instId": str(symbol)}
        await self._send({"op": "subscribe", "args": [arg]})

    # ------------------------------------------------------------------ #
    # 状态 / 等待辅助
    # ------------------------------------------------------------------ #
    def _set_state(self, new: WSConnectionState) -> None:
        old = self._state
        if old == new:
            return
        self._state = new
        _log.debug("WS 状态: %s -> %s", old.value, new.value)
        if new in (
            WSConnectionState.CONNECTED,
            WSConnectionState.SUBSCRIBED,
            WSConnectionState.STREAMING,
        ):
            self._connected_event.set()

    async def _ensure_connected(self) -> None:
        if self._state in (
            WSConnectionState.CONNECTED,
            WSConnectionState.SUBSCRIBED,
            WSConnectionState.STREAMING,
            WSConnectionState.RECONNECTING,
        ):
            return
        if self._state == WSConnectionState.CONNECTING:
            await self._wait_state(
                lambda s: s
                in (
                    WSConnectionState.CONNECTED,
                    WSConnectionState.SUBSCRIBED,
                    WSConnectionState.STREAMING,
                    WSConnectionState.DISCONNECTED,
                ),
                timeout=self._connect_timeout,
            )
            if self.state in (
                WSConnectionState.CONNECTED,
                WSConnectionState.SUBSCRIBED,
                WSConnectionState.STREAMING,
            ):
                return
        raise OKXWebSocketStateError("WS 未连接（需先 connect）")

    async def _wait_state(
        self, predicate: Any, timeout: float
    ) -> None:
        deadline = time.monotonic() + timeout
        while not predicate(self._state):
            if time.monotonic() >= deadline:
                raise OKXWebSocketStateError(
                    f"WS 状态等待超时（当前 {self._state.value}）"
                )
            await asyncio.sleep(0.01)
