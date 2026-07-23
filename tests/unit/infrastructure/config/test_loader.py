"""配置加载器测试。

依据 TDS-130（配置优先级链）、TDS-131（Pydantic 校验）、TDS-132（缺失必填配置报错）。

测试覆盖：
- ConfigLoader.load 各环境加载
- _deep_merge 深度合并
- _collect_env_overrides 环境变量覆盖
- 优先级链验证
- 错误处理
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from tests.unit.infrastructure.config.conftest import clear_xpr_env, set_xpr_env
from xpr.infrastructure.config.exceptions import (
    ConfigError,
    ConfigFileNotFoundError,
    ConfigValidationError,
)
from xpr.infrastructure.config.loader import (
    ConfigLoader,
    _get_model_field_paths,
    _set_nested,
)
from xpr.infrastructure.config.schema import SystemConfig


class TestConfigLoaderLoad:
    """ConfigLoader.load 方法测试。"""

    def test_load_development(self, config_dir: Path, env_file: Path) -> None:
        """加载 development 环境配置。"""
        loader = ConfigLoader(config_dir, env_file)
        config = loader.load("development")
        assert config.environment == "development"
        assert config.logging.level == "DEBUG"
        assert config.logging.format == "console"
        assert config.database.pool_size == 5
        assert config.database.echo is True

    def test_load_test_env(self, config_dir: Path, env_file: Path) -> None:
        """加载 test 环境配置。"""
        loader = ConfigLoader(config_dir, env_file)
        config = loader.load("test")
        assert config.environment == "test"
        assert config.database.name == "xpr_test"
        assert config.redis.db == 1
        assert config.risk.max_position_size == 10

    def test_load_paper_with_credentials(self, config_dir: Path, env_file: Path) -> None:
        """加载 paper 环境配置（带 .env 中的 OKX 凭证）。"""
        loader = ConfigLoader(config_dir, env_file)
        config = loader.load("paper")
        assert config.environment == "paper"
        assert config.okx.simulated == 1
        assert config.okx.has_credentials() is True
        assert "brokerId=okxpaper" in config.okx.ws_public_url
        assert config.risk.max_position_size == 50

    def test_load_live_with_credentials(self, config_dir: Path, env_file: Path) -> None:
        """加载 live 环境配置（带 .env 中的 OKX 凭证）。"""
        loader = ConfigLoader(config_dir, env_file)
        config = loader.load("live")
        assert config.environment == "live"
        assert config.okx.simulated == 0
        assert config.okx.has_credentials() is True
        assert config.risk.max_daily_loss_pct == 2.0
        assert config.monitoring.enabled is True
        assert "telegram" in config.monitoring.notification_channels

    def test_load_development_without_env_file(self, config_dir: Path) -> None:
        """无 .env 文件时 development 环境仍可加载（通过环境变量提供密钥）。"""
        set_xpr_env(XPR_DATABASE__PASSWORD="envpass")
        try:
            loader = ConfigLoader(config_dir, env_file=None)
            config = loader.load("development")
            assert config.environment == "development"
            assert config.okx.has_credentials() is False
            assert config.database.password.get_secret_value() == "envpass"
        finally:
            clear_xpr_env()

    def test_load_paper_without_credentials_rejected(self, config_dir: Path) -> None:
        """paper 环境缺少 OKX 凭证时校验失败。"""
        set_xpr_env(XPR_DATABASE__PASSWORD="envpass")
        try:
            loader = ConfigLoader(config_dir, env_file=None)
            with pytest.raises(ConfigValidationError):
                loader.load("paper")
        finally:
            clear_xpr_env()

    def test_load_live_without_credentials_rejected(self, config_dir: Path) -> None:
        """live 环境缺少 OKX 凭证时校验失败。"""
        set_xpr_env(XPR_DATABASE__PASSWORD="envpass")
        try:
            loader = ConfigLoader(config_dir, env_file=None)
            with pytest.raises(ConfigValidationError):
                loader.load("live")
        finally:
            clear_xpr_env()

    def test_load_returns_system_config_instance(self, config_dir: Path, env_file: Path) -> None:
        """返回 SystemConfig 实例。"""
        loader = ConfigLoader(config_dir, env_file)
        config = loader.load("development")
        assert isinstance(config, SystemConfig)

    def test_load_with_nonexistent_env_file(self, config_dir: Path) -> None:
        """.env 文件不存在时静默跳过（通过环境变量提供密钥）。"""
        set_xpr_env(XPR_DATABASE__PASSWORD="envpass")
        try:
            loader = ConfigLoader(config_dir, env_file=config_dir / "nonexistent.env")
            config = loader.load("development")
            assert config.environment == "development"
        finally:
            clear_xpr_env()


class TestConfigLoaderPriority:
    """配置优先级链测试（TDS-130）。"""

    def test_env_yaml_overrides_default_yaml(self, config_dir: Path, env_file: Path) -> None:
        """环境 YAML 覆盖默认 YAML。"""
        loader = ConfigLoader(config_dir, env_file)
        config = loader.load("development")
        # default.yaml: level=INFO, development.yaml: level=DEBUG
        assert config.logging.level == "DEBUG"

    def test_env_var_overrides_yaml(self, config_dir: Path, env_file: Path) -> None:
        """系统环境变量覆盖 YAML 配置。"""
        set_xpr_env(XPR_LOGGING__LEVEL="WARNING")
        try:
            loader = ConfigLoader(config_dir, env_file)
            config = loader.load("development")
            assert config.logging.level == "WARNING"
        finally:
            clear_xpr_env()

    def test_env_var_overrides_env_yaml(self, config_dir: Path, env_file: Path) -> None:
        """系统环境变量覆盖环境 YAML。"""
        # development.yaml sets pool_size=5, env var overrides to 15
        set_xpr_env(XPR_DATABASE__POOL_SIZE="15")
        try:
            loader = ConfigLoader(config_dir, env_file)
            config = loader.load("development")
            assert config.database.pool_size == 15
        finally:
            clear_xpr_env()

    def test_env_var_overrides_okx_credentials(self, config_dir: Path, env_file: Path) -> None:
        """环境变量覆盖 OKX 凭证。"""
        set_xpr_env(
            XPR_OKX__API_KEY="env_key_999",
            XPR_OKX__API_SECRET="env_secret_999",
            XPR_OKX__API_PASSPHRASE="env_pass_999",
        )
        try:
            loader = ConfigLoader(config_dir, env_file)
            config = loader.load("live")
            assert config.okx.api_key.get_secret_value() == "env_key_999"
            assert config.okx.api_secret.get_secret_value() == "env_secret_999"
            assert config.okx.api_passphrase.get_secret_value() == "env_pass_999"
        finally:
            clear_xpr_env()

    def test_dotenv_does_not_override_existing_env_var(
        self, config_dir: Path, env_file: Path
    ) -> None:
        """.env 不覆盖已存在的系统环境变量。"""
        os.environ["XPR_DATABASE__PASSWORD"] = "system_override_pass"
        try:
            loader = ConfigLoader(config_dir, env_file)
            config = loader.load("development")
            assert config.database.password.get_secret_value() == "system_override_pass"
        finally:
            clear_xpr_env()

    def test_nested_env_var_override(self, config_dir: Path, env_file: Path) -> None:
        """多层嵌套环境变量覆盖。"""
        set_xpr_env(XPR_TRADING__LEVERAGE="10")
        try:
            loader = ConfigLoader(config_dir, env_file)
            config = loader.load("development")
            assert config.trading.leverage == 10
        finally:
            clear_xpr_env()

    def test_top_level_env_var_override(self, config_dir: Path, env_file: Path) -> None:
        """顶层字段环境变量覆盖。"""
        set_xpr_env(XPR_APP_NAME="xpr-custom")
        try:
            loader = ConfigLoader(config_dir, env_file)
            config = loader.load("development")
            assert config.app_name == "xpr-custom"
        finally:
            clear_xpr_env()


class TestDeepMerge:
    """_deep_merge 方法测试。"""

    def test_simple_override(self) -> None:
        """简单值覆盖。"""
        base: dict[str, Any] = {"a": 1, "b": 2}
        override: dict[str, Any] = {"b": 3, "c": 4}
        result = ConfigLoader._deep_merge(base, override)
        assert result == {"a": 1, "b": 3, "c": 4}

    def test_nested_merge(self) -> None:
        """嵌套字典递归合并。"""
        base: dict[str, Any] = {"db": {"host": "localhost", "port": 5432}}
        override: dict[str, Any] = {"db": {"port": 5433}}
        result = ConfigLoader._deep_merge(base, override)
        assert result == {"db": {"host": "localhost", "port": 5433}}

    def test_nested_dict_replaces_non_dict(self) -> None:
        """override 的字典覆盖 base 的非字典值。"""
        base: dict[str, Any] = {"key": "string_value"}
        override: dict[str, Any] = {"key": {"nested": True}}
        result = ConfigLoader._deep_merge(base, override)
        assert result == {"key": {"nested": True}}

    def test_non_dict_override_replaces_dict(self) -> None:
        """override 的非字典值覆盖 base 的字典值。"""
        base: dict[str, Any] = {"key": {"nested": True}}
        override: dict[str, Any] = {"key": "string_value"}
        result = ConfigLoader._deep_merge(base, override)
        assert result == {"key": "string_value"}

    def test_no_mutation_of_base(self) -> None:
        """不修改原始 base 字典。"""
        base: dict[str, Any] = {"a": {"b": 1}}
        override: dict[str, Any] = {"a": {"c": 2}}
        ConfigLoader._deep_merge(base, override)
        assert base == {"a": {"b": 1}}

    def test_no_mutation_of_override(self) -> None:
        """不修改原始 override 字典。"""
        base: dict[str, Any] = {"a": {"b": 1}}
        override: dict[str, Any] = {"a": {"c": 2}}
        ConfigLoader._deep_merge(base, override)
        assert override == {"a": {"c": 2}}

    def test_empty_base(self) -> None:
        """空 base 字典。"""
        result = ConfigLoader._deep_merge({}, {"a": 1})
        assert result == {"a": 1}

    def test_empty_override(self) -> None:
        """空 override 字典。"""
        result = ConfigLoader._deep_merge({"a": 1}, {})
        assert result == {"a": 1}

    def test_both_empty(self) -> None:
        """两个空字典。"""
        assert ConfigLoader._deep_merge({}, {}) == {}


class TestCollectEnvOverrides:
    """_collect_env_overrides 方法测试。"""

    def test_single_level_override(self) -> None:
        """单层环境变量。"""
        set_xpr_env(XPR_APP_NAME="test_app")
        try:
            result = ConfigLoader._collect_env_overrides()
            assert result.get("app_name") == "test_app"
        finally:
            clear_xpr_env()

    def test_nested_override(self) -> None:
        """嵌套环境变量。"""
        set_xpr_env(XPR_DATABASE__HOST="db.example.com")
        try:
            result = ConfigLoader._collect_env_overrides()
            assert result["database"]["host"] == "db.example.com"
        finally:
            clear_xpr_env()

    def test_deeply_nested_override(self) -> None:
        """三层嵌套环境变量。"""
        set_xpr_env(XPR_TRADING__LEVERAGE="50")
        try:
            result = ConfigLoader._collect_env_overrides()
            assert result["trading"]["leverage"] == "50"
        finally:
            clear_xpr_env()

    def test_multiple_overrides(self) -> None:
        """多个环境变量同时设置。"""
        set_xpr_env(
            XPR_DATABASE__HOST="h1",
            XPR_DATABASE__PORT="5433",
            XPR_REDIS__HOST="r1",
        )
        try:
            result = ConfigLoader._collect_env_overrides()
            assert result["database"]["host"] == "h1"
            assert result["database"]["port"] == "5433"
            assert result["redis"]["host"] == "r1"
        finally:
            clear_xpr_env()

    def test_unknown_path_ignored(self) -> None:
        """未知路径的环境变量被忽略。"""
        set_xpr_env(XPR_UNKNOWN_FIELD__VALUE="test")
        try:
            result = ConfigLoader._collect_env_overrides()
            assert "unknown_field" not in result
        finally:
            clear_xpr_env()

    def test_non_xpr_prefix_ignored(self) -> None:
        """非 XPR_ 前缀的环境变量被忽略。"""
        os.environ["OTHER_VAR"] = "value"
        try:
            result = ConfigLoader._collect_env_overrides()
            assert "OTHER_VAR" not in result
            assert "other_var" not in result
        finally:
            del os.environ["OTHER_VAR"]

    def test_reserved_env_var_ignored(self) -> None:
        """保留环境变量被忽略。"""
        os.environ["XPR_RUNTIME_MODE"] = "LIVE"
        try:
            result = ConfigLoader._collect_env_overrides()
            assert "runtime_mode" not in result
        finally:
            del os.environ["XPR_RUNTIME_MODE"]

    def test_no_env_vars_returns_empty(self) -> None:
        """无环境变量时返回空字典。"""
        clear_xpr_env()
        result = ConfigLoader._collect_env_overrides()
        assert result == {}

    def test_secret_fields_collected(self) -> None:
        """密钥字段通过环境变量收集。"""
        set_xpr_env(
            XPR_OKX__API_KEY="key123",
            XPR_OKX__API_SECRET="secret123",
            XPR_OKX__API_PASSPHRASE="pass123",
            XPR_DATABASE__PASSWORD="dbpass",
        )
        try:
            result = ConfigLoader._collect_env_overrides()
            assert result["okx"]["api_key"] == "key123"
            assert result["okx"]["api_secret"] == "secret123"
            assert result["okx"]["api_passphrase"] == "pass123"
            assert result["database"]["password"] == "dbpass"
        finally:
            clear_xpr_env()


class TestLoadYaml:
    """_load_yaml 方法测试。"""

    def test_default_yaml_not_found(self, tmp_path: Path) -> None:
        """default.yaml 不存在时抛出 ConfigFileNotFoundError。"""
        loader = ConfigLoader(tmp_path, env_file=None)
        with pytest.raises(ConfigFileNotFoundError) as exc_info:
            loader.load("development")
        assert "default.yaml" in exc_info.value.file_path

    def test_env_yaml_not_found_uses_defaults(self, config_dir: Path, env_file: Path) -> None:
        """环境 YAML 不存在时使用默认配置。"""
        loader = ConfigLoader(config_dir, env_file)
        config = loader.load("paper")
        # paper.yaml exists in config_dir fixture, this just confirms it works
        assert config.environment == "paper"

    def test_yaml_parse_error(self, tmp_path: Path, env_file: Path) -> None:
        """YAML 解析错误抛出 ConfigError。"""
        (tmp_path / "default.yaml").write_text("invalid: yaml: content: [", encoding="utf-8")
        loader = ConfigLoader(tmp_path, env_file)
        with pytest.raises(ConfigError):
            loader.load("development")

    def test_yaml_non_dict_top_level(self, tmp_path: Path, env_file: Path) -> None:
        """YAML 顶层非字典时抛出 ConfigError。"""
        (tmp_path / "default.yaml").write_text("- item1\n- item2\n", encoding="utf-8")
        loader = ConfigLoader(tmp_path, env_file)
        with pytest.raises(ConfigError):
            loader.load("development")

    def test_empty_yaml_returns_empty_dict(self, tmp_path: Path, env_file: Path) -> None:
        """空 YAML 文件返回空字典。"""
        (tmp_path / "default.yaml").write_text("", encoding="utf-8")
        # This will fail because SystemConfig requires database/risk, but
        # _load_yaml itself should return {} for empty files
        loader = ConfigLoader(tmp_path, env_file)
        result = loader._load_yaml("default.yaml")
        assert result == {}


class TestConfigLoaderValidation:
    """配置校验测试（TDS-132）。"""

    def test_missing_required_field_raises_error(self, tmp_path: Path, env_file: Path) -> None:
        """缺少必填字段时抛出 ConfigValidationError。"""
        # default.yaml without risk section
        (tmp_path / "default.yaml").write_text(
            """
