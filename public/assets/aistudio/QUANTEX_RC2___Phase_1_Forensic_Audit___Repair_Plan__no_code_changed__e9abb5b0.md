# QUANTEX RC2 — Phase 1 Forensic Audit & Repair Plan

**Prepared for:** the QUANTEX founder · **Release audited:** QUANTEX\_ULTIMATE\_PAPER\_CANDIDATE\_20261029\_RC2 · **Scope:** paper-trading research only

> **No source file was modified.** Everything below was found by reading code and by running scripts against a pristine copy of RC2. Implementation starts only after you approve Part 2.

**Evidence labels used throughout** — PASS (executed and passed) · FAIL (executed and failed) · BLOCKED (genuinely could not run) · SKIPPED · NOT RUN. Evidence classes: **REAL** = real sandbox environment; **SHIM** = diagnostic stand-ins for missing packages (not the real libraries); **SIM** = simulated clock or exception text; **READ** = code reading only.

---

## 1. Executive verdict

**Release classification: BLOCKED.** **Phase 1 status: READY FOR REPAIR PLAN** (plan in Part 2, awaiting your approval).

- RC2 is the same release the independent 30 Oct audit reviewed. No RC3 exists yet, so it is neither better nor worse than the audited release: it is that release.
- **All 7 audit findings were confirmed** (5 reproduced by execution; D6 and D7 partly). Nothing in the audit was disproved.
- I found **17 further confirmed defects**, 2 of them Critical:
  - **QX-01** — a transient error while closing a trade makes the **same exit count twice** (equity 10,027.53 instead of 10,013.64; two trades counted).
  - **QX-02** — a NaN profit/loss makes account equity NaN, **silently disables every drawdown lock**, and is saved to disk.
- The scanner acts on every candle about **five minutes late** (QX-10), so paper entries and win-rate evidence are unreliable until fixed.
- **Paper-only boundary:** no defect found. No order, cancel, transfer or balance call exists anywhere in the shipped non-test source (static sweep). Not proven against the real `ccxt` library (not installable here).
- The existing test suite passes (under shims) **while every defect above exists** — the suite does not cover them.
- No profitability or win-rate claim is made or supported.

### Corrections to what I told you earlier

1. I said missing XGBoost would crash startup with a `KeyError`. **Wrong.** Startup does not crash — it silently continues with an untrained model (see QX-12). That is worse.
2. I briefly saw HTTP 500s on status routes. That was my own test harness, not an RC2 defect.
3. I wrote that `test_recovery_fixes` failed for an unknown reason. Now explained (section 3).

---

## 2. Identity and integrity of the release

- Source ZIP SHA-256 `0e63055c…e2985` **matches** the published `.sha256` file. Both ZIPs pass integrity test.
- All **95 of 95** manifest hashes match; the only file on disk not listed is the manifest itself. No competing versions; the reports ZIP duplicates files already in the source ZIP (identical hashes).
- Originals untouched: re-hashed at the end; a fresh extraction differs from my working copy only by runtime artifacts (logs, state folders, harness reports); **0 `.py` files differ**.
- The RC2 changelog answers an **earlier** audit (F-01…F-06 against RC1). It claims nothing about the seven 30 Oct findings.
- **F-01…F-06:** I re-ran the previous Claude's own reproduction script on RC2 (REAL): F-01 not reproducible (no gateway exists), F-02/F-03/F-04/F-06 behave as claimed, F-05 cleanup works. Status: **fixed**, with the caveat that re-running the author's own script is weaker evidence than an independent test.
- Supported runtime: **64-bit Python 3.12.x** (stated in `setup_windows.bat`, `package_info.json`). My sandbox runs 3.12.3 — correct minor version.

---

## 3. Environment, commands and test results

**Environment (REAL):** Linux, Python 3.12.3 64-bit, no network. Installed: numpy 2.4.4 (pin 2.5.2), pandas 3.0.2 (pin 3.0.5), scikit-learn 1.8.0 (pin 1.9.0), Flask, requests, psutil. **Missing:** ccxt, ta, xgboost, lightgbm, flask-socketio, yfinance, pyflakes. **Not Windows.** **SHIM environment:** stand-in modules for ccxt (real exception classes, no network), xgboost/lightgbm (scikit-learn gradient boosting), flask\_socketio. Used only to learn whether blocked tests hide real defects.

### Test suite — `python3 tests/<name>.py` from the project root

