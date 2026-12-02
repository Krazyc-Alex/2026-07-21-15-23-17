"""OKX V5 REST 适配器（M5 Step 3）。

依据 ARCH-040/045（订单/账户端口定义）、OKX-024（签名）、OKX-029（时间同步）、
OKX-045~047（限频）、OKX-151/156（重试策略）、C7（Adapter 异常边界）、C8（Result 错误类型）、
TDS-049/OKX-109（下单串行化）、CODE-068（超时）。

设计要点：
- ``OKXRestClient`` 同时实现 ``OrderPort`` 与 ``AccountPort``；**不实现** ``MarketDataPort``
  （C9/B15），历史/快照数据通过 ``fetch_historical_candles`` / ``get_orderbook`` 助手方法暴露，
  供后续 ``OKXMarketDataAdapter`` 委托调用。
- 单一交易标的（XRP-USDT-SWAP 永续），适配器以 ``instrument_id`` 构造（instrument-scoped），
  干净解析 OKX trade/account 端点必需的 ``instId``，无需修改端口签名（端口仅传 ``client_order_id`` /
  ``exchange_order_id``）。
- 所有交易所错误经 ``Result[T, AdapterError]`` 向应用层传递（C8）；``AccountPort`` 裸返回方法在
  交易所失败时抛 ``OKXAdapterError``（遵循冻结端口契约，不擅改签名）。
- ``_request_json`` 统一封装：限频获取 → 签名 → 超时 → 指数退避重试（≤3，仅可重试错误重试）→
  HTTP 状态/业务码分类（``error_codes.classify``）→ 成功返回 OKX 信封。
- ``asyncio.Lock`` 串行化下单/撤单，避免并发订单竞态（OKX-109 / TDS-049）。
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import aiohttp

from xpr.adapters.okx.dto import (
    okx_balance_to_domain,
    okx_candle_to_domain,
    okx_order_to_domain,
    okx_orderbook_to_domain,
    okx_position_to_domain,
    okx_state_to_status,
    okx_tick_to_domain,
)
from xpr.adapters.okx.error_codes import classify
from xpr.adapters.okx.errors import (
    OKXAdapterError,
    OKXInvalidResponseError,
    OKXNetworkError,
    OKXOrderNotFoundError,
    OKXRateLimitError,
    OKXServerError,
    OKXUnknownError,
)
from xpr.adapters.okx.rate_limiter import TokenBucketRateLimiter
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
    MarginMode,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
)
from xpr.domain.shared.result import Failure, Result, Success
from xpr.domain.shared.types import ExchangeOrderId, Quantity, Symbol, Timestamp
from xpr.infrastructure.logging import get_logger
from xpr.ports.account_port import AccountPort
from xpr.ports.errors import AdapterError
from xpr.ports.order_port import OrderPort

_logger = get_logger(__name__)

# 重试参数（OKX-151/156：指数退避，最多 3 次）。
_MAX_RETRIES = 3
_BASE_BACKOFF = 0.1
_MAX_BACKOFF = 1.0

# OrderType → OKX ordType（OKX 以 ordType 直接编码 IOC/FOK/POST_ONLY；time_in_force 与之冗余，
# 本系统由 OrderType 单一决定，遵循单一职责）。
_ORD_TYPE_TO_OKX: dict[OrderType, str] = {
    OrderType.LIMIT: "limit",
    OrderType.MARKET: "market",
    OrderType.POST_ONLY: "post_only",
    OrderType.FOK: "fok",
    OrderType.IOC: "ioc",
}

# 端点组 → 限频桶配置（OKX-040~044，容量/填充为保守默认，可按生产调优）。
_RATE_LIMIT_GROUPS: dict[str, tuple[int, float]] = {
    "trade": (20, 10.0),
    "account": (20, 10.0),
    "positions": (20, 10.0),
    "market": (20, 10.0),
}


def _errno(exc: Exception) -> str | None:
    """从异常中提取 errno（用于日志与对账）。"""
    errno = getattr(exc, "errno", None)
    return str(errno) if errno is not None else None


def _build_order_from_request(request: OrderRequest, exchange_order_id: str) -> Order:
    """从下单请求构造 SUBMITTED 状态订单（place_order 成功响应不含完整订单字段）。"""
    return Order(
        client_order_id=request.client_order_id or ClientOrderId(str(uuid.uuid4())),
        symbol=request.symbol,
        side=request.side,
        order_type=request.order_type,
        size=request.size,
        price=request.price,
        status=OrderStatus.SUBMITTED,
        exchange_order_id=ExchangeOrderId(exchange_order_id),
        leverage=request.leverage,
        reduce_only=request.reduce_only,
        created_at=Timestamp(int(time.time() * 1000)),
        updated_at=Timestamp(int(time.time() * 1000)),
    )


class OKXRestClient(OrderPort, AccountPort):
    """OKX V5 REST 适配器，实现订单与账户端口（M5 Step 3）。

    不直接实现 ``MarketDataPort``（C9/B15）。
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        signer: OKXSigner,
        time_sync: TimeSync,
        rate_limiter: TokenBucketRateLimiter,
        *,
        base_url: str = "https://www.okx.com",
        instrument_id: Symbol | None = None,
        quote_currency: str = "USDT",
        margin_mode: MarginMode = MarginMode.CROSS,
        max_retries: int = _MAX_RETRIES,
        timeout_seconds: float = 10.0,
    ) -> None:
        """初始化 OKX REST 适配器。

        Args:
            session: aiohttp 客户端会话（生产注入真实会话，测试注入 TestServer 会话）。
            signer: OKX 签名器（接收 SecretProvider，不持明文，C10）。
            time_sync: OKX 时间同步器（纯逻辑，offset 由 ``sync_time`` 校准）。
            rate_limiter: 按端点组令牌桶限频器。
            base_url: OKX REST 基址（默认生产环境）。
            instrument_id: 本适配器服务的交易标的（单一标的，instrument-scoped）。
            quote_currency: 余额计价币种（默认 USDT）。
            margin_mode: 保证金模式（默认全仓）。
            max_retries: 可重试错误最大重试次数（OKX-151）。
            timeout_seconds: 单次请求超时（秒，CODE-068）。
        """
        self._session = session
        self._signer = signer
        self._time_sync = time_sync
        self._rate_limiter = rate_limiter
        self._base_url = base_url.rstrip("/")
        self._instrument_id = instrument_id or Symbol("XRP-USDT-SWAP")
        self._quote_currency = quote_currency
        self._margin_mode = margin_mode
        self._max_retries = max_retries
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)
        self._order_lock = asyncio.Lock()

        for group, (capacity, refill) in _RATE_LIMIT_GROUPS.items():
            self._rate_limiter.configure(group, capacity, refill)

    # === 内部请求核心 ===

    @staticmethod
    def _fail(error: AdapterError, reason: str) -> Failure[AdapterError]:
        """构造 ``Failure[AdapterError]``（显式标注 E，满足 Result 不变性，C8）。"""
        return Failure[AdapterError](error, reason)

    def _backoff(self, attempt: int) -> float:
        """指数退避秒数（OKX-156）。"""
        return float(min(_MAX_BACKOFF, _BASE_BACKOFF * (2**attempt)))

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, str] | None = None,
        endpoint_group: str,
    ) -> Result[dict[str, Any], AdapterError]:
        """发送签名请求并返回 OKX 信封，统一处理限频/超时/重试/错误分类。

        Args:
            method: HTTP 方法（GET/POST/DELETE）。
            path: 请求路径（如 ``/api/v5/trade/order``）。
            params: 查询参数（GET）。
            json_body: 请求体（POST，字典将序列化为紧凑 JSON）。
            endpoint_group: 限频端点组（trade/account/positions/market）。

        Returns:
            成功返回 OKX 响应信封（含 ``code`` / ``data`` / ``msg``）；失败返回
            ``Failure[AdapterError]``。
        """
        await self._rate_limiter.acquire(endpoint_group)

        request_path = path
        if params:
            request_path += "?" + urlencode(params)
        body = (
            json.dumps(json_body, separators=(",", ":"), ensure_ascii=False)
            if json_body is not None
            else ""
        )
        timestamp = self._time_sync.now_iso()
        headers = self._signer.sign_rest(timestamp, method, request_path, body)
        # OKX V5 要求 JSON 请求体显式声明 Content-Type: application/json；
        # aiohttp 的 data=<str> 默认发送 application/x-www-form-urlencoded，
        # 会被 OKX 以 50006 Invalid Content-Type 拒绝（M12.4.3 真实 Demo 实证）。
        if body:
            headers = {**headers, "Content-Type": "application/json"}
        url = f"{self._base_url}{request_path}"

        last_error: AdapterError = OKXUnknownError("OKX 请求未执行")
        for attempt in range(self._max_retries + 1):
            try:
                async with self._session.request(
                    method, url, headers=headers, data=body or None, timeout=self._timeout
                ) as resp:
                    status = resp.status
                    raw_text = await resp.text()
            except (TimeoutError, aiohttp.ClientError, OSError) as exc:
                last_error = OKXNetworkError(
                    f"OKX 网络请求失败: {method} {path}", okx_code=_errno(exc)
                )
                if attempt < self._max_retries and last_error.retryable:
                    await asyncio.sleep(self._backoff(attempt))
                    continue
                return self._fail(last_error, str(exc))

            if status == 429 or 500 <= status < 600:
                error_cls = OKXRateLimitError if status == 429 else OKXServerError
                last_error = error_cls(f"OKX HTTP {status}", okx_code=str(status))
                if attempt < self._max_retries and last_error.retryable:
                    await asyncio.sleep(self._backoff(attempt))
                    continue
                return self._fail(last_error, f"HTTP {status}")

            if status < 200 or status >= 300:
                # OKX 在部分 4xx 响应（如下单参数/权限错误）中仍返回标准信封
                # (code/msg/data)。此前直接丢弃 body，导致调用方只能看到裸
                # "HTTP 400"，真实错误码与原因不可观测（M12.4.3 实证）。
                # 此处解析信封：业务码优先用于分类，msg 原样保留在 reason 中；
                # 非 JSON body 则截断原文，避免日志膨胀。
                parsed_code: str | None = None
                parsed_msg = ""
                try:
                    err_payload = json.loads(raw_text) if raw_text else {}
                except json.JSONDecodeError:
                    err_payload = {}
                if isinstance(err_payload, dict):
                    raw_code = err_payload.get("code")
                    if raw_code is not None and str(raw_code) != "0":
                        parsed_code = str(raw_code)
                    raw_msg = err_payload.get("msg")
                    if raw_msg:
                        parsed_msg = str(raw_msg)
                detail = parsed_msg or raw_text[:500]
                if parsed_code is not None:
                    okx_code = parsed_code
                    err_cls = classify(okx_code) or OKXInvalidResponseError
                else:
                    okx_code = str(status)
                    err_cls = OKXInvalidResponseError
                last_error = err_cls(
                    f"OKX HTTP {status}: {method} {path} "
                    f"(code={okx_code}, msg={detail})",
                    okx_code=okx_code,
                )
                return self._fail(
                    last_error, f"HTTP {status} code={okx_code} msg={detail}"
                )

            try:
                payload: dict[str, Any] = json.loads(raw_text) if raw_text else {}
            except json.JSONDecodeError as exc:
                return self._fail(
                    OKXInvalidResponseError("OKX 响应非合法 JSON", okx_code=str(status)),
                    str(exc),
                )

            code = str(payload.get("code", ""))
            if code != "0":
                err_msg = str(payload.get("msg", "") or "")
                # OKX 顶层 code=1（All operations failed）时，逐项真实原因在
                # data[].sCode/sMsg；此前被丢弃，无法区分余额/权限/参数
                # （M12.4.3 真实 Demo 实证）。此处保留到 reason 供分类。
                data_details: list[str] = []
                raw_data = payload.get("data")
                if isinstance(raw_data, list):
                    for item in raw_data:
                        if not isinstance(item, dict):
                            continue
                        s_code = item.get("sCode") or item.get("errorCode")
                        s_msg = item.get("sMsg") or item.get("errorMessage")
                        if s_code is not None or s_msg:
                            data_details.append(f"sCode={s_code} sMsg={s_msg}")
                detail = err_msg
                if data_details:
                    joined = "; ".join(data_details)
                    detail = f"{detail} | {joined}" if detail else joined
                elif raw_text and raw_text.strip() not in ("", "{}"):
                    # 兜底：data 无逐项错误码时附原始 body 片段，避免再次盲诊。
                    raw_snippet = raw_text[:500]
                    if raw_snippet not in detail:
                        detail = (
                            f"{detail} | raw={raw_snippet}"
                            if detail
                            else f"raw={raw_snippet}"
                        )
                err_cls = classify(code) or OKXUnknownError
                last_error = err_cls(f"OKX 业务错误 {code}: {detail}", okx_code=code)
                if attempt < self._max_retries and last_error.retryable:
                    await asyncio.sleep(self._backoff(attempt))
                    continue
                return self._fail(last_error, detail or f"OKX 业务错误 {code}")

            return Success(payload)

        return self._fail(last_error, "OKX 请求重试耗尽")

    # === OrderPort 实现（C8：Result[T, AdapterError]） ===

    async def place_order(self, request: OrderRequest) -> Result[Order, AdapterError]:
        async with self._order_lock:
            body: dict[str, str] = {
                "instId": request.symbol,
                "tdMode": request.td_mode.value,
                "side": request.side.value,
                "posSide": request.position_side.value,
                "ordType": _ORD_TYPE_TO_OKX[request.order_type],
                "sz": str(request.size),
            }
            if request.price is not None:
                body["px"] = str(request.price)
            cl_oid = request.client_order_id or ClientOrderId(str(uuid.uuid4()))
            body["clOrdId"] = cl_oid
            if request.reduce_only:
                body["reduceOnly"] = "true"

            result = await self._request_json(
                "POST", "/api/v5/trade/order", json_body=body, endpoint_group="trade"
            )
            if isinstance(result, Failure):
                return self._fail(result.error, result.reason)

            data_list = result.value.get("data") or []
            if not data_list:
                return self._fail(
                    OKXInvalidResponseError("OKX 下单响应缺少 data"), "empty data"
                )
            item = data_list[0]
            s_code = item.get("sCode")
            if s_code is not None and s_code != "0":
                err_cls = classify(s_code) or OKXUnknownError
                return self._fail(
                    err_cls(
                        f"OKX 下单失败 {s_code}: {item.get('sMsg', '')}", okx_code=s_code
                    ),
                    item.get("sMsg", "") or "place order failed",
                )
            return Success(_build_order_from_request(request, item.get("ordId", "")))

    async def cancel_order(
        self, client_order_id: ClientOrderId
    ) -> Result[Order, AdapterError]:
        async with self._order_lock:
            body = {"instId": self._instrument_id, "clOrdId": client_order_id}
            result = await self._request_json(
                "POST",
                "/api/v5/trade/cancel-order",
                json_body=body,
                endpoint_group="trade",
            )
            if isinstance(result, Failure):
                return self._fail(result.error, result.reason)

            data_list = result.value.get("data") or []
            item = data_list[0] if data_list else {}
            s_code = item.get("sCode")
            if s_code is not None and s_code != "0":
                err_cls = classify(s_code) or OKXUnknownError
                return self._fail(
                    err_cls(
                        f"OKX 撤单失败 {s_code}: {item.get('sMsg', '')}", okx_code=s_code
                    ),
                    item.get("sMsg", "") or "cancel failed",
                )

            ord_id = item.get("ordId")
            if ord_id:
                try:
                    full = await self.get_order(ExchangeOrderId(ord_id))
                except OKXAdapterError:
                    full = None
                if full is not None:
                    full.status = OrderStatus.CANCELLED
                    return Success(full)

            order = Order(
                client_order_id=client_order_id,
                symbol=self._instrument_id,
                side=OrderSide.BUY,
                order_type=OrderType.LIMIT,
                size=Quantity(Decimal("0")),
                price=None,
                status=OrderStatus.CANCELLED,
                exchange_order_id=ExchangeOrderId(ord_id or ""),
            )
            return Success(order)

    async def get_order_status(
        self, client_order_id: ClientOrderId
    ) -> Result[OrderStatus, AdapterError]:
        params = {"instId": self._instrument_id, "clOrdId": client_order_id}
        result = await self._request_json(
            "GET", "/api/v5/trade/order", params=params, endpoint_group="trade"
        )
        if isinstance(result, Failure):
            return self._fail(result.error, result.reason)
        data_list = result.value.get("data") or []
        if not data_list:
            return self._fail(
                OKXOrderNotFoundError(f"OKX 查询订单不存在: {client_order_id}"),
                "order not found",
            )
        return Success(okx_state_to_status(data_list[0]["state"]))

    async def get_order(self, exchange_order_id: ExchangeOrderId) -> Order | None:
        params = {"instId": self._instrument_id, "ordId": exchange_order_id}
        result = await self._request_json(
            "GET", "/api/v5/trade/order", params=params, endpoint_group="trade"
        )
        if isinstance(result, Failure):
            raise result.error
        data_list = result.value.get("data") or []
        if not data_list:
            return None
        return okx_order_to_domain(data_list[0])

    async def get_active_orders(self, symbol: Symbol) -> list[Order]:
        params = {"instType": "SWAP", "instId": symbol}
        result = await self._request_json(
            "GET", "/api/v5/trade/orders-pending", params=params, endpoint_group="trade"
        )
        if isinstance(result, Failure):
            raise result.error
        return [okx_order_to_domain(item) for item in result.value.get("data") or []]

    # === AccountPort 实现（裸返回，失败抛 OKXAdapterError） ===

    async def get_balance(self) -> Balance:
        result = await self._request_json(
            "GET", "/api/v5/account/balance", endpoint_group="account"
        )
        if isinstance(result, Failure):
            raise result.error
        data_list = result.value.get("data") or []
        if not data_list:
            raise OKXInvalidResponseError("OKX 余额响应缺少 data")
        details = data_list[0].get("details") or []
        for detail in details:
            if detail.get("ccy") == self._quote_currency:
                return okx_balance_to_domain(detail)
        raise OKXInvalidResponseError(f"未找到 {self._quote_currency} 余额明细")

    async def get_position(self, symbol: Symbol) -> Position | None:
        params = {"instType": "SWAP", "instId": symbol}
        result = await self._request_json(
            "GET", "/api/v5/account/positions", params=params, endpoint_group="positions"
        )
        if isinstance(result, Failure):
            raise result.error
        data_list = result.value.get("data") or []
        if not data_list:
            return None
        return okx_position_to_domain(data_list[0])

    async def get_all_positions(self) -> list[Position]:
        params = {"instType": "SWAP"}
        result = await self._request_json(
            "GET", "/api/v5/account/positions", params=params, endpoint_group="positions"
        )
        if isinstance(result, Failure):
            raise result.error
        return [okx_position_to_domain(item) for item in result.value.get("data") or []]

    async def get_account_summary(self) -> AccountSummary:
        balance = await self.get_balance()
        positions = await self.get_all_positions()
        total_upl = sum((p.unrealized_pnl for p in positions), Decimal("0"))
        total_margin = sum((p.margin for p in positions), Decimal("0"))
        return AccountSummary(
            balance=balance,
            positions=positions,
            total_unrealized_pnl=total_upl,
            total_margin_used=total_margin,
            timestamp=balance.timestamp,
        )

    async def set_leverage(self, symbol: Symbol, leverage: int) -> None:
        body = {
            "instId": symbol,
            "lever": str(leverage),
            "mgnMode": self._margin_mode.value,
        }
        result = await self._request_json(
            "POST", "/api/v5/account/set-leverage", json_body=body, endpoint_group="account"
        )
        if isinstance(result, Failure):
            raise result.error

    # === 时间校准 + 行情助手方法（供 OKXMarketDataAdapter 委托，Step 4） ===

    async def sync_time(self) -> None:
        """校准本地与 OKX 服务器时钟偏差（OKX-029）。

        Raises:
            OKXAdapterError: 服务器时间请求失败。
        """
        result = await self._request_json(
            "GET", "/api/v5/public/time", endpoint_group="market"
        )
        if isinstance(result, Failure):
            raise result.error
        data_list = result.value.get("data") or []
        if not data_list:
            raise OKXInvalidResponseError("OKX 服务器时间响应缺少 data")
        server_ts_ms = int(data_list[0]["ts"])
        self._time_sync.update_from_server_ts(server_ts_ms)
        if self._time_sync.exceeds_max_offset():
            _logger.warning(
                "okx 时钟偏差超出阈值",
                offset_ms=self._time_sync.offset_ms,
            )

    async def fetch_historical_candles(
        self, inst_id: str, interval: CandleInterval, limit: int = 100
    ) -> list[Candle]:
        """拉取历史 K 线（助手方法，供 MarketDataAdapter 委托）。

        Args:
            inst_id: 交易对。
            interval: K 线周期。
            limit: 返回根数。

        Returns:
            已闭合 K 线列表（``confirm=0`` 由 DTO 返回 ``None`` 并过滤，AC10-ADD）。

        Raises:
            OKXAdapterError: 请求失败。
        """
        params = {"instId": inst_id, "bar": interval.value, "limit": str(limit)}
        result = await self._request_json(
            "GET", "/api/v5/market/candles", params=params, endpoint_group="market"
        )
        if isinstance(result, Failure):
            raise result.error
        channel = f"candle{interval.value}"
        candles: list[Candle] = []
        for row in result.value.get("data") or []:
            candle = okx_candle_to_domain(inst_id, channel, row)
            if candle is not None:
                candles.append(candle)
        return candles

    async def get_orderbook(self, inst_id: str, size: int = 10) -> OrderBook:
        """拉取订单簿快照（助手方法，供 MarketDataAdapter 委托）。

        Args:
            inst_id: 交易对。
            size: 档位数。

        Returns:
            订单簿值对象。

        Raises:
            OKXAdapterError: 请求失败或响应非法。
        """
        params = {"instId": inst_id, "sz": str(size)}
        result = await self._request_json(
            "GET", "/api/v5/market/books", params=params, endpoint_group="market"
        )
        if isinstance(result, Failure):
            raise result.error
        data_list = result.value.get("data") or []
        if not data_list:
            raise OKXInvalidResponseError("OKX 订单簿响应缺少 data")
        book = data_list[0]
        return okx_orderbook_to_domain(
            inst_id, book.get("bids") or [], book.get("asks") or [], book.get("ts")
        )

    async def get_ticker(self, inst_id: str) -> Tick:
        """拉取最新成交快照（助手方法，供 MarketDataAdapter.get_latest_tick 委托）。

        Args:
            inst_id: 交易对。

        Returns:
            最新成交价快照值对象。

        Raises:
            OKXAdapterError: 请求失败或响应非法（缺数据 / 字段非法）。
        """
        params = {"instId": inst_id}
        result = await self._request_json(
            "GET", "/api/v5/market/tickers", params=params, endpoint_group="market"
        )
        if isinstance(result, Failure):
            raise result.error
        data_list = result.value.get("data") or []
        if not data_list:
            raise OKXInvalidResponseError("OKX 行情快照响应缺少 data")
        return okx_tick_to_domain(inst_id, data_list[0])
