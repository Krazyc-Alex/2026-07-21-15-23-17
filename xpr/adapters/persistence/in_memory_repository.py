"""内存仓储适配器 — 最小实现（M8, C3）。

提供 RepositoryPort 的受控 paper/dev 实现（进程内字典存储）。仅用于 paper/dev，
不得进入 LIVE money path。依据 ADR-017 + M8 契约 C3。
"""

from __future__ import annotations

from typing import TypeVar

from xpr.ports.repository_port import RepositoryPort

__all__ = ["InMemoryRepositoryAdapter"]

T = TypeVar("T")


class InMemoryRepositoryAdapter(RepositoryPort[T]):
    """最小仓储适配器（内存，无 IO）。

    以对象标识为键存储在进程内字典；仅供 paper/dev 审计与测试使用。
    """

    def __init__(self) -> None:
        self._store: dict[str, T] = {}

    async def save(self, entity: T) -> None:
        """保存实体（按对象标识）。"""
        self._store[str(id(entity))] = entity

    async def get_by_id(self, entity_id: str) -> T | None:
        """按 ID 查询实体。"""
        return self._store.get(entity_id)

    async def delete(self, entity_id: str) -> None:
        """删除实体。"""
        self._store.pop(entity_id, None)
