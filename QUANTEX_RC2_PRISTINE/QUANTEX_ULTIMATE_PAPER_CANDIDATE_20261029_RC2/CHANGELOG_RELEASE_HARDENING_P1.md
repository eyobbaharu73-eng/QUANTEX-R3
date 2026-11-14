# CHANGELOG — P1 Model-State Integrity Fix + Release Hardening

Session date: 2026-09-27. Scope: fix a genuine P1 model-state persistence
defect found by independent audit, verify it end-to-end through the real
production path, fix one small related startup-recovery limitation, fix
one unrelated pre-existing crash-on-restart bug discovered while testing
the above, and bring the Windows release package to a single, consistent,
accurate installation/connectivity path. No strategy logic, threshold,
risk limit, indicator, or paper-safety control was changed.

## 1. P1 fix — MetaModel feature-identity/order persistence (`quantex_engine.py`)

**Root cause:** `RobustScaler.transform()` validates column *count* only,
never column *identity*. `FeatureSelector.selected` (which decides which
columns get fed to the scaler/models) is recomputed independently and can
legitimately select a same-size-but-different-identity set between
scheduled retrains, or be empty entirely right after a process restart
(only a *count* was ever persisted for it, never the actual column list).
Empirically reproduced: two disjoint 23-column sets both passed
`RobustScaler.transform()`/`XGBClassifier.predict_proba()`/
`RandomForestClassifier.predict_proba()` silently, producing different,
non-neutral, confident-looking, and wrong predictions.

**Fix:** added `MetaModel.fitted_features` — the single authoritative,
ordered record of which columns the currently-loaded `scaler`/`xgb`/`rf`
were actually fit on. Set only inside `train()`'s existing final-fit step
(atomic with the fit itself). Persisted alongside the existing three
joblib files (`fitted_features.pkl`) and validated against the scaler's
own `n_features_in_` on `load()` — an inconsistent bundle is rejected
outright (treated as untrained) rather than partially trusted.
`predict()` now refuses to run, every call, whenever the currently
selected columns don't exactly equal `fitted_features` — logged at ERROR
with an explicit reason, and exposed via a new `last_predict_status`
attribute (`"ok" | "untrained" | "feature_mismatch" | "error"`) for
programmatic verification without parsing logs.

## 2. Startup-recovery improvement (`quantex_engine.py`, `QuantexUltimate.startup()`)

A successfully restored model's `feat_selector.selected` was immediately
overwritten by an existing, unconditional post-load `feat_selector.
update()` call using a different (freshly-fetched) data window — safe
(the guard above still catches it) but needlessly forced the AI signal
neutral until the next scheduled retrain. Fixed by skipping that specific
recomputation in exactly the one case where `load()` already restored a
provably consistent state; every other case (fresh training, or a load()
that could not restore a consistent bundle) is unchanged. Does not modify
`predict()`'s guard.

## 3. Pre-existing crash-on-restart bug (`quantex_engine.py`, `QuantexUltimate.startup()`)

**Found while building the regression test for #2** — the first time, in
this project's history, that `startup()`'s *load-existing-model* branch
was actually exercised end-to-end (every prior session/audit only ever
had a fresh-training data window available, since no session before this
one had both a persisted model and a second call to `startup()` against
it in the same run). `UnboundLocalError: cannot access local variable
'stats'` — the model-registry-registration block referenced `stats`
(only ever assigned in the fresh-training branch) unconditionally
whenever `self.model.trained` was true, which is also true on the load
path. Present in the original, unmodified archive at the same line —
not a regression introduced this session. Fixed with an explicit
`just_trained` flag, set only in the fresh-training branch; the registry
block now gates on that instead of `self.model.trained`, which also
correctly stops a loaded (not freshly trained) model from being
re-registered as a spurious new "first version" on every restart.

## 4. LightGBM native-dependency error handling (`quantex_engine.py`, `EnsemblePredictionEngine`)

The optional LightGBM import only caught `ImportError`. LightGBM loads
its native library via its own loader, not the standard CPython
extension-import path, so a missing runtime dependency (the OpenMP class
of problem found in one prior deployment environment) can raise `OSError`
instead — uncaught, since `EnsemblePredictionEngine()` is constructed
with no surrounding try/except in `startup()`, this would crash the
entire bot on an explicitly optional, supposed-to-degrade-gracefully
dependency. Now caught and logged loudly (`WARNING`, with the real
exception type and message) rather than crashing or silently swallowing;
behavior for the common "not installed" case is unchanged except the
message is now a `WARNING` instead of an `INFO` and includes the
underlying reason.

