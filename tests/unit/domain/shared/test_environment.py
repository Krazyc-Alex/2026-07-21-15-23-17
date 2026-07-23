"""RuntimeMode 枚举测试 — environment.py（P1-2 验收）。

验证三模式属性：BACKTEST/PAPER/LIVE。
"""

from __future__ import annotations

from xpr.domain.shared.environment import RuntimeMode


class TestRuntimeModeValues:
    """RuntimeMode 枚举值测试。"""

    def test_backtest_value(self) -> None:
        # Assert
        assert RuntimeMode.BACKTEST.value == "backtest"

    def test_paper_value(self) -> None:
        # Assert
        assert RuntimeMode.PAPER.value == "paper"

    def test_live_value(self) -> None:
        # Assert
        assert RuntimeMode.LIVE.value == "live"

    def test_three_modes_exist(self) -> None:
        # Assert
        assert len(list(RuntimeMode)) == 3


class TestRuntimeModeProperties:
    """RuntimeMode 属性测试。"""

    def test_is_live_true_for_live(self) -> None:
        # Assert
        assert RuntimeMode.LIVE.is_live is True

    def test_is_live_false_for_others(self) -> None:
        # Assert
        assert RuntimeMode.BACKTEST.is_live is False
        assert RuntimeMode.PAPER.is_live is False

    def test_is_backtest_true_for_backtest(self) -> None:
        # Assert
        assert RuntimeMode.BACKTEST.is_backtest is True

    def test_is_backtest_false_for_others(self) -> None:
        # Assert
        assert RuntimeMode.PAPER.is_backtest is False
        assert RuntimeMode.LIVE.is_backtest is False

    def test_is_paper_true_for_paper(self) -> None:
        # Assert
        assert RuntimeMode.PAPER.is_paper is True

    def test_is_paper_false_for_others(self) -> None:
        # Assert
        assert RuntimeMode.BACKTEST.is_paper is False
        assert RuntimeMode.LIVE.is_paper is False

    def test_involves_real_api_for_paper(self) -> None:
        # Assert
        assert RuntimeMode.PAPER.involves_real_api is True

    def test_involves_real_api_for_live(self) -> None:
        # Assert
        assert RuntimeMode.LIVE.involves_real_api is True

    def test_involves_real_api_false_for_backtest(self) -> None:
        # Assert
        assert RuntimeMode.BACKTEST.involves_real_api is False
