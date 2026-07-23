"""配置异常层次。

依据 AI-031（异常有层次）、CODE-070（基础设施层抛出技术异常）。
所有配置相关异常继承 ConfigError，便于上层统一捕获。
"""

from __future__ import annotations


class ConfigError(Exception):
    """配置异常基类。

    所有配置加载、校验、密钥获取相关的异常均继承此类。
    """


class ConfigFileNotFoundError(ConfigError):
    """配置文件未找到。

    当指定的 YAML 配置文件不存在时抛出。

    Attributes:
        file_path: 未找到的文件路径。
    """

    def __init__(self, file_path: str) -> None:
        self.file_path = file_path
        super().__init__(f"配置文件未找到: {file_path}")


class ConfigValidationError(ConfigError):
    """配置校验失败。

    当 Pydantic 模型校验不通过时抛出（依据 TDS-132）。

    Attributes:
        field: 校验失败的字段路径。
        reason: 失败原因。
    """

    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        self.reason = reason
        super().__init__(f"配置校验失败 [{field}]: {reason}")


class SecretNotFoundError(ConfigError):
    """密钥未找到。

    当 SecretProvider 无法获取指定密钥时抛出（依据 TDS-135）。

    Attributes:
        key: 未找到的密钥标识。
    """

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"密钥未找到: {key}")