## 5. Windows release reproducibility

- `run_dashboard.bat`: now requires and uses `.venv\Scripts\python.exe`
  explicitly instead of a bare `python` off PATH, matching
  `setup_windows.bat`; refuses to run with a clear message if `.venv`
  doesn't exist yet, rather than silently using whatever global Python
  happens to be on PATH.
- `install_requirements.bat`: retired (it installed into the global
  Python and accepted Python 3.10+, though `requirements.txt`'s pins
  require 3.12.x specifically) — now a thin redirect to
  `setup_windows.bat`, the one remaining canonical installer.
- `setup_windows.bat` / `setup.ps1` / `docs/INSTALLATION.md`: corrected a
  stale closing message claiming the default is `testnet=True`; the
  actual, verified default is `testnet=False`, `market_data_mode=public`
  (real Kraken public data, no sandbox).
- `quantex_connectivity_check.py`: was hardcoded to Binance's
  sandbox/testnet endpoint with a comment claiming that matched "QUANTEX's
  default" — it does not; the actual default is Kraken, public,
  unauthenticated. Rewritten to test exactly that (same read-only
  structure and candle-freshness verdict logic, exchange/mode corrected).


## 6. Paper-only execution boundary (`quantex_engine.py`) — added in the paper-only safety phase

**Finding (independent source audit):** the API-layer floor in `app.py` was strong, but the
lower-level `ExecutionEngine` still contained a reachable path that could build an authenticated
real ccxt client (`dry_run=False`, `testnet=False`) and a live `_place_live` branch, plus
`BrokerAdapter(mode="testnet")` delegated to whatever executor was attached. "No live trading
capability" was therefore too broad a claim.

**Fix (enforced at the deepest layer that can submit an order):**
- New `PaperOnlyReleaseError`. `ExecutionEngine.__init__` now raises it, before touching
  credentials or constructing any exchange object, whenever `dry_run` is falsy — this covers both
  real and exchange-testnet execution. Message: "Real/testnet execution is disabled in this
  paper-only release." Every route to an order (app.py, direct construction, legacy CLI) passes
  through this constructor, so the boundary cannot be bypassed by skipping the API layer.
- `BrokerAdapter.place_order(mode="testnet")` now refuses unconditionally instead of delegating to
  an attached executor (defense in depth; mirrors the existing `mode="real"` stub).
- `ExecutionEngine`'s `cfg.get("testnet", True)` fallback (inconsistent with the authoritative
  `CONFIG["testnet"]=False`) corrected to `False`. All other `testnet`/`dry_run` fallbacks were
  audited and were already consistent.
- The old real/testnet code bodies remain in the file but are unreachable in this release.
- Public Kraken OHLCV acquisition and simulated execution are unchanged.

New permanent test: `tests/test_execution_safety_boundary.py` (15 behavioral checks: hostile
executors/exchanges, attack payloads with fake credentials, `dry_run=False` with and without
`testnet`, `BrokerAdapter` testnet/real, credential-free `DataFetcher`, `/api/start` floor).

## 7. Documentation cleanup

`README.md` and `CONTINUITY_PACKAGE/DEPLOYMENT_GUIDE.md` referenced files that do not exist or lived
in another folder, and a stale check count (18/18); corrected to real paths and a self-correcting
statement. `CONTINUITY_PACKAGE/*` still contains historical cross-references to files that were never
shipped (e.g. STAGE_V_ENGINEERING_REPORT.md); those docs are historical and left untouched.

## 8. Model lifecycle + integrity manifest (`quantex_engine.py`, `MetaModel`) — 2026-09-29 phase

Every model is now in exactly one observable state: `untrained | trained | loaded | invalid`
(`model_status()`; also served per symbol in `/api/status` and shown on the dashboard tile).
`save()` writes every artifact atomically (temp file + rename) and writes `model_meta.json` LAST:
SHA-256 of each artifact and of the calibrator file, plus provenance (model version, UTC training
time, training-frame fingerprint, row counts, feature count, lookahead, holdout fraction,
calibrated flag). `load()` adopts a bundle only if every hash matches and the bundle is
self-consistent; a missing/tampered/half-written/legacy bundle, or a calibrator that does not
belong to it, puts the model in `invalid` (trained=False, reason recorded, ERROR logged) and it
is retrained instead of used. `train()` no longer leaves a stale calibrator paired with a newly
fitted model. Regression tests: `tests/test_model_lifecycle.py`.

