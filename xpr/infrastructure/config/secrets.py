"""密钥管理适配器。

依据 TDS-135（SecretProvider 接口，当前 .env + Docker secrets，预留 Vault）。
通过端口抽象实现密钥来源可替换：当前从环境变量读取，未来可替换为 Vault 实现。
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod

from xpr.infrastructure.config.exceptions import SecretNotFoundError


class SecretProvider(ABC):
    """密钥提供者接口。

    抽象密钥获取逻辑，使业务代码不依赖具体密钥来源。
    当前实现：EnvSecretProvider（环境变量 / .env 文件）。
    未来实现：VaultSecretProvider（HashiCorp Vault）。

    依据 TDS-135、MASTER-010（端口抽象）。
    """

    @abstractmethod
    def get_secret(self, key: str) -> str:
        """获取密钥值。

        Args:
            key: 密钥标识（如 "XPR_OKX__API_KEY"）。

        Returns:
            密钥明文值。

        Raises:
            SecretNotFoundError: 密钥未找到或为空。
        """

    @abstractmethod
    def has_secret(self, key: str) -> bool:
        """检查密钥是否存在。

        Args:
            key: 密钥标识。

        Returns:
            True 如果密钥存在且非空。
        """


class EnvSecretProvider(SecretProvider):
    """环境变量密钥提供者。

    从 os.environ 读取密钥。在本地开发时，.env 文件由 ConfigLoader
    通过 python-dotenv 加载到 os.environ（不覆盖已存在的环境变量）。
    在 Docker 环境中，密钥通过 Docker secrets 或环境变量注入。

    依据 D4（.env + Docker secrets，预留 Vault）。
    """

    def __init__(self, env: dict[str, str] | None = None) -> None:
        """初始化环境变量密钥提供者。

        Args:
            env: 自定义环境变量字典（主要用于测试）。None 表示使用 os.environ。
        """
        self._env: dict[str, str] = env if env is not None else dict(os.environ)

    def get_secret(self, key: str) -> str:
        """从环境变量获取密钥。

        Args:
            key: 环境变量名（如 "XPR_OKX__API_KEY"）。

        Returns:
            密钥明文值。

        Raises:
            SecretNotFoundError: 环境变量未设置或为空字符串。
        """
        value = self._env.get(key, "")
        if value == "":
            raise SecretNotFoundError(key)
        return value

    def has_secret(self, key: str) -> bool:
        """检查环境变量是否存在且非空。

        Args:
            key: 环境变量名。

        Returns:
            True 如果环境变量存在且非空。
        """
        return self._env.get(key, "") != ""
