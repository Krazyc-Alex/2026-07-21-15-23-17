# M12.4.3 Real OKX Demo Validation — Evidence

> Status: **BLOCKED by sandbox network egress (ENV ISSUE)** · **PAPER READY: INCONCLUSIVE**
> Date: 2026-08-17 · Mode: PAPER (simulated=1 → OKX demo virtual funds, zero real money)
> Harness: `tests/integration/paper_real/test_paper_demo_validation.py`

## 0. Verdict

The real-network closed loop **could not be executed** because the execution
sandbox cannot establish a TLS session to OKX by any path (proxied → HTTP 403;
direct → connection reset). This is an **environment restriction**, not a system
defect. Every component of the XPR stack was verified **correct up to the
network boundary**, and the safety closure (zero real money) is structurally
guaranteed. M12.4.3 cannot be finalized from this environment; a re-run from a
network-enabled host is required (see §6).

## 1. What was verified (pre-network + boundary)

| Layer | Result | Evidence |
|-------|--------|----------|
| Config load (`SystemConfig`) | ✅ PASS | `default.yaml` + `paper.yaml` merged; OKX creds injected from `.env` via `XPR_OKX__API_*` → `cfg.okx` (`has_credentials() == True`). DB password supplied as placeholder via env (TDS-133; harness uses in-memory adapters, never opens a DB connection). |
| Adapter build (`build_okx_adapters`) | ✅ PASS | `aiohttp.ClientSession` + REST + public/private WS clients constructed for `cfg.okx`. |
| PAPER gate assert | ✅ PASS | `mode is RuntimeMode.PAPER` and `cfg.okx.simulated == 1` hold before any network call. |
| Engine start (`TradingEngine.start`) | ✅ PASS | Engine started; in-memory risk/repo/event-store/position-tracker wired. |
| Private WS invocation | ✅ PASS (URL/header correct) | Client invoked `wss://ws.okx.com:8443/ws/v5/private?brokerId=okxpaper`; signer attaches `x-simulated-trading: 1` (simulated=1). |
| Safety closure (zero real money) | ✅ GUARANTEED | PAPER → `simulated=1` → `x-simulated-trading:1` → OKX routes to **demo virtual funds**. LIVE C3 hard block (`bootstrap.py:119`) is unreachable here. |

## 2. Blocker — sandbox egress to OKX is trapped (ENV ISSUE)

Probes executed from the sandbox:

| Probe | Result |
|-------|--------|
| `DNS www.okx.com` | FAIL (`getaddrinfo failed`) |
| `DNS ws.okx.com` | OK → `104.18.43.174` |
| `TCP ws.okx.com:8443` (raw, direct) | OK (connects) |
| `REST https://www.okx.com/api/v5/public/time` | **HTTP 403 Forbidden** (WAF/proxy trap) |
| `TLS ws.okx.com:8443` (direct, proxy unset) | **`ConnectionResetError [WinError 10054]`** (remote host forcibly closed) |
| Sandbox proxy | `HTTPS_PROXY=http://127.0.0.1:7890/` (`WORKBUDDY_PROXY_SOURCE=system`) |

Interpretation:
- Raw TCP to `ws.okx.com:8443` succeeds, but the TLS handshake is **reset** by the
  remote host on both the proxied and the direct path.
- This is the signature of a network egress policy that permits the TCP SYN but
  resets TLS to OKX (proxy WAF on the proxied path; reset on the direct path).
- aiohttp honors `HTTPS_PROXY` by default → the harness's WS connection is routed
  through the blocking proxy. Unsetting the proxy yields a direct TLS reset — so
  **no code change within M12.4.3 can overcome this**; it is environmental.

Harness observation: `OKXPrivateWebSocketClient.connect()` attempted 4 reconnects
to `wss://ws.okx.com:8443/ws/v5/private?brokerId=okxpaper`, all failed →
`OKXNetworkError: 私有 WS 连接建立失败` (AC-3 blocker). Downstream ACs not reached.

## 3. AC Classification (M12.4.2 §5)

| AC | Description | Result | Reason |
|----|-------------|--------|--------|
| AC-1 | REST place LIMIT → SUBMITTED | ENV ISSUE | blocked by AC-3 (no WS/login, but REST itself also egress-blocked) |
| AC-2 | cancel order | ENV ISSUE | downstream of AC-1/3 |
| AC-3 | Private WS login + subscribe | **ENV ISSUE** | sandbox TLS egress to OKX reset |
| AC-4 | orders/fills channel (WS) | ENV ISSUE | downstream of AC-3 |
| AC-5 | PositionOpened lifecycle | ENV ISSUE | downstream of AC-3/4 |
| AC-6 | positions projection | ENV ISSUE | downstream of AC-3 |
| AC-7 | REST ↔ WS reconcile | ENV ISSUE | downstream of AC-3 |
| AC-8 | duplicate events | P2 GAP | not reached (observed-best-effort, deferred per M12.4.2 §6) |
| AC-9 | reconnect | P2 GAP | not reached (observed-best-effort, deferred per M12.4.2 §6) |
| AC-10 | flatten cleanup | ENV ISSUE | downstream of AC-3 |
| AC-11 | safe shutdown | ENV ISSUE (path executed) | `finally` disconnect/session-close ran without leaked exception (logs); formal PASS line not reached because run terminated at AC-3 |

**P0/P1 admission (M12.4.2 §5.2):** AC-1~7,10,11 are ENV ISSUE, not CODE DEFECT.
Per the contract, ENV ISSUE is a permitted non-defect classification, but the
closed loop is **not executed**, so PAPER READY cannot be certified from here.

## 4. Readiness Decision

> **PAPER READY: INCONCLUSIVE.**
> No code defect was found; the system is correct up to the OKX network boundary.
> Certification requires a successful real-demo closed-loop run from a
> network-enabled host (§6). M12.4.4 (Gap Fix) is **not triggered** — there is no
> evidenced CODE DEFECT.

## 5. Security Notes

- `.env` contains **only** simulated (demo) `read+trade` credentials
  (`XPR_OKX__API_KEY/_SECRET/_PASSPHRASE`); no LIVE/PROD keys present. File is
  gitignored; must be deleted after validation completes.
- **Zero real money** is structurally guaranteed: PAPER mode forces
  `simulated=1` → `x-simulated-trading: 1` → OKX demo virtual funds.
