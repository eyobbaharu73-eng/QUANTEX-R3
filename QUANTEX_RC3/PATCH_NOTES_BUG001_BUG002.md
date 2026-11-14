> **Historical.** `ExecutionEngine._place_live`/`_reconcile_order` described below no longer exist as working code in RC1: the retry/idempotency
> protocol was moved in RC1 to `IdempotentOrderSubmitter` and REMOVED from the runtime in RC2 (a test-only reference model remains in `tests/_reference_order_protocol.py`). See CHANGELOG_RC2.md.

# QUANTEX — Patch Notes: BUG-001 and BUG-002

Fixes the two P0 findings from `QUANTEX_INDEPENDENT_REVIEW.md` that kept the project's
final gate at YELLOW instead of GREEN. Both were independently re-confirmed against the
actual shipped code in `QUANTEX_RS1_Paper_Ready_Validated.zip` before any change was made
(not just trusted from the review's word), and both fixes have been re-verified the same
way afterward.

## What changed

### BUG-001 — `/api/start` unauthenticated `dry_run`/`testnet` bypass

**File:** `app.py`

Previously, `dry_run`/`testnet` were read straight from the POST body with no floor:
```python
base_cfg["dry_run"] = bool(body.get("dry_run", True))
base_cfg["testnet"] = bool(body.get("testnet", True))
```
Any unauthenticated caller could POST `{"dry_run": false, "testnet": false}` and reach
real `ccxt` order placement, provided exchange credentials happened to be configured.

**Fix:** a new module-level flag, `QUANTEX_ALLOW_LIVE_TRADING`, is read **once at server
startup** from the operator's own environment on the machine running the server — never
from a request body, query string, or any other network input. This mirrors the same
pattern the CLI's `--live` flag already used safely (a local, deliberate flag, not a
remote parameter).

- If `QUANTEX_ALLOW_LIVE_TRADING` is **not set** (the default): `/api/start` ignores
  whatever `dry_run`/`testnet` the request body asks for and force-starts in paper mode.
  A warning is logged, and the JSON response now honestly reports what actually happened
  (`"dry_run": true, "testnet": true, "live_trading_allowed_on_server": false`) instead of
  echoing back the caller's original request.
- If the operator has explicitly set `QUANTEX_ALLOW_LIVE_TRADING=1` on the server itself:
  the request body's values are honored as before — intentional testnet/live use is not
  blocked, only the *unauthenticated default* case is.

**Also hardened alongside this fix:** the dashboard's default host binding changed from
`0.0.0.0` to `127.0.0.1`. Combined with zero route authentication (a separate, larger
change not made here), binding to all interfaces by default meant any device on the same
network could reach `/api/start` at all. Set `QUANTEX_HOST=0.0.0.0` explicitly if you
deliberately want the dashboard reachable from other machines — a warning is logged when
you do.

**What this does NOT fix:** there is still no authentication on any of the 25 routes.
`QUANTEX_ALLOW_LIVE_TRADING` closes the specific reachable path to real money; it is not a
general auth layer. If you ever bind this dashboard to a network other than your own
trusted LAN, add real authentication first.

### BUG-002 — Live order retry loop had no idempotency check

**File:** `quantex_engine.py` (`ExecutionEngine._place_live`)

Previously, any exception during `create_market_order()` — including the common case of a
network timeout *after* the exchange already filled the order — caused an unconditional
resubmission of the identical order, up to 3 times by default.

**Fix:** every order now carries a generated `client_order_id`. Before any retry attempt
(attempt 2 and beyond), a new helper, `ExecutionEngine._check_prior_fill()`, queries the
exchange (`fetch_order` by client order ID) to confirm whether the previous attempt
actually filled. If it did, that fill is returned directly and no duplicate order is
placed. If the status check itself isn't supported by the configured exchange, or fails,
the code falls back to the old retry behavior for that attempt rather than crashing —
this residual risk is documented directly in the method's docstring, since idempotency-key
support varies by exchange and should be confirmed for whichever exchange you actually
configure before relying on this for real capital.

## Verification performed (all re-run against these exact files, not trusted from claims)

- `python3 -m py_compile` on every `.py` file: **clean**.
- `python3 quantex_engine.py --check`: runs successfully.
- `tests/test_rs1_stabilization.py` (the existing 63-test suite): **all pass**, unchanged
  by this patch — confirms nothing else broke.
- **New:** `tests/test_security_fixes.py` — 9 targeted checks, all pass:
  - BUG-001: the exact reproduction from the review (`POST /api/start` with
    `dry_run=false, testnet=false`) is now downgraded to paper mode server-side, and the
    response transparently reports this.
  - BUG-001: an explicit operator opt-in (`QUANTEX_ALLOW_LIVE_TRADING=1`) still works —
    the fix doesn't silently break intentional testnet/live use.
  - BUG-002: a simulated "order filled, response lost" failure is correctly detected via
    status check, and no duplicate order is placed.
  - BUG-002: a genuine failure (never actually filled) still retries normally — the fix
    doesn't block legitimate retries.
  - BUG-002: an exchange with no order-status lookup support fails safe (falls back, does
    not crash).
- `stage_v_validation.py`, re-run fresh in an environment with **real `ccxt` and
  `flask_socketio` installed** (neither the original knowledge base's authors nor the
  independent reviewer had these available in their sandboxes): **19/19 checks pass**
  (18 original + the new security regression file), including the `PipelineParityValidator`
  portion at 11/11.

## What is intentionally NOT changed in this patch

Per the independent review's own prioritization (`§16`/`§17`), everything else — the 26
silent `except Exception: pass` sites, the dual `RiskManager._positions`/
`PortfolioExposureGuardian` risk ledgers, the `DataFetcher._init_ex()` auth-detection gap,
the standalone CLI `--live` path's missing candle-gate — is real but lower-severity and
was left untouched here, so this patch stays scoped to the two items that were blocking
the GREEN gate. See `QUANTEX_INDEPENDENT_REVIEW.md` for full detail on each.

## Before you run this for real

The review's own restrictions still apply until you've independently verified this patch
in your actual environment:

1. Don't configure real exchange API credentials until you've tested BUG-001's fix
   yourself against your actual `app.py` deployment.
2. Leave `QUANTEX_HOST` unset (now defaults to `127.0.0.1`) unless you specifically need
   LAN access, and understand that means no additional auth exists if you do.
3. Confirm your configured exchange actually supports `fetch_order` lookup by
   `clientOrderId` — BUG-002's fix degrades gracefully but not silently-safely if it
   doesn't (it logs a debug line and falls back to the old retry behavior for that one
   attempt).
