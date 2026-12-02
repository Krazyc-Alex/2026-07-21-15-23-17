"""临时诊断脚本（M12.4.3）：验证 ``orders`` 频道是否携带成交明细 + REST fills 可用性。

用完即删，不进产品仓库。目的回答两个问题：
1. ``orders`` 推送在 ``state=filled`` 时是否含 ``fillPx`` / ``fillSz`` / ``fee`` / ``avgPx``
   —— 决定能否在不依赖被 64003 门禁的 ``fills`` 频道前提下重建成交事实。
2. REST ``GET /api/v5/trade/fills`` 是否对该 Demo 账户可用 —— 决定对账路径是否成立。
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime

import aiohttp

from xpr.adapters.okx.signer import OKXSigner
from xpr.infrastructure.config.secrets import EnvSecretProvider

BASE = "https://www.okx.com"
WS_URL = "wss://wspap.okx.com/ws/v5/private"
INST = "XRP-USDT-SWAP"

signer = OKXSigner(EnvSecretProvider(), simulated=1)


def _ts() -> str:
    now = datetime.now(UTC)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


async def req(
    session: aiohttp.ClientSession,
    method: str,
    path: str,
    body: dict[str, str] | None = None,
) -> dict:
    text = json.dumps(body) if body else ""
    headers = signer.sign_rest(_ts(), method, path, text)
    headers["Content-Type"] = "application/json"
    async with session.request(
        method, BASE + path, headers=headers, data=text or None
    ) as resp:
        return await resp.json()


async def drain(ws: aiohttp.ClientWebSocketResponse, dur: float) -> list[dict]:
    out: list[dict] = []
    end = time.monotonic() + dur
    while True:
        remain = end - time.monotonic()
        if remain <= 0:
            return out
        try:
            msg = await ws.receive(timeout=remain)
        except TimeoutError:
            return out
        if msg.type == aiohttp.WSMsgType.TEXT:
            out.append(json.loads(msg.data))
        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE):
            return out


def summarize(row: dict) -> str:
    keys = (
        "state",
        "fillPx",
        "fillSz",
        "avgPx",
        "accFillSz",
        "fee",
        "feeCcy",
        "ordId",
        "clOrdId",
        "side",
        "posSide",
        "reduceOnly",
        "tdMode",
    )
    return json.dumps({k: row.get(k) for k in keys}, ensure_ascii=False)


async def main() -> None:
    async with aiohttp.ClientSession() as session:
        cfg = await req(session, "GET", "/api/v5/account/config")
        data = (cfg.get("data") or [{}])[0]
        print(
            "ACCOUNT "
            + json.dumps(
                {
                    "code": cfg.get("code"),
                    "acctLv": data.get("acctLv"),
                    "posMode": data.get("posMode"),
                    "perm": data.get("perm"),
                    "feeTier": data.get("feeTier"),
                    "level": data.get("level"),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )

        async with session.ws_connect(WS_URL) as ws:
            await ws.send_str(
                json.dumps(
                    {
                        "op": "login",
                        "args": [signer.sign_login(str(int(time.time())))],
                    }
                )
            )
            print(f"LOGIN -> {await drain(ws, 2.0)}", flush=True)
            await ws.send_str(
                json.dumps(
                    {
                        "op": "subscribe",
                        "args": [{"channel": "orders", "instType": "SWAP"}],
                    }
                )
            )
            print(f"SUB orders -> {await drain(ws, 1.5)}", flush=True)

            place = await req(
                session,
                "POST",
                "/api/v5/trade/order",
                {
                    "instId": INST,
                    "tdMode": "cross",
                    "side": "buy",
                    "ordType": "market",
                    "sz": "1",
                },
            )
            ord_id = ((place.get("data") or [{}])[0]).get("ordId")
            print(f"PLACE -> code={place.get('code')} msg={place.get('msg')} ordId={ord_id}", flush=True)

            frames = await drain(ws, 4.0)
            for frame in frames:
                if frame.get("arg", {}).get("channel") == "orders":
                    for row in frame.get("data", []):
                        print(f"ORDERS-PUSH {summarize(row)}", flush=True)
                elif frame.get("event") == "error":
                    print(f"WS-ERROR {frame}", flush=True)

            fills = await req(session, "GET", f"/api/v5/trade/fills?instType=SWAP&instId={INST}")
            print(
                f"REST-FILLS code={fills.get('code')} msg={fills.get('msg')} n={len(fills.get('data') or [])}",
                flush=True,
            )
            for row in (fills.get("data") or [])[:2]:
                print(f"REST-FILL-ROW {summarize(row)}", flush=True)

            close = await req(
                session,
                "POST",
                "/api/v5/trade/order",
                {
                    "instId": INST,
                    "tdMode": "cross",
                    "side": "sell",
                    "ordType": "market",
                    "sz": "1",
                },
            )
            print(f"CLOSE -> code={close.get('code')} msg={close.get('msg')}", flush=True)
            await drain(ws, 2.0)


asyncio.run(main())
