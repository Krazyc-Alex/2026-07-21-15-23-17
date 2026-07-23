"""领域常量 — 交易参数、合约规格、周期定义。

所有硬编码常量集中在此文件（AI-029、B8）。
依据 MASTER-020~026（交易参数）、OKX-040~060（XRP-USDT-SWAP 合约规格）。

注意：
    - 密钥、URL 等环境相关配置不在常量中，通过配置文件管理（M2）。
    - 风控阈值通过配置文件管理，此处仅定义枚举和默认值。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.shared.types import Interval, Percentage, Price, Quantity, Symbol

# === 交易标的（MASTER-020）===

TRADING_SYMBOL: Symbol = Symbol("XRP-USDT-SWAP")
"""主交易标的：XRP-USDT 永续合约。"""

BASE_CURRENCY: str = "XRP"
"""基础币种。"""

QUOTE_CURRENCY: str = "USDT"
"""计价币种。"""

INSTRUMENT_TYPE: str = "SWAP"
"""合约类型：永续合约。"""

# === K 线周期（MASTER-021）===

INTERVAL_15M: Interval = Interval("15m")
"""15 分钟 K 线 — 入场执行周期。"""

INTERVAL_1H: Interval = Interval("1H")
"""1 小时 K 线 — 趋势判断周期。"""

SUPPORTED_INTERVALS: frozenset[Interval] = frozenset({INTERVAL_15M, INTERVAL_1H})
"""系统支持的 K 线周期集合。"""

# === 持仓模式（MASTER-023）===

POSITION_MODE: str = "net"
"""持仓模式：单向（net）。依据 OKX-099。"""

# === 杠杆与保证金（MASTER-022）===

DEFAULT_LEVERAGE: int = 3
"""默认杠杆倍数。依据 MASTER-022。"""

MAX_LEVERAGE: int = 100
"""OKX XRP-USDT-SWAP 最大杠杆。"""

DEFAULT_MARGIN_MODE: str = "cross"
"""默认保证金模式：全仓。"""

# === XRP-USDT-SWAP 合约规格（OKX-040~060）===

CONTRACT_VALUE: Decimal = Decimal("100")
"""合约面值：1 张 = 100 XRP。依据 OKX-040 ctVal。"""

TICK_SIZE: Price = Price(Decimal("0.0001"))
"""价格最小变动单位。依据 OKX-050 tickSz。"""

LOT_SIZE: Quantity = Quantity(Decimal("1"))
"""数量最小变动单位。依据 OKX-051 lotSz。"""

MIN_ORDER_SIZE: Quantity = Quantity(Decimal("1"))
"""最小下单数量（张）。依据 OKX-052 minSz。"""

MAX_ORDER_SIZE: Quantity = Quantity(Decimal("100000"))
"""最大下单数量（张）。依据 OKX-053 maxSz。"""

# === 风控默认值（可被配置覆盖）===

DEFAULT_MAX_DAILY_LOSS: Percentage = Percentage(Decimal("5"))
"""日最大亏损比例默认值：5%。"""

DEFAULT_MAX_DRAWDOWN: Percentage = Percentage(Decimal("15"))
"""最大回撤比例默认值：15%。"""

DEFAULT_MAX_POSITION_RATIO: Percentage = Percentage(Decimal("30"))
"""单标的最大保证金占用比例默认值：30%。"""

# === 时间常量 ===

MS_PER_SECOND: int = 1000
"""毫秒/秒转换。"""

CANDLE_15M_MS: int = 15 * 60 * MS_PER_SECOND
"""15 分钟 K 线毫秒数。"""

CANDLE_1H_MS: int = 60 * 60 * MS_PER_SECOND
"""1 小时 K 线毫秒数。"""

WS_RECONNECT_DELAY_MS: int = 1000
"""WebSocket 重连初始延迟（毫秒）。"""

WS_HEARTBEAT_INTERVAL_MS: int = 15000
"""WebSocket 心跳间隔（毫秒）。依据 OKX-130。"""

# === 订单有效期 ===

DEFAULT_TIME_IN_FORCE: str = "GTC"
"""默认订单有效期：Good Till Cancelled。"""
