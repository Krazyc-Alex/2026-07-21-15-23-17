"""配置管理 — 多环境配置加载、Pydantic Schema、密钥管理。

依据 TDS-130~135（配置管理设计）、M2 验收标准。

公共 API：
    - SystemConfig: 系统顶层配置（Pydantic 模型）
    - ConfigLoader: 多环境配置加载器
    - SecretProvider / EnvSecretProvider: 密钥管理
    - mask_secret / mask_config_dict: 密钥脱敏工具
    - ConfigError 层次: 配置异常
"""

from xpr.infrastructure.config.exceptions import (
    ConfigError,
    ConfigFileNotFoundError,
    ConfigValidationError,
    SecretNotFoundError,
)
from xpr.infrastructure.config.loader import ConfigLoader
from xpr.infrastructure.config.masking import (
    SENSITIVE_FIELD_NAMES,
    is_sensitive_field,
    mask_config_dict,
    mask_secret,
)
from xpr.infrastructure.config.schema import (
    DashboardConfig,
    DatabaseConfig,
    LoggingConfig,
    MonitoringConfig,
    OKXConfig,
    RedisConfig,
    RiskConfig,
    SystemConfig,
    TradingConfig,
)
from xpr.infrastructure.config.secrets import EnvSecretProvider, SecretProvider

__all__ = [
    # Schema
    "SystemConfig",
    "DatabaseConfig",
    "DashboardConfig",
    "LoggingConfig",
    "MonitoringConfig",
    "OKXConfig",
    "RedisConfig",
    "RiskConfig",
    "TradingConfig",
    # Loader
    "ConfigLoader",
    # Secrets
    "SecretProvider",
    "EnvSecretProvider",
    # Masking
    "mask_secret",
    "mask_config_dict",
    "is_sensitive_field",
    "SENSITIVE_FIELD_NAMES",
    # Exceptions
    "ConfigError",
    "ConfigFileNotFoundError",
    "ConfigValidationError",
    "SecretNotFoundError",
]
