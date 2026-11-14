> **HISTORICAL / SUPERSEDED (as of the Aug 2026 QUANTEX_RS1_Paper_Ready_Validated release).**
> This is a Stage F1-era snapshot describing a state where `script.js`'s
> 59 selectors and `index.html`'s 65 ids cross-referenced with zero
> gaps. A later session's package had regressed from this state —
> `templates/index.html` was found completely absent from every
> subsequent upload, and once re-supplied, three specific elements
> (`#tradesTable`, `#signalsTable`, `#pfOpenTable`) were found missing
> and were fixed in Phase 7 of the Aug 2026 release (see
> CONTINUITY_PACKAGE and the release report for detail). The two
> reports aren't really in conflict — they describe two different
> points in the project's history — but only the Aug 2026 report
> describes the file actually shipping in this package. Kept below
> unedited as a historical record.

# VALIDATION_REPORT.md

Every result below was actually run against this package's own files
during implementation, not asserted. Where a check found something,
the finding and the fix are stated plainly rather than omitted.

## 1. Syntax — `ast.parse()`

| File | Result |
|---|---|
| `quantex_engine.py` | PASS (unmodified) |
| `multi_symbol.py` | PASS |
| `app.py` | PASS |
| `setup_check.py` | PASS |

## 2. Static analysis — `pyflakes`

| File | Findings |
|---|---|
| `quantex_engine.py` | 24 (all pre-existing, unmodified — see note below) |
| `multi_symbol.py` | **0** |
| `app.py` | **0** |
| `setup_check.py` | 2 (both intentional — see note below) |

