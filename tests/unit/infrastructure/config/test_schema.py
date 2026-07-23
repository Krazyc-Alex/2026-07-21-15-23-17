"""配置 Schema Pydantic 模型测试。

依据 TDS-131（Pydantic models 含校验）、TDS-132（缺失必填配置报错）、
TDS-133（密钥不出现在日志中）、TDS-134（paper/live 凭证隔离）。
"""

from __future__ import annotations

from typing import Literal

import pytest
from pydantic import SecretStr, ValidationError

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
    _mask_secrets_recursive,
)


class TestLoggingConfig:
    """LoggingConfig 测试。"""

    def test_defaults(self) -> None:
        """默认值正确。"""
        config = LoggingConfig()
        assert config.level == "INFO"
        assert config.format == "json"
        assert config.file_path is None
        assert config.max_file_size_mb == 100
        assert config.backup_count == 5
        # M3 新增字段默认值
        assert config.module_levels == {}
        assert config.rotation_type == "size"
        assert config.rotation_when == "MIDNIGHT"
        assert config.rotation_interval == 1
        assert config.use_async is True
        assert config.date_format == "%Y-%m-%dT%H:%M:%S.%fZ"

    def test_valid_values(self) -> None:
        """合法值通过校验。"""
        config = LoggingConfig(
            level="DEBUG",
            format="console",
            file_path="/var/log/xpr.log",
            max_file_size_mb=50,
            backup_count=10,
        )
        assert config.level == "DEBUG"
        assert config.format == "console"

    def test_invalid_level(self) -> None:
        """非法日志级别被拒绝。"""
        with pytest.raises(ValidationError):
            LoggingConfig(level="TRACE")  # type: ignore[arg-type]

    def test_invalid_format(self) -> None:
        """非法日志格式被拒绝。"""
        with pytest.raises(ValidationError):
            LoggingConfig(format="xml")  # type: ignore[arg-type]

    def test_max_file_size_too_large(self) -> None:
        """max_file_size_mb 超出上限。"""
        with pytest.raises(ValidationError):
            LoggingConfig(max_file_size_mb=2048)

    def test_max_file_size_zero(self) -> None:
        """max_file_size_mb 为 0。"""
        with pytest.raises(ValidationError):
            LoggingConfig(max_file_size_mb=0)

    def test_backup_count_zero(self) -> None:
        """backup_count 为 0。"""
        with pytest.raises(ValidationError):
            LoggingConfig(backup_count=0)

    def test_extra_field_rejected(self) -> None:
        """未知字段被拒绝。"""
        with pytest.raises(ValidationError):
            LoggingConfig(unknown_field="value")  # type: ignore[call-arg]

    def test_validate_assignment(self) -> None:
        """赋值时触发校验。"""
        config = LoggingConfig()
        with pytest.raises(ValidationError):
            config.level = "TRACE"  # type: ignore[assignment]

    # === M3 新增字段测试 ===

    def test_module_levels_valid(self) -> None:
        """合法的模块级别配置。"""
        config = LoggingConfig(
            module_levels={
                "xpr.adapters": "WARNING",
                "xpr.infrastructure": "ERROR",
            }
        )
        assert config.module_levels["xpr.adapters"] == "WARNING"
        assert config.module_levels["xpr.infrastructure"] == "ERROR"

    def test_module_levels_case_insensitive(self) -> None:
        """模块级别不区分大小写，自动转大写。"""
        config = LoggingConfig(module_levels={"test.module": "warning"})
        assert config.module_levels["test.module"] == "WARNING"

    def test_module_levels_invalid_level(self) -> None:
        """模块级别值非法时被拒绝。"""
        with pytest.raises(ValidationError):
            LoggingConfig(module_levels={"test.module": "TRACE"})

    def test_module_levels_empty(self) -> None:
        """空 module_levels 合法。"""
        config = LoggingConfig(module_levels={})
        assert config.module_levels == {}

    def test_rotation_type_valid(self) -> None:
        """合法轮转类型。"""
        config = LoggingConfig(rotation_type="time")
        assert config.rotation_type == "time"

    def test_rotation_type_invalid(self) -> None:
        """非法轮转类型被拒绝。"""
        with pytest.raises(ValidationError):
            LoggingConfig(rotation_type="daily")  # type: ignore[arg-type]

    def test_rotation_when_valid(self) -> None:
        """合法的时间轮转单位。"""
        config = LoggingConfig(rotation_when="H")
        assert config.rotation_when == "H"

    def test_rotation_when_invalid(self) -> None:
        """非法的时间轮转单位被拒绝。"""
        with pytest.raises(ValidationError):
            LoggingConfig(rotation_when="WEEK")  # type: ignore[arg-type]

    def test_rotation_interval_valid(self) -> None:
        """合法的时间轮转间隔。"""
        config = LoggingConfig(rotation_interval=6)
        assert config.rotation_interval == 6

    def test_rotation_interval_zero(self) -> None:
        """轮转间隔为 0 被拒绝。"""
        with pytest.raises(ValidationError):
            LoggingConfig(rotation_interval=0)

    def test_use_async_default_true(self) -> None:
        """异步日志默认启用。"""
        config = LoggingConfig()
        assert config.use_async is True

    def test_use_async_false(self) -> None:
        """可以禁用异步日志。"""
        config = LoggingConfig(use_async=False)
        assert config.use_async is False

    def test_custom_date_format(self) -> None:
        """自定义时间戳格式。"""
        config = LoggingConfig(date_format="%Y-%m-%d %H:%M:%S")
        assert config.date_format == "%Y-%m-%d %H:%M:%S"


