"""配置加载器 — 多环境配置管理。

依据 TDS-130（配置优先级：默认 < 文件 < 环境变量）、TDS-131（Pydantic 校验）、
TDS-132（缺失必填配置报错）。

加载流程：
    1. 加载 .env 文件到 os.environ（不覆盖已有环境变量，依据 python-dotenv 行为）
    2. 加载 default.yaml → 基础配置字典
    3. 加载 {environment}.yaml → 深度合并覆盖
    4. 应用环境变量覆盖（XPR_ 前缀 + __ 分隔符，仅覆盖 schema 中已定义的路径）
    5. Pydantic SystemConfig 校验

优先级（低 → 高）：
    default.yaml < {environment}.yaml < .env < 系统环境变量
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from xpr.infrastructure.config.exceptions import (
    ConfigError,
    ConfigFileNotFoundError,
    ConfigValidationError,
)
from xpr.infrastructure.config.schema import SystemConfig

# 环境变量前缀
_ENV_PREFIX: str = "XPR_"

# 环境变量嵌套分隔符
_ENV_SEPARATOR: str = "__"

# 非配置类环境变量（不作为配置覆盖参与校验）
_RESERVED_ENV_VARS: frozenset[str] = frozenset(
    {
        "XPR_RUNTIME_MODE",
    }
)


class ConfigLoader:
    """多环境配置加载器。

    支持四套环境配置文件（development/test/paper/live），
    通过 YAML 文件 + .env + 环境变量三层覆盖实现配置外部化（TDS-130）。

    依据 TDS-130~135、CODE-102（可调参数通过配置注入）。
    """

    def __init__(
        self,
        config_dir: str | Path,
        env_file: str | Path | None = None,
    ) -> None:
        """初始化配置加载器。

        Args:
            config_dir: YAML 配置文件目录（如 deploy/config/）。
            env_file: .env 文件路径，None 表示不加载 .env 文件。
        """
        self._config_dir = Path(config_dir)
        self._env_file = Path(env_file) if env_file is not None else None

    def load(self, environment: str) -> SystemConfig:
        """加载并校验配置。

        依据 TDS-130 优先级链加载配置，依据 TDS-132 校验必填字段。

        Args:
            environment: 环境名称（development/test/paper/live）。

        Returns:
            校验通过的 SystemConfig 实例。

        Raises:
            ConfigFileNotFoundError: 配置文件未找到。
            ConfigValidationError: 配置校验失败。
        """
        # Step 1: 加载 .env 文件（不覆盖已有环境变量）
        if self._env_file is not None and self._env_file.exists():
            load_dotenv(self._env_file, override=False)

        # Step 2: 加载 default.yaml
        default_data = self._load_yaml("default.yaml")

        # Step 3: 加载环境配置文件并深度合并
        env_filename = f"{environment}.yaml"
        env_data = self._load_yaml(env_filename)
        merged = self._deep_merge(default_data, env_data)

        # Step 4: 应用环境变量覆盖
        env_overrides = self._collect_env_overrides()
        merged = self._deep_merge(merged, env_overrides)

        # 确保环境标识正确
        merged["environment"] = environment

        # Step 5: Pydantic 校验
        try:
            return SystemConfig(**merged)
        except ValidationError as e:
            errors = e.errors()
            if errors:
                first_error = errors[0]
                field = ".".join(str(loc) for loc in first_error.get("loc", []))
                reason = first_error.get("msg", "未知错误")
                raise ConfigValidationError(field, reason) from e
            raise ConfigValidationError("unknown", str(e)) from e

    def _load_yaml(self, filename: str) -> dict[str, Any]:
        """加载单个 YAML 配置文件。

        Args:
            filename: 文件名（如 "default.yaml"）。

        Returns:
            解析后的配置字典。文件不存在时返回空字典。

        Raises:
            ConfigFileNotFoundError: default.yaml 未找到（必需文件）。
            ConfigError: YAML 解析失败。
        """
        file_path = self._config_dir / filename
        if not file_path.exists():
            if filename == "default.yaml":
                raise ConfigFileNotFoundError(str(file_path))
            # 环境配置文件可选（使用默认配置）
            return {}

        try:
            with file_path.open(encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if data is None:
                return {}
            if not isinstance(data, dict):
                raise ConfigError(f"配置文件格式错误: {filename}，顶层必须为字典")
            return data
        except yaml.YAMLError as e:
            raise ConfigError(f"YAML 解析失败: {filename}: {e}") from e

    @staticmethod
    def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        """深度合并两个字典。

        规则：
        - 两个值均为字典时递归合并
        - 否则 override 的值覆盖 base 的值
        - 不修改原始字典

        Args:
            base: 基础字典。
            override: 覆盖字典。

        Returns:
            合并后的新字典。
        """
        result: dict[str, Any] = {}
        for key, value in base.items():
            result[key] = value
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = ConfigLoader._deep_merge(result[key], value)
            else:
                result[key] = value
        return result

    @staticmethod
    def _collect_env_overrides() -> dict[str, Any]:
        """收集环境变量覆盖。

        遍历 os.environ 中以 XPR_ 开头的变量，解析为嵌套字典。
        仅收集与 SystemConfig schema 字段路径匹配的变量。

        命名规则：
            XPR_FIELD__SUBFIELD → {"field": {"subfield": value}}
            XPR_FIELD → {"field": value}

        Returns:
            环境变量覆盖字典。
        """
        known_paths = _get_model_field_paths(SystemConfig)
        overrides: dict[str, Any] = {}

        for env_key, env_value in os.environ.items():
            if not env_key.startswith(_ENV_PREFIX):
                continue
            if env_key in _RESERVED_ENV_VARS:
                continue

            # 解析环境变量名为配置路径
            stripped = env_key[len(_ENV_PREFIX) :]
            parts = stripped.lower().split(_ENV_SEPARATOR)
            path = tuple(parts)

            # 仅应用 schema 中已定义的路径
            if path not in known_paths:
                continue

            _set_nested(overrides, parts, env_value)

        return overrides


def _get_model_field_paths(
    model: type[BaseModel],
    prefix: tuple[str, ...] = (),
) -> set[tuple[str, ...]]:
    """递归获取 Pydantic 模型的所有字段路径。

    Args:
        model: Pydantic 模型类。
        prefix: 当前路径前缀（用于递归）。

    Returns:
        所有字段路径的集合，每个路径是一个元组。
    """
    paths: set[tuple[str, ...]] = set()
    for field_name, field_info in model.model_fields.items():
        current_path = prefix + (field_name,)
        paths.add(current_path)

        # 递归处理嵌套 BaseModel
        annotation = field_info.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            paths.update(_get_model_field_paths(annotation, current_path))

        # 处理 Optional[BaseModel]（如 SecretStr | None 不会被匹配）
        # pydantic 2.x 中 annotation 可能是 Union 类型
        annotation_str = str(annotation)
        if "BaseModel" in annotation_str and not isinstance(annotation, type):
            # 尝试从 Union 中提取 BaseModel 子类
            args = getattr(annotation, "__args__", ())
            for arg in args:
                if isinstance(arg, type) and issubclass(arg, BaseModel):
                    paths.update(_get_model_field_paths(arg, current_path))

    return paths


def _set_nested(data: dict[str, Any], path: list[str], value: str) -> None:
    """在嵌套字典中设置值。

    Args:
        data: 目标字典。
        path: 路径段列表（如 ["database", "host"]）。
        value: 要设置的值。
    """
    current = data
    for part in path[:-1]:
        if part not in current or not isinstance(current[part], dict):
            current[part] = {}
        current = current[part]
    current[path[-1]] = value