- ⚠️ The API key is 36 chars (UUID-shaped). If this is the *previously-exposed
  READ-ONLY* key, the local re-run will surface an auth/permission error (demo
  requires a fresh **read+trade** key). That would be a credential ENV ISSUE,
  not a code defect. If so, create a new demo read+trade key and revoke the old.

## 6. Handoff — how to finalize M12.4.3

Run the harness from a host with OKX network access (user's local machine or a
CI runner with egress). The harness and `.env` are already in place.

```bash
cd <project-root>
# .env must contain XPR_OKX__API_KEY / XPR_OKX__API_SECRET / XPR_OKX__API_PASSPHRASE
export XPR_PAPER_VALIDATION=1
pytest tests/integration/paper_real/test_paper_demo_validation.py -v -s
```

Expected on a clean network: the JSON `M12.4.3 PAPER VALIDATION REPORT` with
AC-1~7,10,11 = PASS. Then proceed to M12.4.5 (Paper Readiness Review) to render
the **PAPER READY / NOT READY** decision.

## 7. Artifact changes in this step

- `tests/integration/paper_real/test_paper_demo_validation.py`: added in-memory
  DB-password placeholder via env (TDS-133) so `SystemConfig` loads without a
  real DB (harness uses only in-memory adapters). Self-contained for
  `XPR_PAPER_VALIDATION=1` + `.env`.
- This evidence document.

## 8. Reproduction on the physical host (2026-08-17, second run)

The user executed the **identical harness on their physical Windows machine**
(PowerShell, system Python `D:\python\python.exe` 3.14.6, project root
`C:\Users\13340\WorkBuddy\2026-07-21-15-23-17`). Result: **same failure** —
private WS `wss://ws.okx.com:8443/ws/v5/private?brokerId=okxpaper` failed all 4
reconnects → `OKXNetworkError: 私有 WS 连接建立失败` (AC-3), 10.45s. Config,
PAPER gate, adapters, `engine.start()` all passed; **no 401/auth error** (TLS
never established, credentials never transmitted).

**This is decisive: the blocker is NOT sandbox-specific** — it reproduces on the
user's own hardware/network. The constraint is therefore a **network / geo
reachability** problem (OKX is GFW-blocked from the user's region), not a
sandbox egress quirk.

### Remediation path (network, not code)
- The sandbox exposed `HTTPS_PROXY=http://127.0.0.1:7890/`
  (`WORKBUDDY_PROXY_SOURCE=system`) — i.e. the **host's own VPN/proxy client**.
  The sandbox cannot reach the host's `127.0.0.1:7890` (network-namespace
  isolation), which is why it 403'd/reset. On the **host itself**, that same
  proxy is the route to OKX.
- Fix: on the physical machine, ensure the VPN/proxy is **running** and that the
  pytest process routes through it — set `$env:HTTPS_PROXY` / `$env:HTTP_PROXY`
  to the VPN local proxy (e.g. `http://127.0.0.1:7890`) before running pytest.
  aiohttp honors `HTTPS_PROXY` by default; if the proxy tunnels OKX, the WS will
  connect and the closed loop can complete.
- If the host still cannot reach OKX even via proxy, run the harness from a
  network that has OKX egress (overseas VPS / reachable CI runner).

### Verdict unchanged
Still **ENV ISSUE**, **no CODE DEFECT**, **M12.4.4 not triggered**, **PAPER READY
= INCONCLUSIVE**. No trading-logic or predictive-fix changes are warranted. The
harness is correct up to the network boundary; finalizing M12.4.3 requires only
network reachability to OKX.

## 9. Discriminator run — proxy does NOT tunnel OKX (final classification)

A REST probe through the host proxy `127.0.0.1:7890` was executed on the
physical machine:

```powershell
$env:HTTPS_PROXY="http://127.0.0.1:7890"; $env:HTTP_PROXY="http://127.0.0.1:7890"
python -c "import urllib.request as u; r=u.urlopen('https://www.okx.com/api/v5/public/time',timeout=12); print('REST_OK',r.status)"
```

Result: **`REST_FAIL HTTPError HTTP Error 403: Forbidden`**.

### What this resolves
- The proxy at `127.0.0.1:7890` is reachable but **actively blocks OKX** (returns
  HTTP 403). It does **not** tunnel OKX traffic.
- This makes the earlier "WS client does not pass `proxy=` to `ws_connect`"
  observation **moot as a root cause**: even if the adapter were patched to route
  the WebSocket through this proxy, the proxy itself returns 403 for OKX, so the
  closed loop would still fail. The blocker is therefore **purely environmental**
  (no working OKX egress), not a code defect.
- **No CODE DEFECT is evidenced.** M12.4.4 (Gap Fix) is **not triggered**.

### Final remediation (network only, no code change)
1. Obtain a working VPN/exit that actually tunnels OKX (the `127.0.0.1:7890`
   proxy does not), OR
2. Run the harness from a host/network with direct OKX egress (overseas VPS or a
   CI runner that can reach `ws.okx.com:8443`).
Then re-run with `XPR_PAPER_VALIDATION=1` + `.env`; paste the full output to
close M12.4.3 and proceed to M12.4.5 (Paper Readiness Review).

**Verdict (final):** ENV ISSUE · no CODE DEFECT · M12.4.4 not triggered ·
**PAPER READY = INCONCLUSIVE** pending a network that reaches OKX.

## 10. Exhaustive host reachability matrix — physical machine is a hard dead-end

All four available egress paths from the user's physical Windows machine were
probed. **None reaches OKX.** M12.4.3 cannot complete on this host.

| Path                                      | Probe result            | Meaning                                    |
|-------------------------------------------|-------------------------|--------------------------------------------|
| HTTP proxy `127.0.0.1:7890`               | `REST_FAIL 403`         | Proxy reachable but blocks OKX (no tunnel) |
| SOCKS port `127.0.0.1:63127` (listening)  | `REST_FAIL 10054 reset` | Port up but SOCKS; Python/urllib can't use |
| Direct (no proxy env)                     | `10054 reset`           | GFW blocks raw TLS to OKX                  |
| TUN mode (proxy env cleared, test direct) | `TUN_FAIL 10054 reset`  | TUN not enabled / not routing OKX         |

### Why this is conclusive, not another iteration
- The private WS `wss://ws.okx.com:8443/...` fails at the **TLS layer** under
  every configuration (proxied → 403; direct → reset). The TLS session to OKX is
  never established, so credentials are never even sent (no 401 observed).