class TestDatabaseConfig:
    """DatabaseConfig 测试。"""

    def test_valid_config(self) -> None:
        """合法配置通过校验。"""
        config = DatabaseConfig(password=SecretStr("secret123"))
        assert config.host == "localhost"
        assert config.port == 5432
        assert config.name == "xpr"
        assert config.user == "xpr"
        assert config.pool_size == 5
        assert config.max_overflow == 15
        assert config.pool_timeout == 30
        assert config.pool_recycle == 300
        assert config.pool_pre_ping is True
        assert config.ssl_mode is None
        assert config.echo is False

    def test_password_is_secret_str(self) -> None:
        """password 存储为 SecretStr。"""
        config = DatabaseConfig(password=SecretStr("my_password"))
        assert isinstance(config.password, SecretStr)
        assert config.password.get_secret_value() == "my_password"

    def test_password_repr_masked(self) -> None:
        """password 的 repr 显示 **********。"""
        config = DatabaseConfig(password=SecretStr("my_password"))
        assert "**********" in repr(config.password)
        assert "my_password" not in repr(config.password)

    def test_url_contains_password(self) -> None:
        """url 属性包含密码明文（用于连接数据库）。"""
        config = DatabaseConfig(
            host="dbhost",
            port=5433,
            name="xprdb",
            user="xpru",
            password=SecretStr("pass123"),
        )
        url = config.url
        assert "postgresql+asyncpg://" in url
        assert "xpru" in url
        assert "pass123" in url
        assert "dbhost:5433/xprdb" in url

    def test_url_masked_hides_password(self) -> None:
        """url_masked 属性隐藏密码。"""
        config = DatabaseConfig(
            host="dbhost",
            port=5433,
            name="xprdb",
            user="xpru",
            password=SecretStr("pass123"),
        )
        masked = config.url_masked
        assert "postgresql+asyncpg://" in masked
        assert "xpru" in masked
        assert "***" in masked
        assert "pass123" not in masked

    def test_url_with_ssl_mode(self) -> None:
        """ssl_mode 注入到连接 URL 查询参数（依据 DB-127）。"""
        config = DatabaseConfig(
            host="dbhost",
            name="xprdb",
            user="xpru",
            password=SecretStr("pass123"),
            ssl_mode="require",
        )
        url = config.url
        assert "ssl=require" in url
        assert "sslmode=require" in url

    def test_url_masked_with_ssl_mode(self) -> None:
        """url_masked 在 SSL 模式下也隐藏密码。"""
        config = DatabaseConfig(
            host="dbhost",
            name="xprdb",
            user="xpru",
            password=SecretStr("pass123"),
            ssl_mode="require",
        )
        masked = config.url_masked
        assert "pass123" not in masked
        assert "***" in masked
        assert "sslmode=require" in masked

    def test_ssl_mode_default_none(self) -> None:
        """默认 ssl_mode 为 None（不附加 SSL 查询参数）。"""
        config = DatabaseConfig(password=SecretStr("pass123"))
        assert config.ssl_mode is None
        assert "ssl" not in config.url

    def test_port_out_of_range(self) -> None:
        """端口超出范围。"""
        with pytest.raises(ValidationError):
            DatabaseConfig(password=SecretStr("pass"), port=0)
        with pytest.raises(ValidationError):
            DatabaseConfig(password=SecretStr("pass"), port=70000)

    def test_pool_size_out_of_range(self) -> None:
        """连接池大小超出范围。"""
        with pytest.raises(ValidationError):
            DatabaseConfig(password=SecretStr("pass"), pool_size=0)
        with pytest.raises(ValidationError):
            DatabaseConfig(password=SecretStr("pass"), pool_size=200)

    def test_missing_password(self) -> None:
        """缺少必填字段 password。"""
        with pytest.raises(ValidationError):
            DatabaseConfig()  # type: ignore[call-arg]


