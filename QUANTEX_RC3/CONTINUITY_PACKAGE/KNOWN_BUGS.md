# KNOWN BUGS AND LIMITATIONS — post-Stage V

Everything here is either (a) a real, disclosed limitation that Stage V
deliberately left open, or (b) a cosmetic issue with no functional
impact. Nothing in this list is hidden or silently worked around
elsewhere.

## Disclosed limitations (not bugs — deliberate scope decisions)

1. **`WalkForwardValidationEngine` doesn't replay the full deployed
   pipeline per window** (only the primary model's architecture) — see
   Finding #2 and Risk R11.
2. **The live scan loop has never run against a real exchange** — this
   build/audit environment cannot reach exchange APIs. See Risk R12.
3. **Correlation model is static group membership**, not a rolling,
   dynamically-estimated correlation matrix — Risk R13, out of Stage
   V's validation-integrity scope (would be a trading-logic change).
4. **Several hand-tuned heuristic weights** (`ConsensusGate`,
   `TradeQualityScorer`, `ExecutionIntelligenceEngine`) have no cited
   empirical derivation — Risk R14. Re-deriving them is itself a
   modeling exercise requiring its own validation; explicitly deferred.
5. **`AdaptiveRegimeSwitcher`'s specialist prediction is computed but
   not used for the live trading decision** — by deliberate design
   decision (D6 in `DECISION_LOG.md`), not an oversight. Surfaced as
   `expert["specialist_shadow_prediction"]` for future study.
6. **`ExecutionSimulator`'s entry-delay modeling is opt-in
   (`cfg["simulate_entry_delay"]`), default off** — enabling it adds
   real wall-clock latency to every trade. See D7.

## Pre-existing cosmetic issues (unchanged by Stage V, no functional impact)

7. `quantex_engine.py` line ~28/8900-ish: `math` is imported at module
   level and re-imported locally in one function — a harmless shadowing
   quirk, not a `NameError` risk. Documented in the original audit;
   out of scope to touch (unrelated to validation integrity).
8. `pyflakes` reports ~22 f-string-missing-placeholder and unused-import
   cosmetic warnings scattered through the original engine code,
   unrelated to Stage V's changes. `stage_v_validation.py` filters
   these explicitly and reports them as non-blocking.

## Genuinely fixed this phase (see STAGE_V_ENGINEERING_REPORT.md for detail)

Findings #1 through #10 — all closed, all regression-tested, all
verified via `stage_v_validation.py` (18/18 checks passing as of the
Aug 2026 QUANTEX_RS1_Paper_Ready_Validated release — updated from 16/16
after `quantex_connectivity_check.py` was added to the package, which
`stage_v_validation.py` auto-discovers and adds 2 static-analysis
checks for; originally shipped at 23/23 before that — see
CONTINUITY_PACKAGE Phase 1-8 history for what changed the check
composition).

## Post-release hotfix (same Aug 2026 release, applied after initial validation)

**Legacy single-instance duplicate-entry guard** — `QuantexUltimate._execute()`
had no check against being called while `self._active_trade` was already
set. In the legacy single-instance `run()`/`process_candle()` path (never
invoked by any shipped `.bat` tooling — confirmed by reading all six),
a second accepted signal while a position was open would silently
overwrite `_active_trade`, permanently orphaning the first position
(`time_close` never set) and dropping its exposure from
`port_guardian`/`risk._positions`. Fixed with a 4-line guard at the top
of `_execute()`; verified structurally unreachable on the production
`SymbolWorker._execute_locked()` path (multi_symbol.py already
guarantees `bot._active_trade is None` before calling `bot._execute()`
there). Three new regression tests added, all passing, including one
proving the guard does NOT block a legitimate sequential re-entry after
a proper close.

## How to verify this list is still accurate

Run `python3 stage_v_validation.py` from the project root. If it
reports anything other than 18/18 PASS, this file is stale — trust the
tool's output over this document's claims, and treat any new failure as
undocumented until it's added here.

---

## RS-1 ADDENDUM (added after this document was originally written)

The items below were found in a later runtime-debugging session, after
this file's original content above. Appended, not merged in, so it's
clear which findings predate RS-1 and which were discovered by it.

### Fixed by RS-1
- **`SymbolWorker.startup()`/`evaluate()` did not catch `SystemExit`** —
  `quantex_engine.py`'s `sys.exit(1)` on insufficient training data
  killed the entire scanner thread, silently preventing every symbol
  later in the watchlist from ever starting. This was the confirmed
  primary cause of "most symbols OFFLINE, only one occasionally
  connects." Fixed — see `RUNTIME_STABILIZATION_REPORT.md` Task 1.
- **No worker recovery lifecycle** — a symbol that failed once (for any
  reason) was excluded from scanning forever, until the entire scanner
  was restarted. Fixed with a bounded exponential-backoff retry —
  Task 2.
- **`/api/status` could serve self-contradictory state** (e.g.
  `scanner_status: "starting_workers"` while `is_running: false`) if
  the background thread died without its exception handler running.
  Fixed via read-time reconciliation — Task 5.

### Still open after RS-1 (unchanged, not newly found)
- **`DataFetcher._init_ex()`'s broad exception-swallowing on exchange
  init failure** — logs a warning and continues rather than surfacing
  a clear startup failure. Not in RS-1's scope; flagged so it isn't
  forgotten.
- **Whether reported "stale candle" warnings are actually caused by
  testnet market sparsity** — RS-1 Task 4 added diagnostics that make
  this conclusively answerable from real logs (exchange, mode, age all
  logged together), but does not itself confirm the hypothesis without
  a real deployment's logs.
- **A genuine multi-hour, live-exchange stability test has not been
  run** — no sandboxed environment in this project's history has had
  live exchange access. The closest available proxy (full thread
  lifecycle through a real background thread, with injected failures)
  has been run and passes — see `RUNTIME_STABILIZATION_REPORT.md`.
