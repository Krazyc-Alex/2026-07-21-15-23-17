"""领域常量测试 — constants.py。

验证交易参数、合约规格、周期定义。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.shared.constants import (
    BASE_CURRENCY,
    CANDLE_1H_MS,
    CANDLE_15M_MS,
    CONTRACT_VALUE,
    DEFAULT_LEVERAGE,
    DEFAULT_MARGIN_MODE,
    DEFAULT_MAX_DAILY_LOSS,
    DEFAULT_MAX_DRAWDOWN,
    DEFAULT_MAX_POSITION_RATIO,
    INSTRUMENT_TYPE,
    INTERVAL_1H,
    INTERVAL_15M,
    LOT_SIZE,
    MAX_LEVERAGE,
    MAX_ORDER_SIZE,
    MIN_ORDER_SIZE,
    MS_PER_SECOND,
    POSITION_MODE,
    QUOTE_CURRENCY,
    SUPPORTED_INTERVALS,
    TICK_SIZE,
    TRADING_SYMBOL,
    WS_HEARTBEAT_INTERVAL_MS,
    WS_RECONNECT_DELAY_MS,
)


class TestTradingSymbol:
    """交易标的常量测试。"""

    def test_trading_symbol(self) -> None:
        assert TRADING_SYMBOL == "XRP-USDT-SWAP"

    def test_base_currency(self) -> None:
        assert BASE_CURRENCY == "XRP"

    def test_quote_currency(self) -> None:
        assert QUOTE_CURRENCY == "USDT"

    def test_instrument_type(self) -> None:
        assert INSTRUMENT_TYPE == "SWAP"


class TestIntervals:
    """K 线周期常量测试。"""

    def test_interval_15m(self) -> None:
        assert INTERVAL_15M == "15m"

    def test_interval_1h(self) -> None:
        assert INTERVAL_1H == "1H"

    def test_supported_intervals_contains_both(self) -> None:
        assert INTERVAL_15M in SUPPORTED_INTERVALS
        assert INTERVAL_1H in SUPPORTED_INTERVALS

    def test_supported_intervals_size(self) -> None:
        assert len(SUPPORTED_INTERVALS) == 2


class TestPositionMode:
    """持仓模式常量测试。"""

    def test_position_mode_net(self) -> None:
        assert POSITION_MODE == "net"


class TestLeverage:
    """杠杆常量测试。"""

    def test_default_leverage(self) -> None:
        assert DEFAULT_LEVERAGE == 3

    def test_max_leverage(self) -> None:
        assert MAX_LEVERAGE == 100

    def test_default_margin_mode(self) -> None:
        assert DEFAULT_MARGIN_MODE == "cross"


class TestContractSpec:
    """合约规格常量测试。"""

    def test_contract_value(self) -> None:
        assert Decimal("100") == CONTRACT_VALUE

    def test_tick_size(self) -> None:
        assert Decimal("0.0001") == TICK_SIZE

    def test_lot_size(self) -> None:
        assert Decimal("1") == LOT_SIZE

    def test_min_order_size(self) -> None:
        assert Decimal("1") == MIN_ORDER_SIZE

    def test_max_order_size(self) -> None:
        assert Decimal("100000") == MAX_ORDER_SIZE


class TestRiskDefaults:
    """风控默认值测试。"""

    def test_default_max_daily_loss(self) -> None:
        assert Decimal("5") == DEFAULT_MAX_DAILY_LOSS

    def test_default_max_drawdown(self) -> None:
        assert Decimal("15") == DEFAULT_MAX_DRAWDOWN

    def test_default_max_position_ratio(self) -> None:
        assert Decimal("30") == DEFAULT_MAX_POSITION_RATIO


class TestTimeConstants:
    """时间常量测试。"""

    def test_ms_per_second(self) -> None:
        assert MS_PER_SECOND == 1000

    def test_candle_15m_ms(self) -> None:
        assert CANDLE_15M_MS == 15 * 60 * 1000

    def test_candle_1h_ms(self) -> None:
        assert CANDLE_1H_MS == 60 * 60 * 1000

    def test_ws_reconnect_delay_ms(self) -> None:
        assert WS_RECONNECT_DELAY_MS == 1000

    def test_ws_heartbeat_interval_ms(self) -> None:
        assert WS_HEARTBEAT_INTERVAL_MS == 15000