- **8 scripts PASS (REAL)**, 281 `[PASS]` lines, 0 FAIL: check\_system, data\_acquisition, feature\_selection\_leak, historical\_dataset\_loader, legacy\_cli\_boundary, lookahead\_integrity, rc2\_execution\_simulation (95), windows\_scripts\_consistency.
- **13 scripts exit non-zero (REAL) → BLOCKED** by missing packages. Re-run under SHIM: **13/13 PASS, 619 `[PASS]` lines, 0 FAIL.** Not equivalent to passing with real dependencies.
- **`test_recovery_fixes` (the one I could not explain):** exactly one assertion fails — B5 runs `tests/test_public_paper_mode.py` as a subprocess; that script prints *“ccxt is required for this focused regression test”* and exits 1. Genuine dependency limit → BLOCKED(ccxt). Under SHIM: 29/29 PASS.
- **Count reconciliation:** the previous report claims 918 assertions; I reproduced **900** `[PASS]` lines (281 REAL + 619 SHIM). The 18-line gap is entirely in two scripts: feature\_selection\_leak (17 vs 34 reported) and windows\_scripts\_consistency (44 vs 45). Cause **not determined**. The 21/21 and 918 figures remain *reported*, not independently reproduced.
- **Project harness** `python3 stage_v_validation.py --strict` (REAL): **FAIL** — 22 pass, 14 fail, 12 skipped (pyflakes missing). The 14 are the 13 blocked scripts + `import app` (flask\_socketio), all dependency-caused. A shimmed harness run could not be used: the harness overwrites `PYTHONPATH` (line 174), so shims never reached its subprocesses.
- **Install preflight scripts (REAL):** `setup_check.py`, `verify_install.py`, `verify_installation.py` correctly **exit 1** when ccxt/ta/xgboost/flask\_socketio are missing. The Windows launcher path is protected; the weaknesses are in runtime and API paths.
- **Existing tests vs this audit:** the suite does not cover QX-01 … QX-14.

### My reproduction scripts (kept; will ship as baseline evidence)

`repro_engine.py` (orders, OHLCV, bookkeeping) · `repro_api.py` (API, health, CSRF) · `repro_accounting.py` (fault injection, restart) · `repro_nan_gates.py` · `probe_window.py` · `probe_concurrency.py` · `probe_failopen.py` · `probe_timing2/3.py` · `probe_leak.py` · `probe_secret.py` · `soak.py`.

### Bounded resource probe (SYNTHETIC data, SHIM ML, direct `evaluate()` calls)

150 evaluations, one symbol, ≈32 s total (0.21 s each). Memory 178.8 → 180.0 MB (flat). Threads constant (2). Open files 10 → 7. Disk 1,932 → 4,047 KB (≈14 KB per evaluation, mostly two unrotated JSONL logs). Retraining every 24 candles (`retrain_interval`). **Limitations:** shim ML; synthetic data; not real time; one symbol; no network; 32 seconds says **nothing** about long-run stability.

### NOT RUN

Windows scripts (setup, launch) · `pip install` of the pinned requirements · public-data connectivity check · any real ccxt / XGBoost / LightGBM / `ta` code path · supervised smoke test · long-run soak · browser-based CSRF test · multi-symbol watchlist run.

---

## 4. Reconciliation of the 30 October audit findings

- **D1 invalid orders — STILL PRESENT (REAL).** See QX-03, QX-04.
- **D2 OHLCV validation — STILL PRESENT (REAL).** See QX-05, QX-06.
- **D3 API numeric config — STILL PRESENT (REAL).** See QX-11.
- **D4 health checks — STILL PRESENT (REAL).** See QX-12.
- **D5 partial bookkeeping — STILL PRESENT (REAL).** See QX-07, QX-01, QX-08, QX-14.
- **D6 legacy/dormant execution paths — NO LIVE ROUTE FOUND (READ + static sweep; boundary tests PASS under SHIM only).** Not proven with real ccxt. See section 5.
- **D7 concurrency/shutdown/persistence — PARTLY VERIFIED.** Lock contention and halt-log location reproduced (QX-16, QX-17). Memory/thread stability only briefly measured. Shutdown logic is well structured and its tests pass under SHIM; real long-run behaviour not measured.
- **D8 evidence limitations — CONFIRMED.** The full suite is not independently reproducible without the real dependencies.

---

## 5. Paper-only safety assessment

