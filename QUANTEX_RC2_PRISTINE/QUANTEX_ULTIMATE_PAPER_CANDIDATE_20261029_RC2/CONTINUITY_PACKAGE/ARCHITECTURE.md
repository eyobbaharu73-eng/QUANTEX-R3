# ARCHITECTURE.md
### Reconstructed from direct code audit (this session), not a pre-existing design document. Reflects what the code actually does, traced line by line — not an idealized description.

## Component dependency map

```
                    ┌─────────────────────────────────┐
                    │         app.py (Flask)          │
                    │  20+ routes, incl. RS-1's new   │
                    │  /api/runtime-health             │
                    └───────────────┬──────────────────┘
                                    │ constructs, holds as SCANNER global
                                    ▼
                    ┌─────────────────────────────────┐
                    │   multi_symbol.MultiSymbolScanner│
                    │  owns: _run_forever() background │
                    │  thread, _scanner_status,         │
                    │  RS-1's _reconcile_status()       │
                    └───────────────┬──────────────────┘
                                    │ constructs N of
                                    ▼
                    ┌─────────────────────────────────┐
                    │   multi_symbol.SymbolWorker       │
                    │  wraps ONE QuantexUltimate,        │
                    │  isolated into state/<SYMBOL>/     │
                    │  RS-1's recovery lifecycle lives   │
                    │  here (STATUS_ERROR_COOLDOWN etc.) │
                    └───────────────┬──────────────────┘
                                    │ bot.startup() / bot._evaluate*()
                                    ▼
                    ┌─────────────────────────────────┐
                    │  quantex_engine.QuantexUltimate   │
                    │  70 classes: DataFetcher,          │
                    │  DataValidator, FeatureEngine,     │
                    │  MetaModel, RiskManager,           │
                    │  TradeDatabase, ...                │
                    │  RS-1's Task 4 diagnostics live in │
                    │  DataFetcher                       │
                    └─────────────────────────────────┘
```

## Three deliberately-shared singletons

Constructed once at the `MultiSymbolScanner` level, injected into every
`SymbolWorker`'s bot after its own (per-symbol-isolated) `startup()`
completes: `TradeDatabase`, `TradeJournalAI`, `PortfolioExposureGuardian`.
This is the actual cross-symbol research dataset. Everything else
(~25 other stateful classes) is isolated per-symbol via
`state/<SYMBOL>/` working-directory redirection — see
`multi_symbol.py`'s own module docstring for the full reasoning, and
`CONTINUITY_PACKAGE/CHANGELOG_STAGE_F1.md` for why this design was
chosen over the alternatives considered.

## Worker lifecycle (as of RS-1)

```
OFFLINE → STARTING → success → WAITING/READY/SCANNING (normal cycle)
                         │
                    failure (Exception OR SystemExit, both caught since RS-1)
                         ↓
              ERROR_COOLDOWN (exponential backoff, configurable)
                         │
        cooldown elapses, retries remain
                         ↓
                    STARTING (automatic retry, once per cycle)
                         │
              retries exhausted
                         ↓
                 ERROR_PERMANENT
```

## Scanner status reconciliation (RS-1 Task 5)

`_scanner_status` (a free-running string field) and `is_running()`
(derived from actual thread liveness) are reconciled at every read via
`_reconcile_status()` — this is what `/api/status` and
`/api/runtime-health` actually serve, never the raw field directly.

## Database

One SQLite file (`brain_data/quantex_trades.db`), schema in
`database/schema.sql` (extracted verbatim, not redesigned). WAL mode.
Two tables: `trades` (every position, open or closed), `signals`
(every signal, approved or rejected — rejected signals are data too).

## What this document does not cover

`templates/index.html`'s actual structure — not in this package (see
`CURRENT_STATE.md`). Anything about live exchange behavior — never
observed in any session in this project's history.
