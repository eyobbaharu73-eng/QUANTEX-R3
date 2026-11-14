# QUANTEX RC3 Security & Paper-Only Safety Report

**Release Candidate:** `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261112_RC3`  
**Operating Classification:** STRICT PAPER-ONLY RESEARCH SYSTEM (NO LIVE TRADING, NO EXCHANGE TESTNET ORDERS)

---

## 1. Structural Paper-Only Execution Boundary

RC3 preserves and reinforces the RC2 runtime boundary preventing real or testnet order submission across all supported production interfaces:

1. **Zero Exchange Order Calls in Runtime Source:** Static AST inspection (`tests/test_paper_only_boundary_p0.py`) verifies zero calls to `create_order`, `create_market_order`, `create_limit_order`, `cancel_order`, `cancel_all_orders`, `edit_order`, `withdraw`, `transfer`, `fetch_balance`, `set_leverage`, or `set_margin_mode` across production runtime modules.
2. **Engine-Level Refusal (`ExecutionEngine` & `BrokerAdapter`):** `ExecutionEngine(dry_run=False)`, direct `dry_run` mutation attempts, and `_place_live` / `_init_exchange` / `_reconcile_order` raise `PaperOnlyReleaseError`. `BrokerAdapter.set_mode()` accepts `"paper"` only and rejects `"live"` or `"testnet"`.
3. **API Floor Enforcement (`POST /api/start`):** Requests specifying `dry_run: false`, `testnet: true`, `execution_backend: "exchange"`, or `market_data_mode: "testnet"` are programmatically overridden to `dry_run=True`, `testnet=False`, `execution_backend="paper"`, and `market_data_mode="public"`.
4. **Public Read-Only Market Data (`DataFetcher` & `MicrostructureEngineV2`):** Market data ingestion uses unauthenticated public exchange REST endpoints (`kraken` default) with zero exchange API keys or trading secrets. Under QX-24, `MicrostructureEngineV2` no longer calls Binance endpoints when configured for non-Binance exchanges or testnet mode.
5. **Process-Wide `PAPER_HALT` Kill Gate:** Any fill simulated through `ExecutionEngine` or `BrokerAdapter` acquires `PAPER_HALT.fill_gate()`. Automatic halts fire immediately upon non-finite equity/P&L updates (QX-02), corrupted account state loads (QX-02/QX-08), or position persistence failures (QX-07), writing to a single `PROJECT_ROOT`-anchored audit trail (`logs/execution_halt.jsonl`, QX-17).

---

## 2. REST API Hardening & Secret Hygiene (QX-11, QX-12, QX-19, QX-20)

| Control Surface | RC2 Vulnerability | RC3 Hardened Behavior | Verifying Check |
|---|---|---|---|
| **Flask Session `SECRET_KEY`** | Static default string `"quantex-secret-key"` when env unset. | Defaults to fresh 64-char cryptographic random hex via `secrets.token_hex(32)` unless `QUANTEX_SECRET_KEY` is provided. | `probe_secret.py` (PASS), `test_rc3_repairs.py` |
| **CSRF & Origin Guard (`_csrf_and_origin_guard`)** | No Origin/Referer verification; `text/plain` POST bypassed CORS preflight. | Rejects cross-origin `Origin` / `Referer` mismatches and blocks `text/plain`, `application/x-www-form-urlencoded`, and `multipart/form-data` on POST/PUT/PATCH/DELETE with **HTTP 403**. | `probe_secret.py` (HTTP 403), `test_rc3_repairs.py` |
| **Server Bind Address** | Risk of unintended LAN exposure. | Defaults strictly to `127.0.0.1` (`QUANTEX_HOST` env opt-in with explicit warning). | `app.py` entrypoint + `test_security_fixes.py` |
| **Payload Type & Numeric Bounds (`/api/start`, `/api/halt`)** | JSON lists, booleans (`True`/`False`), `NaN`/`Inf`, and unbounded ints accepted or panicked (500). | Rejects non-dict JSON, bools in numeric fields, `NaN`/`+/-Inf`, invalid risk ratios, and `max_concurrent_positions` outside `[1, 50]` with **HTTP 400** and zero state mutation. | `repro_api.py` (HTTP 400), `test_rc3_repairs.py` |
| **Telegram & Log Secret Redaction** | Failed Telegram HTTP exceptions logged bot token URLs verbatim to `/api/errors`. | `redact_secrets()` strips `bot<digits>:<token>` strings and bearer tokens before log emission and before serving bounded responses via `GET /api/errors`. | `probe_leak.py` (`bot[REDACTED]`), `test_rc3_repairs.py` |
| **Operational Readiness Separation (`/api/readiness`)** | Reported ready despite missing ML dependencies or untrained models. | Separates `alive`, `dependencies_ready`, `market_data_ready`, `strategy_ready`, and `execution_ready`; `ModelRegistryManager.promote()` refuses nonexistent model versions. | `repro_api.py` (HTTP 200), `test_rc3_repairs.py` |

---

## 3. Security Scope Boundaries (Stated Honestly)
- Paper-only safety protects all supported interfaces (`app.py`, `MultiSymbolScanner`, `QuantexUltimate`, `ExecutionEngine`, `BrokerAdapter`, CLI). It cannot restrict arbitrary Python scripts executed outside the application by a local OS user who manually imports `ccxt` with personal credentials.
- When `QUANTEX_API_TOKEN` is unset on localhost (`127.0.0.1`), local same-origin callers may start/stop the paper scanner (which cannot place live orders). Operators exposing `QUANTEX_HOST=0.0.0.0` should always configure `QUANTEX_API_TOKEN`.
