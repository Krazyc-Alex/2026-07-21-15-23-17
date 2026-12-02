"""OKX 适配器异常层次（M5 Contract Freeze C7）。

依据 AI-031（异常有层次）、C7（Adapter Exception Boundary）、OKX-140~149（错误码分类）。

设计要点：
- ``OKXAdapterError`` 继承端口层 ``AdapterError``（非领域异常），满足 C8 的
  ``Result[T, AdapterError]`` 名义类型要求，同时运行时承载具体 OKX 错误实例。
- 禁止继承任何领域（Domain）异常 —— 交易所故障是外部失败，不是业务规则违规（C7/G-1）。
- 每个子类携带：
  - ``code``：稳定的机器可读错误类别标识（供应用层分类处理）。
  - ``retryable``：是否可指数退避重试（OKX-151/156）。
  - ``okx_code``（实例属性）：原始 OKX 错误码/HTTP 状态码，便于日志与对账。
- 分类覆盖 OKX-140~149 全部类别（限频/5xx/认证/签名/参数/订单不存在/余额/持仓/未知），
  未知码统一归入 ``OKXUnknownError``（OKX-149/150，异常不静默）。

本模块仅依赖端口层 ``AdapterError``，不 import 领域层或第三方库。
"""

from __future__ import annotations

from xpr.ports.errors import AdapterError


class OKXAdapterError(AdapterError):
    """OKX 适配器错误基类。

    所有 OKX 交互失败（HTTP/WS/解析）均通过此类或其子类向上传递，供应用层机器化
    处理（重试 / 告警 / 安全降级）。不继承领域异常（C7）。
    """

    code: str = "OKX_ERROR"
    retryable: bool = False

    def __init__(self, message: str, *, okx_code: str | None = None) -> None:
        """初始化 OKX 适配器错误。

        Args:
            message: 人类可读错误描述。
            okx_code: 原始 OKX 错误码或 HTTP 状态码（可选，用于日志与对账）。
        """
        self.okx_code = okx_code
        super().__init__(message)


class OKXAuthenticationError(OKXAdapterError):
    """认证失败（API key / passphrase 错误，OKX-143，码 50101~50111 不含 50102）。"""

    code = "OKX_AUTH"
    retryable = False


class OKXSignatureError(OKXAdapterError):
    """签名校验失败（OKX-144，码 50102）。不可重试，CRITICAL 告警 + 停止交易。"""

    code = "OKX_SIGNATURE"
    retryable = False


class OKXRateLimitError(OKXAdapterError):
    """请求过频（OKX-141，码 50011 / HTTP 429）。可指数退避重试。"""

    code = "OKX_RATE_LIMIT"
    retryable = True


class OKXServerError(OKXAdapterError):
    """OKX 服务器内部错误（OKX-142，码 50001~50013 不含 50011 / HTTP 5xx）。可重试。"""

    code = "OKX_SERVER"
    retryable = True


class OKXNetworkError(OKXAdapterError):
    """网络层失败（连接中断 / 超时 / DNS）。可指数退避重试（OKX-142 超时场景）。"""

    code = "OKX_NETWORK"
    retryable = True


class OKXInvalidResponseError(OKXAdapterError):
    """响应结构非法或解析失败（非 OKX 业务码，属适配层数据一致性问题）。不可重试。"""

    code = "OKX_INVALID_RESPONSE"
    retryable = False


class OKXInvalidParameterError(OKXAdapterError):
    """请求参数非法（OKX-145，码 51000~51025，特定余额/持仓码除外）。不可重试。"""

    code = "OKX_INVALID_PARAM"
    retryable = False


class OKXOrderNotFoundError(OKXAdapterError):
    """订单不存在 / 已成交或撤单（OKX-146，码 51401 / 51404）。不可重试，走 REST 对账。"""

    code = "OKX_ORDER_NOT_FOUND"
    retryable = False


class OKXInsufficientBalanceError(OKXAdapterError):
    """余额 / 保证金不足（OKX-147，码 51020 / 51008）。不可重试，风控拒绝。"""

    code = "OKX_INSUFFICIENT_BALANCE"
    retryable = False


class OKXPositionLimitError(OKXAdapterError):
    """持仓上限（OKX-148，码 51010）。不可重试，风控拒绝。"""

    code = "OKX_POSITION_LIMIT"
    retryable = False


class OKXUnknownError(OKXAdapterError):
    """未分类错误（OKX-149，其他码）。不可重试，CRITICAL + 安全降级。"""

    code = "OKX_UNKNOWN"
    retryable = False


class OKXWebSocketError(OKXAdapterError):
    """WebSocket 连接 / 协议层失败（OKX-160~177）。可指数退避重连（OKX-151/156）。"""

    code = "OKX_WS"
    retryable = True


class OKXWebSocketStateError(OKXWebSocketError):
    """WebSocket 生命周期状态机非法转换（C9）。不可重试，属适配层编程错误。"""

    code = "OKX_WS_STATE"
    retryable = False


class OKXChannelAccessDeniedError(OKXWebSocketError):
    """私有频道被服务端按**账户属性**拒绝订阅（OKX 60001 / 64003）。

    OKX 对部分私有频道设有准入要求。M12.4.3 探针实证：Demo 账户 ``feeTier`` 为
    ``null``（``level=Lv1``），``fills`` 频道被拒并返回
    ``Your trading fee tier doesn't meet the requirement to access this channel.``；
    且该拒绝与报文**无关**——``instType`` 取 ``SWAP`` / ``ANY`` / 省略 / ``SPOT`` /
    小写 ``swap`` / 追加 ``instId`` 六种变体返回同一错误。

    因此必须与「我方参数错误」（60018）区分开：前者换频道报文无用，后者改报文可解。
    不可重试 —— 重新订阅不会改变账户的费率等级。
    """

    code = "OKX_CHANNEL_ACCESS_DENIED"
    retryable = False

    def __init__(
        self,
        message: str,
        *,
        channel: str,
        okx_code: str | None = None,
    ) -> None:
        """初始化频道准入错误。

        Args:
            message: 人类可读错误描述。
            channel: 被拒绝的频道名（``orders`` / ``fills`` / ``positions``）。
            okx_code: 原始 OKX 错误码（60001 / 64003）。
        """
        self.channel = channel
        super().__init__(message, okx_code=okx_code)
