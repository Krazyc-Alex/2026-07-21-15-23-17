"""M9 信号生成器（应用层，S4 / DP-2 / ADR-018）。

`SignalGenerator` 消费 `TrendDecision` + 最新 `Candle` + `StrategyConfig`，
将「策略判断结果」转换为领域 `Signal`（`domain.strategy.Signal`），
为 Step 9.5 `StrategyRunner` → `TradingEngine.on_signal()` 提供输入。

依据 Step 9.4 Scope Freeze：
- **IN**：`TrendDecision` / `Candle` / `StrategyConfig` → 生成 domain `Signal`。
- **OUT（禁止）**：不调用 `TradingEngine`、不引入下单端口、不构造下单请求、
  不修改 `Signal` domain、不加入 `signal_id` / Indicator 字段、不处理仓位 sizing。
- 信号生成只负责「判断结果 → 领域信号对象」的纯转换；无 IO、无状态、无副作用。
- 可操作过滤（AC-SG-03 / AC-SG-04）：方向为 `NEUTRAL` 或 `strength <= 0` 时返回 ``None``，
  避免将中性 / 零强度判定送入 M8 `TradingEngine.on_signal()`。

方向映射（AC-SG-03）：LONG → `SignalDirection.LONG`、SHORT → `SignalDirection.SHORT`、
NEUTRAL → ``None``（不构造 Signal）。
"""

from __future__ import annotations

from xpr.domain.market.candle import Candle
from xpr.domain.strategy.signal import Signal, SignalDirection
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.trend_model import TrendDecision


class SignalGenerator:
    """将趋势判定转换为领域信号（应用层纯转换）。

    仅做「判定 → 信号」映射，不持有任何执行语义；可操作判定才产出 `Signal`，
    其余（中性 / 零强度）返回 ``None`` 由上层 `StrategyRunner` 抑制下发。
    """

    def __init__(self, config: StrategyConfig) -> None:
        """构造信号生成器。

        Args:
            config: 策略配置（提供信号 `symbol` 等上下文）。
        """
        self._config = config

    def generate(self, decision: TrendDecision, candle: Candle) -> Signal | None:
        """由趋势判定生成领域信号；非可操作判定返回 ``None``。

        链路：``TrendDecision + Candle → SignalGenerator → domain Signal → (9.5) TradingEngine``。

        Args:
            decision: 趋势判定（方向 / 强度 / 理由）。
            candle: 触发信号的周期 K 线（提供收盘价 / 时间戳 / 周期来源）。

        Returns:
            可操作 `Signal`（LONG / SHORT 且 ``strength > 0``）；否则 ``None``
            （NEUTRAL 或 ``strength <= 0`` 抑制，避免进入 M8 闭环）。
        """
        if not self._is_actionable(decision):
            return None
        return Signal(
            symbol=self._config.symbol,
            direction=decision.direction,
            strength=decision.strength,
            interval=candle.to_interval_string(),
            close_price=candle.close_price,
            timestamp=candle.close_time,
            reason=decision.reason,
        )

    @staticmethod
    def _is_actionable(decision: TrendDecision) -> bool:
        """可操作判定：方向非中性且强度严格大于 0（AC-SG-03 / AC-SG-04）。"""
        return decision.direction is not SignalDirection.NEUTRAL and decision.strength > 0