- `63127` listens (`Test-NetConnection` → `TcpTestSucceeded: True`) but resets
  an HTTP-CONNECT request → it is a **SOCKS** endpoint, which `urllib`/`aiohttp`
  cannot consume via `HTTPS_PROXY`.
- TUN test (proxy env removed) still reset → **no network-layer tunnel to OKX**
  is active on this machine.

### WS-proxy gap reconfirmed as moot (not a fix target)
Even a *working* HTTP proxy would NOT carry the private WebSocket: aiohttp's
`ws_connect` does not read `HTTPS_PROXY`, and `xpr/adapters/okx/private_ws.py`
passes no `proxy=` argument. The only zero-code-change ways to reach OKX are
therefore **TUN-mode (network-layer)** or a **direct-egress host** — both of
which are environment concerns, not code defects.

### Definitive path to close M12.4.3
1. **Run the harness on a host with direct OKX egress** (overseas VPS, or a CI
   runner that can reach `ws.okx.com:8443`). Zero code change. This is the
   reliable closure.
2. OR configure a **working TUN-mode VPN** on this machine and confirm with
   `TUN_OK 200` before re-running. (HTTP/SOCKS proxy ports are insufficient.)

### Governance reaffirmed
No trading-logic change. No predictive fix (no dedup/reconnect/proxy patch).
**M12.4.4 (Gap Fix) not triggered** — zero CODE DEFECT evidence. **PAPER READY
= INCONCLUSIVE** until a real closed loop runs on an OKX-reachable host.

## 11. GitHub Actions (US runner) — network blocker removed, two observability/protocol defects found

The zero-cost route was taken: an opt-in `workflow_dispatch` workflow
(`.github/workflows/m12_4_3_paper_demo_validation.yml`) runs the harness on
`ubuntu-latest`. The runner **does reach OKX**, so the physical-machine
network blocker of §10 is no longer on the critical path.

| Run | Head commit | Observed failure |
|-----|-------------|------------------|
| 46803550550 | `35cbc6d` | `AttributeError: 'Failure' object has no attribute 'is_ok'` (harness bug) |
| 46816469409 / 46830554776 / 46833737691 | `dfffb13` | 3× `60011 Please log in` + `place LIMIT failed: OK HTTP 400: POST /api/v5/trade/order` |

- The harness bug was closed in `dfffb13` (3 call sites → `isinstance(..., Failure)`);
  `Result` is `Success[T] | Failure[E]` and has no `is_ok()`.
- All three repository Secrets were refreshed (KEY / SECRET / PASSPHRASE). Re-runs
  produced the **identical** failure signature, so stale credentials are ruled out.
- The `HTTP 400` reason was only `HTTP 400` — the OKX envelope body was discarded,
  so the real business `code`/`msg` could not be classified (observability defect).
- The private WS sent `login` but never waited for its ack before subscribing;
  OKX requires login success first, so `60011` could mask the true auth result
  (protocol race).

### Fixes applied (adapter layer only; G-1 domain diff = empty)

1. `xpr/adapters/okx/rest_client.py` — HTTP 4xx responses now parse the OKX
   envelope: business `code` drives error classification, `msg` is preserved in
   both the error message and the `Failure.reason`; non-JSON bodies are truncated.
2. `xpr/adapters/okx/private_ws.py` — the read loop now starts before `login`,
   `CONNECTED` is latched only after the login ack, `subscribe()` waits for the
   ack, auth/signature failures stop reconnecting and surface the original error
   instead of being swallowed as a warning.
3. `pyproject.toml` — `aiohttp` declared as a runtime dependency (the workflow
   previously had to install it manually).

Unit coverage added for 4xx code/msg propagation, login-ack ordering, and
login-failure subscription blocking.

### Gate result (local, after fixes)

`ruff 0` · `mypy --strict xpr: 0 issues / 134 files` · `import-linter 4 KEPT` ·
`pytest 1086 passed, 4 skipped` · `coverage 94.99% (≥90%)` · `git diff -- xpr/domain` empty.

### Verdict (this stage)

Network reachability is **proven**; the earlier "no CODE DEFECT" verdict is
superseded by two **evidenced adapter defects** (observability + login ordering).
Neither touches trading logic. **PAPER READY remains NOT READY** until a re-run on
the US runner either completes the closed loop or surfaces the real OKX error
code/msg for classification.

## 12. Run 6 (46838762458) — Demo credentials were sent to the LIVE WS domain

Run 6 used head `255eedc` (the observability/login-ack fixes) and failed at
`connect()` with:

```
_privateWebSocketClient._read_loop() done ... ConnectionError('私有 WS 连接被对端关闭')
xpr.adapters.okx.errors.OKXNetworkError: 私有 WS 连接建立失败
```

With the new ack gate, `connect()` can no longer return before login succeeds;
the observed failure therefore means **no login ack arrived**. Root cause found
in configuration, corroborated by OKX's documented environment routing:

| Environment | REST | WebSocket private |
|-------------|------|-------------------|
| Live | `www.okx.com` + no demo header | `wss://ws.okx.com:8443/ws/v5/private` |
| Demo | `www.okx.com` + `x-simulated-trading: 1` | `wss://wspap.okx.com:8443/ws/v5/private` |

`deploy/config/paper.yaml` pointed at `ws.okx.com:8443/...?brokerId=okxpaper`
—— the **live** WS host. Demo credentials were consequently validated against
the live environment: login never acked, and the old (ungated) code then emitted
private-channel subscribes that OKX rejected with `60011 Please log in`. This
also explains why refreshing the secrets changed nothing.

### Fix (fund-safety isolation)

- `deploy/config/paper.yaml` — both WS URLs now use the official Demo domain
  `wspap.okx.com:8443` with `brokerId=9999`.
- `xpr/adapters/okx/factory.py` — `_derive_demo_ws_url()` forces the Demo host
  whenever `simulated == 1`, so a misconfigured paper YAML can never route Demo
  credentials to the live WS endpoint. Caller config is not mutated.
- `tests/integration/test_paper_e2e.py` — paper-startup assertion now expects
  `wspap.okx.com` instead of the obsolete `brokerId=okxpaper` marker.

### Gate result (after fix)

`ruff 0` · `mypy --strict xpr: 0 issues / 134 files` · `import-linter 4 KEPT` ·
`pytest 1087 passed, 4 skipped` · `coverage 95.00%` · domain diff empty.

### Verdict