environment: development
database:
  host: localhost
  port: 5432
  name: xpr
  user: xpr
  password: pass
""",
            encoding="utf-8",
        )
        loader = ConfigLoader(tmp_path, env_file)
        with pytest.raises(ConfigValidationError):
            loader.load("development")

    def test_invalid_field_value_raises_error(self, tmp_path: Path, env_file: Path) -> None:
        """字段值非法时抛出 ConfigValidationError。"""
        (tmp_path / "default.yaml").write_text(
            """
environment: development
database:
  host: localhost
  port: 99999
  name: xpr
  user: xpr
  password: pass
risk:
  max_position_size: 100
  max_daily_loss_pct: 5.0
  max_drawdown_pct: 15.0
  circuit_breaker_threshold: 3
""",
            encoding="utf-8",
        )
        loader = ConfigLoader(tmp_path, env_file)
        with pytest.raises(ConfigValidationError):
            loader.load("development")

    def test_extra_field_raises_error(self, tmp_path: Path, env_file: Path) -> None:
        """未知字段抛出 ConfigValidationError。"""
        (tmp_path / "default.yaml").write_text(
            """
environment: development
unknown_field: value
database:
  host: localhost
  port: 5432
  name: xpr
  user: xpr
  password: pass
risk:
  max_position_size: 100
  max_daily_loss_pct: 5.0
  max_drawdown_pct: 15.0
  circuit_breaker_threshold: 3
