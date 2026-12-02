"""OKX 私有执行事件 WebSocket 客户端（M12.3.2-A / ADR-023）。

依据 ADR-023 Decision 1：**独立**于 public ``OKXWebSocketClient``（不复用其
``asyncio.Queue[Candle]``，保持单一职责）。承载 OKX 私有频道 ``orders`` / ``fills`` /
``positions`` 的登录、订阅、解析与注入式回调分发。

设计要点（与 public ``ws_client.py`` 同构，C9 生命周期状态机）：
- 显式生命周期状态机 ``WSConnectionState``（复用 public 客户端枚举，同一概念）。
- 单一生命周期任务 ``_lifecycle`` 拥有连接建立、读循环、断线重连；``disconnect()`` 幂等关闭。
- 登录复用 ``OKXSigner.sign_login``（OKX-027），订阅原语类比 ``ws_client._subscribe_raw``。
- 解析复用既有的 ``okx_order_to_domain`` / ``okx_position_to_domain``，并新增
  ``okx_ws_fill_to_domain``（见 ``dto.py``）。
- 频道 → 领域对象的解析结果经**注入式回调**分发：``on_order_update`` / ``on_fill`` /
  ``on_position_update``。A 阶段回调可暂存 / 记录，不触发持仓状态变更（属 M12.3.2-B）。
- **不**暴露 ``stream_candles`` / ``_queue``：私有消息不走 public 行情队列（单一职责）。

对比 public 客户端：public 以 ``Queue[Candle]`` 推送行情；本客户端以回调推送执行事件，
二者数据流完全隔离。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Callable
from typing import Any

import aiohttp
from aiohttp import ClientWebSocketResponse, WSMsgType

from xpr.adapters.okx.dto import (
    okx_order_to_domain,
    okx_position_to_domain,
    okx_ws_fill_to_domain,
)
from xpr.adapters.okx.errors import (
    OKXAdapterError,
    OKXAuthenticationError,
    OKXChannelAccessDeniedError,
    OKXNetworkError,
    OKXSignatureError,
    OKXWebSocketError,
    OKXWebSocketStateError,
)
from xpr.adapters.okx.fill_derivation import OrderFillDeriver
from xpr.adapters.okx.rate_limiter import TokenBucketRateLimiter
from xpr.adapters.okx.signer import OKXSigner
from xpr.adapters.okx.ws_client import WSConnectionState
from xpr.domain.account.position import Position
from xpr.domain.order.entities import Fill, Order
from xpr.domain.shared.types import Symbol
from xpr.infrastructure.config.schema import OKXConfig

_log = logging.getLogger(__name__)

# 应用层心跳参数（秒）。
_DEFAULT_HEARTBEAT_INTERVAL = 25.0
_DEFAULT_HEARTBEAT_TIMEOUT = 30.0
# 重连退避上限（秒）。
_RECONNECT_CAP = 30.0
# 私有频道限频桶（OKX-045，订阅 / 登录消息限频，独立于 market/trade 等）。
_PRIVATE_RATE_GROUP = "private"
_PRIVATE_RATE_CAPACITY = 20
_PRIVATE_RATE_REFILL = 10.0
# OKX WS 协议要求 login 成功 ack 后才能订阅私有频道；等待 ack 的上限（秒）。
_LOGIN_ACK_TIMEOUT = 10.0
# 逐频道订阅后等待服务端 ack/error 的宽限（秒）。OKX 的 error 事件不带 arg，
# 只能靠「发送后窗口期内是否出现 error」把失败归因到具体频道。
_SUBSCRIBE_ACK_GRACE = 0.6
# 私有频道「账户属性」准入拒绝的错误码：含义为「账户不具备访问该频道的资格」
# （如 fills 要求费率等级），与报文参数无关。M12.4.3 探针在 Demo 账户
# （feeTier=null / level=Lv1）上实测两个码均出现且文案相同。
_CHANNEL_ACCESS_DENIED_CODES = frozenset({"60001", "64003"})
# 执行事件默认订阅集（ADR-024 Decision 1）：成交改由 orders 派生，fills 退出。
# `fills` 频道被服务端按账户属性门禁（M12.4.3 §24 实证 64003 / feeTier=null），
# 把它留在订阅集只会让每次启动都在准入处失败。INV-FILL-05：不得与派生同时启用。
_EXECUTION_CHANNELS = ("orders", "positions")


def _noop(*_args: object, **_kwargs: object) -> None:
    """默认无操作回调（A 阶段占位，B/C 替换为真实处理）。

    接受任意参数以兼容 ``Callable[[T], None]`` 类型（mypy：``Callable[..., None]``
    可赋值给 ``Callable[[T], None]``）。
    """


def _parse_reduce_only(raw: object) -> bool:
    """从 OKX raw fill 的 ``reduceOnly`` 字段解析布尔（B-INVARIANT-03）。

    OKX 可能以字符串 ``"true"/"false"`` 或布尔直接返回；缺失/非法一律视为 ``False``，
    绝不抛错（单条消息解析失败已在读循环层被抑制，见 ``_read_loop``）。
    """
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() == "true"
    return False


class OKXPrivateWebSocketClient:
    """OKX 私有执行事件 WS 客户端（ADR-023 Decision 1）。

    默认承载 ``orders`` / ``positions`` 私有频道；成交事实由 ``orders`` 推送派生
    （ADR-024）。``fills`` 频道可显式订阅，但受账户属性门禁且不得与派生同时启用
    （INV-FILL-05）。解析后的领域对象经注入式回调分发。不暴露行情流
    （无 ``stream_candles`` / ``_queue``），与 public 客户端单一职责隔离。

    生命周期：``connect()`` → 登录（若含凭证）→ 订阅 → 读循环 → 断线重连（指数退避）
    → ``disconnect()``（幂等）。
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
        on_order_update: Callable[[Order], None] = _noop,
        on_fill: Callable[[Fill, bool], None] = _noop,
        on_position_update: Callable[[Position], None] = _noop,
    ) -> None:
        """初始化私有 WS 客户端。

        Args:
            config: OKX 配置（含 ``ws_private_url`` / 凭证）。
            signer: HMAC 签名器（WS 登录用 ``sign_login``）。
            rate_limiter: 令牌桶限频器（订阅 / 登录消息）。
            session: aiohttp 会话（与 REST / public WS 共用或独立均可）。
            instrument_id: 默认交易对，缺省 ``XRP-USDT-SWAP``。
            heartbeat_interval: 应用层 ping 发送间隔（秒）。
            heartbeat_timeout: 无消息判僵死阈值（秒）。
            max_reconnect_attempts: 最大重连次数。
            reconnect_base: 重连指数退避基数（秒）。
            connect_timeout: 等待首连建立的超时（秒）。
            on_order_update: ``orders`` 频道回调（接收 ``Order``）。
            on_fill: ``fills`` 频道回调（接收 ``(Fill, reduce_only)``，B 阶段由
                ``set_fill_handler`` 覆盖；``reduce_only`` 来自 OKX raw fill 的
                ``reduceOnly``，B-INVARIANT-03）。
            on_position_update: ``positions`` 频道回调（接收 ``Position``）。

        Notes:
            A 阶段回调缺省为无操作；B/C 阶段由调用方（bootstrap）注入真实处理。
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

        # 自配置私有限频桶（与 rest_client 自配置各组一致），保证 subscribe 前桶已就绪。
        self._rate_limiter.configure(
            _PRIVATE_RATE_GROUP, _PRIVATE_RATE_CAPACITY, _PRIVATE_RATE_REFILL
        )

        self._state = WSConnectionState.DISCONNECTED
        self._ws: ClientWebSocketResponse | None = None
        # 频道 → (instType, instId)。重连必须**原样重放**订阅参数：OKX 的
        # orders/fills/positions 均要求显式 instType，丢掉会返 60018（M12.4.3 实证）。
        self._subscriptions: dict[str, tuple[str | None, str | None]] = {}

        self._on_order_update = on_order_update
        self._on_fill = on_fill
        self._on_position_update = on_position_update
        # ADR-024：成交事实由 orders 推送派生（fills 频道被账户属性门禁，不可依赖）。
        # 派生游标跨重连保留：重连期间继续成交的增量必须继续计入。
        self._fill_deriver = OrderFillDeriver()

        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._connected_event = asyncio.Event()
        self._connect_failed_event = asyncio.Event()
        # 登录 ack 门闩：login 成功/失败均由读循环 set，subscribe 前必须等待，
        # 避免未登录订阅私有频道被 OKX 拒绝（60011 Please log in）。
        self._login_event = asyncio.Event()
        self._login_reason: str | None = None
        # 最近一次服务端 error 事件原文（供订阅逐频道校验归因，见
        # subscribe_execution_events）。
        self._last_error: str | None = None
        self._read_task: asyncio.Task[None] | None = None
        self._connect_failure: OKXAdapterError | None = None
        self._lifecycle_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._last_recv = 0.0
        self._reconnect_attempts = 0

    # ------------------------------------------------------------------ #
    # 公共 API（C9 生命周期）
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
            self._connect_failure = None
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
        if self._connect_failure is not None:
            raise self._connect_failure
        raise OKXNetworkError("私有 WS 连接建立失败")

    async def authenticate(self) -> None:
        """私有频道登录（OKX-027）。

        无凭证（paper 模式未配置 key）时为空操作——私有频道需凭证方能登录。
        """
        await self._ensure_connected()
        if not self._config.has_credentials():
            return
        if self._login_event.is_set():
            if self._login_reason is not None:
                raise OKXAuthenticationError(f"私有 WS 登录失败: {self._login_reason}")
            return
        await self._authenticate_raw()

    async def subscribe(
        self,
        channel: str,
        *,
        inst_type: str | None = None,
        inst_id: Symbol | None = None,
    ) -> None:
        """订阅单个私有频道（``orders`` / ``fills`` / ``positions``）。

        Args:
            channel: 频道名。
            inst_type: 可选 ``instType``（如 ``SWAP``，positions 常用）。
            inst_id: 可选 ``instId`` 过滤。
        """
        await self._ensure_connected()
        await self._ensure_authenticated()
        await self._rate_limiter.acquire(_PRIVATE_RATE_GROUP)
        self._subscriptions[channel] = (
            inst_type,
            str(inst_id) if inst_id is not None else None,
        )
        await self._subscribe_raw(channel, inst_type=inst_type, inst_id=inst_id)

    async def subscribe_execution_events(
        self,
        *,
        inst_type: str = "SWAP",
        allow_degraded: bool = False,
    ) -> dict[str, str | None]:
        """一次性订阅默认执行事件私有频道（逐频道校验订阅结果）。

        默认订阅集为 ``orders`` + ``positions``（ADR-024 Decision 1）：成交事实改由
        ``orders`` 推送派生，``fills`` 频道不再订阅。

        OKX 的这两个频道**都要求显式 ``instType``**；缺省时服务端返回 ``60018
        Subscribe failed, wrong URL or channel/parameters``（M12.4.3 run #15/#16 实证）。

        订阅是异步协议：``subscribe`` 只负责发送，服务端的 ``event=error`` 经由读循环
        异步到达。仅在发送后即标记成功会掩盖真实失败（run #17 实证：fills 被拒后
        AC-3 仍判 PASS，错误延迟到 AC-4 才以 ENV ISSUE 形式暴露）。故此处逐频道
        发送 + 短暂等待，若期间收到 error 事件即归因到该频道。

        拒绝分两类，处置不同：
          - **账户属性拒绝**（``_CHANNEL_ACCESS_DENIED_CODES``）：如 Demo 账户
            ``feeTier=null`` 导致 ``fills`` 被 64003 拒绝。换报文无用，重试无用。
          - **报文/参数错误**（如 60018）：属我方缺陷，必须修，不得降级。

        Args:
            inst_type: 订阅的 ``instType``（默认 ``SWAP``）。
            allow_degraded: 为 ``True`` 时，账户属性拒绝**不抛错**，而是把该频道记入
                返回值的失败明细后继续订阅其余频道。生产路径必须保持默认 ``False``——
                缺 ``fills`` 会破坏 ADR-023 的成交事实来源，宁可启动失败也不可静默
                降级（资金安全优先）。

        Returns:
            频道 → 错误描述（成功为 ``None``）。``allow_degraded=False`` 时仅在全部
            成功的情况下正常返回。

        Raises:
            OKXChannelAccessDeniedError: 某频道因账户属性被拒且 ``allow_degraded``
                为 ``False``。
            OKXWebSocketError: 某频道因报文/参数错误被拒。
        """
        results: dict[str, str | None] = {}
        for channel in _EXECUTION_CHANNELS:
            self._last_error = None
            await self.subscribe(channel, inst_type=inst_type)
            await asyncio.sleep(_SUBSCRIBE_ACK_GRACE)
            error = self._take_last_error()
            if error is None:
                results[channel] = None
                continue
            # 被拒频道从订阅集合回滚：否则每次重连都会重放它、再被拒一次。
            self._subscriptions.pop(channel, None)
            code, _, _msg = error.partition(": ")
            if code in _CHANNEL_ACCESS_DENIED_CODES:
                if allow_degraded:
                    results[channel] = error
                    _log.warning(
                        "私有 WS 频道 %s 被账户属性拒绝（instType=%s）: %s",
                        channel,
                        inst_type,
                        error,
                    )
                    continue
                raise OKXChannelAccessDeniedError(
                    f"私有 WS 频道 {channel} 不具备访问权限（instType={inst_type}）: "
                    f"{error}",
                    channel=channel,
                    okx_code=code,
                )
            raise OKXWebSocketError(
                f"私有 WS 频道 {channel} 订阅失败（instType={inst_type}）: {error}",
                okx_code=code or None,
            )
        return results

    async def disconnect(self) -> None:
        """幂等关闭连接并停止所有任务（C9）。"""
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
            self._set_state(WSConnectionState.DISCONNECTED)

    # ------------------------------------------------------------------ #
    # 生命周期（单一 supervisor 任务）
    # ------------------------------------------------------------------ #
    async def _lifecycle(self) -> None:
        """连接生命周期主管：建立 → 读循环 → 断线重连（指数退避）。"""
        attempt = 0
        while not self._stop_event.is_set():
            reader: asyncio.Task[None] | None = None
            try:
                reader = await self._open_once()
            except (TimeoutError, OKXAdapterError, OSError) as exc:
                if self._stop_event.is_set():
                    break
                _log.warning("私有 WS 连接失败（第 %d 次）: %s", attempt + 1, exc)
                if isinstance(exc, (OKXAuthenticationError, OKXSignatureError)):
                    # 认证/签名失败不可重试（OKX-156）：重连只会放大风险，
                    # 且会掩盖真实凭证问题（M12.4.3）。
                    _log.error("私有 WS 认证失败，停止重连: %s", exc)
                    self._connect_failure = exc
                    self._connect_failed_event.set()
                    self._set_state(WSConnectionState.DISCONNECTED)
                    break
            if self._stop_event.is_set():
                break
            if reader is not None:
                try:
                    await reader
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - 读循环异常已记录
                    if not self._stop_event.is_set():
                        _log.warning("私有 WS 读循环异常: %s", exc)
            await self._close_current()
            if self._stop_event.is_set():
                break
            attempt += 1
            if attempt >= self._max_reconnect_attempts:
                _log.error("私有 WS 重连次数超限（%d），放弃", self._max_reconnect_attempts)
                self._connect_failed_event.set()
                self._set_state(WSConnectionState.DISCONNECTED)
                break
            backoff = min(_RECONNECT_CAP, self._reconnect_base * (2 ** (attempt - 1)))
            _log.info("私有 WS 重连退避 %.1fs", backoff)
            try:
                await asyncio.sleep(backoff)
            except asyncio.CancelledError:
                break
        self._set_state(WSConnectionState.DISCONNECTED)

    async def _open_once(self) -> asyncio.Task[None]:
        """建立单次连接、登录、恢复订阅，并启动读循环与心跳任务。

        Returns:
            读循环任务，由 ``_lifecycle`` 持有并 await。读循环必须先于 login 启动：
            login ack 由读循环分发，先等 ack 再启动读循环会死锁。
        """
        self._set_state(WSConnectionState.CONNECTING)
        try:
            ws = await self._session.ws_connect(
                self._config.ws_private_url, autoping=False
            )
        except (TimeoutError, OSError) as exc:
            self._set_state(WSConnectionState.DISCONNECTED)
            raise OKXNetworkError(
                f"私有 WS 连接失败: {self._config.ws_private_url}"
            ) from exc
        self._ws = ws
        self._last_recv = time.monotonic()
        # 每次连接重置登录门闩（重连必须重新登录）。
        self._login_event.clear()
        self._login_reason = None
        self._read_task = asyncio.create_task(self._read_loop())
        try:
            if self._config.has_credentials():
                await self._authenticate_raw()
            # CONNECTED 门闩在 login ack 之后才置位：connect() 不会在认证完成前返回。
            self._set_state(WSConnectionState.CONNECTED)
            # 恢复既有订阅（重连场景；此时 login ack 已确认）。
            await self._restore_subscriptions()
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
            if self._subscriptions:
                self._set_state(WSConnectionState.SUBSCRIBED)
        except Exception:
            self._read_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._read_task
            self._read_task = None
            raise
        return self._read_task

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
                    _log.warning("私有 WS 单条消息处理异常（已跳过）: %s", exc)
        if not self._stop_event.is_set():
            raise ConnectionError("私有 WS 连接被对端关闭")

    async def _close_current(self) -> None:
        """关闭当前连接与读/心跳任务（不重置 stop_event）。"""
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None
        reader = self._read_task
        if reader is not None and not reader.done():
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reader
        self._read_task = None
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
                    # 发送 ``{"op":"ping"}`` 会被拒：60012 Illegal request（M12.4.3 实证）。
                    await self._send_text("ping")
            if (
                self._heartbeat_timeout > 0
                and time.monotonic() - self._last_recv > self._heartbeat_timeout
            ):
                _log.warning("私有 WS 心跳超时，判定僵死")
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
            raise OKXWebSocketError(f"私有 WS 协议错误: {exc}")
        elif msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED):
            if not self._stop_event.is_set():
                raise ConnectionError("私有 WS 连接被对端关闭")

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
            raise OKXWebSocketError(f"私有 WS 消息非 JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise OKXWebSocketError("私有 WS 消息非对象")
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
        _log.debug("私有 WS 未识别消息: %s", payload)

    def _handle_event(self, payload: dict[str, Any]) -> None:
        event = payload.get("event")
        code = payload.get("code")
        if event == "error":
            # 记录原始错误：订阅校验需要在不中断连接的前提下读到它（60018/60001 等）。
            self._last_error = f"{code}: {payload.get('msg', '')}"
            raise OKXWebSocketError(
                f"私有 WS 事件错误 {code}: {payload.get('msg', '')}"
            )
        if event == "login":
            # login ack 必须在读循环内消费：成功/失败都唤醒等待者，由调用方抛错，
            # 避免读循环把认证异常吞成 warning 后继续发出未登录订阅（60011）。
            if code != "0":
                self._login_reason = f"{code}: {payload.get('msg', '')}"
            else:
                self._login_reason = None
            self._login_event.set()
            return
        _log.debug("私有 WS 事件 %s code=%s", event, code)

    def _handle_data(self, payload: dict[str, Any]) -> None:
        """分发私有频道数据到注入式回调。

        - ``orders``    → ``okx_order_to_domain`` → ``on_order_update``，
          随后按 ADR-024 由同一行派生成交 → ``on_fill(Fill, reduce_only)``
        - ``fills``     → ``okx_ws_fill_to_domain`` → ``on_fill``
          （**默认不订阅**，见 `_EXECUTION_CHANNELS`；INV-FILL-05 禁止与派生同开）
        - ``positions`` → ``okx_position_to_domain`` → ``on_position_update``
        """
        arg = payload.get("arg", {})
        channel = arg.get("channel", "") if isinstance(arg, dict) else ""
        rows = payload.get("data", [])
        if channel == "orders":
            for row in rows:
                self._on_order_update(okx_order_to_domain(row))
                # ADR-024：成交由 orders 推送派生（accFillSz 单调差分）。
                # 逐行派生保持「订单更新 → 该订单的成交」配对顺序。
                for fill, reduce_only in self._fill_deriver.derive([row]):
                    self._on_fill(fill, reduce_only)
        elif channel == "fills":
            for row in rows:
                fill = okx_ws_fill_to_domain(row)
                # B-INVARIANT-03：reduceOnly 自原始 row 提取，不得丢弃（D-01 不消费 clOrdId）。
                reduce_only = _parse_reduce_only(row.get("reduceOnly"))
                self._on_fill(fill, reduce_only)
        elif channel == "positions":
            for row in rows:
                self._on_position_update(okx_position_to_domain(row))
        else:
            _log.debug("私有 WS 未识别频道: %s", channel)

    def set_fill_handler(self, cb: Callable[[Fill, bool], None]) -> None:
        """注入填充处理器（M12.3.2-B / ADR-023 Decision 5，B-3 / B-INVARIANT-08）。

        单一 fill handler + 生命周期：由应用/入口层注入，``private_ws`` 不直接引用
        ``TradingEngine``（保持 adapter → application 单向）。须在 ``connect()`` 之前
        注入，避免启动窗口内收到 fill 但 handler 未安装导致丢事件（B-4）。

        Args:
            cb: 接收 ``(Fill, reduce_only)`` 的同步回调。
        """
        self._on_fill = cb

    def set_position_handler(self, cb: Callable[[Position], None]) -> None:
        """注入持仓快照处理器（M12.3.2-C / ADR-023 Decision 5/6，C-3 / C-INVARIANT-08）。

        单一 position handler + 生命周期：由应用/入口层注入，``private_ws`` 不直接引用
        ``TradingEngine``（保持 adapter → application 单向，C-INVARIANT-07）。须在
        ``connect()`` 之前注入，避免启动窗口内收到 positions 快照但 handler 未安装
        导致丢事件（C-4）。与 ``set_fill_handler`` 对称。

        Args:
            cb: 接收 ``Position`` 的同步回调。
        """
        self._on_position_update = cb

    # ------------------------------------------------------------------ #
    # 发送 / 订阅原语
    # ------------------------------------------------------------------ #
    async def _send(self, obj: dict[str, Any]) -> None:
        ws = self._ws
        if ws is None or ws.closed:
            raise OKXWebSocketStateError("私有 WS 未连接，无法发送")
        # 紧凑分隔符对齐 OKX 官方示例（``{"op":"subscribe","args":[...]}``），
        # 避免服务端做字符串级校验时因空白拒绝。
        await ws.send_str(json.dumps(obj, separators=(",", ":")))

    async def _send_text(self, text: str) -> None:
        """发送纯文本帧（OKX 心跳 ``ping`` / ``pong`` 专用）。"""
        ws = self._ws
        if ws is None or ws.closed:
            raise OKXWebSocketStateError("私有 WS 未连接，无法发送")
        await ws.send_str(text)

    async def _ensure_authenticated(self) -> None:
        """私有频道订阅前确认 login ack（无凭证时为空操作）。

        Raises:
            OKXAuthenticationError: ack 超时或 login 失败。
        """
        if not self._config.has_credentials():
            return
        try:
            await asyncio.wait_for(self._login_event.wait(), timeout=_LOGIN_ACK_TIMEOUT)
        except TimeoutError as exc:
            raise OKXAuthenticationError("私有 WS 登录 ack 超时") from exc
        if self._login_reason is not None:
            raise OKXAuthenticationError(f"私有 WS 登录失败: {self._login_reason}")

    async def _authenticate_raw(self) -> None:
        timestamp = str(int(time.time()))
        params = self._signer.sign_login(timestamp)
        await self._send({"op": "login", "args": [params]})
        await self._ensure_authenticated()

    def _take_last_error(self) -> str | None:
        """取出并清空最近一次事件错误（订阅校验用）。

        独立成方法而非直接读 ``self._last_error``：在 ``self._last_error = None``
        之后直接读取会被静态检查窄化为 ``None``，导致后续分支被判不可达。
        """
        error = self._last_error
        self._last_error = None
        return error

    async def _restore_subscriptions(self) -> None:
        """重放既有订阅（重连场景）。

        必须原样重放 ``instType`` / ``instId``：OKX 的 ``orders`` / ``fills`` /
        ``positions`` 缺 ``instType`` 即返 ``60018``（M12.4.3 实证）。此前只重放频道名，
        导致任何一次断线重连都会让三个频道订阅全部失败。
        """
        for channel, (inst_type, inst_id) in list(self._subscriptions.items()):
            await self._subscribe_raw(
                channel,
                inst_type=inst_type,
                inst_id=Symbol(inst_id) if inst_id is not None else None,
            )

    async def _subscribe_raw(
        self,
        channel: str,
        *,
        inst_type: str | None = None,
        inst_id: Symbol | None = None,
    ) -> None:
        arg: dict[str, str] = {"channel": channel}
        if inst_type is not None:
            arg["instType"] = inst_type
        if inst_id is not None:
            arg["instId"] = str(inst_id)
        await self._send({"op": "subscribe", "args": [arg]})

    # ------------------------------------------------------------------ #
    # 状态 / 等待辅助
    # ------------------------------------------------------------------ #
    def _set_state(self, new: WSConnectionState) -> None:
        old = self._state
        if old == new:
            return
        self._state = new
        _log.debug("私有 WS 状态: %s -> %s", old.value, new.value)
        if new in (
            WSConnectionState.CONNECTED,
            WSConnectionState.SUBSCRIBED,
        ):
            self._connected_event.set()

    async def _ensure_connected(self) -> None:
        if self._state in (
            WSConnectionState.CONNECTED,
            WSConnectionState.SUBSCRIBED,
            WSConnectionState.RECONNECTING,
        ):
            return
        if self._state == WSConnectionState.CONNECTING:
            await self._wait_state(
                lambda s: s
                in (
                    WSConnectionState.CONNECTED,
                    WSConnectionState.SUBSCRIBED,
                    WSConnectionState.DISCONNECTED,
                ),
                timeout=self._connect_timeout,
            )
            if self.state in (
                WSConnectionState.CONNECTED,
                WSConnectionState.SUBSCRIBED,
            ):
                return
        raise OKXWebSocketStateError("私有 WS 未连接（需先 connect）")

    async def _wait_state(
        self, predicate: Any, timeout: float
    ) -> None:
        deadline = time.monotonic() + timeout
        while not predicate(self._state):
            if time.monotonic() >= deadline:
                raise OKXWebSocketStateError(
                    f"私有 WS 状态等待超时（当前 {self._state.value}）"
                )
            await asyncio.sleep(0.01)
