"""数据库仓储包 — 领域实体的持久化实现。

依据 ARCH-048（RepositoryPort 是持久化抽象边界）、ARCH-061（用例层依赖端口而非实现）、
DB-075（仓储实现 RepositoryPort 接口）。
"""

from xpr.adapters.database.repositories.candle_repository import CandleRepository
from xpr.adapters.database.repositories.order_repository import OrderRepository
from xpr.adapters.database.repositories.position_repository import PositionRepository
from xpr.adapters.database.repositories.signal_repository import SignalRepository

__all__ = [
    "CandleRepository",
    "OrderRepository",
    "PositionRepository",
    "SignalRepository",
]
