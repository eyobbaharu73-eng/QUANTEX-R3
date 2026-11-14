# DEPLOYMENT GUIDE — post-Stage V baseline

This package is the new official baseline. Nothing here requires
rebuilding in a future session — every file needed to run, validate, or
continue developing QUANTEX is included.

## 1. First-time setup (Windows)

```
install_requirements.bat  # installs dependencies, verifies via setup_check.py
run_dashboard.bat     # starts the dashboard at http://localhost:5000
```

Same on macOS/Linux (development):
```
pip install -r requirements.txt --break-system-packages
python3 setup_check.py
python3 app.py
```

## 2. Verify Stage V is intact before trusting anything

```
python3 stage_v_validation.py
```

Expect `OVERALL: PASS` with every check passing. The exact total grows
release over release as tests are added (the exact figure for a release is in its `VALIDATION_REPORT.md` and `RELEASE_MANIFEST.txt`); if the
number differs from what a specific document claims, trust this
command's own output over any document's stated count. This re-runs
every regression test and the pipeline-parity object-identity checks
fresh — it does not trust cached results. Run this:
- after pulling/copying this package into a new environment
- after any future code change to `quantex_engine.py`
- before starting any new extended paper-trading collection run

If it fails, treat every downstream number (win rate, Sharpe,
readiness verdict) as untrusted until it passes again.

## 3. Start paper trading (Stage F1 multi-symbol scanner)

Open the dashboard's **Control** tab, choose your watchlist/timeframe/
risk settings, click **Start scanner**. See the original
`README.md`/`INSTALL.md` (included) for the full walkthrough — Stage V
did not change this workflow, only the correctness of the numbers it
produces.

**New in Stage V, worth knowing before you start:**
- `/api/analytics` now includes a `data_lineage` block — check
  `possibly_truncated` if you're running a long, multi-month collection.
- `/api/readiness` now gates on statistical *power*, not just trade
  count and win rate — expect it to require more evidence than it used
  to before returning READY_FOR_TESTNET, especially for modest edges.
- `cfg["simulate_entry_delay"]` (default `False`) can be enabled for a
  more realistic (but slower) slippage model — see
  `STAGE_V_ENGINEERING_REPORT.md` Finding #7 before turning it on.

## 4. Continuous validation going forward

`stage_v_validation.py` is a standing tool, not a one-off script.
Recommended: run it as part of any future change before merging/
deploying. It is intentionally dependency-light (stdlib + packages
already required by `quantex_engine.py`) so it can run anywhere this
project runs.

```
python3 stage_v_validation.py --quick     # faster, smaller synthetic dataset
python3 stage_v_validation.py             # full-size pipeline parity checks
```

Outputs `STAGE_V_VALIDATION_REPORT.json` (machine-readable) and
`STAGE_V_VALIDATION_REPORT.md` (human-readable) every run, timestamped,
so "did it pass" has a durable, reproducible answer.

## 5. What NOT to do next

Per `STAGE_V_ENGINEERING_REPORT.md` and the project's own consistent
philosophy across every phase: **do not start Stage F2** (dynamic
timeframe switching) or any new prediction model/indicator. The correct
next action is running the now-validated Stage F1 scanner and collecting
real evidence — Stage V exists so that evidence can finally be trusted
once it's collected.

## 6. File manifest (what's in this package and why)

See `PROJECT_STRUCTURE.md` for the full annotated tree. Summary:

| File/dir | Role |
|---|---|
| `quantex_engine.py` | The engine — Phase A-E+, with all 10 Stage V fixes applied in place |
| `multi_symbol.py` | Stage F1 multi-symbol orchestration (unchanged by Stage V) |
| `app.py` | Flask+SocketIO dashboard server (unchanged by Stage V) |
| `stage_v_validation.py` | Standing validation harness — run this anytime |
| `tests/test_finding*.py` | One regression-test file per Stage V finding |
| `templates/`, `static/` | Dashboard UI (unchanged by Stage V) |
| `STAGE_V_ENGINEERING_REPORT.md` | Full findings detail |
| `RISK_REGISTER.md` | Every tracked risk, open and closed |
| `DECISION_LOG.md` | Why each non-obvious call was made |
| `KNOWN_BUGS.md` | What's still open, and why |
| `STAGE_V_VALIDATION_REPORT.{md,json}` | Last real validation run's output |
| `README.md`, `INSTALL.md`, `CHANGELOG.md`, `PROJECT_STRUCTURE.md`, `VALIDATION_REPORT.md` | Carried forward from Stage F1, still accurate |
| `install_requirements.bat`, `run_dashboard.bat`, `setup_check.py`, `requirements.txt` | Filenames corrected Aug 2026 — see HISTORICAL note in docs/VALIDATION_REPORT_STAGE_F1.md |
