# CHANGELOG — Stage F1

Honest record of what was built, what was found, and why each
non-obvious decision was made. `quantex_engine.py` was never modified
— every entry below is either a new file or a composition-level
decision about how to use the existing engine correctly.

## Added

- `multi_symbol.py` — 7 new classes: `_CandleGate`, `RandomizedScheduler`,
  `PortfolioPositionManager`, `OpportunityRankingEngine`,
  `ResearchDatasetStats`, `SymbolWorker`, `MultiSymbolScanner`.
- `app.py` — Flask + SocketIO dashboard server, 20 routes.
- Multi-symbol dashboard (`templates/index.html`, `static/style.css`,
  `static/script.js`) — 12 tabs.
- `install.bat`, `run_quantex.bat`.
- Stage F1 project-file import check added to `setup_check.py`.

## Fixed — the two bugs already documented by prior planning

Both confirmed present in `quantex_engine.py` by direct inspection
before writing any orchestration code, and both fixed exactly as
prior planning specified:

1. **Position sizing risk_pct caching.** `PositionSizer.__init__`
   reads `cfg.get("risk_pct", 0.010)` once and never again —
   `bot.cfg["risk_pct"] = X` after construction has zero effect on
   actual position size. Fix: `SymbolWorker.execute_candidate()`
   overrides `bot.risk.sizer.risk_pct` directly.
2. **`PortfolioExposureGuardian` shared-path collision.** Its
   `_path` (`brain_data/portfolio_exposure.json`) is hardcoded with no
   per-instance parameterization. Fix: exactly one instance,
   constructed at the `MultiSymbolScanner` orchestrator level, never
   one per `SymbolWorker`.

## Found during implementation — three more, not in prior planning

