"""M9 趋势模型（应用层，S4 / DP-4 / DP-5 / ADR-018）。

`TrendModel` 消费 15m（入场周期）+ 1h（趋势上下文）双周期 `Candle` 窗口，
调用 Step 9.2 的 EMA 纯函数，输出 `TrendDecision`（方向 + 强度 + 理由），
为 Step 9.4 `SignalGenerator` 提供输入。

依据 Step 9.3 Scope Freeze 与 M9 契约：
- **本步骤不生成 `Signal`**，也不触碰任何执行组件（`TradingEngine` / `OrderRequest` /
  `RiskGate` / `Position` / `MarketDataPort`）；趋势判断 ≠ 信号生成 ≠ 执行。
- 纯计算、无 IO、无日志依赖、无状态缓存；相同输入恒得相同输出（AC-TM-02）。
- 仅依赖 domain（`Candle` / `SignalDirection`）、应用层指标（`ema`）与 `StrategyConfig`；
  不 import 任何端口 / 适配器 / 基础设施 / 入口（AC-TM-01 / G-4）。

双周期规则（冻结）：
- 1H 趋势过滤：``close > EMA(trend_ema_period)`` → 上行偏向（内部以 `SignalDirection.LONG` 承载）；
  ``close < EMA`` → 下行偏向（`SignalDirection.SHORT` 承载）；相等 → NEUTRAL。
- 15m 入场：``EMA(ema_fast) > EMA(ema_slow)`` → 多头入场偏向（`LONG` 承载）；``<`` → 空头入场偏向
  （`SHORT` 承载）；相等 → NEUTRAL。
- 方向合成：H1 上行 + M15 多头 → LONG；H1 下行 + M15 空头 → SHORT；否则 NEUTRAL（抑制下发）。
- 强度：基于 15m EMA 偏离度 ``|fast - slow| / close`` 经 `strength_scale` 归一化并夹取 [0, 1]。
- 失败安全：任一窗口不足（EMA 无法播种）→ 返回 NEUTRAL（Runner 不应崩溃，§5）。

注：中间「偏向」复用以 `SignalDirection` 承载（上行=LONG / 下行=SHORT），不另立方向枚举
（遵循 Step 9.3「不创建新的 Direction」）；只有最终 `TrendDecision.direction` 才是交易方向。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.market.candle import Candle
from xpr.domain.strategy.signal import SignalDirection
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.indicators import ema


@dataclass(frozen=True)
class TrendDecision:
    """趋势判断结果（应用层，9.4 SignalGenerator 的输入）。

    仅描述「方向 + 强度 + 理由」，不直接表达执行意图；`Signal` 由 9.4 构造。

    Attributes:
        direction: 趋势方向（LONG / SHORT / NEUTRAL），复用 domain `SignalDirection`。
        strength: 归一化强度，``Decimal("0") <= strength <= Decimal("1")``。
        reason: 人类可读的判定理由（确定性，便于审计与日志）。
    """

    direction: SignalDirection
    strength: Decimal
    reason: str


class TrendModel:
    """双周期趋势模型（应用层纯计算）。

    依据 `StrategyConfig` 中的周期与强度尺度，将 15m/1h 双周期 K 线窗口融合为
    单一 `TrendDecision`。无状态、无副作用。
    """

    def __init__(self, config: StrategyConfig) -> None:
        """构造趋势模型。

        Args:
            config: 策略配置（含 15m EMA 快慢线周期、1h 趋势 EMA 周期、强度归一化尺度）。
        """
        self._config = config

    def evaluate(
        self,
        candles_15m: Sequence[Candle],
        candles_1h: Sequence[Candle],
    ) -> TrendDecision:
        """评估双周期窗口，输出趋势判定。

        链路：``Candle Window → TrendModel → TrendDecision → (9.4) SignalGenerator``。

        Args:
            candles_15m: 15m 入场周期 K 线窗口（收盘价用于 EMA12/EMA26 交叉）。
            candles_1h: 1h 趋势上下文 K 线窗口（收盘价用于 EMA200 趋势过滤）。

        Returns:
            `TrendDecision`：方向 / 强度 / 理由。窗口不足或周期方向冲突时返回 NEUTRAL
            （强度 0，reason 说明原因），绝不抛异常、绝不崩溃。
        """
        h1_trend = self._h1_trend(candles_1h)
        if h1_trend is None:
            return TrendDecision(
                direction=SignalDirection.NEUTRAL,
                strength=Decimal(0),
                reason="insufficient_h1_window",
            )

        m15 = self._m15_indicators(candles_15m)
        if m15 is None:
            return TrendDecision(
                direction=SignalDirection.NEUTRAL,
                strength=Decimal(0),
                reason="insufficient_m15_window",
            )
        fast, slow = m15

        m15_entry = self._entry_from(fast, slow)
        direction = self._combine(h1_trend, m15_entry)
        if direction is SignalDirection.NEUTRAL:
            return TrendDecision(
                direction=SignalDirection.NEUTRAL,
                strength=Decimal(0),
                reason=self._neutral_reason(h1_trend, m15_entry),
            )

        strength = self._strength(fast, slow, candles_15m[-1].close_price)
        return TrendDecision(
            direction=direction,
            strength=strength,
            reason=self._action_reason(direction),
        )

    # --- 内部纯函数 ---

    def _h1_trend(self, candles_1h: Sequence[Candle]) -> SignalDirection | None:
        """1h 趋势过滤：收盘价相对 EMA(trend_ema_period)。

        中间偏向以 `SignalDirection` 承载（上行=LONG / 下行=SHORT），非交易方向。

        Returns:
            上行偏向(LONG) / 下行偏向(SHORT) / 无偏向(NEUTRAL)；窗口不足返回 ``None``。
        """
        if not candles_1h:
            return None
        closes = [c.close_price for c in candles_1h]
        ema_values = ema(closes, self._config.trend_ema_period)
        if not ema_values:
            return None
        last_ema = ema_values[-1]
        last_close = closes[-1]
        if last_close > last_ema:
            return SignalDirection.LONG
        if last_close < last_ema:
            return SignalDirection.SHORT
        return SignalDirection.NEUTRAL

    def _m15_indicators(
        self, candles_15m: Sequence[Candle]
    ) -> tuple[list[Decimal], list[Decimal]] | None:
        """计算 15m EMA 快线 / 慢线。

        Returns:
            ``(fast_ema, slow_ema)``；任一窗口不足返回 ``None``。
        """
        if not candles_15m:
            return None
        closes = [c.close_price for c in candles_15m]
        fast = ema(closes, self._config.ema_fast_period)
        slow = ema(closes, self._config.ema_slow_period)
        if not fast or not slow:
            return None
        return fast, slow

    @staticmethod
    def _entry_from(fast: list[Decimal], slow: list[Decimal]) -> SignalDirection:
        """15m 入场偏向：快线相对慢线。

        中间偏向以 `SignalDirection` 承载（多头=LONG / 空头=SHORT），非交易方向。

        Returns:
            多头入场偏向(LONG) / 空头入场偏向(SHORT) / 无交叉(NEUTRAL)。
        """
        last_fast = fast[-1]
        last_slow = slow[-1]
        if last_fast > last_slow:
            return SignalDirection.LONG
        if last_fast < last_slow:
            return SignalDirection.SHORT
        return SignalDirection.NEUTRAL

    @staticmethod
    def _combine(h1: SignalDirection, m15: SignalDirection) -> SignalDirection:
        """合成最终方向。

        - H1 上行(LONG) + M15 多头(LONG) → LONG
        - H1 下行(SHORT) + M15 空头(SHORT) → SHORT
        - 其余（含 H1 无偏向 / M15 无交叉 / 方向冲突）→ NEUTRAL
        """
        if h1 is SignalDirection.LONG and m15 is SignalDirection.LONG:
            return SignalDirection.LONG
        if h1 is SignalDirection.SHORT and m15 is SignalDirection.SHORT:
            return SignalDirection.SHORT
        return SignalDirection.NEUTRAL

    def _strength(
        self, fast: list[Decimal], slow: list[Decimal], last_close: Decimal
    ) -> Decimal:
        """基于 15m EMA 偏离度归一化强度到 [0, 1]。

        公式：``strength = min(|fast - slow| / close / strength_scale, 1)``。
        """
        deviation = (fast[-1] - slow[-1]) / last_close
        raw = abs(deviation) / self._config.strength_scale
        if raw > Decimal(1):
            return Decimal(1)
        return raw

    @staticmethod
    def _neutral_reason(h1: SignalDirection, m15: SignalDirection) -> str:
        """NEUTRAL 理由（确定性，便于审计）。"""
        if h1 is SignalDirection.NEUTRAL:
            return "h1_no_trend_bias"
        if m15 is SignalDirection.NEUTRAL:
            return "m15_no_cross"
        return "trend_entry_misaligned"

    def _action_reason(self, direction: SignalDirection) -> str:
        """LONG / SHORT 理由（含周期参数，便于溯源）。"""
        fast = self._config.ema_fast_period
        slow = self._config.ema_slow_period
        if direction is SignalDirection.LONG:
            return f"h1_uptrend+m15_ema{fast}_above_ema{slow}"
        return f"h1_downtrend+m15_ema{fast}_below_ema{slow}"
