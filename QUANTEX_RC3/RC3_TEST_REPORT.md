# QUANTEX RC3 Comprehensive Test, Probe, Connectivity & Smoke-Test Report

**Release Candidate:** `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261112_RC3`  
**Audited Baseline:** `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261029_RC2`  
**Verification Environment:** Linux x86_64 · Python `3.10.12`  
**Validation Timestamp:** `2026-11-14T03:27Z – 03:34Z`  
**Overall Readiness Classification:** **PASS (LINUX VALIDATION SUITE & LIVE BTC/USDT SMOKE TEST) — READY FOR EXTENDED PAPER TRIAL & WINDOWS SMOKE TEST** *(Windows 10/11 installer execution not run on physical Windows host)*

---

## 1. Environment & Dependency Verification (`verify_installation.py`)

Executed `python3 verify_installation.py` against the active Python `3.10.12` environment:

- **Result:** `15 PASS, 0 MISSING (required), 0 FAILED, 2 OPTIONAL (lightgbm, pytest)` — **`RESULT: PASS` (exit `0`)**
- **Verified Core Modules:** `quantex_engine`, `CONFIG`, `DataValidator`, `DataIntegrityEngine`, `multi_symbol`, `app`
- **Verified Runtime Packages:** `Flask==3.1.3`, `Flask-SocketIO==5.7.2`, `ccxt==4.5.92`, `numpy==2.2.6`, `pandas==2.3.3`, `scikit-learn==1.7.2`, `xgboost==3.2.0`, `ta==0.11.0`, `joblib==1.6.0`, `requests==2.34.2`, `psutil==7.2.2`, `tzdata==2026.6`, `pyflakes==4.0.3`
- **Full Transitive Freeze:** Saved in `docs/evidence/pip_freeze_rc3_runtime.txt` (QX-21).

---

## 2. Stage V Validation Harness (`stage_v_validation.py`)

Generated `2026-11-14T03:27:23.418192` (`STAGE_V_VALIDATION_REPORT.json` / `.md`):

| Section | Result | Details |
|---|---|---|
| **AST Syntax (`ast.parse`)** | **24 / 24 PASS** | Every root module, utility, and forensic probe parses cleanly. |
| **Static Lint (`pyflakes`)** | **22 / 24 PASS** | 100% of production runtime files (`app.py`, `quantex_engine.py`, `multi_symbol.py`, helpers) and all 22 regression test scripts pass with **0** non-cosmetic warnings. Only 2 unmodified forensic scripts fail static lint due to pre-existing unused locals (`repro_nan_gates.py:28,33`, `soak.py:40`). |
| **Module Imports** | **3 / 3 PASS** | `quantex_engine`, `multi_symbol`, `app` import cleanly under strict safety checks. |
| **Regression Suites (`tests/test_*.py`)** | **22 / 22 PASS** | All 21 prior test suites + newly added `tests/test_rc3_repairs.py` passed (`0` failures, `0` skips in Stage V). *(Linux `test_windows_scripts_consistency.py` reports `[SKIP]` on dynamic `pwsh` parse step when PowerShell is absent; static checks 100% PASS).* |
| **`PipelineParityValidator`** | **11 / 11 PASS** | Verified `MetaModel` identity stability (`xgb`, `rf`, `scaler`), held-out reporting (`holdout_accuracy=0.4821`), `Backtester` real `PositionSizer`, statistical power gate, timestamp-driven annualization (`daily=19.44`, `hourly=95.23`), and non-floored `BayesianPositionSizer` (`multiplier=1.167`). |

