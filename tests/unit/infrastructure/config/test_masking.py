"""密钥脱敏工具测试。"""

from __future__ import annotations

from xpr.infrastructure.config.masking import (
    SENSITIVE_FIELD_NAMES,
    is_sensitive_field,
    mask_config_dict,
    mask_secret,
)


class TestMaskSecret:
    """mask_secret 函数测试。"""

    def test_mask_secret_long_value(self) -> None:
        """长密钥：前 4 + *** + 后 4。"""
        result = mask_secret("sk-abcdefghij1234567890")
        assert result == "sk-a***7890"

    def test_mask_secret_short_value(self) -> None:
        """短密钥（<= 8 字符）：全部替换为 ***。"""
        assert mask_secret("short") == "***"
        assert mask_secret("12345678") == "***"

    def test_mask_secret_empty(self) -> None:
        """空字符串：返回 ***。"""
        assert mask_secret("") == "***"

    def test_mask_secret_exact_9_chars(self) -> None:
        """恰好 9 字符：前 4 + *** + 后 4。"""
        result = mask_secret("123456789")
        assert result == "1234***6789"


class TestMaskConfigDict:
    """mask_config_dict 函数测试。"""

    def test_mask_flat_dict(self) -> None:
        """扁平字典：敏感字段被脱敏。"""
        data = {
            "api_key": "sk-abcdefghij1234567890",
            "name": "xpr",
            "password": "secretpass",
        }
        result = mask_config_dict(data)
        assert result["api_key"] == "sk-a***7890"
        assert result["name"] == "xpr"
        assert result["password"] == "secretpass"[:4] + "***" + "secretpass"[-4:]

    def test_mask_nested_dict(self) -> None:
        """嵌套字典：递归脱敏。"""
        data = {
            "okx": {
                "api_key": "sk-abcdefghij1234567890",
                "api_secret": "secretvalue123",
                "rest_url": "https://www.okx.com",
            },
            "database": {
                "host": "localhost",
                "password": "dbpassword456",
            },
        }
        result = mask_config_dict(data)
        assert result["okx"]["api_key"] == "sk-a***7890"
        assert result["okx"]["rest_url"] == "https://www.okx.com"
        assert result["database"]["host"] == "localhost"
        assert result["database"]["password"] != "dbpassword456"

    def test_mask_does_not_modify_original(self) -> None:
        """脱敏不修改原始字典。"""
        data = {"api_key": "sk-abcdefghij1234567890"}
        result = mask_config_dict(data)
        assert data["api_key"] == "sk-abcdefghij1234567890"
        assert result["api_key"] == "sk-a***7890"

    def test_mask_case_insensitive(self) -> None:
        """字段名不区分大小写。"""
        data = {"API_KEY": "sk-abcdefghij1234567890", "Password": "secretpass"}
        result = mask_config_dict(data)
        assert result["API_KEY"] == "sk-a***7890"
        assert result["Password"] != "secretpass"

    def test_mask_no_sensitive_fields(self) -> None:
        """无敏感字段的字典不变。"""
        data = {"host": "localhost", "port": 5432, "name": "xpr"}
        result = mask_config_dict(data)
        assert result == data


class TestIsSensitiveField:
    """is_sensitive_field 函数测试。"""

    def test_is_sensitive_field_true(self) -> None:
        """已知敏感字段名返回 True。"""
        assert is_sensitive_field("api_key") is True
        assert is_sensitive_field("password") is True
        assert is_sensitive_field("api_secret") is True
        assert is_sensitive_field("passphrase") is True
        assert is_sensitive_field("token") is True

    def test_is_sensitive_field_false(self) -> None:
        """非敏感字段名返回 False。"""
        assert is_sensitive_field("host") is False
        assert is_sensitive_field("port") is False
        assert is_sensitive_field("name") is False

    def test_is_sensitive_field_case_insensitive(self) -> None:
        """字段名不区分大小写。"""
        assert is_sensitive_field("API_KEY") is True
        assert is_sensitive_field("Password") is True
        assert is_sensitive_field("SECRET") is True


class TestSensitiveFieldNames:
    """SENSITIVE_FIELD_NAMES 常量测试。"""

    def test_contains_known_sensitive_fields(self) -> None:
        """包含所有已知敏感字段名。"""
        expected = {
            "api_key",
            "api_secret",
            "api_passphrase",
            "secret",
            "password",
            "passphrase",
            "token",
            "sign",
            "private_key",
            "secret_key",
        }
        assert expected.issubset(SENSITIVE_FIELD_NAMES)

    def test_is_frozenset(self) -> None:
        """是 frozenset 类型。"""
        assert isinstance(SENSITIVE_FIELD_NAMES, frozenset)