**On `quantex_engine.py`'s 24 findings:** this file was not modified.
Its pre-existing findings are 22 cosmetic f-string/unused-import
warnings and one substantive one worth naming: `math` is imported at
line 28 and re-imported at line 8794 (`redefinition of unused 'math'`).
This is a real, harmless shadowing quirk in the delivered engine —
not a `NameError` risk (pyflakes' actual purpose), and out of scope to
fix here since it lives inside `quantex_engine.py`, which Stage F1
does not touch under any circumstances.

**On `setup_check.py`'s 2 findings:** `'quantex_engine' imported but
unused` and `'multi_symbol' imported but unused` are correct and
intentional — that check's entire purpose is confirming those two
files import without raising, so the import itself, not anything
subsequently used from it, is the assertion.

## 3. Import verification

`quantex_engine`, `multi_symbol`, and `app` all import cleanly in a
clean virtualenv with every `requirements.txt` package installed
(including the previously-optional `flask_socketio`, `xgboost`,
`lightgbm`, `ccxt`, `ta`, `yfinance` — all verified present, not just
assumed).

## 4. Regression — every Phase A–E+ class still present, unmodified

All 70 documented classes (32 base + 4 Phase A + 7 Phase B + 7 Phase C
+ 9 Phase D + 8 Phase E + 3 Phase E+) confirmed present in
`quantex_engine.py` by name, programmatically, against the class list
in `QUANTEX_CURRENT_STATE.md`. Zero missing.

## 5. Runtime verification — real behaviour, not mocked

Every item below was executed for real against this package's own
code, using synthetic data only where a live exchange connection would
otherwise be required (this sandbox has no route to exchange APIs —
see item 8).

- **`symbol_workdir()` isolation**: constructed two isolated
  directories (`state/BTC_USDT/`, `state/ETH_USDT/`), confirmed `cwd`
  correctly resolves to each in turn and returns to the project root
  afterward.
- **`_CandleGate`**: fed a synthetic 50-candle DataFrame with a
  genuinely closed last candle (10 minutes old, 5m timeframe) — kept
  unchanged. Fed a still-forming one (1 minute old) — correctly
  dropped the last row.
- **`RandomizedScheduler`**: ran 200 cycles across a 4-symbol
  watchlist; every symbol's average scan position landed within
  [1.41, 1.61] of the theoretical fair value 1.5 — measured, not
  asserted.
- **`OpportunityRankingEngine.rank()`**: given 4 synthetic candidates
  of varying quality, correctly ranked the highest-intrinsic-quality
  candidate first and correctly excluded the one with
  `trade_approved=False`.
- **`PortfolioExposureGuardian` sequential budget check** (proves
  "could concurrent trades interfere with portfolio evaluation?" is
  correctly answered "no"): five sequential `check()`/`add_position()`
  calls against a real `PortfolioExposureGuardian` with a 2.0% total
  budget correctly allowed the first four 0.5%-risk candidates and
  correctly rejected the fifth once the budget was exhausted.
- **`ResearchDatasetStats.compute()`**: against 40 real rows written
  into a real `TradeDatabase` (via its own `sqlite3` connection, not
  hand-edited), correctly computed 40 closed trades, 3-way even symbol
  split with 0.9994 normalized entropy, 45-minute average holding
  time, and a linear-projection ETA — all matching hand-calculated
  expected values.
- **`PortfolioPositionManager.aggregate_account()`**: given two
  synthetic worker equity snapshots, correctly summed to $20,000
  portfolio equity and the correct blended win rate
  (19/35 = 54.29%), confirmed against manual calculation.
- **Full `InstitutionalAnalyticsDashboard` → `/api/analytics` path**:
  populated the shared `TradeJournalAI` with 60 realistically-shaped
  entries; the resulting Sharpe ratio, profit factor, regime
  performance matrix, and confidence reliability curve all computed
  without error and were internally consistent (e.g. the regime with
  the highest win rate also had the highest average PnL, as expected).

## 6. Two real bugs found and fixed via this runtime testing (not in prior planning)

1. **`signal.signal()` off the main thread.** Reproduced directly:
   starting the scanner via the Flask test client raised
   `ValueError: signal only works in main thread of the main
   interpreter` on the very first `SymbolWorker.startup()` call. Fixed
   via a scoped monkey-patch in `_construct_bot_thread_safe()`; retested
   and confirmed the same call path now proceeds correctly through
   engine startup (observed real log output: "Phase D engines
   initialised", "Phase B engines initialised", etc., all the way to
   the network fetch step).
2. **`stop()` dishonesty under a blocking network retry.** Reproduced
   directly: calling `/api/stop` while a worker was mid-retry against
   an intentionally-unreachable host returned "stopped" after
   `thread.join(timeout=30)` even though the background thread was
   still alive. Fixed by checking `thread.is_alive()` after the join
   and returning HTTP 202 "stopping" with an honest explanation
   instead of HTTP 200 "stopped" when that's what actually happened;
   retested and confirmed (measured: returned "stopping" after exactly
   30.0s, matching the configured join timeout).

## 7. API verification — every route, Flask test client

**With no scanner started** (22 routes): every route that depends on a
running scanner returns a clean HTTP 404 with a structured
`{"error": "Scanner has not been started"}` body — never an unhandled
500. Routes that don't need a scanner (`/`, `/api/status`,
`/api/config`, `/api/errors`) return 200.

**With a scanner constructed and a populated shared `TradeDatabase`**
(35 real rows written via `record_signal`/`record_trade_open`/
`record_trade_close`): all 16 data-dependent routes
(`/api/status`, `/api/trades`, `/api/signals`, `/api/portfolio`,
`/api/research-stats`, `/api/analytics`, `/api/readiness`,
`/api/health`, `/api/candidates`, `/api/scan-order`, `/api/config`,
`/api/montecarlo`, `/api/session-report`, `/api/failure-report`,
`/api/daily-report`, `/api/errors`) returned HTTP 200 with correctly
computed content — spot-checked `/api/research-stats` against the
known synthetic input (35 trades, 18/17 symbol split) and confirmed an
exact match.

## 8. Frontend/backend cross-reference

Every `api(...)` call path in `static/script.js` was extracted
programmatically (including template-literal paths like
`` `/api/replay/${id}` ``) and diffed against every `@app.route(...)`
in `app.py`. Result: **zero missing routes.** (Several backend routes
— `/api/daily-report`, `/api/failure-report`, `/api/pocketoption`,
`/api/session-report`, `/api/scan-order`, `/api/montecarlo`,
`/exports/<file>` — are intentionally not called directly by the
dashboard's JS, matching the original single-symbol dashboard's own
8-tab layout not surfacing every CLI-equivalent report as a dedicated
tab; they remain available as plain JSON APIs.)

Every `getElementById(...)` call in `static/script.js` (59 unique IDs)
was cross-referenced against `id="..."` attributes actually present in
`templates/index.html` (65 defined). Result: **zero missing element
IDs.**

## 9. Dashboard verification

- `GET /` renders `index.html` via Flask's Jinja2 `render_template`
  without error and correctly resolves both `url_for('static', ...)`
  calls to `style.css` and `script.js`.
- `GET /static/style.css` and `GET /static/script.js` both serve 200.
- `static/script.js` passes `node --check` (valid JavaScript syntax).

## 10. What could not be validated in this build environment

This sandbox's network egress is restricted to package registries
(PyPI, npm, GitHub) — it cannot reach exchange APIs. This means:

- The actual live scan loop against a real exchange (Binance or
  otherwise) has not been exercised end-to-end.
- `DataFetcher`'s real retry/backoff behaviour against a genuinely
  reachable-but-rate-limited exchange has not been observed (only its
  behaviour against a genuinely unreachable host, which is what
  surfaced the `stop()` honesty issue above).

This matches `QUANTEX_NEXT_STEPS.md`'s own stated limitation ("No
live/paper trading test is possible without a real exchange
connection — cannot be validated in a sandboxed session") and is not
a gap introduced by this build. Everything upstream of the network
call — state isolation, ranking, portfolio budgeting, every report
route, the full dashboard — has been validated as described above.
