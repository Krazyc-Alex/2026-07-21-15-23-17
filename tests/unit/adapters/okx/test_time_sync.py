"""TimeSync 测试（OKX-029/030，Step 1 纯逻辑）。"""

from __future__ import annotations

import re

from xpr.adapters.okx.time_sync import MAX_OFFSET_MS, TimeSync


class _FakeClock:
    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


class TestTimeSync:
    """时间同步器测试。"""

    def test_update_computes_offset(self) -> None:
        clock = _FakeClock(1_000_000.0)
        ts = TimeSync(get_local_ms=clock)
        ts.update_from_server_ts(1_000_500)  # server 比 local 快 500ms
        assert ts.offset_ms == 500

    def test_now_ms_aligned(self) -> None:
        clock = _FakeClock(1_000_000.0)
        ts = TimeSync(get_local_ms=clock)
        ts.update_from_server_ts(1_000_500)
        clock.advance(100)
        assert ts.now_ms() == 1_000_600

    def test_now_iso_format(self) -> None:
        clock = _FakeClock(0.0)
        ts = TimeSync(get_local_ms=clock)
        ts.update_from_server_ts(1_600_000_000_000)  # 2020-09-13T12:26:40Z
        iso = ts.now_iso()
        assert iso.endswith("Z")
        # ISO8601 UTC 毫秒格式：YYYY-MM-DDTHH:MM:SS.mmmZ（OKX-024）。
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", iso)

    def test_exceeds_max_offset_true(self) -> None:
        clock = _FakeClock(1_000_000.0)
        ts = TimeSync(get_local_ms=clock)
        ts.update_from_server_ts(1_000_000 + MAX_OFFSET_MS + 1)
        assert ts.exceeds_max_offset() is True

    def test_exceeds_max_offset_false(self) -> None:
        clock = _FakeClock(1_000_000.0)
        ts = TimeSync(get_local_ms=clock)
        ts.update_from_server_ts(1_000_000 + MAX_OFFSET_MS - 1)
        assert ts.exceeds_max_offset() is False

    def test_zero_offset_by_default(self) -> None:
        ts = TimeSync(get_local_ms=_FakeClock(123.0))
        assert ts.offset_ms == 0
