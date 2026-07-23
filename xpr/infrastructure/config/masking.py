"""密钥脱敏工具。

依据 CODE-090（密钥只显示前 4 后 4，中间 ***）、CODE-091（formatter 自动脱敏）。
用于日志输出时自动遮蔽 API Key、Secret、Passphrase 等敏感字段。
"""

from __future__ import annotations

from typing import Any

# 依据 CODE-091：已知敏感字段名集合
SENSITIVE_FIELD_NAMES: frozenset[str] = frozenset(
    {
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
)

# 脱敏后最小显示长度
_MIN_MASK_LENGTH: int = 8

# 前缀/后缀保留字符数
_MASK_PREFIX_LEN: int = 4
_MASK_SUFFIX_LEN: int = 4


def mask_secret(value: str) -> str:
    """脱敏单个密钥值。

    规则（CODE-090）：前 4 字符 + *** + 后 4 字符。
    长度 <= 8 时全部替换为 ***。

    Args:
        value: 原始密钥值。

    Returns:
        脱敏后的字符串。

    Examples:
        >>> mask_secret("sk-abcdefghij1234567890")
        'sk-a***7890'
        >>> mask_secret("short")
        '***'
    """
    if len(value) <= _MIN_MASK_LENGTH:
        return "***"
    return f"{value[:_MASK_PREFIX_LEN]}***{value[-_MASK_SUFFIX_LEN:]}"


def mask_config_dict(data: dict[str, Any]) -> dict[str, Any]:
    """递归脱敏配置字典中的敏感字段。

    遍历字典的所有层级，将敏感字段名的值替换为脱敏后的版本。
    依据 CODE-091（日志 formatter 自动脱敏已知敏感字段）。

    Args:
        data: 原始配置字典。

    Returns:
        脱敏后的字典副本（不修改原始字典）。
    """
    masked: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, dict):
            masked[key] = mask_config_dict(value)
        elif isinstance(value, str) and key.lower() in SENSITIVE_FIELD_NAMES:
            masked[key] = mask_secret(value)
        else:
            masked[key] = value
    return masked


def is_sensitive_field(field_name: str) -> bool:
    """判断字段名是否为敏感字段。

    Args:
        field_name: 字段名（不区分大小写）。

    Returns:
        True 如果是敏感字段。
    """
    return field_name.lower() in SENSITIVE_FIELD_NAMES
