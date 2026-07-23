"""仓储端口 — 领域对象持久化的抽象接口。

依据 ARCH-048（仓储端口定义）、ARCH-053（端口只依赖领域层）。
端口由适配器层实现（PostgreSQL 仓储适配器）。

使用泛型设计，支持不同领域对象的 CRUD 操作。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Generic, TypeVar
from uuid import UUID

from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import Timestamp

T = TypeVar("T")


class RepositoryPort(ABC, Generic[T]):
    """仓储端口抽象基类（泛型）。

    提供领域对象的持久化操作接口。
    由数据库适配器实现（PostgreSQL + SQLAlchemy）。

    依据 ARCH-048：仓储端口是系统唯一的持久化抽象边界。
    依据 DDD：仓储封装聚合根的持久化细节。
    """

    @abstractmethod
    async def save(self, entity: T) -> None:
        """保存领域对象。

        新对象插入，已存在对象更新。

        Args:
            entity: 领域对象。
        """

    @abstractmethod
    async def get_by_id(self, entity_id: str) -> T | None:
        """根据 ID 查询领域对象。

        Args:
            entity_id: 对象 ID。

        Returns:
            领域对象，不存在时返回 None。
        """

    @abstractmethod
    async def delete(self, entity_id: str) -> None:
        """删除领域对象。

        Args:
            entity_id: 对象 ID。
        """


class EventStorePort(ABC):
    """事件存储端口抽象基类。

    提供领域事件的持久化和查询接口。
    用于事件溯源和审计日志。

    依据 ARCH-048：事件存储是仓储端口的特化。
    """

    @abstractmethod
    async def append_event(self, event: DomainEvent) -> UUID:
        """追加领域事件到事件存储。

        Args:
            event: 领域事件。

        Returns:
            事件 ID。
        """

    @abstractmethod
    async def get_events(
        self,
        aggregate_id: str,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
    ) -> list[DomainEvent]:
        """查询聚合的事件流。

        Args:
            aggregate_id: 聚合根 ID。
            start: 开始时间戳（None 表示从头）。
            end: 结束时间戳（None 表示到最新）。

        Returns:
            事件列表（按时间升序）。
        """

    @abstractmethod
    async def get_events_by_type(
        self,
        event_type: str,
        limit: int = 100,
    ) -> list[DomainEvent]:
        """按类型查询事件。

        Args:
            event_type: 事件类型名称。
            limit: 最大返回数量。

        Returns:
            事件列表。
        """
