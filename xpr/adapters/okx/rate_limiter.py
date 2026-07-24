"""按端点组的令牌桶限频器（M5 Step 1）。

依据 OKX-045（令牌桶按端点组独立配置容量与填充速率）、OKX-046（无令牌时等待，不直发）、
OKX-047（限频使用率指标，>80% 告警）。

设计要点：
- 每个端点组（market / account / trade / positions / bills，OKX-040~044）拥有独立的
  令牌桶，容量与填充速率可配置。
- 令牌桶基于时间填充（``refill_rate`` 令牌/秒），``acquire`` 在无足够令牌时按缺口
  异步等待，避免触发 OKX 封禁（OKX-045/046）。
- ``get_usage`` 返回已用比例（used/capacity），供上层暴露指标与 WARNING 告警（OKX-047）。
- 时钟通过 ``get_time`` 注入，便于确定性单元测试（无真实 ``sleep`` 需求）。
- 未配置端点组的 ``acquire`` / ``get_usage`` 抛 ``ConfigurationError``（局部异常层次，
  AI-031），不静默。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

from xpr.infrastructure.logging import get_logger

_logger = get_logger(__name__)

# 使用率告警阈值（OKX-047）。
USAGE_WARN_THRESHOLD = 0.8


class RateLimiterError(Exception):
    """限频器异常基类（AI-031，局部层次，非领域异常）。"""


class ConfigurationError(RateLimiterError):
    """限频器配置错误（端点组未配置或参数非法）。"""


@dataclass
class _Bucket:
    capacity: float
    tokens: float
    refill_rate: float  # 令牌/秒
    last_refill: float  # 单调秒


class TokenBucketRateLimiter:
    """按端点组的令牌桶限频器（OKX-045~047）。

    纯逻辑（仅依赖标准库与注入时钟），无网络 IO，可单元测试。
    """

    def __init__(self, get_time: Callable[[], float] | None = None) -> None:
        """初始化限频器。

        Args:
            get_time: 返回单调秒的可调用对象（测试注入假时钟）。默认 ``time.monotonic``。
        """
        self._buckets: dict[str, _Bucket] = {}
        self._get_time = get_time if get_time is not None else time.monotonic

    def configure(
        self, endpoint_group: str, capacity: int, refill_rate_per_sec: float | None = None
    ) -> None:
        """配置某端点组的令牌桶（OKX-045）。

        Args:
            endpoint_group: 端点组名（如 ``trade`` / ``market``）。
            capacity: 桶容量（令牌数）。
            refill_rate_per_sec: 填充速率（令牌/秒）。缺省按容量/2 估算（贴近 OKX 2 秒窗口）。

        Raises:
            ConfigurationError: 容量非正或填充速率非正。
        """
        if capacity <= 0:
            raise ConfigurationError(f"限频桶容量必须为正: {endpoint_group}={capacity}")
        rate = refill_rate_per_sec if refill_rate_per_sec is not None else float(capacity) / 2.0
        if rate <= 0:
            raise ConfigurationError(f"限频填充速率必须为正: {endpoint_group}")
        now = self._get_time()
        self._buckets[endpoint_group] = _Bucket(
            capacity=float(capacity),
            tokens=float(capacity),
            refill_rate=rate,
            last_refill=now,
        )

    def _bucket(self, endpoint_group: str) -> _Bucket:
        bucket = self._buckets.get(endpoint_group)
        if bucket is None:
            raise ConfigurationError(f"未配置端点组限频: {endpoint_group}")
        return bucket

    def _refill(self, bucket: _Bucket, now: float) -> None:
        elapsed = now - bucket.last_refill
        if elapsed <= 0:
            return
        bucket.tokens = min(bucket.capacity, bucket.tokens + elapsed * bucket.refill_rate)
        bucket.last_refill = now

    async def acquire(self, endpoint_group: str, tokens: int = 1) -> None:
        """获取令牌，无足够令牌时异步等待（OKX-045/046）。

        Args:
            endpoint_group: 端点组名。
            tokens: 需要的令牌数（默认 1）。

        Raises:
            ConfigurationError: 端点组未配置或 ``tokens`` 非正。
        """
        if tokens <= 0:
            raise ConfigurationError(f"请求令牌数必须为正: {tokens}")
        bucket = self._bucket(endpoint_group)
        while True:
            now = self._get_time()
            self._refill(bucket, now)
            if bucket.tokens >= tokens:
                bucket.tokens -= tokens
                usage = self.get_usage(endpoint_group)
                if usage >= USAGE_WARN_THRESHOLD:
                    _logger.warning(
                        "okx 限频使用率偏高",
                        endpoint_group=endpoint_group,
                        usage=round(usage, 3),
                    )
                return
            deficit = tokens - bucket.tokens
            wait = deficit / bucket.refill_rate
            await asyncio.sleep(wait)

    def get_usage(self, endpoint_group: str) -> float:
        """返回指定端点组的限频使用率（已用/容量，0.0~1.0，OKX-047）。

        Args:
            endpoint_group: 端点组名。

        Returns:
            使用率（0.0 表示空闲，1.0 表示已满）。

        Raises:
            ConfigurationError: 端点组未配置。
        """
        bucket = self._bucket(endpoint_group)
        now = self._get_time()
        self._refill(bucket, now)
        return 1.0 - (bucket.tokens / bucket.capacity)
