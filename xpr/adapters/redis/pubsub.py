"""Redis 发布/订阅 — 组件间事件广播。

依据 DB-101~103（Pub/Sub 频道命名、JSON 消息格式、消息丢失补偿）。
频道命名：`events:{上下文}:{事件类型}`（依据 DB-101）。
消息格式：JSON（含 event_type / timestamp / trace_id / payload，依据 DB-102）。

注意：Redis Pub/Sub 不保证持久化（依据 DB-103），关键事件（如订单成交）应同时写数据库，
消费者通过数据库对账补偿。本模块仅负责广播，不负责持久化。
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from redis.asyncio import Redis


class RedisPubSub:
    """Redis 发布/订阅客户端。

    提供 publish（广播事件）与 subscribe（消费事件流）能力。
    """

    def __init__(self, client: Redis) -> None:
        self._client = client

    async def publish_event(
        self,
        channel: str,
        event_type: str,
        payload: dict[str, Any],
        trace_id: str | None = None,
    ) -> int:
        """发布事件到频道。

        Args:
            channel: 频道名（建议 events:{ctx}:{type}，依据 DB-101）。
            event_type: 事件类型。
            payload: 事件负载（可 JSON 序列化）。
            trace_id: 链路追踪 ID（可选）。

        Returns:
            收到消息的订阅者数量。
        """
        message = json.dumps(
            {
                "event_type": event_type,
                "timestamp": int(time.time() * 1000),
                "trace_id": trace_id or str(uuid.uuid4()),
                "payload": payload,
            },
            ensure_ascii=False,
        )
        return await self._client.publish(channel, message)

    async def subscribe(self, channel: str) -> AsyncIterator[dict[str, Any]]:
        """订阅频道并异步迭代事件。

        用法：
            async for event in pubsub.subscribe("events:order:filled"):
                ...

        Args:
            channel: 频道名。

        Yields:
            解析后的事件字典（event_type / timestamp / trace_id / payload）。
        """
        pubsub = self._client.pubsub()
        await pubsub.subscribe(channel)
        try:
            async for raw in pubsub.listen():
                if raw is None or raw.get("type") != "message":
                    continue
                data = raw.get("data")
                if not isinstance(data, str):
                    continue
                try:
                    yield json.loads(data)
                except json.JSONDecodeError:
                    continue
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()  # type: ignore[no-untyped-call]

    async def publish_raw(self, channel: str, message: str) -> int:
        """发布原始字符串消息。"""
        return await self._client.publish(channel, message)
