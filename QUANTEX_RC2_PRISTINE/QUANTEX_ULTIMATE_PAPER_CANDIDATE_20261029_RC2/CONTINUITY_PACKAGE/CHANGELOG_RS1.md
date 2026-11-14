# CHANGELOG — Runtime Stabilization Milestone RS-1

## Fixed
- **`multi_symbol.py`**: `SymbolWorker.startup()`/`evaluate()` now catch
  `SystemExit` alongside `Exception` — this was the confirmed primary
  cause of "most symbols OFFLINE": `quantex_engine.py`'s
  `sys.exit(1)` on insufficient training data was uncaught, silently
  killing the entire scanner thread and preventing every symbol later
  in the watchlist from ever attempting startup.

## Added
- **`multi_symbol.py`**: worker recovery lifecycle —
  `STATUS_ERROR_COOLDOWN` / `STATUS_ERROR_PERMANENT`, exponential
  backoff, configurable retry count/cooldown, automatic per-cycle retry
  of cooldown-expired workers, full state reset on successful recovery.
- **`multi_symbol.py`**: structured logging (symbol, phase, exception
  type/message, thread id, retry count) for every startup/shutdown/
  cooldown/recovery transition.
- **`quantex_engine.py`**: `DataFetcher._log_fetch_diagnostics()` —
  logs exchange, mode (DRY-RUN/TESTNET/LIVE), last candle timestamp,
  current UTC, age, and threshold on every fetch attempt; cache-fallback
  path now logs distinctly from a fresh-fetch staleness rejection.
  Zero changes to `DataValidator.validate()` (confirmed single call
  site before touching anything).
- **`multi_symbol.py`**: `_reconcile_status()` — guarantees
  `/api/status` can never serve a scanner_status/is_running combination
  that contradicts itself; new `"crashed"` terminal state, distinct
  from a clean `"stopped"`.
- **`app.py`**: `GET /api/runtime-health` — worker counts by lifecycle
  state, exchange-connectivity signal, last successful candle/signal,
  uptime, memory/CPU (via new optional `psutil` dependency).
- **`script.js`/`style.css`**: explicit rendering for `error_cooldown`/
  `error_permanent`/`crashed` states (previously fell through to a
  misleadingly calm generic "idle" appearance); fixed two places
  (`renderOverviewKpis`, `renderStartupProgress`) that would have
  silently miscounted cooldown/permanent-failure workers as healthy.
- **`test_rs1_stabilization.py`**: 22-check regression suite covering
  all 6 tasks.
- **`requirements.txt`/`setup_check.py`**: `psutil` added as a new
  soft/optional dependency, degrading gracefully like every existing
  optional dependency in this codebase.

## Not done this pass (explicitly out of RS-1's scope, not forgotten)
- `DataFetcher._init_ex()`'s broad exception-swallowing on exchange
  init failure (Priority 1/2 finding from the original debugging
  session) — untouched.
- Confirming whether testnet market sparsity is actually the cause of
  reported stale candles — Task 4 makes this conclusively answerable
  from real logs; it does not answer it from this sandbox.
- A genuine long-running (multi-hour, live-exchange) stability test —
  not possible without real exchange access.