These were not in any of the six planning/handoff documents (all of
which referenced a `QUANTEX_PHASE_HISTORY.md` that was not part of
this build's input set). Each was found by reading the actual engine
source and/or by running real code against it, not assumed.

### 1. The state-collision bug is much larger than documented

Prior planning treated `PortfolioExposureGuardian`'s hardcoded path as
*the* collision risk. Grepping `quantex_engine.py` for every hardcoded
`brain_data/*.json` path turns up roughly two dozen classes with the
identical pattern: `ExperienceMemory`, `AccountState`, `CooldownManager`,
`FeatureSelector`, `ProbabilityCalibrator`, `MetaLabeler`,
`WalkForwardValidationEngine`, `DrawdownGuardian`, `OnlineLearningManager`,
`BayesianPositionSizer`, `ModelRegistryManager`, `ShadowValidationEngine`,
`MarketDriftEngine`, `AdaptiveEnsembleWeightManager`, `NewsEventShield`,
`CrossAssetIntelligence`, `MicrostructureEngineV2`, `ExecutionSimulator`,
`SystemHealthController`, `ExperimentTracker`, `DailyReportScheduler` —
plus every trained model file under `cfg["model_dir"]`. Running N
`QuantexUltimate` instances from one working directory would silently
merge all of their state.

An initial plan to fix this by renaming each class's private path
attribute after construction was rejected: several of these classes
(`ModelRegistryManager` in particular) **write** during `bot.startup()`
itself, so the first write would already land in the shared path before
any post-construction fix could run. Instead, each symbol gets a fully
isolated OS working directory (`state/<SYMBOL>/{brain_data,models,logs}/`),
entered via a lock-protected `chdir` context manager
(`symbol_workdir()`) around every operation on that symbol's bot. This
isolates all two dozen components with no knowledge of their
individual attribute names, and isolates them from the very first line
of `startup()`. The three components Stage F1 deliberately shares
(`TradeDatabase`, `TradeJournalAI`, `PortfolioExposureGuardian`) are
constructed once at the project root and have their path attributes
rewritten to absolute paths so they stay correct regardless of which
symbol's directory happens to be active elsewhere in the process.

**Consequence accepted deliberately:** per-symbol startup (model
training) is sequential, not `ThreadPoolExecutor`-parallelized as
earlier planning assumed, because `chdir` is process-wide, not
thread-local — parallelizing it would make the very corruption this
fix exists to prevent easy to reintroduce. Correctness of the research
dataset was judged more important than a faster cold start. This can
be revisited later if a future, deliberate change adds real per-symbol
path injection to `quantex_engine.py` itself — out of scope for Stage F1.

### 2. `signal.signal()` cannot run off the main thread

`QuantexUltimate.__init__` unconditionally registers SIGINT/SIGTERM
handlers via `signal.signal()`. Python only allows this from the main
thread of the main interpreter. `MultiSymbolScanner` constructs every
`SymbolWorker`'s bot from its own background scan thread — calling
`QuantexUltimate(cfg)` there raises `ValueError` unconditionally. This
is not hypothetical: it was reproduced via this build's own Flask test
client while validating `app.py`.

Fix: `multi_symbol._construct_bot_thread_safe()` temporarily
monkey-patches `signal.signal` to a no-op for the duration of
construction only, then restores it. Confirmed safe: the handler
being skipped (`_on_signal`) only sets `self.running = False`, a flag
read by `bot.run()` — the single-symbol CLI's own loop, which Stage F1
never calls. `MultiSymbolScanner._stop_flag` is what actually controls
the scan loop here.

### 3. `_execute()` reads `cfg["risk_pct"]` a second time, separately from the sizer

Beyond `PositionSizer.risk_pct`, `_execute()` independently reads
`self.cfg.get("risk_pct", 0.01)` again when logging the trade's
exposure into `PortfolioExposureGuardian.add_position()`. Overriding
only `bot.risk.sizer.risk_pct` sizes the trade correctly but logs a
stale (too-large) exposure figure into the shared guardian — the
original per-worker ceiling, never the smaller amount ranking actually
allocated — overstating true portfolio risk (safe-direction, but still
inaccurate). Fix: `execute_candidate()` sets both
`bot.risk.sizer.risk_pct` and `bot.cfg["risk_pct"]` together so every
code path inside the unmodified `_execute()` agrees.

## Design decisions worth knowing about

- **`process_candle()` could not be called as-is.** It executes
  internally, which conflicts directly with "never execute immediately
  after scanning one symbol." `SymbolWorker` splits it into `evaluate()`
  (every step up to, but excluding, `_execute()`) and
  `execute_candidate()` (called only for `OpportunityRankingEngine`-
  selected candidates), calling the engine's own existing granular
  methods (`_get_data`, `_check_active_trade`, `guardian.evaluate`,
  `_run_pipeline`, `risk.evaluate`, `_execute`) individually, in the
  same order `process_candle()` already uses.
- **Risk sizing is recomputed, not just relabeled, at execution time.**
  `_execute()` sizes a trade from an already-computed `RiskReport`
  rather than reading `risk_pct` itself — so overriding the sizer
  attribute alone would change nothing a later step reads.
  `execute_candidate()` re-runs `bot.risk.evaluate()` after applying
  the override, producing a fresh `RiskReport` with a correctly
  adjusted position size. Confirmed idempotent/side-effect-free to call
  twice per cycle by reading `RiskManager.evaluate()`'s source directly.
- **`_dashboard()`/`_dashboard_guardian()` (console ASCII UI) are
  deliberately never called.** With up to 10 symbols cycling
  continuously, that output would make the console log unreadable.
  This project's own web dashboard is the intended display surface.
- **Ranking excludes recency/win-rate-based scoring on principle, not
  convenience.** `QUANTEX_CURRENT_STATE.md` lists "asset-level
  opportunity score using recent win-rate history" under items
  intentionally postponed, for the same reason Stage F2 itself was
  deferred: recency-weighted scoring is a live form of overfitting.
  Using it here — even just to choose scan/execution priority rather
  than a trading decision — would reintroduce the same risk through a
  side door. `OpportunityRankingEngine` ranks only on each candidate's
  own intrinsic, already-computed signal-quality outputs (confidence,
  quality score, execution score, ensemble agreement).
- **`stop()` is honest about a real limitation rather than hiding it.**
  If a worker is mid-retry against an unreachable exchange when
  `stop()` is called, that retry loop lives entirely inside the
  unmodified `DataFetcher` and cannot see the stop flag until it
  returns. `stop()` now reports "stopping" (HTTP 202) rather than
  falsely claiming "stopped" if the background thread hasn't actually
  finished within the join timeout — confirmed via direct testing
  (`stop()` correctly returned "stopping" after a real ~30s wait
  against a genuinely unreachable exchange).
- **`TradeJournalAI` and `TradeDatabase` are shared singletons, matching
  documented original intent**, not per-symbol-isolated like the other
  ~23 stateful classes — `QUANTEX_CURRENT_STATE.md` explicitly
  describes this sharing as correct and beneficial, and the CLI's own
  `main()` constructs both fresh, at the root path, for every
  reporting mode, confirming they were always meant to be the single
  unified cross-symbol dataset.

## Validation performed

See `VALIDATION_REPORT.md` for the full, itemized results.
