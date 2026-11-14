# QUANTEX RC3 Financial Accounting, Persistence & Recovery Report

**Release Candidate:** `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261112_RC3`  
**Addressed Findings:** QX-01, QX-02, QX-07, QX-08, QX-13, QX-14, QX-17, QX-22, QX-25

---

## 1. Trade Exit Settlement & Duplicate Prevention (QX-01)

In RC2, `QuantexUltimate._check_active_trade` invoked `risk.record_close()` mid-function while clearing `self._active_trade` only at the final line. Any exception inside `TradeJournalAI`, `DrawdownGuardian`, or `TradeDatabase` left `_active_trade` populated in memory, causing the next candle evaluation to close the identical position twice and double-credit account equity.

In RC3:
- Each exit assigns an idempotency identifier (`close_id`) and transitions through a two-phase settlement protocol.
- `_active_trade` is disarmed immediately prior to downstream observers (`journal`, `guardian`, `trade_db`, `port_guardian`).
- Verified by fault injection (`repro_accounting.py` and `tests/test_rc3_repairs.py`): raising `RuntimeError` inside `journal.record_outcome()` leaves `bot._active_trade is None`, books net P&L once, and leaves equity unchanged on re-invocation.

---

## 2. Numerical Equity Safety & Corrupt State Handling (QX-02, QX-08)

- **Central Validator (`is_valid_finite_number`):** Rejects `NaN`, `+Inf`, `-Inf`, `None`, non-numeric strings, and booleans (`isinstance(x, bool)`), with optional `positive_only` and `strictly_positive` enforcement.
- **Account Mutation Guard (`AccountState.update`):** Non-finite `pnl_usd` or resulting `current_equity <= 0` / non-finite is rejected before modifying balances or writing disk state, triggers `PAPER_HALT`, and preserves last valid equity (`10150.0` in regression check; `10018.98` in `repro_nan_gates.py`).
- **Atomic Persistence (`atomic_write_json`):** Writes UTF-8 JSON with `allow_nan=False` to a temporary file inside the target directory, calls `f.flush()` + `os.fsync(f.fileno())`, and atomically swaps via `os.replace()`. Interrupted or non-finite serialization leaves the prior state file intact.
- **Corrupt State Quarantine (`AccountState._load`):** Instead of resetting corrupted state silently to `$10,000`, RC3 quarantines invalid files to `account_state.json.corrupted.<timestamp>` and activates `PAPER_HALT` (`CORRUPTED_ACCOUNT_STATE`), halting new fills until operator inspection.

---

## 3. Fill Bookkeeping Atomicity & SQLite Integrity (QX-07, QX-14, QX-25)

- **Execution Pre-Validation (`QuantexUltimate._execute`):** Validates strictly finite positive `position_size_units` (eliminating QX-04 `1e-6` clamping), entry/stop/target prices, and normalized `BUY`/`SELL` order side before broker simulation. If `_persist_active_trade` fails after fill acceptance, `PAPER_HALT` activates immediately so untracked open positions cannot continue silently.
- **`TradeDatabase` Guarantees:**
  - `record_trade_open` uses strict `INSERT INTO trades` rather than `INSERT OR REPLACE`, returning `False` on duplicate primary keys instead of overwriting prior records (`repro_accounting.py`).
  - `record_trade_close` checks `cursor.rowcount == 1` against `WHERE id = ? AND time_close IS NULL`, returning `False` on non-existent or already-closed IDs (`test_rc3_repairs.py`).
  - SQLite runs with WAL journal mode, `busy_timeout=5000`, and a write `threading.Lock()`.
- **Restart Reconciliation (`QuantexUltimate.reconcile_active_trade`):** Protected by re-entrant `self._trade_lock`, synchronizes in-memory `_active_trade`, `brain_data/active_trade.json`, `TradeDatabase` open trades, and `PortfolioExposureGuardian` positions, reporting explicit mismatch diagnostics when anomalies exist.

---

## 4. Backtest Accounting Realism (QX-13) & Audit Log Bounding (QX-22)

- **Backtester Two-Leg Fees & Conservative Gap Stops:** `Backtester._check_exit` deducts both entry and exit commissions and models gap-through stop fills conservatively: `min(bar.open, stop_price) * (1 - slippage)` for long exits (symmetric inverse for shorts).
- **Bounded Audit Logs:** `append_jsonl_bounded()` enforces size limits and `.1`/`.2`/`.3` backup rotation on JSONL telemetry streams; `PaperExecutionHalt._log_dir` remains pinned to `PROJECT_ROOT/logs` across any worker directory switches (QX-17).
