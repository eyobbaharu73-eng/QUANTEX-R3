> **HISTORICAL / SUPERSEDED (as of the Aug 2026 QUANTEX_RS1_Paper_Ready_Validated release).**
> Describes the Stage F1-era file layout, including two now-renamed
> scripts (`install.bat`→`install_requirements.bat`,
> `run_quantex.bat`→`run_dashboard.bat`). Kept below unedited as a
> historical record.

# PROJECT_STRUCTURE.md

```
QUANTEX_STAGE_F1/
│
├── quantex_engine.py          Unmodified Phase A–E+ engine (70 classes, ~10,660 lines)
├── multi_symbol.py            Stage F1 orchestration (7 classes, no engine edits)
├── app.py                     Flask + SocketIO dashboard server (20 routes)
├── setup_check.py             Pre-flight dependency + project-file import check
├── requirements.txt           Pinned dependencies
│
├── install.bat                Windows: installs dependencies, verifies
├── run_quantex.bat            Windows: pre-flight check + starts the dashboard
│
├── templates/
│   └── index.html             12-tab multi-symbol dashboard shell
├── static/
│   ├── style.css              Dark trading-terminal design system
│   └── script.js               Dashboard behaviour: nav, REST calls, Socket.IO
│
├── brain_data/                 Shared, root-level state (created at runtime)
│   ├── quantex_trades.db       The unified TradeDatabase — every symbol's trades+signals
│   ├── trade_journal.json      The unified TradeJournalAI
│   ├── portfolio_exposure.json The shared PortfolioExposureGuardian
│   ├── db_backups/             Rotating TradeDatabase backups
│   ├── analytics_report.json   Cached last /api/analytics result
│   ├── readiness_result.json   Cached last /api/readiness result
│   ├── montecarlo_result.json  Cached last Monte Carlo stress result
│   └── ai_review_report.json   Last AI review snapshot
│
├── state/                      Per-symbol ISOLATED state (created at runtime)
│   └── <SYMBOL>/                One directory per watchlist symbol, e.g. BTC_USDT/
│       ├── brain_data/          That symbol's OWN ExperienceMemory, AccountState,
│       │                        CooldownManager, calibrator, WFV results, guardian
│       │                        state, online-learning state, Bayesian sizer,
│       │                        model registry metadata, shadow validation, drift
│       │                        baseline, adaptive weights, news/cross-asset cache,
│       │                        microstructure cache, execution simulator, health
│       │                        score history, experiment log, daily reports
│       ├── models/               That symbol's own trained MetaModel/HMM/ensemble/
│       │                        MetaLabeler/registry snapshots
│       └── logs/                 That symbol's own explanations.jsonl, signals.jsonl,
│                                 alerts.jsonl (per-symbol audit trail; unified
│                                 WARNING+ logging still goes to the root logs/ below)
│
├── logs/                       Root-level, UNIFIED across every symbol
│   ├── system.log               Every INFO+ log line, every symbol, one file
│   └── errors.log                Every WARNING+ log line — what the Errors tab reads
│
└── exports/                    CSV exports land here (served via /exports/<file>)
```

## Why two different state trees (`brain_data/` + `state/<SYMBOL>/` vs. `logs/`)

- **`brain_data/` (root)** — the three components Stage F1 deliberately
  shares across every symbol: the unified trade database, the unified
  trade journal, and the shared portfolio exposure guardian. This is
  the actual research dataset.
- **`state/<SYMBOL>/`** — everything else the engine persists, which is
  genuinely per-symbol (a trained model, a calibration curve, a drift
  baseline) and would silently corrupt across symbols if shared. See
  `multi_symbol.py`'s module docstring and `CHANGELOG.md` for the full
  reasoning.
- **`logs/` (root)** — Python's own logging handlers are opened once,
  at process start, before any per-symbol directory isolation begins,
  so they remain a single unified, cwd-immune feed for the whole
  scanner for free. This is deliberately NOT per-symbol, since a
  unified error feed is what the Errors tab actually needs.

## Class map — `multi_symbol.py`

| Class | Responsibility |
|---|---|
| `_CandleGate` | Refuses to evaluate a still-forming candle, per symbol |
| `RandomizedScheduler` | Fresh randomized scan order every cycle, with a fairness audit |
| `PortfolioPositionManager` | The one shared portfolio: exposure, risk budget, concurrent slots, aggregate PnL/drawdown |
| `OpportunityRankingEngine` | Ranks a cycle's whole candidate batch, then executes best-first against the live portfolio budget |
| `ResearchDatasetStats` | Real diversity/progress metrics computed from the shared TradeDatabase |
| `SymbolWorker` | Wraps one `QuantexUltimate` instance for one symbol, isolated into its own working directory |
| `MultiSymbolScanner` | Owns everything above; runs the background scan loop; the single point of truth `app.py` talks to |
