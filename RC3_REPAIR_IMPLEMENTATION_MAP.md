# RC3 REPAIR IMPLEMENTATION MAP
**System:** QUANTEX Research Environment (RC2 → RC3 Controlled Repair)  
**Target:** BTC/USDT Paper-Trading & Simulation Integrity  
**Date:** November 2026  
**Scope:** Remediation of Forensic Audit Findings QX-01 through QX-24 (and QX-25)

---

## Batch 1: Numerical Safety & Fail-Closed Protection (Priority: CRITICAL)

### QX-02: NaN Account Equity & Silently Disabled Drawdown Protection
- **Affected File & Functions:**
  - `quantex_engine.py`: `AccountState.update`, `AccountState._save`, `AccountState._load`, `AccountState.record_trade_close`
  - `quantex_engine.py`: `DrawdownProtector.evaluate`, `DrawdownGuardian.evaluate`, `RiskManager.evaluate`
- **Root Cause:**
  Lack of strict numeric type/value validation allows NaN P&L to propagate to account equity. Python comparisons with NaN (`nan > limit`, `nan < limit`) always evaluate to `False`, permanently preventing peak drawdown breaches from firing. Non-finite values are serialized to disk (`account_state.json`), and corrupted files trigger silent equity resets to initial capital ($10,000) rather than raising an alert or halting.
- **Proposed Repair:**
  1. Introduce central validation utility `is_valid_finite_number(x, positive_only=False, strictly_positive=False)`.
  2. In `AccountState.update`, validate incoming P&L and target equity before state mutation.
  3. If invalid P&L or equity is detected, preserve last valid equity, refuse disk write, log an audit alert, and trigger `PAPER_HALT` with reason `INVALID_FINANCIAL_NUMERIC`.
  4. Enforce strict JSON serialization with `json.dumps(..., allow_nan=False)`.
  5. In `AccountState._load`, backup corrupted state to `account_state.json.corrupted.<timestamp>`, refuse silent capital reset, and halt paper execution.
  6. In `DrawdownProtector` and `DrawdownGuardian`, validate equity, daily P&L, weekly P&L, and ATR ratios before calculations; non-finite inputs trigger fail-closed HALT.
- **Required Invariant:**
  `math.isfinite(account.equity) == True` and `account.equity > 0` at all times. Any non-finite value must halt execution with financial state preserved.
- **Regression Tests:**
  `repro_nan_gates.py`, `tests/test_nan_safety.py`.
- **Dependencies:** None (foundation for all subsequent batches).
- **Potential Regressions:** Strategies or tests passing mock NaN metrics will now be rejected.

---

### QX-09: Fail-Open Safety Gates
- **Affected File & Functions:**
  - `quantex_engine.py`: `_run_pipeline`, `ExecutionIntelligenceEngine.evaluate`, `WalkForwardValidationEngine.evaluate`, `NewsEventShield.is_blocked`, `PortfolioGuardian.check`, `TradeQualityScorer.score`
  - `multi_symbol.py`: `SymbolWorker._evaluate_locked`, `SymbolWorker._get_data`
- **Root Cause:**
  Broad `except Exception: pass` and permissive defaults (e.g., `model_approved = True` on missing WFV data, `approved = True` when ExecutionIntelligence has fewer than 5 rows, NaN trade quality scores passing threshold) cause safety gates to approve orders when components throw or data is absent.
- **Proposed Repair:**
  1. Enforce fail-closed architecture across all gates.
  2. Every gate must return a typed, validated result object (`approved: bool`, `reason: str`, `score: float`).
  3. Any exception, missing input, insufficient row count (< 5), or NaN score must evaluate to `approved = False` / `HOLD`.
  4. Set WFV default to `model_approved = False`.
- **Required Invariant:**
  In the absence of explicit, positive, error-free gate validation, order approval MUST be `False` / `HOLD`.
- **Regression Tests:**
  `probe_failopen.py`, `tests/test_fail_closed_gates.py`.
- **Dependencies:** Central numeric validation from QX-02.
- **Potential Regressions:** Synthetic test mocks that omit mock gate responses will correctly produce HOLD instead of unexpected fills.

---