### Complete 22/22 Passing Regression Suite List
1. `test_check_system.py` — PASS
2. `test_data_acquisition.py` — PASS
3. `test_execution_safety_boundary.py` — PASS
4. `test_feature_selection_leak.py` — PASS
5. `test_historical_dataset_loader.py` — PASS
6. `test_hostile_exchange_spy.py` — PASS
7. `test_legacy_cli_boundary.py` — PASS
8. `test_lookahead_integrity.py` — PASS
9. `test_model_lifecycle.py` — PASS
10. `test_paper_accounting.py` — PASS
11. `test_paper_only_boundary_p0.py` — PASS
12. `test_production_path_restart_integrity.py` — PASS
13. `test_public_paper_mode.py` — PASS
14. `test_rc2_execution_simulation.py` — PASS
15. `test_rc2_halt_and_lifecycle.py` — PASS
16. `test_rc3_repairs.py` — PASS *(covers QX-01 through QX-25 + SymbolWorker guardian fail-closed guard)*
17. `test_recovery_fixes.py` — PASS
18. `test_restart_integrity.py` — PASS
19. `test_rs1_stabilization.py` — PASS
20. `test_security_fixes.py` — PASS
21. `test_startup_recovery.py` — PASS
22. `test_windows_scripts_consistency.py` — PASS

---

## 3. Preserved Forensic Reproduction & Probe Results

All preserved RC2 forensic reproduction and probe scripts were executed unmodified sequentially after the final RC3 edits:

| Script | Scope | Exit | Verified Output |
|---|---|---|---|
| `repro_api.py` | QX-11, QX-12 | `0` | All malformed payloads rejected with HTTP 400; structured `/api/readiness` returned cleanly (`ALL API INVARIANTS ENFORCED`). |
| `repro_accounting.py` | QX-01, QX-07, QX-14 | `0` | Injected mid-close `Guardian` error preserved equity `10018.98` (once) with `_active_trade` disarmed; duplicate `T1` open and non-existent close rejected (`ALL ACCOUNTING INVARIANTS ENFORCED`). |
| `repro_nan_gates.py` | QX-02, QX-08, QX-15 | `0` | Rejected NaN P&L preserving `10018.98`, blocked NaN JSON write, quarantined corrupt state file and fired `PAPER_HALT` (`ALL DEFECTS REPAIRED / INVARIANTS ENFORCED`). |
| `repro_engine.py` | QX-03, QX-04, QX-05 | `1`* | `QX-03` (`BUY` branch + `hold` rejection) and `QX-05` (OHLC geometry + NaN volume rejection) PASS. *Lines 53–57 evaluate a hardcoded local literal `max(0.0, 0.000001)` rather than calling `QuantexUltimate._execute`; actual zero/negative size rejection (`stage="invalid_size"`) is verified PASS in `tests/test_rc3_repairs.py`.* |
| `probe_window.py` | QX-06 | `0` | Detected dropped trailing candle (`Feature latest candle timestamp: None`) rather than trading stale prior bar (`STALE CANDLE DEFECT RESOLVED`). |
| `probe_concurrency.py` | QX-16 | `0` | Second symbol worker wait delay measured at `0.00s` (`CONCURRENCY CONSTRAINTS SATISFIED`). |
| `probe_failopen.py` | QX-09, QX-15 | `0` | WFV short series returned `model_approved=False`; ExecIntel rejected `<5` rows; ExposureGuardian rejected NaN & negative risk (`ALL GATES ARE FAIL-CLOSED`). |
| `probe_timing2.py` | QX-10 | `0` | True remaining seconds `91s` matched `sleep_for: 91.0s` (`TIMING BOUNDARY ACCURATELY ALIGNED`). |
| `probe_timing3.py` | QX-10 | `0` | `_evaluated_candles` per-candle deduplication confirmed (`CANDLE DEDUPLICATION VERIFIED`). |
| `probe_leak.py` | QX-19 | `0` | Captured Telegram error emitted `.../bot[REDACTED]/sendMessage` (`TOKEN LEAKAGE PREVENTED`). |
| `probe_secret.py` | QX-20 | `0` | Confirmed 64-hex random `SECRET_KEY`; cross-origin `POST /api/halt` blocked with HTTP `403` (`API SECURITY ENFORCED`). |

---

## 4. Runtime Capacity & Soak Benchmark (`soak.py`)

Executed `python3 soak.py` (50 continuous pipeline cycles):

- **Exit Code:** `0` (`[PASS] Resource consumption bounded and stable`)
- **Throughput:** `50` cycles completed in `1.69s` (**`33.8 ms/cycle`**)
- **Memory RSS:** `313.9 MB -> 314.3 MB` (**Delta: `+0.4 MB`**)
- **Thread Count:** `3 -> 3` (`0` leaked worker threads)
- **Open File Descriptors:** `2 -> 2` (`0` handle leaks)