**PAPER READY still NOT READY.** The Demo-vs-live WS routing defect is now fixed
and will be re-verified on the US runner. The REST `HTTP 400` business code/msg
remains unclassified because run 6 never reached order placement; the new 4xx
envelope parser will surface it on the next run.

## 13. Run 7 (46840438499) — real OKX 400 code surfaced: 50006 Invalid Content-Type

The Demo WS domain fix worked: `connect()` no longer timed out and the harness
reached order placement in ~3s. The newly added 4xx envelope parser finally
exposed the real REST failure:

```
place LIMIT failed: ... HTTP 400 code=50006
msg=Invalid Content-Type, please use the application/json format
```

Root cause: `OKXRestClient._request_json` sent `aiohttp` `data=<json str>` without
an explicit header, so aiohttp defaulted to `application/x-www-form-urlencoded`.
OKX V5 requires `Content-Type: application/json` for signed JSON bodies. This is
a genuine adapter defect (not an ENV ISSUE), previously masked by the discarded
4xx body. Fix: add the header whenever a JSON body is present; signature is
unchanged (the header is not part of the OKX prehash).

Two private-channel subscription errors were also observed but did not block
order placement: `60018 Subscribe failed, wrong URL or channel:orders` and
`64003 Your trading fee tier doesn't meet the requirement`. They are swallowed
by the read loop as per-message warnings; their impact on AC-4/6 remains to be
classified after the REST path passes.

### Gate result (after fix)

`ruff 0` · `mypy --strict xpr: 0 issues / 134 files` · `import-linter 4 KEPT` ·
`pytest 1088 passed, 4 skipped` · `coverage 95.00%` · domain diff empty.

### Verdict

**PAPER READY still NOT READY.** Next run must show a successfully SUBMITTED
LIMIT order; only then can cancel/MARKET/fill/lifecycle/positions be classified.

## 14. Run 8 (46841094519) — 50006 resolved; next envelope layer exposed code 1

The `application/json` fix worked: `50006` is gone. The harness now reaches the
OKX business layer and fails with:

```
place LIMIT failed: OKX 业务错误 1: All operations failed / All operations failed
```

`code=1` is a generic OKX envelope; the per-item reason is carried in
`data[].sCode` / `data[].sMsg`, which `_request_json` was discarding on the
`code != 0` path. Fix: preserve those fields in both the error message and
`Failure.reason`, with a truncated raw-body fallback when no per-item code is
present. No trading-logic change; signature path unchanged.

The private-channel warnings persist and remain unclassified:
`60018 Subscribe failed, wrong URL or channel:orders doesn't exist` and
`64003 Your trading fee tier doesn't meet the requirement to access this
channel`. They do not block REST order placement.

### Gate result (after fix)

`ruff 0` · `mypy --strict xpr: 0 issues / 134 files` · `import-linter 4 KEPT` ·
`pytest 1089 passed, 4 skipped` · `coverage 95.02%` · domain diff empty.

### Verdict

**PAPER READY still NOT READY.** Run 9 must reveal the underlying `sCode`
(e.g. balance / permission / instrument parameter) before any further fix.

## 15. Run 9 (46842060997) — root cause: clOrdId format rejected by OKX

The per-item envelope parser worked:

```
OKX 业务错误 1: All operations failed | sCode=51000 sMsg=Parameter clOrdId error
```

OKX V5 requires `clOrdId` to be **1–32 case-sensitive alphanumeric characters**
(no hyphens / underscores). The harness generated `xpr-paper-l-<ms>` (hyphens),
so every order was rejected before any trading logic ran. This also affects the
adapter's default ID: `str(uuid.uuid4())` contains hyphens and would be rejected
identically.

### Fix

- `tests/integration/paper_real/test_paper_demo_validation.py` — all three
  client order IDs are now alphanumeric (`xprpaperl<ms>` / `xprpaperm<ms>` /
  `xprpaperc<ms>`).
- `xpr/adapters/okx/rest_client.py` — both default `ClientOrderId` constructions
  use `uuid.uuid4().hex` (32 hex chars, OKX-safe). Unit test asserts the
  generated ID is alphanumeric and ≤32 chars.

### Known gap recorded for M12.4.4 (not changed here, G-1 discipline)

`xpr/use_cases/trading/engine.py:168` builds `xpr-{uuid4()}` and
`xpr/domain/order/entities.py:120` uses `str(uuid.uuid4())`; both contain
hyphens and would hit the same `51000` on the real trading path. The domain
layer is frozen (G-1: zero diff), and the use-case change is outside the
currently evidenced harness path, so both are logged as gap candidates for a
separate, explicitly authorized change rather than silently patched here.

The private-channel warnings (`60018 orders doesn't exist`, `64003 fee tier`)
persist and remain to be classified after the REST loop passes.

### Gate result (after fix)

`ruff 0` · `mypy --strict xpr: 0 issues / 134 files` · `import-linter 4 KEPT` ·
`pytest 1090 passed, 4 skipped` · `coverage 95.02%` · domain diff empty.

### Verdict

**PAPER READY still NOT READY.** Run 10 is the first attempt with an OKX-legal
client order ID; it should either reach SUBMITTED or expose the next real code.

## 16. Run 10 (46843115582) — account mode rejected the order (51010)

With an OKX-legal `clOrdId`, the envelope parser surfaced the next layer:

```
OKX 业务错误 1: All operations failed
| sCode=51010 sMsg=You can't complete this request under your current account mode.
```

`51010` here is an **account-mode** rejection, not an instrument/parameter bug.
The frozen design requires single-direction (net) positions (ADR-006), so the
harness must not silently switch `posSide` to long/short. Instead, a preflight
probe of `GET /api/v5/account/config` was added to the harness so the next run
reports `acctMode` / `posMode` alongside the failure. That will allow an
explicit decision: either configure the Demo account to the required mode, or
authorize a documented contract change.

The private-channel warnings (`60018`, `64003`) remain unchanged and are still
unclassified; they do not block REST order placement.

### Gate result (after preflight probe)

`ruff 0` · `pytest 1090 passed, 4 skipped` · domain diff empty.

### Verdict

**PAPER READY still NOT READY.** This is an environment/account configuration
finding, not a trading-logic defect. Awaiting `acctMode` / `posMode` evidence.

## 17. Runs 11–12 — account mode confirmed as the remaining blocker

Runs 11 (`46843976474`) and 12 (`46845356136`) both reproduced exactly:

```
sCode=51010 sMsg=You can't complete this request under your current account mode.
```

The added preflight probe of `GET /api/v5/account/config` returned an empty
`data` array on the Demo key, so `acctMode`/`posMode` could not be read through
that endpoint. No further code change can resolve this without guessing at the
account configuration, which would violate the evidence-driven governance rule.

### Final classification

| Layer | Status |
|-------|--------|
| Host network (physical machine) | ENV ISSUE — bypassed via US Actions runner |
| Harness `Result` API | FIXED (`dfffb13`) |
| REST 4xx / business-code observability | FIXED (`255eedc`, `31138c7`) |
| WS login ack gate + auth error surfacing | FIXED (`255eedc`) |
| Demo WS host routing (`wspap.okx.com`) | FIXED (`565d8ba`) |
| REST `Content-Type: application/json` | FIXED (`a418d12`) |
| `clOrdId` alphanumeric format | FIXED (`90aec3f`) |
| **OKX Demo account mode** | **USER/ENV ACTION REQUIRED** |

The private-channel warnings (`60018 orders doesn't exist`, `64003 fee tier`)
persist but are downstream of the account/configuration question and remain
unclassified; they do not block REST order submission.

### Resolution: user-authorized harness adaptation (2026-12-02)

The user explicitly authorized adapting the **harness** to the Demo account's
long/short (two-way) position mode instead of changing the account. Section 18
records that change. The product contract (ADR-006, one-way `posSide=net`) and
the whole production path remain untouched; only the validation entry point
mirrors the account mode it is exercising.

### Final verdict (superseded by §18)

**M12.4.3 = NOT PASS. M12.4.5 PAPER READY = NOT READY.** All evidenced code
defects are closed with zero domain-layer diff; the remaining blocker is an
OKX Demo account configuration outside the codebase.

## 18. Harness adapted to long/short (two-way) Demo account mode

Runs 10-12 proved the Demo key belongs to a **long/short** account: every order
sent with `posSide=net` (the frozen product design) returned
`sCode=51010 You can't complete this request under your current account mode`.
The user authorized adapting the harness rather than switching the account,
because ADR-006 freezes the product to one-way and the account is not ours to
change for a validation run.

### What changed (harness only, `tests/integration/paper_real/`)

| Concern | net mode (product) | long/short mode (harness now) |
|---------|--------------------|-------------------------------|
| Opening order | `posSide=net`, `reduceOnly=false` | `posSide=long`, `reduceOnly` omitted |
| Flatten order | `side=sell`, `posSide=net`, `reduceOnly=true` | `side=sell`, `posSide=long`, `reduceOnly` omitted |
| Mode source | — | `XPR_OKX_POS_MODE` env → `posMode` probe → dual default |

- `_resolve_pos_mode()` records both the resolved mode and its **source**
  (`env` / `probe posMode` / evidence-based default) in the report, so the run
  is never ambiguous about which account mode it exercised.
- `OrderRequest.validate()` forbids `reduce_only=True` with a non-NET
  `position_side`, so a dual-mode close cannot be expressed as `reduceOnly`;
  it is `side=sell` + `posSide=long`, which is how OKX closes a long in
  long/short mode.
- The workflow sets `XPR_OKX_POS_MODE: "long_short"` explicitly (deterministic,
  reviewable in the run diff) instead of relying on client-side detection.

### Consequence for the product path (M12.4.4 gap candidate, NOT changed)

`use_cases/trading/engine.py` builds close orders with `reduce_only=True` and
the adapter hardcodes `posSide=net`. Against a long/short account that path
would fail with the same 51010. This is **out of M12.4.3 scope** (the harness
exercises adapters + trading layer directly, per M12.4.2 §8) and remains a
documented gap for M12.4.4 adjudication, together with the alphanumeric
`clOrdId` gap already logged.

### Expected next-run outcomes

| Observed | Classification |
|----------|----------------|
| LIMIT → SUBMITTED, cancel OK, MARKET fills, AC-1~7 PASS | M12.4.3 PASS → M12.4.5 PAPER READY candidate |
| New `sCode` (balance / instrument / permission) | New evidenced defect, fix and re-run |
| 51010 persists with `posSide=long` | Account is not long/short either → re-open account-mode question |

Gates after this change: `ruff 0`, `mypy --strict 0`, `import-linter 4 KEPT`,
`pytest 1090 passed / 4 skipped`, `coverage 95.02%`, `git diff -- xpr/domain`
empty (G-1 held).


## 19. Run 13 — real root cause: `acctLv=1` (Simple/Spot mode), not position mode

Run 13 (`46875890967`, head `98b41a1`) executed with `XPR_OKX_POS_MODE=long_short`
and finally printed the account configuration that runs 11-12 could not read:

```
OKX_ACCOUNT_MODE: {'acctLv': '1', 'acctMode': None, 'posMode': 'net_mode'}
OKX_POS_MODE_USED: long_short (source=env XPR_OKX_POS_MODE)
```

Then the LIMIT order still failed with the identical envelope:

```
place LIMIT failed: OKX 业务错误 1: All operations failed |
  sCode=51010 sMsg=You can't complete this request under your current account mode.
```

### Correction of the §18 hypothesis

`posMode` is **`net_mode`** — the account was already one-way, so the
long/short adaptation authorized earlier was unnecessary. The single blocking
fact is `acctLv=1` (**Simple / Spot mode**), which cannot trade any derivative:
OKX rejects SWAP orders from a spot-mode account with 51010 regardless of
`posSide`. Per OKX's own guidance, only `acctLv` 2/3/4 support derivatives.

`acctMode: None` also shows the earlier probe read a field that V5 does not
return; `acctLv` + `posMode` are the authoritative fields, and they are now what
the harness records.

### Harness change (still harness-only)

| Step | Behaviour |
|------|-----------|
| Preflight A | Reads `acctLv`/`posMode`/`perm`/`uid` **before** any WS connection |
| Level switch | If `XPR_OKX_ACCOUNT_LEVEL` is set and differs, calls `POST /api/v5/account/set-account-level` (demo-only endpoint) and re-reads the config |
| Fail fast | If `acctLv` is still `1`, fails immediately with an actionable message instead of one more cryptic 51010 |
| Pos mode | `XPR_OKX_POS_MODE` → probe `posMode` → one-way default (probe is now authoritative; it answered `net_mode`) |