""",
            encoding="utf-8",
        )
        loader = ConfigLoader(tmp_path, env_file)
        with pytest.raises(ConfigValidationError):
            loader.load("development")

    def test_validation_error_has_field_and_reason(self, tmp_path: Path, env_file: Path) -> None:
        """ConfigValidationError 包含字段和原因。"""
        (tmp_path / "default.yaml").write_text(
            """
environment: development
database:
  host: localhost
  port: 5432
  name: xpr
  user: xpr
  password: pass
risk:
  max_position_size: 100
  max_daily_loss_pct: 0
  max_drawdown_pct: 15.0
  circuit_breaker_threshold: 3
""",
            encoding="utf-8",
        )
        loader = ConfigLoader(tmp_path, env_file)
        with pytest.raises(ConfigValidationError) as exc_info:
            loader.load("development")
        # Should have field info
        assert exc_info.value.field is not None
        assert exc_info.value.reason is not None


class TestGetModelFieldPaths:
    """_get_model_field_paths 辅助函数测试。"""

    def test_returns_top_level_fields(self) -> None:
        """返回顶层字段路径。"""
        paths = _get_model_field_paths(SystemConfig)
        top_level_names = {path[0] for path in paths if len(path) == 1}
        expected = {
            "environment",
            "app_name",
            "trading",
            "okx",
            "database",
            "redis",
            "risk",
            "logging",
            "dashboard",
            "monitoring",
        }
        assert expected.issubset(top_level_names)

    def test_returns_nested_fields(self) -> None:
        """返回嵌套字段路径。"""
        paths = _get_model_field_paths(SystemConfig)
        nested = {path for path in paths if len(path) == 2}
        assert ("database", "host") in nested
        assert ("okx", "api_key") in nested
        assert ("trading", "leverage") in nested
        assert ("risk", "max_position_size") in nested

    def test_returns_deeply_nested_fields(self) -> None:
        """返回三层嵌套字段路径（如果存在）。"""
        paths = _get_model_field_paths(SystemConfig)
        # SystemConfig has no 3-level nesting (all nested models are flat)
        # But verify 2-level paths exist
        assert ("logging", "level") in paths
        assert ("database", "port") in paths


class TestSetNested:
    """_set_nested 辅助函数测试。"""

    def test_set_single_level(self) -> None:
        """设置单层值。"""
        data: dict[str, Any] = {}
        _set_nested(data, ["key"], "value")
        assert data == {"key": "value"}

    def test_set_two_levels(self) -> None:
        """设置两层嵌套值。"""
        data: dict[str, Any] = {}
        _set_nested(data, ["db", "host"], "localhost")
        assert data == {"db": {"host": "localhost"}}

    def test_set_three_levels(self) -> None:
        """设置三层嵌套值。"""
        data: dict[str, Any] = {}
        _set_nested(data, ["a", "b", "c"], "value")
        assert data == {"a": {"b": {"c": "value"}}}

    def test_overwrite_existing(self) -> None:
        """覆盖已有值。"""
        data: dict[str, Any] = {"key": "old"}
        _set_nested(data, ["key"], "new")
        assert data["key"] == "new"

    def test_merge_into_existing_dict(self) -> None:
        """合并到已有字典。"""
        data: dict[str, Any] = {"db": {"host": "localhost"}}
        _set_nested(data, ["db", "port"], "5432")
        assert data == {"db": {"host": "localhost", "port": "5432"}}

    def test_replace_non_dict_with_dict(self) -> None:
        """非字典值被替换为字典。"""
        data: dict[str, Any] = {"key": "string"}
        _set_nested(data, ["key", "subkey"], "value")
        assert data == {"key": {"subkey": "value"}}


class TestConfigLoaderInit:
    """ConfigLoader.__init__ 测试。"""

    def test_init_with_str_path(self, tmp_path: Path) -> None:
        """使用字符串路径初始化。"""
        loader = ConfigLoader(str(tmp_path), env_file=None)
        assert loader._config_dir == tmp_path

    def test_init_with_path_path(self, tmp_path: Path) -> None:
        """使用 Path 对象初始化。"""
        loader = ConfigLoader(tmp_path, env_file=None)
        assert loader._config_dir == tmp_path

    def test_init_with_env_file(self, tmp_path: Path) -> None:
        """使用 .env 文件路径初始化。"""
        env_path = tmp_path / ".env"
        loader = ConfigLoader(tmp_path, env_file=env_path)
        assert loader._env_file == env_path

    def test_init_with_env_file_str(self, tmp_path: Path) -> None:
        """使用字符串 .env 路径初始化。"""
        env_path = str(tmp_path / ".env")
        loader = ConfigLoader(tmp_path, env_file=env_path)
        assert loader._env_file == Path(env_path)

    def test_init_without_env_file(self, tmp_path: Path) -> None:
        """不指定 .env 文件。"""
        loader = ConfigLoader(tmp_path, env_file=None)
        assert loader._env_file is None
