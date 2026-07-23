"""数据库适配器 — PostgreSQL 持久化实现（M4）。

对外暴露公共 API：
    - 引擎/会话工厂：create_engine, dispose_engine, create_session_factory
    - ORM 模型：Base, CandleModel, OrderModel, SignalModel, PositionModel
    - 映射器：candle/order/signal/position 双向转换
    - 仓储：CandleRepository, OrderRepository, SignalRepository, PositionRepository
    - 健康检查：DatabaseHealthCheck

依据 DB-012（SQLAlchemy 2.0 async）、ARCH-048（仓储端口）。
"""

from xpr.adapters.database.engine import create_engine, dispose_engine
from xpr.adapters.database.health import DatabaseHealthCheck
from xpr.adapters.database.mappers import (
    candle_from_model,
    candle_to_model,
    order_from_model,
    order_to_model,
    position_from_model,
    position_to_model,
    signal_from_model,
    signal_to_model,
)
from xpr.adapters.database.models import (
    Base,
    CandleModel,
    OrderModel,
    PositionModel,
    SignalModel,
)
from xpr.adapters.database.repositories import (
    CandleRepository,
    OrderRepository,
    PositionRepository,
    SignalRepository,
)
from xpr.adapters.database.session import create_session_factory

__all__ = [
    "Base",
    "CandleModel",
    "OrderModel",
    "PositionModel",
    "SignalModel",
    "CandleRepository",
    "OrderRepository",
    "PositionRepository",
    "SignalRepository",
    "DatabaseHealthCheck",
    "create_engine",
    "dispose_engine",
    "create_session_factory",
    "candle_to_model",
    "candle_from_model",
    "order_to_model",
    "order_from_model",
    "signal_to_model",
    "signal_from_model",
    "position_to_model",
    "position_from_model",
]