### QX-15: NaN-Blind Risk Calculations
- **Affected File & Functions:**
  - `quantex_engine.py`: `PositionSizer.calculate`, `RiskManager.evaluate`, `PortfolioExposureGuardian.check`, `DynamicRiskEngine.calculate`, `TradeQualityScorer.evaluate`
- **Root Cause:**
  `PositionSizer` and `RiskManager` compute stop distances, size units, and risk scores without asserting finite positivity. `entry = +inf` causes ZeroDivisionError; `close = NaN` produces NaN stop distances; `x or 1.0` coerces `0.0` ATR ratio to `1.0`.
- **Proposed Repair:**
  1. Assert `is_valid_finite_number` strictly positive for `entry_price`, `stop_price`, `target_price`, `atr`, `equity`.
  2. Distinguish `0.0` from `None` (replace `val or 1.0` with `1.0 if val is None else val`).
  3. If risk parameters are invalid or non-finite, set `trade_allowed = False` with `reason = "INVALID_RISK_NUMERICS"`.
- **Required Invariant:**
  `risk.trade_allowed == True` ONLY when `entry_price > 0`, `stop_price > 0`, `position_size_units > 0`, and `risk_score` are strictly finite.
- **Regression Tests:**
  `repro_nan_gates.py`, `tests/test_nan_safety.py`.
- **Dependencies:** QX-02 central validator.
- **Potential Regressions:** Disallows zero-sized orders.

---

## Batch 2: Transaction Integrity, Duplicate Trades, & Recovery (Priority: CRITICAL)

### QX-01: Duplicate Trade-Close Accounting
- **Affected File & Functions:**
  - `quantex_engine.py`: `QuantexUltimate._check_active_trade` (lines ≈4290–4480)
- **Root Cause:**
  `risk.record_close()` updates balance in the middle of the close sequence, but `self._active_trade` is only cleared at the very end. If any downstream collaborator (guardian, journal, trade database, event emitter, or persistence) raises an exception, the active position remains set in memory. On the subsequent candle evaluation, `_check_active_trade` finds the position still active and executes the close again, double-crediting P&L and inflating trade counts.
- **Proposed Repair:**
  1. Introduce an idempotency key and close-state lifecycle on the trade: `trade["close_status"] = "PENDING_SETTLEMENT"`, `trade["close_id"] = str(uuid.uuid4())`.
  2. Implement an atomic, two-phase close procedure.
  3. Disarm the active position immediately before downstream updates, holding it in an uncommitted settlement context.
  4. Ensure `risk.record_close` checks if `close_id` was already recorded.
- **Required Invariant:**
  Every trade exit is credited/debited to account equity exactly once. A retry or post-fill exception must never double-book P&L.
- **Regression Tests:**
  `repro_accounting.py`, `tests/test_trade_lifecycle_integrity.py`.
- **Dependencies:** QX-02, QX-08, QX-14.
- **Potential Regressions:** Error recovery must properly reconcile uncommitted closes rather than dropping open positions.

---

### QX-07: Partial Execution Bookkeeping
- **Affected File & Functions:**
  - `quantex_engine.py`: `QuantexUltimate._execute` (lines ≈4770–5010)
- **Root Cause:**
  Broker fill is executed first, but meta-labeler, guardian, risk ledger, journal, and trade database writes occur sequentially afterward without transactional rollback. If `meta_labeler` is `None` or throws, a fill occurs without being tracked in `_active_trade`. If persistence fails, worker logs `executed=True` while state on disk has no position.
- **Proposed Repair:**
  1. Pre-validate all bookkeeping dependencies before placing the paper order.
  2. Wrap position registration, ledger update, and persistence in a single coordinated lifecycle block.
  3. If mandatory post-fill bookkeeping encounters a critical failure, quarantine the position and transition to safe HALT rather than silently dropping state.
  4. Never report `executed=True` unless all durable records succeed.
- **Required Invariant:**
  Every accepted fill MUST result in an active tracked position and durable record.
- **Regression Tests:**
  `repro_engine.py`, `repro_accounting.py`.
- **Dependencies:** QX-01, QX-08, QX-14.
- **Potential Regressions:** Strict checks mean an unpersisted fill will trigger a halt rather than running untracked.

---