class TestRedisConfig:
    """RedisConfig 测试。"""

    def test_defaults(self) -> None:
        """默认值正确。"""
        config = RedisConfig()
        assert config.host == "localhost"
        assert config.port == 6379
        assert config.db == 0
        assert config.password is None
        assert config.maxmemory == "256mb"
        assert config.max_connections == 50
        assert config.socket_timeout == 5.0
        assert config.socket_connect_timeout == 5.0
        assert config.health_check_interval == 30
        assert config.decode_responses is True

    def test_with_password(self) -> None:
        """带密码配置。"""
        config = RedisConfig(password=SecretStr("redis_pass"))
        assert isinstance(config.password, SecretStr)
        assert config.password.get_secret_value() == "redis_pass"

    def test_db_out_of_range(self) -> None:
        """db 编号超出范围。"""
        with pytest.raises(ValidationError):
            RedisConfig(db=16)
        with pytest.raises(ValidationError):
            RedisConfig(db=-1)

    def test_port_out_of_range(self) -> None:
        """端口超出范围。"""
        with pytest.raises(ValidationError):
            RedisConfig(port=0)


class TestOKXConfig:
    """OKXConfig 测试。"""

    def test_defaults(self) -> None:
        """默认值正确。"""
        config = OKXConfig()
        assert config.simulated == 1
        assert config.rest_url == "https://www.okx.com"
        assert config.timeout_seconds == 10
        assert config.api_key.get_secret_value() == ""

    def test_credentials_are_secret_str(self) -> None:
        """凭证字段为 SecretStr。"""
        config = OKXConfig(
            api_key=SecretStr("my_key"),
            api_secret=SecretStr("my_secret"),
            api_passphrase=SecretStr("my_passphrase"),
        )
        assert isinstance(config.api_key, SecretStr)
        assert isinstance(config.api_secret, SecretStr)
        assert isinstance(config.api_passphrase, SecretStr)
        assert config.api_key.get_secret_value() == "my_key"

    def test_credentials_repr_masked(self) -> None:
        """凭证的 repr 显示 **********。"""
        config = OKXConfig(
            api_key=SecretStr("my_key"),
            api_secret=SecretStr("my_secret"),
            api_passphrase=SecretStr("my_passphrase"),
        )
        assert "my_key" not in repr(config)
        assert "my_secret" not in repr(config)
        assert "my_passphrase" not in repr(config)

    def test_has_credentials_false_empty(self) -> None:
        """空凭证返回 False。"""
        config = OKXConfig()
        assert config.has_credentials() is False

    def test_has_credentials_false_partial(self) -> None:
        """部分凭证返回 False。"""
        config = OKXConfig(api_key=SecretStr("key"), api_secret=SecretStr("secret"))
        assert config.has_credentials() is False

    def test_has_credentials_true(self) -> None:
        """完整凭证返回 True。"""
        config = OKXConfig(
            api_key=SecretStr("key"),
            api_secret=SecretStr("secret"),
            api_passphrase=SecretStr("passphrase"),
        )
        assert config.has_credentials() is True

    def test_simulated_validator_valid(self) -> None:
        """simulated 0 和 1 合法。"""
        assert OKXConfig(simulated=0).simulated == 0
        assert OKXConfig(simulated=1).simulated == 1

    def test_simulated_validator_invalid(self) -> None:
        """simulated 非 0/1 被拒绝。"""
        with pytest.raises(ValidationError):
            OKXConfig(simulated=2)
        with pytest.raises(ValidationError):
            OKXConfig(simulated=-1)

    def test_timeout_out_of_range(self) -> None:
        """超时时间超出范围。"""
        with pytest.raises(ValidationError):
            OKXConfig(timeout_seconds=0)
        with pytest.raises(ValidationError):
            OKXConfig(timeout_seconds=200)


