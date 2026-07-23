"""资金安全测试骨架 — conftest.py。

依据 PRD-190~199 资金安全测试场景。
M1 阶段仅骨架，具体测试在 M9/M14 添加。
"""

from __future__ import annotations

import pytest

from xpr.domain.fund_safety.safety_context import FundSafetyContext


@pytest.fixture
def safety_context() -> FundSafetyContext:
    """资金安全上下文 fixture。"""
    return FundSafetyContext()


# M9 阶段添加重复下单检测测试
# M14 阶段添加实盘资金安全验证测试