## 9. Selection-drift defect (found by running the real production path, 100 cycles)

`MetaModel.update()` re-ran feature selection every cycle on FeatureSelector's own 48-call clock
while the scaler/xgb/rf stayed fit on the previous columns until the next refit. `predict()`
correctly refused to run, but the AI vote went neutral (`feature_mismatch`) in normal operation
(2 of 60 cycles, no restart involved; reproduced deterministically on the previous code). Fix: a
trained model's feature set changes only inside `train()` (which now recomputes selection on the
leak-safe pre-holdout slice at every refit, `force=True`). Result: 100/100 cycles `ok`. The
offline `--retrain` CLI no longer runs a redundant full-frame selection before `train()`.

## 10. Data-flow fix: the AI scored a stale candle

`MetaModel.predict()` took the last row of `_prep()`'s output, which has already dropped the final
row (its training label is unknown), so the model scored the SECOND-TO-LAST closed candle — one
candle staler than the SMC/regime/ensemble inputs of the same decision. It now scores the latest
closed candle (a NaN/inf feature row yields a neutral `input_invalid` result instead of a guess).
`_prep()` now drops exactly `lookahead` trailing rows (identical for the only value in use, 1).
Behavioral test: `tests/test_model_lifecycle.py` (spies on the exact row reaching the scaler).

## 11. Paper accounting defects (found by probing a real bot before changing anything)

Probe of the previous release showed: SHORT P&L had no direction sign (wins booked as losses and
vice versa); a candle touching both stop and target counted as a WIN; a gap through the stop
filled at the stop price; no fees; no exit slippage; only the newest candle was ever examined, so
a skipped scan cycle could hide a stop touch. Fixed in `_check_active_trade` / new
`_resolve_exit` / `_settle_trade`: first-touch over every closed candle since the last check,
stop priority inside an ambiguous candle, stop fills at the worse of stop and candle open plus
adverse slippage (`bt_slippage`), take-profit at the limit price, gross and net P&L from the
ACTUAL simulated entry and exit fills signed by direction, entry and exit fees (`bt_commission`
per side). Equity, the trade journal, alerts and the DB use NET P&L; the DB gained additive
columns (size, stop, target, entry/exit fee, gross/net P&L, exit reason, exit slippage) with an
in-place migration. These change reported results: paper P&L is now lower and more honest.
Regression tests: `tests/test_paper_accounting.py`.

## 12. Open-position persistence (restart safety)

An open paper position lived only in memory: a restart silently orphaned it (DB row never closed,
risk/exposure books wrong). It is now written to `brain_data/active_trade.json` (per-symbol state
dir, atomic write) when opened, removed when closed, and restored at startup with risk/portfolio
exposure re-registered and stop/target checks resuming from the last examined candle. A corrupt,
implausible or other-asset file is quarantined (`.corrupt`) and reported at ERROR — never trusted,
never silently dropped.

## 13. Portability, observability, research-integrity tests

- `check_system.py` (new, stdlib only) runs first in both installers: Windows version, 64-bit
  Python, CPU architecture, RAM, free disk — hard minimums enforced, unknown values reported as
  UNKNOWN. Both installers now pin their working directory to the project folder and verify a
  pre-existing `.venv` is 64-bit Python 3.12. `verify_installation.py` adds an actionable hint
  (Visual C++ Redistributable) for native-library import failures.
- Each worker snapshot / `/api/status` now exposes mode, data source, timeframe, last candle,
  position (entry/stop/target/unrealized), equity, realized P&L, fees and model status; the
  dashboard tile shows them.
- `tests/test_lookahead_integrity.py`: mutates every future candle and requires all 46 model
  features for past rows to be bit-identical (also truncation invariance, label alignment,
  holdout/embargo separation) — behavioral proof the primary-timeframe pipeline is causal.
- The hostile-exchange spy test was renamed `tests/test_hostile_exchange_spy.py` (standard
  banner) so the single authoritative command now executes it; it previously was a standalone
  script the harness skipped.
