"""M12.3.2-C Position Event Integration 时序集成测试（ADR-023 Decision 5/6 / C-INVARIANT-01~10）。

验证 positions 快照投影管道：private WS positions → PositionUpdated →
``PositionTracker.update_projection``（仅写 ``_projections``，不触动 ``_lifecycle``）
→ 引擎经 ``_process_position`` 处理，**绝不** emit ``PositionOpened``/``PositionClosed``
（C-INVARIANT-05）。两条轴（B 由 fill 驱动 ``_lifecycle`` / C 由 positions 驱动
``_projections``）严格隔离（C-2 方案 A）。
"""

from __future__ import annotations

import asyncio

from aiohttp import ClientSession

from xpr.adapters.okx.private_ws import OKXPrivateWebSocketClient
from xpr.adapters.okx.rate_limiter import TokenBucketRateLimiter
from xpr.adapters.okx.signer import OKXSigner
from xpr.domain.account.position import Position
from xpr.infrastructure.config.schema import OKXConfig
from xpr.infrastructure.config.secrets import EnvSecretProvider
from xpr.use_cases.trading.events import PositionUpdated
from xpr.use_cases.trading.position_tracker import PositionTracker

from .factories import SYMBOL, build_harness, make_position

# 与 test_private_ws 相同的 positions 样本（OKX raw 字段）。
_SAMPLE_POSITION_RAW: dict[str, str] = {
    "instId": "XRP-USDT-SWAP",
    "pos": "10",
    "avgPx": "0.50",
    "lever": "3",
    "margin": "1.5",
    "upl": "0.2",
    "liqPx": "",
    "uTime": "1600000000000",
    "cTime": "1600000000000",
}


def _make_private_client() -> OKXPrivateWebSocketClient:
    config = OKXConfig(ws_private_url="ws://localhost:0/ws", timeout_seconds=5)
    signer = OKXSigner(EnvSecretProvider({}))
    limiter = TokenBucketRateLimiter()
    limiter.configure("private", 100, 50)
    session = ClientSession()
    return OKXPrivateWebSocketClient(config, signer, limiter, session)


def _emitted_events(harness) -> list:
    return [c.args[0] for c in harness.event_store.append_event.call_args_list]


def _emitted_types(harness) -> list[str]:
    return [type(c.args[0]).__name__ for c in harness.event_store.append_event.call_args_list]


# --------------------------------------------------------------------------- #
# C-R7 / 契约：PositionUpdated 最小快照事件
# --------------------------------------------------------------------------- #
async def test_position_updated_is_minimal_snapshot_event() -> None:
    """C-R7：PositionUpdated 仅含 position 字段，frozen，承担快照语义。"""
    pos = make_position(SYMBOL, open_=True)
    evt = PositionUpdated(position=pos)
    assert evt.position is pos
    # frozen：不可重新赋值
    try:
        evt.position = pos  # type: ignore[misc]
    except (AttributeError, TypeError):
        pass
    else:
        raise AssertionError("PositionUpdated 应为 frozen dataclass")


# --------------------------------------------------------------------------- #
# C-INVARIANT-03/04：update_projection 仅写 _projections，绝不改写 _lifecycle
# --------------------------------------------------------------------------- #
async def test_update_projection_writes_projection_only_never_lifecycle() -> None:
    """WS positions 快照经 update_projection 仅更新投影，不重置 B 阶段生命周期。"""
    pt = PositionTracker()
    # 模拟 B 阶段已处于 OPENING 生命周期（由 fill 流驱动）
    pt.on_order_placed(SYMBOL, reduce_only=False)
    assert pt.get_state(SYMBOL).value == "opening"

    pos = make_position(SYMBOL, open_=True)
    pt.update_projection(SYMBOL, pos)
    # 投影已更新
    assert pt.get_projection(SYMBOL) is pos
    # 生命周期未被 WS 快照触碰（C-2 方案 A 核心）
    assert pt.get_state(SYMBOL).value == "opening"

    # None 投影：清空投影，仍不触碰生命周期
    pt.update_projection(SYMBOL, None)
    assert pt.get_projection(SYMBOL) is None
    assert pt.get_state(SYMBOL).value == "opening"


# --------------------------------------------------------------------------- #
# C-INVARIANT-05：_process_position 仅 emit PositionUpdated，绝不 emit 生命周期事件
# --------------------------------------------------------------------------- #
async def test_process_position_emits_only_position_updated() -> None:
    """_process_position 仅 emit PositionUpdated，绝不 emit PositionOpened/Closed。"""
    h = build_harness()
    # 模拟 B 阶段已处于 OPENING 生命周期，证明 WS 快照不重置它
    h.engine._position_tracker.on_order_placed(SYMBOL, reduce_only=False)
    assert h.engine._position_tracker.get_state(SYMBOL).value == "opening"

    pos = make_position(SYMBOL, open_=True)
    await h.engine._process_position(pos)

    events = _emitted_events(h)
    types = _emitted_types(h)
    updated = [e for e in events if isinstance(e, PositionUpdated)]
    assert len(updated) == 1
    assert updated[0].position is pos
    # 关键红线：不得出现任何生命周期事件
    assert "PositionOpened" not in types
    assert "PositionClosed" not in types
    # 投影已写入，生命周期不变（B/C 双轴隔离）
    assert h.engine._position_tracker.get_projection(SYMBOL) is pos
    assert h.engine._position_tracker.get_state(SYMBOL).value == "opening"


# --------------------------------------------------------------------------- #
# Step 2：private_ws.set_position_handler 注入契约
# --------------------------------------------------------------------------- #
async def test_set_position_handler_routes_positions_and_isolates_engine() -> None:
    """C-3 / C-INVARIANT-07/08：单一 position handler 注入，不反向引用 engine。"""
    client = _make_private_client()
    try:
        received: list[Position] = []
        client.set_position_handler(lambda p: received.append(p))
        assert not hasattr(client, "engine")  # adapter → application 单向
        payload = {"arg": {"channel": "positions"}, "data": [_SAMPLE_POSITION_RAW]}
        client._handle_data(payload)
        assert len(received) == 1
        assert received[0].symbol == SYMBOL
        assert isinstance(received[0], Position)
    finally:
        await client._session.close()


# --------------------------------------------------------------------------- #
# 全链路：WS positions → set_position_handler → create_task → engine._process_position
# --------------------------------------------------------------------------- #
async def test_positions_ws_routes_to_process_position_via_create_task() -> None:
    """C 全链路：私有 WS positions → 注入 handler → create_task → _process_position。

    验证 bootstrap 接线语义（不启真实 server）：set_position_handler 注入的同步
    回调经 asyncio.create_task 转入引擎，最终仅产生 PositionUpdated，无生命周期事件。
    """
    h = build_harness()
    client = _make_private_client()
    try:
        def _on_private_position(position: Position) -> None:
            asyncio.create_task(h.engine._process_position(position))

        client.set_position_handler(_on_private_position)
        payload = {"arg": {"channel": "positions"}, "data": [_SAMPLE_POSITION_RAW]}
        client._handle_data(payload)
        # 等待 create_task 内 _process_position 真正执行完毕
        await asyncio.sleep(0.05)

        types = _emitted_types(h)
        assert "PositionUpdated" in types
        assert "PositionOpened" not in types
        assert "PositionClosed" not in types
        assert h.engine._position_tracker.get_projection(SYMBOL) is not None
    finally:
        await client._session.close()