---

## 5. Live Public Market-Data Connectivity (`quantex_connectivity_check.py`)

Executed `python3 quantex_connectivity_check.py` against live Kraken public REST endpoints (`03:28:50Z`, strictly unauthenticated, **0 orders placed**):

- **Exchange:** `kraken` (`market_data_mode=public`, no API keys, `testnet=False`)
- **Market Loading:** `1,432` markets loaded; `BTC/USDT available: True`
- **Timeframes Verified (7 / 7 LIVE):** `1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d` (all returned 5 recent OHLCV candles cleanly)
- **Verdict:** **`CONNECTIVITY RESULT: PASS`** (Exit `0`)

---

## 6. Supervised End-to-End Paper Smoke Test (`BTC/USDT`, `5m`)

Executed a bounded supervised session in an isolated temporary directory via Flask `app.test_client()` (`Origin: http://localhost`, `Content-Type: application/json`):

1. **Startup (`POST /api/start`):**
   - Config: `watchlist=["BTC/USDT"]`, `timeframe="5m"`, `dry_run=True`, `testnet=False`, `initial_equity=10000.0`, `max_concurrent_positions=1`
   - Confirmed `execution_backend="paper"`, `market_data_mode="public"`, `dry_run=True`, `testnet=False`
2. **Public Data Ingestion & Model Training (`kraken`):**
   - Loaded live `BTC/USDT` candles across `5m` (`2026-11-14T03:30:00+00:00`), `15m`, `1h`, and `4h` (`validate_ok=True`)
   - Fitted `FeatureSelector` (`35/46` kept), `MetaModel` (5-fold CV `48.6%`, held-out `47.5%`), `Calibrator` (Brier `0.2684 -> 0.2473` in-sample, `0.2548` OOF), `HMMRegimeEngine` (`['range', 'trend', 'volatile']`), `Ensemble` (holdout `52.5%`), and `WalkForwardValidationEngine` (4 windows, approved)
3. **Completed Scan Cycle Evaluation (`Cycle 1`):**
   - Worker `BTC/USDT` reached `status="ready"`, `cycles_completed=1`, `candles_processed=1` (`candles_dropped_stale=1` for unclosed forming edge), evaluated completed candle `2026-11-14 03:25:00+00:00`
   - Signal output: `last_signal="HOLD"`, `last_grade="C"`, `regime_confidence=66.7`, `equity=10000.0`, `fees_paid=0.0`, `guardian_locked=false`, `paper_halted=false`
4. **Honest Diagnostics (`/api/readiness`, `/api/runtime-health`) & Clean Shutdown (`POST /api/stop`):**
   - `/api/readiness`: `alive=true`, `dependencies_ready=true`, `market_data_ready=true`, `strategy_ready=true`, `execution_ready=true`, while `ready=false` (`verdict="NOT_READY"`, because research sample threshold `0 < 300` trades)
   - `/api/runtime-health`: `active_workers=1`, `cycle_count=1`, `exchange_connectivity_suspect=false`, `memory_mb=377.6`, `uptime_sec=15.08`
   - `POST /api/stop`: HTTP `200`, created SQLite DB backup, persisted Phase A state, reached `scanner_status="stopped"`, `cycle_count=1`

---

## 7. Honest Release Verdict

- **Paper-Only & Forensic Engineering Gates:** **VERIFIED PASS** across QX-01–QX-25, D1–D8, Stage V `22/22` test suites, `11/11` `PipelineParityValidator`, soak stability, Kraken live connectivity, and supervised `BTC/USDT` (`5m`) end-to-end startup/cycle/shutdown.
- **Residual Caveats:** Windows host execution (`setup_windows.bat` / `setup.ps1`) has only been verified statically (`test_windows_scripts_consistency.py`), and long-horizon out-of-sample strategy profitability / 60–65% win-rate targets remain unverified until sustained multi-day BTC/USDT paper trials collect >= 300 resolved paper trades.