class TestTradingConfig:
    """TradingConfig 测试。"""

    def test_defaults(self) -> None:
        """默认值正确。"""
        config = TradingConfig()
        assert config.symbol == "XRP-USDT-SWAP"
        assert config.position_mode == "net"
        assert config.leverage == 3
        assert config.margin_mode == "cross"

    def test_valid_values(self) -> None:
        """合法值通过校验。"""
        config = TradingConfig(
            symbol="BTC-USDT-SWAP",
            position_mode="long_short",
            leverage=20,
            margin_mode="isolated",
        )
        assert config.symbol == "BTC-USDT-SWAP"
        assert config.leverage == 20

    def test_leverage_out_of_range(self) -> None:
        """杠杆超出范围。"""
        with pytest.raises(ValidationError):
            TradingConfig(leverage=0)
        with pytest.raises(ValidationError):
            TradingConfig(leverage=101)

    def test_invalid_position_mode(self) -> None:
        """非法持仓模式。"""
        with pytest.raises(ValidationError):
            TradingConfig(position_mode="hedge")  # type: ignore[arg-type]

    def test_invalid_margin_mode(self) -> None:
        """非法保证金模式。"""
        with pytest.raises(ValidationError):
            TradingConfig(margin_mode="partial")  # type: ignore[arg-type]


class TestRiskConfig:
    """RiskConfig 测试。"""

    def test_valid_config(self) -> None:
        """合法配置通过校验。"""
        config = RiskConfig(
            max_position_size=100,
            max_daily_loss_pct=5.0,
            max_drawdown_pct=15.0,
            circuit_breaker_threshold=3,
        )
        assert config.max_position_size == 100
        assert config.max_daily_loss_pct == 5.0

    def test_all_fields_required(self) -> None:
        """所有字段均为必填。"""
        with pytest.raises(ValidationError):
            RiskConfig()  # type: ignore[call-arg]

    def test_max_position_size_must_be_positive(self) -> None:
        """max_position_size 必须为正数。"""
        with pytest.raises(ValidationError):
            RiskConfig(
                max_position_size=0,
                max_daily_loss_pct=5.0,
                max_drawdown_pct=15.0,
                circuit_breaker_threshold=3,
            )

    def test_max_daily_loss_pct_zero_rejected(self) -> None:
        """max_daily_loss_pct 必须大于 0。"""
        with pytest.raises(ValidationError):
            RiskConfig(
                max_position_size=100,
                max_daily_loss_pct=0,
                max_drawdown_pct=15.0,
                circuit_breaker_threshold=3,
            )

    def test_max_drawdown_pct_over_100_rejected(self) -> None:
        """max_drawdown_pct 不能超过 100。"""
        with pytest.raises(ValidationError):
            RiskConfig(
                max_position_size=100,
                max_daily_loss_pct=5.0,
                max_drawdown_pct=101.0,
                circuit_breaker_threshold=3,
            )

    def test_circuit_breaker_zero_rejected(self) -> None:
        """circuit_breaker_threshold 必须为正数。"""
        with pytest.raises(ValidationError):
            RiskConfig(
                max_position_size=100,
                max_daily_loss_pct=5.0,
                max_drawdown_pct=15.0,
                circuit_breaker_threshold=0,
            )


class TestDashboardConfig:
    """DashboardConfig 测试。"""

    def test_defaults(self) -> None:
        """默认值正确。"""
        config = DashboardConfig()
        assert config.enabled is False
        assert config.host == "0.0.0.0"
        assert config.port == 8080

    def test_port_out_of_range(self) -> None:
        """端口超出范围。"""
        with pytest.raises(ValidationError):
            DashboardConfig(port=0)
        with pytest.raises(ValidationError):
            DashboardConfig(port=70000)