- **Static sweep** of all shipped non-test `.py` files for `create_order`, `createOrder`, `create_market/limit/stop`, `cancel_order`, `edit_order`, `fetch_balance`, `withdraw`, `transfer(`, `set_leverage`, `fetch_positions`, `privateGet/Post`: **no matches.** Credentials (`apiKey`/`secret`) appear only at `quantex_engine.py` lines 312-313 in the public-data client setup.
- **Execution boundary (READ):** `ExecutionEngine` refuses `dry_run=False`; `_init_exchange`, `_place_live`, `_reconcile_order` raise; `BrokerAdapter` refuses non-paper modes; `/api/start` forces paper mode. `testnet` exists only as a *market-data* option (`set_sandbox_mode`), never an order path. Tests for these boundaries PASS under SHIM (97 + 37 + 28 assertions) and `legacy_cli_boundary` PASSES under REAL.
- **Non-trading network egress found:** Telegram alerts (opt-in), a hard-coded Binance public `aggTrades` call in the microstructure engine, optional yfinance. None can trade. See QX-19, QX-24.
- **Conclusion:** no route to real or testnet execution found. The invalid-input holes (QX-03/04) and fail-open gates (QX-09) weaken *simulation quality and risk control*, not the paper-only boundary. Residual uncertainty: not proven with the real library; no browser or penetration test.

---

## 6. Verified defect register

Format: **ID · severity · where · evidence class** — what is wrong → why it matters. “Reproduce” names the script.

### Critical

**QX-01 · Critical · `_check_active_trade` (quantex\_engine.py ≈4292-4470) · REAL** — The account balance is updated by `risk.record_close()` in the *middle* of a long block; the position is cleared only at the *end*. If anything throws in between (I injected one error in the guardian), the same exit is found again next cycle and booked again: equity 10,027.53 vs correct 10,013.64, `trades_counted=2`. → Corrupt balance, win-rate and drawdown. *Reproduce:* `repro_accounting.py` B2.

**QX-02 · Critical · `AccountState.update/_save/_load`, `DrawdownProtector.evaluate`, `DrawdownGuardian.evaluate` · REAL** — A NaN P&L makes equity NaN; `peak_dd` becomes 0; every limit comparison is False, so **no drawdown lock can trip**; NaN is written to `account_state.json` and reloaded after restart. DrawdownGuardian also ignores NaN daily/weekly P&L and NaN ATR ratio. → The main protection against runaway losses silently switches off. *Reproduce:* B8, `repro_nan_gates.py`.

### High

**QX-03 · High · `ExecutionEngine._simulate_order/place_order/place_bracket`; `BrokerAdapter._paper_fill/place_order` · REAL** — No validation: NaN/negative/zero/infinite quantity, price 0/NaN/negative/infinite, and unknown sides all return `success=True` and are logged. **Uppercase `BUY` becomes a SELL:** line 2786 is `if side == "buy": … else: <sell math>`, so any other string (`"BUY"`, `"hold"`, `""`) takes the SELL branch; `.upper()` is used only for the log line. `side=None` is accepted into the order log, then raises. The strategy path (`_execute`) passes lowercase itself, so production does not hit the case bug, but the public methods are unsafe. *Reproduce:* `repro_engine.py` D1.

**QX-04 · High · `QuantexUltimate._execute` (line 4820) · REAL** — Size NaN or +inf passes into the broker; size 0 or negative is silently converted to **1e-6 units** (`max(units, 0.000001)`). **No exchange minimum order size is modelled anywhere** (grep for min\_notional/min\_qty/precision: none). → Artificial trades; invalid sizes treated as valid.

**QX-05 · High · `DataValidator.validate`, `DataIntegrityEngine.validate` · REAL** — Accepted: NaN volume, negative volume, +inf volume, open above high, close above high, close below low. `DataValidator` even accepts a NaN close (NaN is never `< high`); only `DataIntegrityEngine` catches it. Two missing candles → "clean"; ten → "minor" and not blocking. Stale-data rejection works (3-hour-old data rejected). *Reproduce:* `repro_engine.py` D2.

**QX-06 · High · `FeatureEngine.build` (`df.dropna`, line 576) via `_get_data` · REAL** — One NaN volume anywhere in the last 20 candles poisons rolling features, `dropna` silently discards the newest rows, and the pipeline decides on an **older candle (up to 20 candles = 100 min at 5m) while reporting severity `clean`.** Measured: K=0→1 candle stale, K=3→4, K=10→11, K=19→20. This is exactly the behaviour your policy forbids. *Reproduce:* `probe_window.py`.

