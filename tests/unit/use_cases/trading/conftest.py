"""M8 交易核心单元测试 fixtures。

提供 ``engine`` fixture（基于 ``build_harness`` 的引擎实例），供各测试模块复用。
"""

from __future__ import annotations

import pytest

from xpr.use_cases.trading.engine import TradingEngine

from .factories import build_harness


@pytest.fixture
def engine() -> TradingEngine:
    """构造 TradingEngine（默认空规则）。"""
    return build_harness().engine