### QX-08: Unsafe Persistence & Recovery
- **Affected File & Functions:**
  - `quantex_engine.py`: `_persist_active_trade`, `AccountState._save`, `AccountState._load`
- **Root Cause:**
  State files (`active_trade.json`, `account_state.json`) are written via non-atomic `open(path, "w")`. A crash or interrupted write leaves truncated or zero-byte files. On restart, corrupted files cause silent resets of account balance and wipe risk counters.
- **Proposed Repair:**
  1. Implement atomic file replacement: write to a temporary file in the same directory (`tempfile.NamedTemporaryFile(dir=target_dir, delete=False)`), flush, `os.fsync(f.fileno())`, close, and `os.replace`.
  2. Propagate persistence errors to the caller rather than swallowing.
  3. On load failure, preserve corrupted files and attempt recovery from authoritative DB journal or halt.
- **Required Invariant:**
  Persistence writes must be atomic; a process crash cannot leave a half-written state file. Restart must restore exact balance, trade history, and open positions.
- **Regression Tests:**
  `repro_accounting.py`, `tests/test_persistence_atomicity.py`.
- **Dependencies:** QX-01, QX-02, QX-14.
- **Potential Regressions:** Requires write permissions in state directories (already verified).

---

### QX-14: TradeDatabase Integrity & Reconciliation
- **Affected File & Functions:**
  - `quantex_engine.py`: `TradeDatabase` (`record_trade_open`, `record_trade_close`, `get_open_trades`)
- **Root Cause:**
  `record_trade_open` uses `INSERT OR REPLACE`, which allows trade ID collisions to overwrite prior trades. `record_trade_close` does not check `cursor.rowcount` and swallows database exceptions. Trade IDs omit symbol identity. No cross-reconciliation exists between SQLite DB, JSON state files, and account equity.
- **Proposed Repair:**
  1. Replace `INSERT OR REPLACE` with `INSERT INTO trades` with unique trade IDs.
  2. Format trade IDs with symbol: `f"TRD_{symbol}_{timestamp_ms}_{uuid_short}"`.
  3. Verify `cursor.rowcount == 1` upon closing; raise if row does not exist or was already closed.
  4. Propagate database errors.
  5. Add startup reconciliation between database open trades and `active_trade.json`.
- **Required Invariant:**
  A trade record in `TradeDatabase` can never be overwritten or closed twice. Database open status must match `active_trade.json`.
- **Regression Tests:**
  `repro_accounting.py`, `tests/test_database_integrity.py`.
- **Dependencies:** QX-01, QX-07, QX-08.
- **Potential Regressions:** Calling `record_trade_close` on an already closed trade will now raise an explicit error.

---

## Batch 3: Order Validation & Market-Data Integrity (Priority: HIGH)

### QX-03: Invalid Order Inputs & Case Normalization
- **Affected File & Functions:**
  - `quantex_engine.py`: `ExecutionEngine._simulate_order`, `ExecutionEngine.place_order`, `BrokerAdapter._paper_fill`, `BrokerAdapter.place_order`
- **Root Cause:**
  `if side == "buy": ... else: <sell>` logic treats `"BUY"`, `"hold"`, and `""` as SELL orders. Zero, negative, NaN, and infinite prices/quantities return `success=True`. Artificial `1e-6` clamp masks invalid quantities.
- **Proposed Repair:**
  1. Build a unified `validate_order_parameters(symbol, side, qty, price, order_type)` helper.
  2. Normalize side: `side = side.strip().upper()`. Accept ONLY `"BUY"` and `"SELL"`. Reject anything else.
  3. Require `qty > 0` and `price > 0` to be strictly finite numbers.
  4. Eliminate the artificial `1e-6` clamp.
  5. Reject invalid orders with explicit reason.
- **Required Invariant:**
  Only explicitly validated `"BUY"` or `"SELL"` orders with finite `qty > 0` and `price > 0` can be accepted.
- **Regression Tests:**
  `repro_engine.py`, `tests/test_order_validation.py`.
- **Dependencies:** QX-02 numeric validator.
- **Potential Regressions:** Code previously passing uppercase `"BUY"` or `"buy"` will now both cleanly succeed, while invalid sides fail.

---