- Two `test_rs1_stabilization.py` fixtures were corrected (not their assertions): they
  re-used the entry candle as the exit candle and shared per-symbol state across tests.

## 14. Bounded release correction (review of the 20260929 build)

Defects demonstrated by review of the uploaded 20260929 release, and what was done:

1. **Vacuous safety test.** `place_bracket()` in the hostile-exchange test ended in `... or True` /
   an unconditional `True`, and the hostile objects only *raised* on contact, which the engine's own
   `except Exception` live branches would swallow. Rewritten (`tests/test_hostile_exchange_spy.py`):
   the spy RECORDS every touch and safety is asserted from the record; exact dry-run results are
   asserted field by field; a detector self-test proves a leaky path that swallows the raise is still
   caught; a tamper regression flips `dry_run` to False after construction. That regression FAILS on
   the previous engine (it reached the exchange) — fixed by refusing in `ExecutionEngine.place_order`,
   the single submission point, independent of the constructor guard. All other unconditional
   assertions found in the suite were removed or made real (placeholders in the boundary test, a
   tautological retrain check, weak system-check and production-path checks); the `/api/start`
   test now takes six hostile payloads through the real route and builds a real `ExecutionEngine`
   from the configuration the scanner would hand each worker.
2. **Stale metadata.** `package_info.json` still reported 19/19 and 34/34 from an earlier milestone
   while the report said otherwise. Counts now exist only in files generated from one results
   object at pack time (`VALIDATION_REPORT.md`, `RELEASE_MANIFEST.txt`,
   `QUANTEX_RELEASE_PREVIEW.md`, `package_info.json`) and are cross-checked against a fresh
   extraction; hand-written documents no longer repeat counts.
3. **Legacy CLI forming-candle gap.** `python quantex_engine.py` with no mode flag now REFUSES
   (exit 2, no startup, no fetch, no training) and `QuantexUltimate.run()` raises
   `LegacyLoopUnsupportedError`; `--live` / `--testnet` are refused up front (previously `--live`
   printed "real money at risk" before the engine refused). Everything that consumes candles outside
   the SymbolWorker — including **`startup()`'s initial training frame**, which previously could
   include a still-forming candle — now goes through `_get_closed_data()` (same closed-candle test
   as `_CandleGate`): startup, `--demo`, `--backtest`, `--retrain`, `--replay`, `--compare-versions`.
   Tests: `tests/test_legacy_cli_boundary.py`.
4. **Installers.** The BAT activated the venv while the PowerShell script only located it; both
   closed by telling the user to activate and run bare `python app.py` (the global-Python trap),
   contradicting the documented explicit-interpreter commands; the compile list omitted
   `check_system.py`; `INSTALLATION.md` offered three routes and contained leftover first-person text.
   Now: identical steps, identical compile list, identical closing commands (`.venv\\Scripts\\python.exe
   ...`), `setup_windows.bat` is the single recommended route and `setup.ps1` the documented
   equivalent (`powershell -ExecutionPolicy Bypass -File .\\setup.ps1`). Tests:
   `tests/test_windows_scripts_consistency.py` (static, plus a real PowerShell parse of `setup.ps1`
   whenever `pwsh`/`powershell` exists — on Windows it always does).

## Regression evidence

`stage_v_validation.py` (the ONE authoritative command): every check passes, 0 failed, 0
skipped; the exact counts of the packaged release are in `VALIDATION_REPORT.md` (never repeated by
hand in documents, so they cannot go stale). Its checks are: static parse/lint checks over every project file, one dynamic run per
test file in `tests/` (each such file is a script of many individual assertions), and the
pipeline-parity validator. The exact per-category and per-file assertion counts for the packaged
release are in `VALIDATION_REPORT.md`.

## Explicitly not changed

Strategy weights, decision thresholds (65/80 confidence floors, quality/ensemble/risk gates),
indicators and feature definitions, risk percentages and position-sizing formulas, candle-quality
thresholds, the 85/15 train/holdout split and embargo, model architecture and hyper-parameters,
exchange configuration, and the paper/live gates (API floor, `PaperOnlyReleaseError`,
`BrokerAdapter` stubs). Two things DO change reported numbers and are documented above: the AI
component now scores the latest closed candle (section 10) and paper P&L is now net of fees and
exit slippage with conservative exits (section 11).
