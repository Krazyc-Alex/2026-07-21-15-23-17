"""M4 Redis 发布/订阅测试（依据 DB-101~103）。

使用 mock Redis 客户端，不依赖真实 Redis 服务。
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

from xpr.adapters.redis.pubsub import RedisPubSub


async def _aiter(items: list[dict]) -> object:
    """构造异步迭代器。"""
    for item in items:
        yield item


def _pubsub_client() -> tuple[RedisPubSub, MagicMock, AsyncMock]:
    client = AsyncMock()
    mock_pubsub = MagicMock()
    mock_pubsub.subscribe = AsyncMock()
    mock_pubsub.unsubscribe = AsyncMock()
    mock_pubsub.aclose = AsyncMock()
    # pubsub.py calls `self._client.pubsub()` synchronously, so pubsub must
    # be a non-async MagicMock (an AsyncMock would make it a coroutine).
    client.pubsub = MagicMock(return_value=mock_pubsub)
    return RedisPubSub(client), mock_pubsub, client


class TestRedisPubSub:
    """RedisPubSub 测试。"""

    async def test_publish_event_serializes_json(self) -> None:
        pubsub, _, client = _pubsub_client()
        client.publish.return_value = 1
        result = await pubsub.publish_event("ch", "order_filled", {"id": 1})
        assert result == 1
        sent = client.publish.call_args.args[1]
        parsed = json.loads(sent)
        assert parsed["event_type"] == "order_filled"
        assert parsed["payload"] == {"id": 1}
        assert "timestamp" in parsed
        assert "trace_id" in parsed

    async def test_publish_raw(self) -> None:
        pubsub, _, client = _pubsub_client()
        client.publish.return_value = 2
        assert await pubsub.publish_raw("ch", "hello") == 2
        client.publish.assert_awaited_once_with("ch", "hello")

    async def test_subscribe_yields_parsed_events(self) -> None:
        pubsub, mock_pubsub, _ = _pubsub_client()
        messages = [
            {"type": "subscribe", "data": "irrelevant"},
            {
                "type": "message",
                "data": json.dumps(
                    {"event_type": "x", "timestamp": 1, "trace_id": "t", "payload": {"a": 1}}
                ),
            },
            {
                "type": "message",
                "data": json.dumps(
                    {"event_type": "y", "timestamp": 2, "trace_id": "t", "payload": {"b": 2}}
                ),
            },
        ]
        mock_pubsub.listen.return_value = _aiter(messages)
        collected = [event async for event in pubsub.subscribe("ch")]
        assert len(collected) == 2
        assert {e["event_type"] for e in collected} == {"x", "y"}
        mock_pubsub.unsubscribe.assert_awaited_once_with("ch")