### QX-04: Invalid Strategy-Generated Sizes
- **Affected File & Functions:**
  - `quantex_engine.py`: `QuantexUltimate._execute` (line ≈4820)
- **Root Cause:**
  `max(units, 0.000001)` silently converts zero or negative sizes into artificial micro-trades. NaN or infinite sizes pass directly into the broker adapter.
- **Proposed Repair:**
  1. Validate `units` strictly: must be finite, strictly positive, and meet configured minimum paper unit threshold.
  2. If `units <= 0` or non-finite: reject execution, log diagnostic rejection, and abort trade.
- **Required Invariant:**
  No trade may be executed with non-finite or non-positive unit sizing.
- **Regression Tests:**
  `repro_engine.py`, `tests/test_order_validation.py`.
- **Dependencies:** QX-03.
- **Potential Regressions:** Eliminates unwanted sub-micro dust fills.

---

### QX-05: Weak OHLCV Validation
- **Affected File & Functions:**
  - `quantex_engine.py`: `DataValidator.validate`, `DataIntegrityEngine.validate`
- **Root Cause:**
  `DataValidator` permits NaN/negative/infinite volume and invalid OHLC bar geometry (open > high, close > high, close < low). Missing candle detection treats up to 10 missing candles as non-blocking.
- **Proposed Repair:**
  1. Validate all fields: finite positive O, H, L, C, and finite non-negative V.
  2. Validate geometry: `high >= max(open, close)` and `low <= min(open, close)` and `high >= low`.
  3. Strictly check timestamp monotonicity and spacing.
  4. Reject bars with corrupted relationships.
- **Required Invariant:**
  Every candle passed to strategy pipeline must satisfy strict physical bar geometry and non-negative volume.
- **Regression Tests:**
  `repro_engine.py`, `tests/test_market_data_integrity.py`.
- **Dependencies:** QX-02.
- **Potential Regressions:** Malformed synthetic datasets will be rejected.

---

### QX-06: Stale Candles Caused by Silent Feature-Row Removal
- **Affected File & Functions:**
  - `quantex_engine.py`: `FeatureEngine.build`, `QuantexUltimate._get_data`
- **Root Cause:**
  `df.dropna()` in `FeatureEngine.build` discards the newest candle row if a single rolling indicator encounters a NaN, causing the strategy to evaluate and trade on an older candle (up to 20 candles stale) while reporting `clean`.
- **Proposed Repair:**
  1. Check timestamp of the final feature row against the latest source candle timestamp.
  2. If the latest candle row was dropped or warm-up is incomplete, return `decision = HOLD` with reason `STALE_OR_DROPPED_LATEST_CANDLE`.
  3. Associate strategy decisions explicitly with the decision candle timestamp.
- **Required Invariant:**
  A strategy decision must always correspond to the latest completed source candle timestamp.
- **Regression Tests:**
  `probe_window.py`, `tests/test_stale_candle_prevention.py`.
- **Dependencies:** QX-05.
- **Potential Regressions:** Signals will pause during indicator warm-up periods until full feature window is populated.

---

## Batch 4: Candle Timing & Quantitative Validity (Priority: HIGH)

### QX-10: Scanner Timing & Candle Deduplication
- **Affected File & Functions:**
  - `multi_symbol.py`: `MultiSymbolScanner._seconds_until_next_candle`, `MultiSymbolScanner._evaluate_locked`
- **Root Cause:**
  `_seconds_until_next_candle` subtracts elapsed cycle time twice from the candle boundary, causing evaluations to run ~5 minutes late in steady state. Additionally, missing per-candle deduplication allows the same candle to trigger duplicate evaluations.
- **Proposed Repair:**
  1. Calculate exact remaining seconds to candle boundary: `(interval_sec - (current_epoch % interval_sec))`.
  2. Maintain a set of processed candle timestamps: `_evaluated_candles: set[tuple[str, int]]`.
  3. Skip evaluation if the completed candle timestamp for symbol/timeframe was already processed.
- **Required Invariant:**
  Each completed candle boundary is evaluated exactly once, synchronized with the candle close.
- **Regression Tests:**
  `probe_timing2.py`, `probe_timing3.py`, `tests/test_candle_timing.py`.
