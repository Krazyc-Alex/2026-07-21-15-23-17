"""配置 Schema — Pydantic 模型定义。

依据 TDS-131（Pydantic models 含校验）、TDS-132（缺失必填配置报错）、
TDS-133（密钥不出现在日志中）、TDS-134（paper/live 凭证物理隔离）。

使用 pydantic.SecretStr 存储敏感字段（API Key/Secret/Passphrase/Password），
SecretStr 的 __repr__ 和 __str__ 返回 "**********"，天然防止日志泄露（TDS-133）。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator


class _BaseConfigModel(BaseModel):
    """所有配置模型的基类。

    禁止未知字段（extra="forbid"），防止 YAML 拼写错误被静默忽略（TDS-132）。
    """

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class LoggingConfig(_BaseConfigModel):
    """日志配置。

    依据 TDS-190（JSON 格式）、CODE-082~086（日志级别）。
    M3 扩展：按模块级别配置（AC4）、文件轮转策略、异步日志（TDS-193）。

    Attributes:
        level: 全局日志级别。
        format: 日志格式（json/console）。
        file_path: 日志文件路径，None 表示只输出到 stdout。
        max_file_size_mb: 单个日志文件最大大小（MB），按大小轮转时使用。
        backup_count: 保留的日志文件备份数。
        module_levels: 按模块独立配置日志级别（AC4），键为模块名，值为级别。
        rotation_type: 文件轮转策略（size=按大小，time=按时间）。
        rotation_when: 时间轮转单位（S/M/H/D/MIDNIGHT），仅 rotation_type=time 时生效。
        rotation_interval: 时间轮转间隔数量，仅 rotation_type=time 时生效。
        use_async: 是否使用异步日志（QueueHandler/QueueListener），依据 TDS-193。
        date_format: 时间戳格式字符串。
    """

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    format: Literal["json", "console"] = "json"
    file_path: str | None = None
    max_file_size_mb: int = Field(default=100, ge=1, le=1024)
    backup_count: int = Field(default=5, ge=1, le=100)
    module_levels: dict[str, str] = Field(default_factory=dict)
    rotation_type: Literal["size", "time"] = "size"
    rotation_when: Literal["S", "M", "H", "D", "MIDNIGHT"] = "MIDNIGHT"
    rotation_interval: int = Field(default=1, ge=1)
    use_async: bool = True
    date_format: str = "%Y-%m-%dT%H:%M:%S.%fZ"

    @field_validator("module_levels")
    @classmethod
    def validate_module_levels(cls, v: dict[str, str]) -> dict[str, str]:
        """校验模块级别值必须为有效日志级别。

        Args:
            v: 模块级别字典。

        Returns:
            校验后的字典。

        Raises:
            ValueError: 级别值不在允许列表中。
        """
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        for module, level in v.items():
            if level.upper() not in valid_levels:
                raise ValueError(
                    f"模块 '{module}' 的日志级别 '{level}' 无效，"
                    f"支持: {', '.join(sorted(valid_levels))}"
                )
        # 统一转为大写
        return {k: v_.upper() for k, v_ in v.items()}


class DatabaseConfig(_BaseConfigModel):
    """PostgreSQL 数据库配置。

    依据 TDS-174（连接池 min=5, max=20）、DB-076（连接池健康检查间隔 300s）、
    DB-127（生产环境 SSL/TLS 连接）。

    Attributes:
        host: 数据库主机。
        port: 数据库端口。
        name: 数据库名。
        user: 数据库用户。
        password: 数据库密码（SecretStr，日志中显示 **********）。
        pool_size: 连接池最小连接数（min_size，依据 DB-076=5）。
        max_overflow: 连接池最大溢出连接数（max_size - pool_size，依据 DB-076=15→max=20）。
        pool_timeout: 从连接池获取连接的超时时间（秒，依据 DB-076=30）。
        pool_recycle: 连接回收间隔（秒），防止长时间空闲连接失效（依据 DB-076=300）。
        pool_pre_ping: 取出连接前执行轻量健康检查，检测失效连接。
        ssl_mode: SSL 模式（生产必填 require，依据 DB-127），None 表示不强制。
        echo: 是否输出 SQL 日志（开发环境使用）。
    """

    host: str = "localhost"
    port: int = Field(default=5432, ge=1, le=65535)
    name: str = "xpr"
    user: str = "xpr"
    password: SecretStr
    pool_size: int = Field(default=5, ge=1, le=100)
    max_overflow: int = Field(default=15, ge=0, le=100)
    pool_timeout: int = Field(default=30, ge=1, le=300)
    pool_recycle: int = Field(default=300, ge=0, le=86400)
    pool_pre_ping: bool = True
    ssl_mode: str | None = None
    echo: bool = False

    @property
    def url(self) -> str:
        """异步数据库连接 URL（含密码明文，禁止记录到日志）。"""
        return self._build_url()

    @property
    def url_masked(self) -> str:
        """脱敏的数据库连接 URL（可安全记录到日志）。"""
        base = f"postgresql+asyncpg://{self.user}:***@{self.host}:{self.port}/{self.name}"
        return base + self._ssl_query

    def _build_url(self) -> str:
        """构造数据库连接 URL（含密码明文）。"""
        base = (
            f"postgresql+asyncpg://{self.user}:"
            f"{self.password.get_secret_value()}"
            f"@{self.host}:{self.port}/{self.name}"
        )
        return base + self._ssl_query

    @property
    def _ssl_query(self) -> str:
        """SSL 查询参数片段（依据 DB-127）。"""
        if self.ssl_mode:
            return f"?ssl=require&sslmode={self.ssl_mode}"
        return ""


class RedisConfig(_BaseConfigModel):
    """Redis 缓存配置。

    依据 TDS-025~028（Redis 用途）、DB-090~103（Redis 数据结构与连接管理）。

    Attributes:
        host: Redis 主机。
        port: Redis 端口。
        db: Redis 数据库编号。
        password: Redis 密码（None 表示无密码，依据 TDS-133 脱敏）。
        maxmemory: Redis 最大内存。
        max_connections: 连接池最大连接数（依据 DB-098 连接复用）。
        socket_timeout: Socket 读写超时（秒）。
        socket_connect_timeout: Socket 连接超时（秒）。
        health_check_interval: 连接健康检查间隔（秒，依据 DB-100 锁续期/连接有效性）。
        decode_responses: 是否自动解码响应为 str（True 便于 JSON 序列化）。
    """

    host: str = "localhost"
    port: int = Field(default=6379, ge=1, le=65535)
    db: int = Field(default=0, ge=0, le=15)
    password: SecretStr | None = None
    maxmemory: str = "256mb"
    max_connections: int = Field(default=50, ge=1, le=1000)
    socket_timeout: float = Field(default=5.0, gt=0, le=60)
    socket_connect_timeout: float = Field(default=5.0, gt=0, le=60)
    health_check_interval: int = Field(default=30, ge=1, le=300)
    decode_responses: bool = True


class OKXConfig(_BaseConfigModel):
    """OKX 交易所 API 配置。

    依据 TDS-060~065（REST 客户端设计）、TDS-134（paper/live 凭证隔离）。

    敏感字段（api_key/api_secret/api_passphrase）使用 SecretStr，
    日志中自动显示为 **********（依据 TDS-133、CODE-090）。

    Attributes:
        api_key: API Key（SecretStr）。
        api_secret: API Secret（SecretStr）。
        api_passphrase: API Passphrase（SecretStr）。
        simulated: 0=实盘, 1=模拟盘。
        rest_url: REST API 基础 URL。
        ws_public_url: WebSocket 公有频道 URL。
        ws_private_url: WebSocket 私有频道 URL。
        timeout_seconds: API 请求超时时间（秒）。
    """

    api_key: SecretStr = SecretStr("")
    api_secret: SecretStr = SecretStr("")
    api_passphrase: SecretStr = SecretStr("")
    simulated: int = Field(default=1, ge=0, le=1)
    rest_url: str = "https://www.okx.com"
    ws_public_url: str = "wss://ws.okx.com:8443/ws/v5/public"
    ws_private_url: str = "wss://ws.okx.com:8443/ws/v5/private"
    timeout_seconds: int = Field(default=10, ge=1, le=120)

    @field_validator("simulated")
    @classmethod
    def validate_simulated(cls, v: int) -> int:
        """simulated 只能为 0（实盘）或 1（模拟盘）。"""
        if v not in (0, 1):
            raise ValueError("simulated 必须为 0（实盘）或 1（模拟盘）")
        return v

    def has_credentials(self) -> bool:
        """检查是否已配置 API 凭证。

        Returns:
            True 如果三个凭证字段均非空。
        """
        return (
            self.api_key.get_secret_value() != ""
            and self.api_secret.get_secret_value() != ""
            and self.api_passphrase.get_secret_value() != ""
        )


class TradingConfig(_BaseConfigModel):
    """交易参数配置。

    依据 MASTER-020~026（交易参数）、OKX-099（单向持仓）。

    Attributes:
        symbol: 交易标的（如 XRP-USDT-SWAP）。
        position_mode: 持仓模式（net=单向，long_short=双向）。
        leverage: 杠杆倍数（1-100）。
        margin_mode: 保证金模式（cross=全仓，isolated=逐仓）。
    """

    symbol: str = "XRP-USDT-SWAP"
    position_mode: Literal["net", "long_short"] = "net"
    leverage: int = Field(default=3, ge=1, le=100)
    margin_mode: Literal["cross", "isolated"] = "cross"


class RiskConfig(_BaseConfigModel):
    """风控参数配置。

    依据 RISK-010~050（风控规范）、TDS-090~095（风控引擎设计）。

    Attributes:
        max_position_size: 最大持仓量（张）。
        max_daily_loss_pct: 日最大亏损比例（%）。
        max_drawdown_pct: 最大回撤比例（%）。
        circuit_breaker_threshold: 熔断触发阈值（连续亏损次数）。
    """

    max_position_size: int = Field(ge=1)
    max_daily_loss_pct: float = Field(gt=0, le=100)
    max_drawdown_pct: float = Field(gt=0, le=100)
    circuit_breaker_threshold: int = Field(ge=1)


class DashboardConfig(_BaseConfigModel):
    """Dashboard 配置（M15 填充）。

    Attributes:
        enabled: 是否启用 Dashboard。
        host: 监听地址。
        port: 监听端口。
    """

    enabled: bool = False
    host: str = "0.0.0.0"
    port: int = Field(default=8080, ge=1, le=65535)


class MonitoringConfig(_BaseConfigModel):
    """监控告警配置（M17 填充）。

    Attributes:
        enabled: 是否启用监控。
        metrics_interval_seconds: 指标采集间隔（秒）。
        notification_channels: 通知渠道列表。
    """

    enabled: bool = False
    metrics_interval_seconds: int = Field(default=5, ge=1, le=300)
    notification_channels: list[str] = Field(default_factory=list)


class SystemConfig(_BaseConfigModel):
    """系统顶层配置。

    依据 TDS-130（配置优先级）、TDS-131（Pydantic 校验）、TDS-134（凭证隔离）。

    通过 Pydantic 校验确保所有必填字段存在且合法（TDS-132）。
    密钥字段使用 SecretStr，日志中自动脱敏（TDS-133）。

    Attributes:
        environment: 运行环境（development/test/paper/live）。
        app_name: 应用名称。
        trading: 交易参数。
        okx: OKX API 配置。
        database: 数据库配置。
        redis: Redis 配置。
        risk: 风控参数。
        logging: 日志配置。
        dashboard: Dashboard 配置。
        monitoring: 监控配置。
    """

    environment: Literal["development", "test", "paper", "live"]
    app_name: str = "xpr"
    trading: TradingConfig = Field(default_factory=TradingConfig)
    okx: OKXConfig = Field(default_factory=OKXConfig)
    database: DatabaseConfig
    redis: RedisConfig = Field(default_factory=RedisConfig)
    risk: RiskConfig
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)

    @model_validator(mode="after")
    def validate_credentials_for_environment(self) -> SystemConfig:
        """根据环境校验 OKX 凭证（TDS-134）。

        paper 和 live 环境必须配置完整的 OKX API 凭证。
        development 和 test 环境允许空凭证（无 OKX 连接）。

        Raises:
            ValueError: paper/live 环境缺少 OKX 凭证。
        """
        if self.environment in ("paper", "live") and not self.okx.has_credentials():
            raise ValueError(
                f"环境 '{self.environment}' 需要完整的 OKX API 凭证 "
                f"(api_key, api_secret, api_passphrase)，"
                f"请通过环境变量或 .env 文件配置"
            )
        return self

    def to_safe_dict(self) -> dict[str, Any]:
        """返回脱敏的配置字典（可安全记录到日志）。

        SecretStr 字段输出为 "**********"，非敏感字段正常输出。
        依据 TDS-133（密钥不出现在日志中）。

        Returns:
            脱敏后的配置字典。
        """
        result: dict[str, Any] = self.model_dump(mode="json")
        return result

    def to_masked_dict(self) -> dict[str, Any]:
        """返回部分脱敏的配置字典（显示字段结构，隐藏密钥值）。

        与 to_safe_dict 类似，但 SecretStr 字段输出 "***" 而非 "**********"。
        用于调试和日志输出。

        Returns:
            部分脱敏后的配置字典。
        """
        data: dict[str, Any] = self.model_dump(mode="python")
        masked: dict[str, Any] = _mask_secrets_recursive(data)
        return masked


def _mask_secrets_recursive(data: Any) -> Any:
    """递归将 SecretStr 值替换为简短脱敏标记。

    Args:
        data: 原始数据（可能包含 SecretStr）。

    Returns:
        脱敏后的数据。
    """
    if isinstance(data, dict):
        return {k: _mask_secrets_recursive(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_mask_secrets_recursive(item) for item in data]
    if isinstance(data, SecretStr):
        return "***"
    return data
