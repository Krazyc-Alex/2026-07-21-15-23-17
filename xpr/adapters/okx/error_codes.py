"""OKX 错误码分类表（M5 Step 1）。

依据 OKX-140~149（错误码分类）、OKX-150（分类表必须完整覆盖）、OKX-156（不可重试绝不重试）。

设计要点：
- ``classify(code)`` 接收 OKX 业务码（str/int）或 HTTP 状态码（int，如 429/5xx），
  返回对应的 ``OKXAdapterError`` **子类**（供调用方实例化并携带 message）。
- 成功码 ``"0"`` 返回 ``None``（无需抛出异常），调用方应先判成功再分类。
- 未知码统一归入 ``OKXUnknownError``（OKX-149/150，异常不静默）。
- 具体码优先于范围匹配（如余额/持仓码落在参数码范围内，需先判定）。
- 仅依赖本模块 ``errors``，不 import 领域层。
"""

from __future__ import annotations

from xpr.adapters.okx.errors import (
    OKXAdapterError,
    OKXAuthenticationError,
    OKXInsufficientBalanceError,
    OKXInvalidParameterError,
    OKXOrderNotFoundError,
    OKXPositionLimitError,
    OKXRateLimitError,
    OKXServerError,
    OKXSignatureError,
    OKXUnknownError,
)

# 成功码（OKX-140）。
_SUCCESS_CODE = "0"

# 限频（OKX-141：50011 / HTTP 429）。
_RATE_LIMIT_CODES = {"50011"}
_HTTP_TOO_MANY_REQUESTS = 429

# 认证失败（OKX-143：50101~50111）。
_AUTH_RANGE = range(50101, 50112)
# 签名错误（OKX-144：50102）。
_SIGNATURE_CODE = "50102"

# 参数错误（OKX-145：51000~51025）。
_PARAM_RANGE = range(51000, 51026)
# 余额不足（OKX-147：51020 / 51008）。
_INSUFFICIENT_BALANCE_CODES = {"51020", "51008"}
# 持仓上限（OKX-148：51010）。
_POSITION_LIMIT_CODE = "51010"

# 订单不存在（OKX-146：51401 / 51404）。
_ORDER_NOT_FOUND_CODES = {"51401", "51404"}

# 服务器错误（OKX-142：50001~50013，不含已归入限频的 50011）。
_SERVER_RANGE = range(50001, 50014)
# HTTP 5xx。
_HTTP_SERVER_RANGE = range(500, 600)


def classify(code: str | int) -> type[OKXAdapterError] | None:
    """将 OKX 错误码分类为具体异常类（OKX-150）。

    Args:
        code: OKX 业务码（``"0"``/``"50011"`` 等）或 HTTP 状态码（``429``/``503``）。

    Returns:
        对应的 ``OKXAdapterError`` 子类；成功码 ``"0"`` 返回 ``None``。
    """
    if code == _SUCCESS_CODE or code == 0:
        return None

    code_str = str(code)
    try:
        numeric = int(code_str)
    except ValueError:
        numeric = None

    # 1) 具体码优先。
    if code_str in _RATE_LIMIT_CODES:
        return OKXRateLimitError
    if code_str == _SIGNATURE_CODE:
        return OKXSignatureError
    if code_str in _INSUFFICIENT_BALANCE_CODES:
        return OKXInsufficientBalanceError
    if code_str == _POSITION_LIMIT_CODE:
        return OKXPositionLimitError
    if code_str in _ORDER_NOT_FOUND_CODES:
        return OKXOrderNotFoundError
    if numeric == _HTTP_TOO_MANY_REQUESTS:
        return OKXRateLimitError

    # 2) 范围匹配。
    if numeric is not None:
        if numeric in _AUTH_RANGE:
            return OKXAuthenticationError
        if numeric in _PARAM_RANGE:
            return OKXInvalidParameterError
        if numeric in _SERVER_RANGE:
            return OKXServerError
        if numeric in _HTTP_SERVER_RANGE:
            return OKXServerError

    # 3) 未知码（OKX-149）。
    return OKXUnknownError
