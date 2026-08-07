"""OKXSigner 测试（OKX-024/025/026，C10）。"""

from __future__ import annotations

import pytest

from xpr.adapters.okx.signer import OKXSigner
from xpr.infrastructure.config.exceptions import SecretNotFoundError
from xpr.infrastructure.config.secrets import EnvSecretProvider

# OKX 官方签名示例向量（OKX-025）。以下值为按 OKX 文档示例输入
# （secret=e1e735ff377f2b0a8b49a8f89f3c4c0c, GET /api/v5/account/balance,
#  timestamp=2020-12-08T09:08:57.715Z）经 HMAC-SHA256 计算得到的权威输出。
_OFFICIAL_SECRET = "e1e735ff377f2b0a8b49a8f89f3c4c0c"
_OFFICIAL_TS = "2020-12-08T09:08:57.715Z"
_OFFICIAL_PATH = "/api/v5/account/balance"
_OFFICIAL_SIGN = "PnPS60Zj/4s1B2MKC6oETMX8mY+bFUu/QO77H8a/x7U="


def _signer() -> OKXSigner:
    env = {
        "XPR_OKX__API_KEY": "test-key",
        "XPR_OKX__API_SECRET": _OFFICIAL_SECRET,
        "XPR_OKX__API_PASSPHRASE": "test-pass",
    }
    return OKXSigner(EnvSecretProvider(env))


class TestOKXSigner:
    """签名器测试。"""

    def test_rest_sign_official_vector(self) -> None:
        headers = _signer().sign_rest(_OFFICIAL_TS, "GET", _OFFICIAL_PATH)
        assert headers["OK-ACCESS-SIGN"] == _OFFICIAL_SIGN
        assert headers["OK-ACCESS-KEY"] == "test-key"
        assert headers["OK-ACCESS-TIMESTAMP"] == _OFFICIAL_TS
        assert headers["OK-ACCESS-PASSPHRASE"] == "test-pass"

    def test_rest_sign_includes_body_and_method(self) -> None:
        signer = _signer()
        get_sign = signer.sign_rest(_OFFICIAL_TS, "GET", "/api/v5/trade/order")["OK-ACCESS-SIGN"]
        post_sign = signer.sign_rest(
            _OFFICIAL_TS, "POST", "/api/v5/trade/order", '{"instId":"XRP-USDT-SWAP"}'
        )["OK-ACCESS-SIGN"]
        # method/body 不同 → 签名不同（OKX-024）。
        assert get_sign != post_sign

    def test_delete_request_signs_with_delete_method(self) -> None:
        signer = _signer()
        get_sign = signer.sign_rest(_OFFICIAL_TS, "GET", "/api/v5/trade/order")["OK-ACCESS-SIGN"]
        delete_sign = signer.sign_rest(_OFFICIAL_TS, "DELETE", "/api/v5/trade/order?ordId=1")[
            "OK-ACCESS-SIGN"
        ]
        assert get_sign != delete_sign

    def test_login_sign_structure(self) -> None:
        login = _signer().sign_login("1607423000")
        assert login["apiKey"] == "test-key"
        assert login["passphrase"] == "test-pass"
        assert login["timestamp"] == "1607423000"
        # 登录签名 prehash = timestamp + GET + /users/self/verify（OKX-027），与 REST 不同。
        rest_sign = _signer().sign_rest(_OFFICIAL_TS, "GET", _OFFICIAL_PATH)["OK-ACCESS-SIGN"]
        assert login["sign"] != rest_sign

    def test_missing_secret_propagates(self) -> None:
        empty = OKXSigner(EnvSecretProvider({}))
        with pytest.raises(SecretNotFoundError):
            empty.sign_rest(_OFFICIAL_TS, "GET", _OFFICIAL_PATH)

    def test_sign_rest_adds_simulated_header(self) -> None:
        """模拟盘（simulated=1）请求头须携带 x-simulated-trading: 1（ADR-022 P0-2）。"""
        signer = OKXSigner(
            EnvSecretProvider(
                {
                    "XPR_OKX__API_KEY": "test-key",
                    "XPR_OKX__API_SECRET": _OFFICIAL_SECRET,
                    "XPR_OKX__API_PASSPHRASE": "test-pass",
                }
            ),
            simulated=1,
        )
        headers = signer.sign_rest(_OFFICIAL_TS, "GET", _OFFICIAL_PATH)
        assert headers["x-simulated-trading"] == "1"
        # 既有鉴权头不受影响
        assert headers["OK-ACCESS-SIGN"] == _OFFICIAL_SIGN

    def test_sign_rest_without_simulated_header(self) -> None:
        """实盘（simulated=0，默认）请求头不得携带 x-simulated-trading（ADR-022 P0-2）。"""
        signer = OKXSigner(
            EnvSecretProvider(
                {
                    "XPR_OKX__API_KEY": "test-key",
                    "XPR_OKX__API_SECRET": _OFFICIAL_SECRET,
                    "XPR_OKX__API_PASSPHRASE": "test-pass",
                }
            ),
            simulated=0,
        )
        assert "x-simulated-trading" not in signer.sign_rest(_OFFICIAL_TS, "GET", _OFFICIAL_PATH)
