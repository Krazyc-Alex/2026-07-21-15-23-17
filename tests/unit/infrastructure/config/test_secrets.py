"""密钥管理适配器测试。"""

from __future__ import annotations

import os

import pytest

from xpr.infrastructure.config.exceptions import SecretNotFoundError
from xpr.infrastructure.config.secrets import EnvSecretProvider, SecretProvider


class TestEnvSecretProvider:
    """EnvSecretProvider 测试。"""

    def test_get_secret_found(self) -> None:
        """环境变量存在时返回值。"""
        provider = EnvSecretProvider(env={"XPR_TEST_KEY": "test_value"})
        assert provider.get_secret("XPR_TEST_KEY") == "test_value"

    def test_get_secret_not_found(self) -> None:
        """环境变量不存在时抛出 SecretNotFoundError。"""
        provider = EnvSecretProvider(env={})
        with pytest.raises(SecretNotFoundError) as exc_info:
            provider.get_secret("XPR_MISSING_KEY")
        assert "XPR_MISSING_KEY" in str(exc_info.value)

    def test_get_secret_empty_string(self) -> None:
        """环境变量为空字符串时抛出 SecretNotFoundError。"""
        provider = EnvSecretProvider(env={"XPR_EMPTY_KEY": ""})
        with pytest.raises(SecretNotFoundError):
            provider.get_secret("XPR_EMPTY_KEY")

    def test_has_secret_true(self) -> None:
        """环境变量存在且非空时返回 True。"""
        provider = EnvSecretProvider(env={"XPR_TEST_KEY": "value"})
        assert provider.has_secret("XPR_TEST_KEY") is True

    def test_has_secret_false_missing(self) -> None:
        """环境变量不存在时返回 False。"""
        provider = EnvSecretProvider(env={})
        assert provider.has_secret("XPR_MISSING_KEY") is False

    def test_has_secret_false_empty(self) -> None:
        """环境变量为空字符串时返回 False。"""
        provider = EnvSecretProvider(env={"XPR_EMPTY_KEY": ""})
        assert provider.has_secret("XPR_EMPTY_KEY") is False

    def test_default_uses_os_environ(self) -> None:
        """默认使用 os.environ。"""
        os.environ["XPR_TEST_OS_ENV"] = "from_os"
        try:
            provider = EnvSecretProvider()
            assert provider.get_secret("XPR_TEST_OS_ENV") == "from_os"
        finally:
            del os.environ["XPR_TEST_OS_ENV"]

    def test_custom_env_dict(self) -> None:
        """使用自定义环境变量字典。"""
        custom_env = {"XPR_CUSTOM": "custom_value", "XPR_OTHER": "other"}
        provider = EnvSecretProvider(env=custom_env)
        assert provider.get_secret("XPR_CUSTOM") == "custom_value"
        assert provider.has_secret("XPR_OTHER") is True
        assert provider.has_secret("XPR_NOT_IN_CUSTOM") is False


class TestSecretProviderABC:
    """SecretProvider 抽象基类测试。"""

    def test_cannot_instantiate_abc(self) -> None:
        """不能直接实例化抽象基类。"""
        with pytest.raises(TypeError):
            SecretProvider()  # type: ignore[abstract]

    def test_env_provider_is_subclass(self) -> None:
        """EnvSecretProvider 是 SecretProvider 子类。"""
        assert issubclass(EnvSecretProvider, SecretProvider)