- **Dependencies:** None.
- **Potential Regressions:** Scanner sleep intervals will be aligned with the true boundary.

---

### QX-13: Backtest Transaction-Cost & Stop-Fill Errors
- **Affected File & Functions:**
  - `quantex_engine.py`: `Backtester._check_exit`, `Backtester.run`
- **Root Cause:**
  Normal exits deduct only the exit-leg fee, omitting the entry-leg fee. Stops fill exactly at the stop price even when price gaps below the stop. Fallback size defaults to arbitrary `0.001`.
- **Proposed Repair:**
  1. Charge both entry and exit fees on all completed trades.
  2. Model conservative stop fills: if `bar.low < stop_price`, fill at `min(bar.open, stop_price) - slippage`.
  3. Remove artificial fallback size; require configured sizing.
- **Required Invariant:**
  Backtest cost and fill logic must match conservative paper-simulation accounting.
- **Regression Tests:**
  `tests/test_backtest_accounting.py`.
- **Dependencies:** QX-02, QX-03.
- **Potential Regressions:** Backtested P&L figures will reflect true two-leg costs and slippage.

---

## Batch 5: API Validation, Readiness, & Security (Priority: HIGH)

### QX-11: API Input Validation
- **Affected File & Functions:**
  - `app.py`: `api_start`, `api_halt`, `api_config`, `api_stop`
- **Root Cause:**
  Endpoints accept JSON arrays or non-dict payloads, boolean equity values, NaN/infinity parameters, and out-of-range concurrency without proper HTTP 400 responses.
- **Proposed Repair:**
  1. Validate JSON payloads: must be dict, required fields present, numeric fields strictly finite.
  2. Reject boolean values where numbers are expected.
  3. Validate parameter ranges: equity > 0, confidence in [0, 100], max_concurrent_positions in [1, 50].
  4. Return JSON error response with HTTP 400 status.
- **Required Invariant:**
  Invalid API requests return HTTP 400 and cause ZERO state mutation.
- **Regression Tests:**
  `repro_api.py`, `tests/test_api_validation.py`.
- **Dependencies:** QX-02.
- **Potential Regressions:** Malformed external API requests will now receive 400 Bad Request.

---

### QX-12: Health/Readiness & Model Promotion
- **Affected File & Functions:**
  - `app.py`: `api_health`, `api_readiness`
  - `quantex_engine.py`: `ModelRegistry.promote`, `HealthChecker`
  - `quantex_connectivity_check.py`
- **Root Cause:**
  Readiness confuses process aliveness with dependency and model readiness. Startup promotes untrained models (0 features, 0 accuracy) to production. Connectivity check prints failure but exits 0.
- **Proposed Repair:**
  1. Separate readiness dimensions: `alive`, `dependencies_ready`, `market_data_ready`, `strategy_ready`, `execution_ready`.
  2. Block readiness if XGBoost or critical packages are missing or model is untrained.
  3. Refuse model promotion unless validation criteria are met.
  4. Ensure connectivity check exits with code 1 on failure.
- **Required Invariant:**
  Untrained models or missing dependencies MUST block execution readiness.
- **Regression Tests:**
  `repro_api.py`, `tests/test_readiness_lifecycle.py`.
- **Dependencies:** None.
- **Potential Regressions:** System will refuse to trade if model training failed or was bypassed.

---

### QX-19: Telegram Token Leakage
- **Affected File & Functions:**
  - `quantex_engine.py`: `TelegramConnector.send`
  - `app.py`: `api_errors`
- **Root Cause:**
  Failed HTTP requests to Telegram API include bot tokens in the exception URL, which gets written to `system.log` and `errors.log`, and served unauthenticated via `/api/errors`.
- **Proposed Repair:**
  1. Sanitize error messages and URLs: mask bot tokens matching `r'bot\d+:[A-Za-z0-9_-]+'`.
  2. Bounded log output on `/api/errors` (max 100 lines) with token redaction filter.
- **Required Invariant:**
  Bot tokens and secrets must never appear in logs or API responses.
- **Regression Tests:**
  `probe_leak.py`, `tests/test_security_sanitization.py`.
- **Dependencies:** None.
- **Potential Regressions:** None.

---

