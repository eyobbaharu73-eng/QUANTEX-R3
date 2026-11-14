> **HISTORICAL / SUPERSEDED (as of the Aug 2026 QUANTEX_RS1_Paper_Ready_Validated release).**
> Written for the Stage F1 release specifically. Two filenames below are
> now stale — the actual scripts in this package are
> `install_requirements.bat` and `run_dashboard.bat`, not `install.bat`/
> `run_quantex.bat`. Kept below unedited as a historical record of the
> Stage F1 release; for current instructions see the top-level README.md.

# QUANTEX Stage F1 — Multi-Symbol Research Scanner

Turns the single-symbol QUANTEX engine into a multi-symbol paper-trading
research platform that scans a configurable watchlist, ranks
opportunities fairly, executes only the best ones within a shared
portfolio risk budget, and collects the trade evidence QUANTEX's whole
design philosophy depends on.

**This phase does not change trading philosophy, does not optimise
historical performance, and does not increase overfitting risk.** Its
only job is accelerating evidence collection. `quantex_engine.py` is
used exactly as delivered in Phases A–E+ — this package contains zero
modifications to it.

---

## What's in this package

| File | Role |
|---|---|
| `quantex_engine.py` | The unmodified Phase A–E+ trading engine (70 classes) |
| `multi_symbol.py` | Stage F1 orchestration — 7 new classes, no engine edits |
| `app.py` | Flask + SocketIO dashboard server |
| `templates/index.html`, `static/style.css`, `static/script.js` | Multi-symbol dashboard |
| `setup_check.py` | Pre-flight dependency + import check |
| `install.bat`, `run_quantex.bat` | Windows install/launch scripts |
| `requirements.txt` | Pinned dependencies |

## Quick start (Windows)

1. `install.bat` — installs Python dependencies, runs a verification pass.
2. `run_quantex.bat` — starts the dashboard at `http://localhost:5000`.
3. Open that URL, go to **Control**, choose your watchlist/timeframe/risk
   settings, click **Start scanner**.

The scanner never starts automatically — you always choose when paper
trading begins.

## What Stage F1 actually does, end to end

Every scan cycle:

1. **Scan** — every symbol in the watchlist is evaluated independently,
   in a freshly randomized order (see *Fairness* below), running the
   **full, unmodified** Phase A–E+ pipeline for each one: data
   validation → features → regime detection → ensemble prediction →
   calibration → risk sizing.
2. **Batch** — nothing executes yet. Every symbol's result for this
   cycle (a "candidate") is collected first.
3. **Rank** — once every symbol has been evaluated, `OpportunityRankingEngine`
   ranks the whole batch by each candidate's own intrinsic signal
   quality (confidence, quality score, execution score, ensemble
   agreement) — deliberately never by a symbol's own recent win rate,
   which would reintroduce the exact recency-chasing overfitting risk
   Stage F2 was deferred over.
4. **Execute** — the ranked list is walked best-first. Each candidate
   is checked against the shared portfolio's remaining risk budget,
   concurrent-position cap, and correlation-group exposure limit
   *before* it executes, and the budget is re-checked after each
   acceptance — so trades within one cycle are never concurrent, only
   strictly sequential and re-verified.
5. **Record** — every signal (approved or rejected) and every trade
   (open or closed) is written to one shared, unified `TradeDatabase`
   across all symbols — this is the actual research dataset.

## Fairness

Scan order is freshly randomized every cycle (`RandomizedScheduler`,
seeded from OS entropy, never a fixed seed) and every order used is
recorded. The **Research** dashboard tab shows a live, real (not
simulated) fairness audit: the average scan position each symbol has
received across every recorded cycle — with true randomization these
converge toward the same value as more cycles run.

## Portfolio

One portfolio is shared by every symbol (`PortfolioPositionManager` +
the engine's own `PortfolioExposureGuardian`, run as a single
orchestrator-level instance):