class TestMonitoringConfig:
    """MonitoringConfig 测试。"""

    def test_defaults(self) -> None:
        """默认值正确。"""
        config = MonitoringConfig()
        assert config.enabled is False
        assert config.metrics_interval_seconds == 5
        assert config.notification_channels == []

    def test_with_channels(self) -> None:
        """带通知渠道配置。"""
        config = MonitoringConfig(
            enabled=True,
            notification_channels=["telegram", "email"],
        )
        assert config.enabled is True
        assert config.notification_channels == ["telegram", "email"]

    def test_interval_out_of_range(self) -> None:
        """采集间隔超出范围。"""
        with pytest.raises(ValidationError):
            MonitoringConfig(metrics_interval_seconds=0)
        with pytest.raises(ValidationError):
            MonitoringConfig(metrics_interval_seconds=301)


class TestSystemConfig:
    """SystemConfig 测试。"""

    @staticmethod
    def _make_valid_config(
        environment: Literal["development", "test", "paper", "live"] = "development",
        with_okx_credentials: bool = False,
    ) -> SystemConfig:
        """创建合法的 SystemConfig 实例。"""
        if with_okx_credentials:
            okx = OKXConfig(
                api_key=SecretStr("key123"),
                api_secret=SecretStr("secret123"),
                api_passphrase=SecretStr("pass123"),
                simulated=1,
            )
        else:
            okx = OKXConfig(simulated=1)
        return SystemConfig(
            environment=environment,
            database=DatabaseConfig(password=SecretStr("dbpass123")),
            risk=RiskConfig(
                max_position_size=100,
                max_daily_loss_pct=5.0,
                max_drawdown_pct=15.0,
                circuit_breaker_threshold=3,
            ),
            okx=okx,
        )

    def test_valid_development(self) -> None:
        """development 环境合法配置。"""
        config = self._make_valid_config("development")
        assert config.environment == "development"
        assert config.app_name == "xpr"
        assert config.database.password.get_secret_value() == "dbpass123"

    def test_valid_test_env(self) -> None:
        """test 环境合法配置。"""
        config = self._make_valid_config("test")
        assert config.environment == "test"

    def test_paper_without_credentials_rejected(self) -> None:
        """paper 环境缺少 OKX 凭证被拒绝（TDS-134）。"""
        with pytest.raises(ValidationError) as exc_info:
            self._make_valid_config("paper", with_okx_credentials=False)
        assert "paper" in str(exc_info.value).lower() or "凭证" in str(exc_info.value)

    def test_live_without_credentials_rejected(self) -> None:
        """live 环境缺少 OKX 凭证被拒绝（TDS-134）。"""
        with pytest.raises(ValidationError) as exc_info:
            self._make_valid_config("live", with_okx_credentials=False)
        assert "live" in str(exc_info.value).lower() or "凭证" in str(exc_info.value)

    def test_paper_with_credentials_accepted(self) -> None:
        """paper 环境带 OKX 凭证通过校验。"""
        config = self._make_valid_config("paper", with_okx_credentials=True)
        assert config.environment == "paper"
        assert config.okx.has_credentials() is True

    def test_live_with_credentials_accepted(self) -> None:
        """live 环境带 OKX 凭证通过校验。"""
        config = self._make_valid_config("live", with_okx_credentials=True)
        assert config.environment == "live"
        assert config.okx.has_credentials() is True

    def test_development_without_credentials_accepted(self) -> None:
        """development 环境允许无 OKX 凭证。"""
        config = self._make_valid_config("development", with_okx_credentials=False)
        assert config.okx.has_credentials() is False

    def test_invalid_environment(self) -> None:
        """非法环境名被拒绝。"""
        with pytest.raises(ValidationError):
            SystemConfig.model_validate(
                {
                    "environment": "staging",
                    "database": {"password": "pass"},
                    "risk": {
                        "max_position_size": 100,
                        "max_daily_loss_pct": 5.0,
                        "max_drawdown_pct": 15.0,
                        "circuit_breaker_threshold": 3,
                    },
                }
            )

    def test_missing_database_rejected(self) -> None:
        """缺少 database 被拒绝。"""
        with pytest.raises(ValidationError):
            SystemConfig(  # type: ignore[call-arg]
                environment="development",
                risk=RiskConfig(
                    max_position_size=100,
                    max_daily_loss_pct=5.0,
                    max_drawdown_pct=15.0,
                    circuit_breaker_threshold=3,
                ),
            )

    def test_missing_risk_rejected(self) -> None:
        """缺少 risk 被拒绝。"""
        with pytest.raises(ValidationError):
            SystemConfig(  # type: ignore[call-arg]
                environment="development",
                database=DatabaseConfig(password=SecretStr("pass")),
            )

    def test_extra_field_rejected(self) -> None:
        """未知字段被拒绝。"""
        with pytest.raises(ValidationError):
            SystemConfig.model_validate(
                {
                    "environment": "development",
                    "database": {"password": "pass"},
                    "risk": {
                        "max_position_size": 100,
                        "max_daily_loss_pct": 5.0,
                        "max_drawdown_pct": 15.0,
                        "circuit_breaker_threshold": 3,
                    },
                    "unknown_field": "value",
                }
            )

    def test_to_safe_dict_masks_secrets(self) -> None:
        """to_safe_dict 输出中 SecretStr 变为 **********。"""
        config = self._make_valid_config("development", with_okx_credentials=True)
        safe = config.to_safe_dict()
        assert safe["okx"]["api_key"] == "**********"
        assert safe["okx"]["api_secret"] == "**********"
        assert safe["okx"]["api_passphrase"] == "**********"
        assert safe["database"]["password"] == "**********"
        assert "key123" not in str(safe)
        assert "secret123" not in str(safe)
        assert "dbpass123" not in str(safe)

    def test_to_safe_dict_preserves_non_secrets(self) -> None:
        """to_safe_dict 保留非敏感字段。"""
        config = self._make_valid_config("development")
        safe = config.to_safe_dict()
        assert safe["environment"] == "development"
        assert safe["database"]["host"] == "localhost"
        assert safe["database"]["port"] == 5432
        assert safe["trading"]["symbol"] == "XRP-USDT-SWAP"

    def test_to_masked_dict_masks_secrets(self) -> None:
        """to_masked_dict 输出中 SecretStr 变为 ***。"""
        config = self._make_valid_config("development", with_okx_credentials=True)
        masked = config.to_masked_dict()
        assert masked["okx"]["api_key"] == "***"
        assert masked["okx"]["api_secret"] == "***"
        assert masked["database"]["password"] == "***"
        assert "key123" not in str(masked)

    def test_to_masked_dict_preserves_non_secrets(self) -> None:
        """to_masked_dict 保留非敏感字段。"""
        config = self._make_valid_config("development")
        masked = config.to_masked_dict()
        assert masked["environment"] == "development"
        assert masked["database"]["host"] == "localhost"
        assert masked["trading"]["leverage"] == 3