### QX-20: CSRF & API Security
- **Affected File & Functions:**
  - `app.py`
- **Root Cause:**
  Hard-coded default `SECRET_KEY`, lack of origin validation on state-modifying endpoints (`/api/start`, `/api/stop`, `/api/halt`).
- **Proposed Repair:**
  1. Generate cryptographically secure random secret key if not provided via environment.
  2. Enforce Origin/Referer check or require custom header `X-Requested-With` / JSON Content-Type to prevent browser simple-request CSRF.
  3. Bind server strictly to `127.0.0.1`.
- **Required Invariant:**
  State-modifying API endpoints reject cross-origin requests without authorized headers.
- **Regression Tests:**
  `probe_secret.py`, `tests/test_api_security.py`.
- **Dependencies:** QX-11.
- **Potential Regressions:** Local scripts calling API must pass JSON Content-Type.

---

## Batch 6: Concurrency, Reliability, & Operational Hardening (Priority: MEDIUM)

### QX-16: Working Directory Isolation
- **Affected File & Functions:**
  - `multi_symbol.py`: `symbol_workdir`, `root_workdir`
- **Root Cause:**
  Process-wide `os.chdir` lock held during symbol worker startup and evaluation causes dashboard routes to stall.
- **Proposed Repair:**
  Pass explicit absolute directory paths to symbol worker instances (`state_dir`, `logs_dir`, `data_dir`) rather than mutating process working directory.
- **Required Invariant:**
  Worker operations must not mutate process-wide working directory.
- **Regression Tests:**
  `probe_concurrency.py`, `tests/test_symbol_isolation.py`.
- **Dependencies:** QX-17.

---

### QX-17: Absolute Halt Log Path
- **Affected File & Functions:**
  - `quantex_engine.py`: `PAPER_HALT._record`
- **Root Cause:**
  Relative log path causes halt events to be written into worker subdirectories rather than central project log.
- **Proposed Repair:**
  Anchor halt log path to project-level absolute path `PROJECT_ROOT / "logs" / "execution_halt.jsonl"`.
- **Required Invariant:**
  All halt events write to single authoritative audit file regardless of worker context.
- **Regression Tests:**
  `tests/test_halt_path.py`.

---

### QX-18: News Event Time Parsing & DST
- **Affected File & Functions:**
  - `quantex_engine.py`: `NewsEventShield`
- **Root Cause:**
  ISO timestamps with `Z` or offsets raise `TypeError`. Fixed 13:30 UTC assumes winter time for NFP (8:30 AM ET is 12:30 UTC in EDT).
- **Proposed Repair:**
  Parse ISO timestamps with `datetime.fromisoformat` supporting `Z`. Compute US daylight saving transitions for America/New_York. Fail closed on corrupted news schedule.
- **Required Invariant:**
  News shield correctly detects blackout windows under standard and daylight saving time.
- **Regression Tests:**
  `tests/test_news_shield.py`.

---

### QX-21: Dependency Reproducibility
- **Affected File:** `requirements.txt`
- **Proposed Repair:** Full dependency tree lock file with pinned hashes.

---

### QX-22: Audit Log Growth Bounding
- **Affected Files:** `quantex_engine.py`, `multi_symbol.py`
- **Proposed Repair:** Bounded size rotation for `.jsonl` audit logs.

---

### QX-23: Test Harness Environment Preservation
- **Affected File:** `stage_v_validation.py`
- **Proposed Repair:** Prepend rather than overwrite `PYTHONPATH`. Reconcile assertion counts.

---

### QX-24: Market-Data Consistency (Microstructure)
- **Affected File:** `quantex_engine.py`: `MicrostructureEngine`
- **Proposed Repair:** Use configured exchange adapter; disable microstructure gracefully with explicit status when public trades are unavailable for the selected exchange.

---

### QX-25: Concurrency Race on Trade Reconcile & Recovery (New Audit Finding)
- **Affected File:** `quantex_engine.py`: `QuantexUltimate.reconcile_active_trade`
- **Root Cause:** Concurrent file check and SQLite query during crash recovery can create duplicate active trade handle if engine boots while worker is completing a close.
- **Proposed Repair:** Lock-guarded file-and-database reconciliation with recovery lease file.