**QX-07 · High · `_execute` (lines ≈4770-5000) · REAL (collaborators are test doubles, real `_execute`)** — Broker fill is recorded first; meta-labeler, guardian, risk ledger, journal, trade DB and persistence follow as separate steps. Failure at: meta-labeler → fill with no position; guardian/risk/journal → position active in memory but **not persisted, not in the DB, not in the risk ledger**, while the worker reports `executed=True`; DB or persist failure → swallowed. If `meta_labeler` is None, a fill is accepted but **no position is tracked at all**. *Reproduce:* `repro_engine.py` D5.

**QX-08 · High · `_persist_active_trade`, `AccountState._save/_load`, TradeDatabase writes · REAL** — Persistence errors are logged and swallowed; state files are written non-atomically (`open(path, "w")`). A truncated `account_state.json` → restart silently resets equity to the initial value and forgets drawdown/consecutive-loss counters (error logged at DEBUG only). If the persist step failed, a restart finds no position, the DB row stays **OPEN forever**, and the same candle can be traded again. *Reproduce:* B6, B7.

**QX-09 · High · `_run_pipeline`, `SymbolWorker`, `_get_data`, `ExecutionIntelligenceEngine`, `WalkForwardValidationEngine` · REAL (pipeline) / READ (guardian path)** — Safety gates fail **open**: when PortfolioGuardian, TradeQualityScorer, ExecutionIntelligence or NewsShield throws, a BUY is still approved (executed on the real `_run_pipeline`). Also: quality score NaN passes the threshold; execution-intelligence returns **approved** when fewer than 5 rows exist; `DataIntegrityEngine` exceptions are swallowed in `_get_data`; the WFV engine defaults to `model_approved=True` and approves on `insufficient_data`. *Reproduce:* `probe_failopen.py`, `repro_nan_gates.py`.

**QX-10 · High · `MultiSymbolScanner._seconds_until_next_candle` (multi\_symbol.py 1777-1787) · SIM (real function, simulated clock)** — `remaining_to_boundary` is already measured from *now*, then `elapsed` is subtracted again. The scanner wakes `elapsed` seconds **before** the next candle boundary. In steady state each candle is evaluated once but **≈300 − cycle-seconds after it closed** (2 s cycle → 298 s late; 100 s cycle → 200 s late), with a duplicate evaluation at start-up. Consequences: paper entries priced from a stale candle close; the candle in progress at "entry" is then used for stop/target checks although much of it happened before entry. There is also **no per-candle dedupe** in `_evaluate_locked`. *Reproduce:* `probe_timing2.py`, `probe_timing3.py`. Live behaviour not observed.

**QX-11 · High · `app.py` `api_start` · REAL (Flask test client, flask\_socketio stub, scanner spy)** — Accepted: NaN/Infinity risk limits, NaN/Infinity/negative/zero equity, equity 1e300, `min_confidence` NaN/-50/500, 100,000 concurrent positions, `exchange=123`, boolean equity. HTTP 500 instead of 400 for `max_concurrent_positions=Infinity` (uncaught OverflowError), non-numeric `min_confidence`, and a JSON-array body. Rejected requests change no state (correct). *Reproduce:* `repro_api.py`.

**QX-12 · High · `HealthChecker.full_report`, `startup`, `ModelRegistry`, `quantex_connectivity_check.py` · REAL** — `core_ok` ignores ccxt/ta/xgboost. With them missing (e2e fixture, REAL): startup prints "Missing packages" and continues; logs **"Model trained: acc=0.0%"**; registers and **promotes a bogus model (0 features) to production** — a new version on *every restart* (v1, then v2); prints **"WFV: model approved ✅"** and **"All components ready ✅"**. There is no endpoint that separates *alive / dependencies / data / strategy / execution* readiness (`/api/health` returns 404 until a scanner exists). The connectivity script prints `FAIL` but **exits 0**, and bypasses QUANTEX's own fetcher and validator. XGBoost is **mandatory in practice** (MetaModel, ensemble, meta-labeler all require it). *Reproduce:* `repro_api.py` D4, e2e fixture without xgboost.