The workflow sets `XPR_OKX_ACCOUNT_LEVEL: "2"` (Spot and futures mode) and drops
the `long_short` override, so the run exercises the product's own one-way
semantics instead of an incorrect dual-mode assumption.

### Next-run classification

| Observed | Meaning |
|----------|---------|
| `set-account-level` OK + LIMIT SUBMITTED + AC-1~7 PASS | M12.4.3 PASS → PAPER READY candidate |
| `set-account-level` rejected (59000/50113/etc.) | Account cannot switch via API → user must switch in the OKX Demo web UI, then re-run |
| New `sCode` after the switch | New evidenced defect; fix and re-run |

Gates: `ruff 0`, `mypy --strict 0`, `import-linter 4 KEPT`, `pytest 1090 passed /
4 skipped`, `git diff -- xpr/domain` empty (G-1 held).

## 20. Run 14 — API-level account-level switch rejected (`51070`)

Run 14 (`46877218161`, head `454e54d`) executed the new preflight. The probe now
answers reliably (the earlier "empty data" was a mis-observed run):

```
OKX_ACCOUNT_MODE_BEFORE:  {'acctLv': '1', 'posMode': 'net_mode', 'perm': 'read_only,withdraw,trade', 'uid': '202611076301463552'}
OKX_POS_MODE_USED: net (source=probe posMode)
```

`POST /api/v5/account/set-account-level {"acctLv": "2"}` was then refused:

```
{"code":"51070","data":[],
 "msg":"You do not meet the requirements for switching to this account mode.
        Please upgrade your account mode on the OKX website or app."}

OKX_ACCOUNT_MODE_AFTER_SWITCH: {'acctLv': '1', ...}
```

The harness then failed fast as designed (no order was sent):

```
Failed: OKX Demo 账户为简单交易/现货模式（acctLv=1），无法交易 SWAP：
任何下单都会返回 sCode=51010。...
```

### Classification

| Item | Result |
|------|--------|
| Probe (`acctLv`/`posMode`/`perm`/`uid`) | WORKS — harness evidence is now complete |
| Position mode resolution | CORRECT (`net`, from probe; §18 dual-mode override removed) |
| API account-level switch | **BLOCKED by OKX (`51070`)** — requires the OKX website/app |
| Order path | Never reached (fail-fast, zero orders sent) |

`51070` is an OKX-side prerequisite (account/KYC/risk agreement), not a code or
signature defect. No further code change can lift it; the account mode must be
changed in the OKX Demo web or app UI.

### Security observation (non-blocking, flagged)

The Demo API key carries `perm: read_only,withdraw,trade`. A validation-only
harness never needs `withdraw`. Recommend re-issuing the Demo key with
`read_only,trade` only; this does not affect M12.4.3 results.

### Required next step (single, external)

In the OKX **Demo** account: switch the account mode from Simple/Spot (`acctLv=1`)
to **Single-currency margin (`acctLv=2`)**. Then re-run the workflow; the harness
will read `acctLv=2` and proceed straight to the closed loop.

Gates unchanged: `ruff 0`, `mypy --strict 0`, `import-linter 4 KEPT`,
`pytest 1090 passed / 4 skipped`, `git diff -- xpr/domain` empty.

---

## 21. Account mode switched (`acctLv` 1 → 2) via the OKX web UI

`51070` (§20) is only liftable in the OKX web/app UI, and the switch had a
precondition the API never reported: the Demo account carried an outstanding
borrowing (`BTC` equity `-0.7683`, ≈ `$46k` liability), and OKX refuses any
account-mode change while a debt exists.

Resolution path (all done in the browser, no API):

1. Trading page showed `切换账户模式并交易` instead of Buy/Sell → opened the
   right-hand `账户模式设置` drawer.
2. The drawer reported `您还未还清借币`. `/zh-hans/loan` and
   `/zh-hans/trade-convert` both failed to redirect; `借币管理` showed
   `暂无活期借币` (the debt was not an open *loan*, so no repayment button).
3. Repaid by **buying 46,200 USDT of BTC** at market on the spot page
   (≈ `0.7692 BTC`); a spot buy of the borrowed coin auto-covers the same-coin
   liability. Assets page then showed `维持保证金率 无借币 / 借币金额 $0`,
   `BTC` equity = balance = `0.7778`.
4. Selected `合约模式` → `切换` → accepted the risk dialog (`立即切换`).
5. Order button became `买入（做多）/ 卖出（做空）`; the `现货模式` tag on the
   assets page disappeared.

Confirmed by run 15:

```
OKX_ACCOUNT_MODE_BEFORE: {'acctLv': '2', 'posMode': 'net_mode',
                          'perm': 'read_only,withdraw,trade', ...}
```

`51010` is gone permanently. Note the account ended up in `net_mode`, which is
exactly the one-way mode ADR-006 requires — the §18 dual-mode harness override
is now unnecessary but harmless (it resolves `net` from the probe).

## 22. Runs 15–17 — four more real adapter defects, then a misleading green

Each run peeled one envelope layer. All four are genuine adapter defects, fixed
and pushed:

| Run | Symptom | Root cause | Fix |
|-----|---------|------------|-----|
| 15 | Every `positions` message dropped: `字段 margin 缺失或为空` | Cross margin assigns no per-position margin, OKX returns `margin: ""` | `_parse_optional_decimal(...) or Decimal("0")` |
| 15/16 | WS `60018 Subscribe failed` on all three channels | `orders`/`fills` subscriptions omitted `instType` | pass `inst_type` to all three |
| 16 | WS `60012 Illegal request: {"op":"ping"}` | OKX heartbeat is **plain text** `ping`/`pong`, not JSON | `_send_text("ping")`, handle text before `json.loads` |
| 17 | AC-3 reported PASS while `fills` was actually rejected | `subscribe` only sends; `event=error` arrives asynchronously | per-channel send + 0.6 s attribution window |

Run 17 is the important one: it produced a **false green** on AC-3. `subscribe`
is fire-and-forget, so a rejected channel still counted as subscribed and the
failure only resurfaced later as an unattributable `AC-4 = ENV ISSUE`.

## 23. Run 18 (`da229de`) — attribution worked, wrong code reported

The per-channel attribution landed and named the culprit:

```
私有 WS 频道 fills 订阅失败（instType=SWAP）:
60001: Your trading fee tier doesn't meet the requirement to access this channel.
```

`orders` and `positions` subscribed fine (and `positions` immediately pushed a
snapshot); only `fills` was refused. The reported code was `60001`.

