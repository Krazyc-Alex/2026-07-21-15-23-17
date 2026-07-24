"""TokenBucketRateLimiter 测试（OKX-045/047，AC6）。"""

from __future__ import annotations

import asyncio

import pytest

from xpr.adapters.okx.rate_limiter import ConfigurationError, TokenBucketRateLimiter


class _ManualClock:
    def __init__(self, t: float = 1000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


class TestTokenBucketRateLimiter:
    """令牌桶限频器测试。"""

    def test_configure_and_usage_starts_full(self) -> None:
        limiter = TokenBucketRateLimiter(get_time=_ManualClock())
        limiter.configure("trade", capacity=10)
        assert limiter.get_usage("trade") == 0.0

    async def test_acquire_consumes_token(self) -> None:
        limiter = TokenBucketRateLimiter(get_time=_ManualClock())
        limiter.configure("trade", capacity=10)
        await limiter.acquire("trade")
        assert limiter.get_usage("trade") == pytest.approx(0.1)

    async def test_concurrent_acquire_all_succeed(self) -> None:
        limiter = TokenBucketRateLimiter(get_time=_ManualClock())
        limiter.configure("trade", capacity=100, refill_rate_per_sec=1000.0)
        results: list[object] = await asyncio.gather(*[limiter.acquire("trade") for _ in range(50)])
        assert len(results) == 50
        assert limiter.get_usage("trade") == pytest.approx(0.5)

    async def test_acquire_waits_and_refills(self, monkeypatch: pytest.MonkeyPatch) -> None:
        clock = _ManualClock()
        limiter = TokenBucketRateLimiter(get_time=clock)
        limiter.configure("trade", capacity=1, refill_rate_per_sec=1.0)
        await limiter.acquire("trade")  # tokens 1 -> 0
        assert limiter.get_usage("trade") == pytest.approx(1.0)

        # 注入假 sleep：直接推进时钟，使等待路径触发令牌填充（确定性，无真实等待）。
        async def fake_sleep(dt: float) -> None:
            clock.advance(dt)

        monkeypatch.setattr(asyncio, "sleep", fake_sleep)
        await limiter.acquire("trade")  # 计算等待 1.0s → 填充 1 令牌 → 成功
        assert limiter.get_usage("trade") == pytest.approx(1.0)

    def test_unconfigured_group_raises(self) -> None:
        limiter = TokenBucketRateLimiter(get_time=_ManualClock())
        with pytest.raises(ConfigurationError):
            limiter.get_usage("unknown")

    async def test_unconfigured_acquire_raises(self) -> None:
        limiter = TokenBucketRateLimiter(get_time=_ManualClock())
        with pytest.raises(ConfigurationError):
            await limiter.acquire("unknown")

    def test_negative_capacity_rejected(self) -> None:
        limiter = TokenBucketRateLimiter(get_time=_ManualClock())
        with pytest.raises(ConfigurationError):
            limiter.configure("trade", capacity=0)
