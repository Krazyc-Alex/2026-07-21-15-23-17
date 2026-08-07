"""OKX V5 HMAC-SHA256 签名器（M5 Step 1）。

依据 OKX-024（签名算法）、OKX-025（官方向量测试）、OKX-026（纯函数无状态）、
C10（签名器接收 SecretProvider，不持有明文凭证）、OKX-027（WS 登录签名）。

设计要点：
- 接收 ``SecretProvider`` 接口而非明文三要素，使凭证来源可替换（.env / Docker secrets /
  Vault），且签名器内存中不长期持有明文（C10）。
- 每次签名时按需从 ``SecretProvider`` 取凭证（惰性），避免构造期强依赖凭证存在性。
- 纯函数核心 ``_hmac_sha256``，无可变状态，可单元测试（OKX-026）。
- REST 签名与 WS 登录签名 prehash 结构不同（OKX-027），分别提供 ``sign_rest`` /
  ``sign_login``。
"""

from __future__ import annotations

import base64
import hashlib
import hmac

from xpr.infrastructure.config.secrets import SecretProvider

# SecretProvider 中的密钥标识（依据 MS-005 §6 命名约定；与 ConfigLoader / schema.py 统一为
# XPR_OKX__API_*，消除历史上 signer 侧使用的 SECRET_KEY / PASSPHRASE 旧命名漂移（TECH-DEBT-008）。
OKX_API_KEY_ENV = "XPR_OKX__API_KEY"
OKX_API_SECRET_ENV = "XPR_OKX__API_SECRET"
OKX_API_PASSPHRASE_ENV = "XPR_OKX__API_PASSPHRASE"

# WS 登录签名使用的固定 prehash 片段（OKX-027）。
_WS_LOGIN_METHOD = "GET"
_WS_LOGIN_PATH = "/users/self/verify"


class OKXSigner:
    """OKX V5 HMAC-SHA256 签名器。

    满足 OKX-024/025/026 与 C10。不持有明文凭证，惰性从 ``SecretProvider`` 获取。
    """

    def __init__(self, secrets: SecretProvider, *, simulated: int = 0) -> None:
        """初始化签名器。

        Args:
            secrets: 密钥提供者（如 ``EnvSecretProvider``），提供 API key / secret /
                passphrase。
            simulated: OKX ``simulated`` 标志（0=实盘，1=模拟盘）。模拟盘下 ``sign_rest``
                会在请求头附加 ``x-simulated-trading: 1``。默认 0（实盘，保守）。
                该值由工厂依据运行模式注入（Factory 决策、Signer 执行），签名器自身
                不推断运行模式（ADR-022 P0-2）。
        """
        self._secrets = secrets
        self._simulated = simulated

    def _api_key(self) -> str:
        return self._secrets.get_secret(OKX_API_KEY_ENV)

    def _secret(self) -> str:
        return self._secrets.get_secret(OKX_API_SECRET_ENV)

    def _passphrase(self) -> str:
        return self._secrets.get_secret(OKX_API_PASSPHRASE_ENV)

    @staticmethod
    def _hmac_sha256(secret: str, prehash: str) -> str:
        """计算 HMAC-SHA256 并 Base64 编码（OKX-024）。

        Args:
            secret: 签名密钥明文。
            prehash: 待签名原始串（timestamp+method+path+body 或 WS 登录串）。

        Returns:
            Base64 编码的签名串。
        """
        mac = hmac.new(
            secret.encode("utf-8"),
            prehash.encode("utf-8"),
            hashlib.sha256,
        )
        return base64.b64encode(mac.digest()).decode("utf-8")

    def sign_rest(
        self,
        timestamp: str,
        method: str,
        request_path: str,
        body: str = "",
    ) -> dict[str, str]:
        """生成 REST 请求签名头（OKX-024）。

        Args:
            timestamp: ISO8601 UTC 时间戳（如 ``2026-07-21T12:00:00.000Z``）。
            method: HTTP 方法大写（GET / POST / DELETE）。
            request_path: 完整请求路径（含 query string）。
            body: 请求体 JSON 字符串，GET 为空串。

        Returns:
            含 ``OK-ACCESS-KEY`` / ``OK-ACCESS-SIGN`` / ``OK-ACCESS-TIMESTAMP`` /
            ``OK-ACCESS-PASSPHRASE`` 的头部字典；模拟盘（``simulated == 1``）额外含
            ``x-simulated-trading: 1``（ADR-022 P0-2）。
        """
        prehash = f"{timestamp}{method}{request_path}{body}"
        signature = self._hmac_sha256(self._secret(), prehash)
        headers = {
            "OK-ACCESS-KEY": self._api_key(),
            "OK-ACCESS-SIGN": signature,
            "OK-ACCESS-TIMESTAMP": timestamp,
            "OK-ACCESS-PASSPHRASE": self._passphrase(),
        }
        if self._simulated == 1:
            # 模拟盘路由隔离：请求头携带 x-simulated-trading=1（OKX 语义，仅模拟盘）。
            headers["x-simulated-trading"] = "1"
        return headers

    def sign_login(self, timestamp: str) -> dict[str, str]:
        """生成 WS 私有频道登录消息参数（OKX-027）。

        Args:
            timestamp: Unix 秒级时间戳字符串。

        Returns:
            登录参数字典：``apiKey`` / ``passphrase`` / ``timestamp`` / ``sign``。
        """
        prehash = f"{timestamp}{_WS_LOGIN_METHOD}{_WS_LOGIN_PATH}"
        signature = self._hmac_sha256(self._secret(), prehash)
        return {
            "apiKey": self._api_key(),
            "passphrase": self._passphrase(),
            "timestamp": timestamp,
            "sign": signature,
        }