## 24. Ground truth — direct Demo WS probe (no client code in the path)

Rather than keep guessing from client-side logs, a throwaway workflow
(`workflow_dispatch`, deleted afterwards) connected straight to
`wss://wspap.okx.com/ws/v5/private`, logged in, and printed **raw frames** for
every `instType` variant of `fills`.

### 24.1 The error code is `64003`, not `60001`, and is instType-independent

```
LOGIN -> {"event":"login","msg":"","code":"0","connId":"e54fb05d"}
SUB [{"channel":"fills","instType":"SWAP"}]  -> {"event":"error","code":"64003",
     "msg":"Your trading fee tier doesn't meet the requirement to access this channel."}
SUB [{"channel":"fills","instType":"ANY"}]   -> 64003 (identical message)
SUB [{"channel":"fills"}]                    -> 64003 (identical message)
SUB [{"channel":"fills","instType":"SPOT"}]  -> 64003 (identical message)
SUB [{"channel":"fills","instType":"swap"}]  -> 64003 (identical message)
SUB [{"channel":"fills","instType":"SWAP","instId":"XRP-USDT-SWAP"}] -> 64003
```

Six variants, one identical rejection. The gate is **not** a payload problem, so
no `instType` juggling can clear it. (Note the code differs from the `60001`
seen in run 18 — OKX returns both codes with the same wording for this gate,
hence `_CHANNEL_ACCESS_DENIED_CODES = {"60001", "64003"}`.)

Subscribing all three channels in a single batch confirms ordering is not the
issue either: `orders` and `positions` still succeed while `fills` errors.

### 24.2 Root cause: the Demo account has no fee tier

```
ACCOUNT {"acctLv":"2","posMode":"net_mode","perm":"read_only,withdraw,trade",
         "feeTier":null,"level":"Lv1"}
```

`feeTier` is `null`. That is the whole story: the channel gate reads an account
attribute that the Demo account does not have. Nothing in `xpr/` can change it.

### 24.3 `orders` already carries the full fill facts

A real 1-contract `XRP-USDT-SWAP` market order, with only `orders` subscribed:

```
ORDERS-PUSH {"state":"live",   "fillPx":"",       "fillSz":"0", "accFillSz":"0", "fee":"0"}
ORDERS-PUSH {"state":"filled", "fillPx":"0.9376", "fillSz":"1", "avgPx":"0.9376",
             "accFillSz":"1", "fee":"-0.04688", "feeCcy":"USDT",
             "reduceOnly":"false", "posSide":"net", "tdMode":"cross"}
```

Every field needed to reconstruct a `Fill` (price, size, cumulative size, fee,
reduce-only, position side) is present in the `orders` push.

### 24.4 REST `/trade/fills` works on the same account

```
GET /api/v5/trade/fills?instType=SWAP  -> code=0, n=9
```

So fill *data* is available; only the **WS `fills` channel** is gated.

### 24.5 Classification

| Item | Verdict |
|------|---------|
| `fills` WS rejection | **ENV ISSUE** — account attribute (`feeTier=null`), not a code defect |
| `orders` / `positions` WS | PASS — subscribe + snapshot verified |
| `orders`-derived fills | VIABLE fallback — full fill facts verified in the push |
| REST `/trade/fills` | VIABLE fallback — `code=0` |
| ADR-023 (`fills` channel as fill source) | **NOT proven broken in LIVE** — a live account has a real `feeTier`, so the gate may not apply there |

## 25. Code changes in this round

Two real defects plus one diagnostic upgrade. No domain change (G-1 intact).

| File | Change | Why |
|------|--------|-----|
| `xpr/adapters/okx/errors.py` | new `OKXChannelAccessDeniedError` (`channel`, `okx_code`, `retryable=False`) | separate "account attribute denied" from "our payload is wrong" (60018) |
| `xpr/adapters/okx/private_ws.py` | `_subscriptions: dict[str, (instType, instId)]` + `_restore_subscriptions()` | reconnect used to replay the channel **name only**, dropping `instType` → every reconnect re-triggered `60018` |
| `xpr/adapters/okx/private_ws.py` | denied channel rolled back from `_subscriptions` | otherwise each reconnect replays the rejected channel forever |
| `xpr/adapters/okx/private_ws.py` | `subscribe_execution_events(allow_degraded=False)` now returns per-channel results | default stays fail-fast (missing `fills` breaks ADR-023 → must not silently degrade); validation may opt into degradation and record evidence |
| `tests/integration/paper_real/…` | AC-3 uses `allow_degraded=True` and records per-channel outcome | previously the first rejection aborted the whole loop, so AC-4…AC-7 never ran — hiding the fact that the other channels are healthy |

Gate status after this round:

```
ruff check                  All checks passed
mypy --strict               0 errors (134 files)
lint-imports                4 kept, 0 broken
pytest                      1094 passed, 4 skipped
git diff -- xpr/domain      empty
```

### 25.1 Repo hygiene issue found (unpinned `ruff`)

`pyproject.toml` declares `ruff>=0.5.0` with no lock, and the local toolchain
resolves to `0.16.0`, whose formatter wants to reflow 32 files — including
files untouched by this milestone (`position_tracker.py`, `rest_client.py`).
That is pre-existing drift, not introduced here, so no mass reformat was done.
`ruff format --check` will therefore fail on this repo until `ruff` is pinned.
Flagged for a separate decision; `ruff check` (lint rules) is clean.

---

## 26. Run 19 (`421b8a9`) — full AC report, failure narrowed to `fills` only

`46902153618`, head `421b8a9`. Account preflight now clean on the first read
(no switch attempt needed):

```
OKX_ACCOUNT_MODE_BEFORE: {'acctLv': '2', 'posMode': 'net_mode',
                          'perm': 'read_only,withdraw,trade',
                          'uid': '202611076301463552'}
OKX_POS_MODE_USED: net (source=probe posMode)
```

Full classification:

```
{
  "AC-1":  "PASS",        // LIMIT order accepted → SUBMITTED
  "AC-2":  "PASS",        // cancel accepted
  "AC-3":  "ENV ISSUE",   // fills channel denied (64003, feeTier=null)
  "AC-4":  "ENV ISSUE",   // no WS fill delivery (consequence of AC-3)
  "AC-5":  "ENV ISSUE",   // no PositionOpened (consequence of AC-3)
  "AC-6":  "PASS",        // positions channel projection established over WS
  "AC-7":  "PASS",        // REST position == WS projection
  "AC-8":  "P2 GAP",
  "AC-9":  "P2 GAP",
  "AC-10": "PASS",        // flatten cleanup
  "AC-11": "PASS"         // WS disconnect + session close
}
```