**QX-13 · High (research validity) · `Backtester._check_exit` / `run` (quantex\_engine.py 3254-3270) · REAL** — Normal stop/target exits deduct **only the exit-leg fee**; the entry fee is computed but never subtracted (only the final forced close does). Stops fill exactly at the stop price — no gap-through-open and no exit slippage (a gap to 48,000 against a 49,000 stop books −10.49). Live paper accounting handles both correctly, so backtest and live disagree. With tight 5m stops the missing 0.1% entry fee can be a large share of one risk unit. `run_backtest`, `run_replay`, A/B testing and regime reports all use it. Also `size_units … else 0.001` is a second artificial size.

### Medium

**QX-14 · Medium · `TradeDatabase` · REAL** — Every write swallows its own error and returns None. `record_trade_open` uses `INSERT OR REPLACE` (re-using an id **overwrites** the earlier trade); `record_trade_close` never checks affected rows (closing a non-existent id: rowcount 0, no signal) and a second close **overwrites** the first. Trade ids contain only a microsecond timestamp and signal, no symbol. **No reconciliation exists** between DB open rows, `active_trade.json`, the risk ledger, `portfolio_exposure.json` and account equity.

**QX-15 · Medium · `PositionSizer.calculate`, `RiskManager.evaluate`, `PortfolioExposureGuardian.check`, `DynamicRiskEngine`, `ExecutionIntelligenceEngine`, `TradeQualityScorer` · REAL** — NaN close → trade **allowed** with NaN size and stop; entry=+inf → uncaught `ZeroDivisionError`; equity=+inf → size +inf; equity NaN → allowed; NaN or negative proposed risk → allowed (negative exposure); NaN ensemble agreement → treated as full agreement (multiplier 1.0); `x or 1.0` silently turns an ATR ratio of 0 into 1.0. Root cause: Python comparisons with NaN are always False, and `max(0, nan)` returns 0.

**QX-16 · Medium · `symbol_workdir` / `root_workdir` (multi\_symbol.py 165-245) · REAL** — The scanner holds a process-wide `os.chdir` lock during a symbol's **entire** startup (data fetch with retries and model training) and evaluation. 12 dashboard routes wait for it: measured **3.00 s wait for a 3.0 s hold**; in real startups that can be minutes. Retraining every 24 candles also runs inside the lock.

**QX-17 · Medium · `PAPER_HALT._record` + relative paths · REAL** — A halt triggered while a worker is inside its folder writes the audit line to `state/BTC_USDT/logs/execution_halt.jsonl` instead of the main `logs/`. The halt itself works; its audit trail is split.

**QX-18 · Medium · `NewsEventShield` · REAL (TypeError) / READ (DST)** — Only NFP is calculated, fixed at 13:30 UTC (correct for US winter time only; 8:30 ET is 12:30 UTC in summer). FOMC/CPI need a manual JSON. An event time with `Z` or `+00:00` raises `TypeError` — today that is swallowed (fail-open); under fail-closed it would block **all** trading until the file is fixed.

**QX-19 · Medium · `TelegramConnector.send`, `/api/errors` · REAL with SIM exception text** — A failed send logs the raw exception, which contains the bot token in the URL; the token landed in `logs/system.log` **and** `logs/errors.log`, and `/api/errors` serves that file without authentication. Only relevant when Telegram is configured. Real network failure not observed.

**QX-20 · Low–Medium · `app.py` · REAL (Flask test client only)** — With no token set (default), `POST /api/halt`, `/api/start`, `/api/stop` accept a foreign `Origin` with `text/plain` and an empty body (a browser "simple request" — no preflight). `halt/release` needs JSON, so a browser would preflight it. Hard-coded default `SECRET_KEY`. `POST /api/montecarlo` has no auth and holds the global lock while computing. `/api/errors?n=0` returns the whole file. Server binds `127.0.0.1` by default (good). No browser test.

**QX-21 · Medium · requirements · READ + file comparison** — The 14 direct pins match the recorded clean-venv freeze exactly, but **51 transitive packages are unpinned** and there is no lock file. Whether every pin exists on PyPI could not be checked offline.

### Low

**QX-22** Unrotated append-only logs (`orders.jsonl`, `execution_rejections.jsonl`, `data_integrity.jsonl`, `explanations.jsonl`, `signals.jsonl`; ≈1.5 KB per evaluation per symbol measured). **QX-23** Test/harness gaps: the harness replaces `PYTHONPATH`; fixed 180 s per-test timeout; 900-vs-918 count gap. **QX-24** Microstructure uses a hard-coded Binance `aggTrades` endpoint regardless of the configured exchange (default Kraken) — mixed data sources.
