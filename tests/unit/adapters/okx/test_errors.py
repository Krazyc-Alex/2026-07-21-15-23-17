"""OKX 适配器异常层次测试（C7 / AC9）。"""

from __future__ import annotations

import pytest

from xpr.adapters.okx.errors import (
    OKXAdapterError,
    OKXAuthenticationError,
    OKXInvalidParameterError,
    OKXNetworkError,
    OKXRateLimitError,
    OKXServerError,
    OKXSignatureError,
    OKXUnknownError,
)
from xpr.ports.errors import AdapterError


class TestOKXAdapterErrorHierarchy:
    """异常层次与边界（C7）。"""

    def test_base_inherits_adapter_error_not_domain(self) -> None:
        assert issubclass(OKXAdapterError, AdapterError)

    def test_subclasses_inherit_okx_adapter_error(self) -> None:
        for cls in (
            OKXAuthenticationError,
            OKXSignatureError,
            OKXRateLimitError,
            OKXServerError,
            OKXNetworkError,
            OKXInvalidParameterError,
            OKXUnknownError,
        ):
            assert issubclass(cls, OKXAdapterError)

    @pytest.mark.parametrize(
        ("cls", "expected_code", "expected_retryable"),
        [
            (OKXAuthenticationError, "OKX_AUTH", False),
            (OKXSignatureError, "OKX_SIGNATURE", False),
            (OKXRateLimitError, "OKX_RATE_LIMIT", True),
            (OKXServerError, "OKX_SERVER", True),
            (OKXNetworkError, "OKX_NETWORK", True),
            (OKXInvalidParameterError, "OKX_INVALID_PARAM", False),
            (OKXUnknownError, "OKX_UNKNOWN", False),
        ],
    )
    def test_code_and_retryable(
        self, cls: type[OKXAdapterError], expected_code: str, expected_retryable: bool
    ) -> None:
        assert cls.code == expected_code
        assert cls.retryable is expected_retryable

    def test_instance_stores_okx_code(self) -> None:
        err = OKXRateLimitError("too many", okx_code="50011")
        assert isinstance(err, OKXAdapterError)
        assert err.okx_code == "50011"
        assert "too many" in str(err)

    def test_does_not_inherit_domain_exception(self) -> None:
        # C7/G-1：OKXAdapterError 禁止继承领域异常。此处断言其 MRO 不含领域异常基类。
        mro_names = [base.__name__ for base in OKXAdapterError.__mro__]
        assert "DomainError" not in mro_names