The gate then stopped on the first non-PASS P0/P1 item:

```
AssertionError: AC-3 = ENV ISSUE (P0/P1 must PASS for PAPER READY)
```

### 26.1 What this run actually proves

This is the first run where the **WS execution-event path is genuinely
exercised end to end**, and it works for two of the three channels:

- `orders` accepted, real LIMIT placed (`AC-1`) and cancelled (`AC-2`).
- `positions` channel pushed a real snapshot and the `PositionTracker`
  projection was created from it (`AC-6` PASS) — this is the C-phase
  `update_projection` path under real market data.
- REST reconciliation agreed with the WS projection (`AC-7` PASS).
- Cleanup flattened the position (`AC-10`) and shutdown was clean (`AC-11`).

Only the three `fills`-dependent items are unresolved, and they are all the same
single root cause: `feeTier=null` on the Demo account (§24.2).

### 26.2 The admission rule contradicts its own contract

The assert reads:

```python
# P0/P1 admission (M12.4.2 §5.2): all must PASS (or proven ENV ISSUE non-defect).
for ac in (1, 2, 3, 4, 5, 6, 7, 10, 11):
    assert results.get(ac) == "PASS", ...
```

The comment admits "proven ENV ISSUE non-defect", the code does not. With §24
now supplying the proof, whether AC-3/4/5 may be admitted as ENV ISSUE is an
**adjudication item**, not a code change to be made unilaterally — it decides
whether M12.4.5 is PAPER READY.

---

## 27. ADR-024 实施：成交改由 `orders` 派生 —— M12.4.3 通过

Adjudication: the `fills` channel was ruled out as a structural dependency
(§24) and ADR-024 froze the replacement contract (fill derivation from
`orders`). Two commits implement it, then three runs close the milestone.

| Commit | Content |
|--------|---------|
| `9d9eb84` (tag `m12-step12.4.4-adr024-fill-derivation-v1.0`) | ADR-024 Contract Freeze |
| `7967a0b` (tag `m12-step12.4.4-fill-derivation-implementation-v1.0`) | `OrderFillDeriver` + subscription set 3→2 + 12 unit tests |
| `e37a397` | harness: flat-start preflight + AC-5 polling |
| `fcdc570` | harness: post-cleanup position judged by `is_open` |

### 27.1 Run 20 — derivation works, AC-4 turns PASS, AC-5 still not

```
AC-1 PASS  AC-2 PASS  AC-3 PASS  AC-4 PASS  AC-5 ENV ISSUE
AC-6 PASS  AC-7 PASS  AC-10 PASS AC-11 PASS
evidence: fills_received=2, position_opened_events=0
```

AC-3 turned PASS (both channels subscribe) and AC-4 turned PASS — the derived
fill really arrives. AC-5 produced no `PositionOpened`, and the evidence held
two independent causes:

1. **A leftover position.** `TradingEngine.start()` reconciles against
   `AccountPort` in the background; with an existing position
   `PositionTracker._lifecycle` starts as `OPEN`, so a non-reducing fill lands
   `before == after` → `NONE` → no `PositionOpened`. A0 now flattens before
   `start()` and re-verifies emptiness, failing fast if it cannot.
2. **A read-after-schedule race.** `_on_fill` appends to `fills`
   *synchronously* but hands `_process_fill` to `create_task`; AC-4 returned on
   the append and AC-5 then read an empty event store. AC-5 now polls until
   `OBSERVE_TIMEOUT`.

Both are harness defects, not product defects — `update_from_fill` behaved
exactly as ADR-023 specifies.

### 27.2 Runs 21 / 22 — green, twice

```
AC-1 PASS   AC-2 PASS   AC-3 PASS   AC-4 PASS   AC-5 PASS
AC-6 PASS   AC-7 PASS   AC-8 P2 GAP AC-9 P2 GAP
AC-10 PASS  AC-11 PASS
```

Run 21 (`e37a397`): `1 passed`, `fills_received=1`, `position_opened_events=1`.
Run 22 (`fcdc570`): identical, plus `post_cleanup_position_open=false`,
`post_cleanup_position_size="0"`.

`fills_received=1` is the meaningful number: the market order produced **one**
derived fill from `accFillSz: 0 → 1`, and it drove **one** lifecycle transition.
Run 20's `2` was the leftover-position artifact.

### 27.3 M12.4.3 verdict

| AC | Result | Basis |
|----|--------|-------|
| AC-1 | PASS | LIMIT accepted → `SUBMITTED` (accepted ≠ filled) |
| AC-2 | PASS | cancel accepted |
| AC-3 | PASS | `orders` + `positions` login/subscribe |
| AC-4 | PASS | derived fill delivered to the app layer |
| AC-5 | PASS | `PositionOpened` emitted on a real transition |
| AC-6 | PASS | `positions` WS projection established |
| AC-7 | PASS | REST position ≡ WS projection |
| AC-8 / AC-9 | P2 GAP | duplicate events / reconnect — out of M12.4.3 scope (M12.4.2 §6) |
| AC-10 | PASS | flatten cleanup, verified flat (`size=0`) |
| AC-11 | PASS | WS disconnect + session close |

**M12.4.3 = PASS** (all P0/P1 items green, verified on two consecutive runs).

### 27.4 Residual items carried forward

- **AC-8 / AC-9 remain P2 GAP.** They were never pre-implemented as code
  (M12.4.2 §6) and must be classified from real behaviour before LIVE.
- **`trade_id` is synthetic** (`{ordId}@{accFillSz}`) per ADR-024 Decision 3 —
  no exchange-level trade id is available on the `orders` channel.
- **`orders` snapshot replay** — if OKX ever adds one, ADR-024 Decision 4 must
  be re-reviewed (a replay would be counted as new fills).
- **Security (unchanged):** the Demo key still carries `withdraw`. Re-issue as
  `read_only,trade`.

Gate status at the close of M12.4.3:

```
ruff check                  All checks passed
mypy --strict               0 errors (135 files)
lint-imports                4 kept, 0 broken
pytest                      1107 passed, 4 skipped
git diff -- xpr/domain      empty
```
