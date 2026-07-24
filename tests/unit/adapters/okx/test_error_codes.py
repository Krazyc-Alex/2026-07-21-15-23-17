"""error_codes.classify 测试（OKX-140~150，AC5）。"""

from __future__ import annotations

from xpr.adapters.okx.error_codes import classify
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


class TestClassify:
    """错误码分类测试。"""

    def test_success_returns_none(self) -> None:
        assert classify("0") is None
        assert classify(0) is None

    def test_rate_limit(self) -> None:
        assert classify("50011") is OKXRateLimitError
        assert classify(429) is OKXRateLimitError

    def test_server_error(self) -> None:
        assert classify("50001") is OKXServerError
        assert classify("50013") is OKXServerError
        assert classify(503) is OKXServerError

    def test_authentication(self) -> None:
        assert classify("50101") is OKXAuthenticationError
        assert classify("50111") is OKXAuthenticationError

    def test_signature(self) -> None:
        # 50102 落在认证范围内，但应优先判为签名错误（OKX-144）。
        assert classify("50102") is OKXSignatureError

    def test_invalid_parameter(self) -> None:
        assert classify("51000") is OKXInvalidParameterError
        assert classify("51025") is OKXInvalidParameterError

    def test_insufficient_balance_priority_over_param(self) -> None:
        # 51020 / 51008 落在参数范围内，但应优先判为余额不足（OKX-147）。
        assert classify("51020") is OKXInsufficientBalanceError
        assert classify("51008") is OKXInsufficientBalanceError

    def test_position_limit_priority_over_param(self) -> None:
        assert classify("51010") is OKXPositionLimitError

    def test_order_not_found(self) -> None:
        assert classify("51401") is OKXOrderNotFoundError
        assert classify("51404") is OKXOrderNotFoundError

    def test_unknown(self) -> None:
        assert classify("99999") is OKXUnknownError
        assert classify("xyz") is OKXUnknownError

    def test_all_results_are_adapter_errors(self) -> None:
        for code in (
            "50011",
            "50001",
            429,
            "50101",
            "50102",
            "51000",
            "51020",
            "51010",
            "51401",
            "99999",
        ):
            cls = classify(code)
            if cls is not None:
                assert issubclass(cls, OKXAdapterError)

    def test_retryable_flags(self) -> None:
        assert classify("50011").retryable is True
        assert classify(503).retryable is True
        assert classify("50101").retryable is False
        assert classify("50102").retryable is False
        assert classify("51020").retryable is False