class TestMaskSecretsRecursive:
    """_mask_secrets_recursive 辅助函数测试。"""

    def test_dict_with_secret_str(self) -> None:
        """字典中的 SecretStr 被替换为 ***。"""
        data: dict[str, object] = {"key": SecretStr("value"), "name": "xpr"}
        result = _mask_secrets_recursive(data)
        assert result["key"] == "***"
        assert result["name"] == "xpr"

    def test_nested_dict(self) -> None:
        """嵌套字典递归脱敏。"""
        data: dict[str, object] = {
            "okx": {"api_key": SecretStr("secret")},
            "host": "localhost",
        }
        result = _mask_secrets_recursive(data)
        assert result["okx"]["api_key"] == "***"
        assert result["host"] == "localhost"

    def test_list_with_secret_str(self) -> None:
        """列表中的 SecretStr 被替换。"""
        data: list[object] = [SecretStr("a"), "b", 123]
        result = _mask_secrets_recursive(data)
        assert result[0] == "***"
        assert result[1] == "b"
        assert result[2] == 123

    def test_plain_value_unchanged(self) -> None:
        """非 SecretStr 值不变。"""
        assert _mask_secrets_recursive("hello") == "hello"
        assert _mask_secrets_recursive(42) == 42
        assert _mask_secrets_recursive(None) is None

    def test_empty_dict(self) -> None:
        """空字典返回空字典。"""
        assert _mask_secrets_recursive({}) == {}

    def test_empty_list(self) -> None:
        """空列表返回空列表。"""
        assert _mask_secrets_recursive([]) == []
