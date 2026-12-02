"""OKX 适配器工厂（M5 Step 5）。

依据 ARCH-064（入口层/组合根负责装配具体实现）、ARCH-066（运行模式 → 端口实现映射）、
C9（WebSocket 生命周期由 bootstrap 统一关闭）。

设计要点：
- ``build_okx_adapters`` 是 OKX 三端口的**组合根**：创建共享 ``aiohttp.ClientSession``、
  ``OKXSigner``、``TokenBucketRateLimiter``、``TimeSync``，构造 ``OKXRestClient``（实现
  ``OrderPort`` + ``AccountPort``）、``OKXWebSocketClient``、``OKXMarketDataAdapter``
  （实现 ``MarketDataPort``），并组合它们。
- 返回 ``OKXAdapters`` 数据类，在冻结 M5 计划 ``tuple[OrderPort, MarketDataPort, AccountPort]``
  三个端口之上，**额外暴露 ``ws`` 与 ``session`` 句柄**——这是 C9 优雅关闭所必需的
  （``bootstrap.shutdown`` 需 ``ws.disconnect()`` 并关闭共享 session），属最小、必要的扩展。
- 运行模式 → OKX ``simulated`` 标志：``LIVE`` → 0（实盘），其余（``PAPER`` / ``BACKTEST``）
  → 1（模拟盘）。使用 ``model_copy`` 派生配置，**不污染**调用方传入的 ``OKXConfig``；
  ``simulated`` 同时注入 ``OKXSigner``，使模拟盘请求携带 ``x-simulated-trading: 1`` 头
  （ADR-022 P0-2，M12.3.1 打通此前 dead end）。
- 工厂本身不导入 DI 容器（保持可单测、无副作用）；容器注册由 ``ApplicationBootstrap`` 完成。
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import aiohttp

from xpr.adapters.okx.market_data import OKXMarketDataAdapter
from xpr.adapters.okx.private_ws import OKXPrivateWebSocketClient
from xpr.adapters.okx.rate_limiter import TokenBucketRateLimiter
from xpr.adapters.okx.rest_client import OKXRestClient
from xpr.adapters.okx.signer import OKXSigner
from xpr.adapters.okx.time_sync import TimeSync
from xpr.adapters.okx.ws_client import OKXWebSocketClient
from xpr.domain.shared.environment import RuntimeMode
from xpr.domain.shared.types import Symbol
from xpr.infrastructure.config.schema import OKXConfig
from xpr.infrastructure.config.secrets import SecretProvider
from xpr.ports.account_port import AccountPort
from xpr.ports.market_data_port import MarketDataPort
from xpr.ports.order_port import OrderPort


@dataclass(frozen=True)
class OKXAdapters:
    """OKX 适配器装配结果（组合根输出）。

    Attributes:
        order: 订单端口实现（``OKXRestClient``）。
        market: 行情端口实现（``OKXMarketDataAdapter``）。
        account: 账户端口实现（``OKXRestClient``）。
        ws: WebSocket 客户端句柄（供 bootstrap 在 shutdown 时统一 disconnect，C9）。
        session: 共享 aiohttp 会话（供 bootstrap 在 shutdown 时关闭）。
    """

    order: OrderPort
    market: MarketDataPort
    account: AccountPort
    ws: OKXWebSocketClient
    private_ws: OKXPrivateWebSocketClient
    session: aiohttp.ClientSession


def _derive_simulated(mode: RuntimeMode) -> int:
    """将运行模式映射为 OKX ``simulated`` 标志。

    OKX ``simulated``：0=实盘，1=模拟盘（依据 TDS-134 paper/live 凭证隔离）。

    Args:
        mode: 运行模式（``RuntimeMode``）。

    Returns:
        0 表示实盘（仅 ``LIVE``），1 表示模拟盘（其他模式）。
    """
    return 0 if mode is RuntimeMode.LIVE else 1


def _derive_demo_ws_url(url: str, simulated: int) -> str:
    """模拟盘 WS 必须走 OKX Demo 独立域名 ``wspap.okx.com``。

    OKX REST 以同一 host + ``x-simulated-trading: 1`` 头区分环境；WS 则以**独立域名**
    区分（实盘 ``ws.okx.com`` / 模拟盘 ``wspap.okx.com``）。若 paper 配置误写实盘域名
    （即便带旧的 ``brokerId=okxpaper`` 参数），Demo 凭证会被当作实盘凭证校验，
    login 无 ack、私有频道订阅返回 60011（M12.4.3 实证）。此处在组合根按运行模式
    强制纠正 host，属资金安全隔离，不改变调用方配置对象。
    """
    if simulated != 1:
        return url
    parts = urlsplit(url)
    if parts.hostname not in ("ws.okx.com", "www.okx.com"):
        return url
    netloc = parts.netloc.replace(parts.hostname, "wspap.okx.com", 1)
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def build_okx_adapters(
    config: OKXConfig,
    secrets: SecretProvider,
    mode: RuntimeMode,
    *,
    instrument_id: Symbol | None = None,
) -> OKXAdapters:
    """构建 OKX 三端口适配器（组合 rest + ws）。

    这是 OKX 适配器层的组合根。工厂创建所有共享依赖（会话 / 签名器 / 限频器 / 时间同步），
    并装配 ``OKXRestClient``、``OKXWebSocketClient``、``OKXMarketDataAdapter``。

    依据 C9：``ws`` 与 ``session`` 句柄随 ``OKXAdapters`` 返回，供 ``ApplicationBootstrap``
    在 ``shutdown`` 时统一释放（``ws.disconnect()`` + ``session.close()``）。

    Args:
        config: OKX 配置（``OKXConfig``）。不会被修改（内部派生副本）。
        secrets: 密钥提供者（``SecretProvider``，如 ``EnvSecretProvider``）。
        mode: 运行模式（``RuntimeMode``），决定 ``simulated`` 标志。
        instrument_id: 交易标的，缺省 ``XRP-USDT-SWAP``。

    Returns:
        ``OKXAdapters``：含三端口 + ws/session 句柄。
    """
    # 运行模式 → OKX simulated 标志 + Demo WS 域名；派生副本不污染入参。
    simulated = _derive_simulated(mode)
    okx_config = config.model_copy(
        update={
            "simulated": simulated,
            "ws_public_url": _derive_demo_ws_url(config.ws_public_url, simulated),
            "ws_private_url": _derive_demo_ws_url(config.ws_private_url, simulated),
        }
    )

    session = aiohttp.ClientSession()
    # ADR-022 P0-2（M12.3.1）：打通此前 dead end —— 将运行模式派生的 simulated 标志
    # 注入签名器，使其 sign_rest 在模拟盘下携带 x-simulated-trading: 1 头。
    signer = OKXSigner(secrets, simulated=okx_config.simulated)
    rate_limiter = TokenBucketRateLimiter()
    time_sync = TimeSync()

    rest = OKXRestClient(
        session,
        signer,
        time_sync,
        rate_limiter,
        base_url=okx_config.rest_url,
        instrument_id=instrument_id,
        timeout_seconds=float(okx_config.timeout_seconds),
    )
    ws = OKXWebSocketClient(
        okx_config,
        signer,
        rate_limiter,
        session,
        instrument_id=instrument_id,
    )
    private_ws = OKXPrivateWebSocketClient(
        okx_config,
        signer,
        rate_limiter,
        session,
        instrument_id=instrument_id,
    )
    market = OKXMarketDataAdapter(rest, ws)

    return OKXAdapters(
        order=rest,
        market=market,
        account=rest,
        ws=ws,
        private_ws=private_ws,
        session=session,
    )
