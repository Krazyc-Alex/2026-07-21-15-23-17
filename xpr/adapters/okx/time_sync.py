"""OKX 服务器时间同步器（M5 Step 1）。

依据 OKX-029（客户端与服务器偏差 < 100ms）、OKX-030（启动校准 + 每 10 分钟复校）。

设计要点：
- 本模块只承载**纯逻辑**：持有 ``offset_ms``（server - local）并提供
  ``now_ms`` / ``now_iso`` 对齐接口；实际的 ``GET /api/v5/public/time`` IO 由
  调用方（Step 3 的 ``OKXRestClient``）执行后，将服务器毫秒时间戳传入
  ``update_from_server_ts``，保持 Step 1 零 IO、可单元测试。
- ``now_iso`` 输出 ISO8601 UTC（如 ``2026-07-21T12:00:00.000Z``），用于签名时间戳。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime

# 允许的最大时钟偏差（毫秒），超出应触发告警（OKX-029）。
MAX_OFFSET_MS = 100


class TimeSync:
    """OKX 服务器时间同步器（纯逻辑，无 IO）。

    持有时钟偏移量，将本地时间对齐到 OKX 服务器时间，供签名与超时判断使用。
    """

    def __init__(self, get_local_ms: Callable[[], float] | None = None) -> None:
        """初始化时间同步器。

        Args:
            get_local_ms: 返回本地毫秒时间戳的可调用对象（测试可注入假时钟）。
                默认使用 ``time.time``。
        """
        self._offset_ms: int = 0
        self._get_local_ms = (
            get_local_ms if get_local_ms is not None else lambda: float(time.time() * 1000)
        )

    @property
    def offset_ms(self) -> int:
        """当前时钟偏移量（server - local，毫秒）。"""
        return self._offset_ms

    def update_from_server_ts(self, server_ts_ms: int) -> None:
        """用服务器时间戳更新偏移量（OKX-030）。

        Args:
            server_ts_ms: OKX 服务器返回的毫秒时间戳（``data[0].ts``）。
        """
        local_ts_ms = self._get_local_ms()
        self._offset_ms = int(server_ts_ms - local_ts_ms)

    def now_ms(self) -> int:
        """返回对齐后的毫秒时间戳。

        Returns:
            与 OKX 服务器对齐的毫秒时间戳。
        """
        return int(self._get_local_ms() + self._offset_ms)

    def now_iso(self) -> str:
        """返回对齐后的 ISO8601 UTC 时间戳，用于 REST 签名（OKX-024）。

        Returns:
            形如 ``2026-07-21T12:00:00.000Z`` 的时间戳字符串。
        """
        aligned_s = self.now_ms() / 1000.0
        dt = datetime.fromtimestamp(aligned_s, tz=UTC)
        # OKX 要求毫秒级时间戳（3 位小数），如 2026-07-21T12:00:00.000Z（OKX-024）。
        return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"

    def exceeds_max_offset(self) -> bool:
        """判断当前偏移是否超出允许阈值（OKX-029）。

        Returns:
            True 如果 ``|offset_ms| > MAX_OFFSET_MS``。
        """
        return abs(self._offset_ms) > MAX_OFFSET_MS