- Total open positions and available risk budget
- Correlation-group exposure (all crypto currently treated as one
  correlated group, matching the base engine's own `ASSET_GROUPS`)
- Maximum concurrent positions (default 6, configurable)
- Daily/weekly PnL and portfolio drawdown — real sums across every
  symbol's own equity curve, not an estimate

## Research dataset

The **Research** tab reports real, computed-from-data metrics: symbol/
session/regime diversity (Shannon entropy), average holding time,
observed trades/day, and a linear-projection ETA to the 300-trade
Readiness target. None of this is simulated — it's all read straight
out of the shared `TradeDatabase`.

## What changed vs. the single-symbol Phase F dashboard

- 9 tabs become 12: the original Overview / Trades / Signals /
  Analytics / Replay / Readiness / Health / Errors are joined by
  **Portfolio**, **Research**, and **Ranking** (the fairness/
  transparency window into each cycle's scan order and rank
  decisions), plus a dedicated **Control** tab for starting/stopping
  the scanner and choosing the watchlist.
- Every report (`/api/analytics`, `/api/readiness`, `/api/ai-report`,
  etc.) is now portfolio-wide by default, since the underlying
  `TradeJournalAI`/`TradeDatabase` are shared across every symbol —
  see "Engineering notes" below for exactly which fields are genuinely
  aggregated vs. drawn from one representative symbol.

## Engineering notes — read this before trusting any specific number

**Portfolio-wide, real aggregates:** win rate, Sharpe/Sortino/Calmar,
profit factor, expectancy, statistical significance, every diversity
metric, and readiness trade count — all computed directly from the
shared `TradeDatabase`/`TradeJournalAI` across every symbol.

**Worst-case aggregated (not averaged):** the portfolio Health score
and Drift status shown in the Health tab are the *worst* single
symbol's real score/status, not an average — a portfolio is only as
healthy as its weakest member, and averaging would hide that.

**One representative symbol, clearly labelled:** the Analytics tab's
`drift_status`/`calibrator_active` fields are drawn from one symbol
worker (not an aggregate), because `InstitutionalAnalyticsDashboard.generate()`
takes a single `MarketDriftEngine`/`ProbabilityCalibrator` by design.
The response includes a `_note` field saying exactly this — check
Health/Portfolio for genuine aggregates of those specific concepts.

**A structural, not cosmetic, engineering decision found while
building this:** a full audit of `quantex_engine.py` found that ~25
Phase A–E+ classes (not just `PortfolioExposureGuardian`, which prior
planning had already identified) hardcode relative state paths like
`brain_data/xxx.json`, which would silently collide across symbols if
N engine instances shared one working directory. Every symbol gets its
own isolated OS working directory (`state/<SYMBOL>/...`) for exactly
this reason — see `multi_symbol.py`'s module docstring for the full
reasoning, and `CHANGELOG.md` for the complete list of what this
affects.

## Limitations, stated plainly

- **Startup is sequential, not parallelized.** Each symbol's model
  training happens one at a time. This was a deliberate reversal of
  earlier planning that assumed `ThreadPoolExecutor`-parallelized
  startup — see CHANGELOG.md for why correctness won out over a
  faster cold start.
- **Stopping the scanner while a symbol is mid-startup can take up to
  the exchange retry timeout to fully finish** (default: up to ~90s).
  This is a limitation of the underlying engine's own retry loop,
  which cannot be interrupted mid-call without modifying
  `quantex_engine.py`. `/api/stop` reports this honestly (HTTP 202
  "stopping", not a premature "stopped") rather than hiding it.
- No live/paper trading behaviour can be validated inside a sandboxed
  build environment without real exchange connectivity — this package
  was validated with real synthetic-data unit tests of every new
  Stage F1 class (`_CandleGate`, `RandomizedScheduler`,
  `PortfolioPositionManager`, `OpportunityRankingEngine`,
  `ResearchDatasetStats`) plus a full Flask-app smoke test, but the
  actual live scan loop against a real exchange has not been.

## What Stage F1 deliberately does NOT do

- No Stage F2 (dynamic per-symbol timeframe switching) — still
  deferred pending real Stage F1 evidence, per the project's own
  documented reasoning.
- No new prediction model, indicator, or AI layer.
- No reinforcement learning, no GPT-driven trade decisions.
- No real-money execution path — `BrokerAdapter.RealBroker` remains
  intentionally unimplemented.
- No lowering of `ReadinessGate` thresholds.

## After Stage F1: what to actually do

Run it. Let it collect real paper trades across the watchlist. Check
the Research tab's ETA periodically. The correct next action after
Stage F1 is delivered is *collecting evidence*, not starting Stage F2
or any other new feature — this is the project's own founding
discipline, repeated across every phase's planning documents, and
Stage F1 exists only to make that collection faster.
