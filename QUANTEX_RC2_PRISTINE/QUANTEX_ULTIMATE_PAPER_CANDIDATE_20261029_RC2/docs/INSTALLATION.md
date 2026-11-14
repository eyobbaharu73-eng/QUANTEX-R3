# QUANTEX — Installation

## Supported Python

**Required: Python 3.12.x.** Verified precisely against every pinned package's own published
metadata (not assumed): `numpy==2.5.2` requires `>=3.12`, `xgboost==3.4.1` requires `>=3.12` —
these two are the binding constraint. The other pins (`pandas`, `scikit-learn` need `>=3.11`;
`lightgbm`, `ccxt` need `>=3.10`; `flask` needs `>=3.9`) would tolerate an older Python, but
numpy and xgboost, at these exact versions, will not.

**Only Python 3.12.3 on 64-bit Linux has been tested** (fresh-venv install, full strict validation run, real
application startup — see `VALIDATION_REPORT.md`). Windows has not been tested. Python 3.12.0 (a valid 3.12.x) is expected to work but has not been run.

**If your Python is not 3.12.x, that is the most likely cause of an installation failure.** Run
`py -0p` first (lists installed Pythons). You do NOT need to uninstall Python 3.13: the installers pick 3.12 through the `py` launcher
(`py -3.12`), falling back to `python` only if that is itself 64-bit 3.12. If no 3.12 exists, install 64-bit Python 3.12 and re-run setup.
No alternative pin set is provided or tested.

**Not supported:** Python 3.9 or earlier under any circumstances (nothing here would install).

## System requirements

`check_system.py` runs automatically at the start of `setup_windows.bat` / `setup.ps1` (before the
virtual environment exists, standard library only) and prints what it found.

| Item | Minimum (setup refuses below this) | Recommended |
|---|---|---|
| OS | Windows 10 or 11, 64-bit | Windows 11 |
| Python | 3.12.x, 64-bit | 3.12.x |
| CPU | x86-64 (ARM64 Windows: not verified, setup warns) | 4+ cores |
| RAM | 4 GB installed (a 4 GB PC reports ~3.8-3.9 GB; setup accepts >= 3.5 GB reported) | 8 GB |
| Free disk (project folder) | 3 GB | 5 GB |

Resource use, **measured** on Linux/Python 3.12.3: the virtual environment is about 1.0 GB on disk;
one symbol worker (startup + model training + evaluation, 700 candles) peaked at about 250 MB of
RAM. A watchlist of N symbols runs N workers, so expect roughly N x 250 MB (**estimate**, not
measured for N > 1). The smoke test uses one symbol. **Not measured on Windows.**

## Installation (Windows) — one recommended route

**Recommended: `setup_windows.bat`** (double-click it, or run it from a Command Prompt in the
project folder). It always runs from the project folder, whatever directory you start it from.

```
setup_windows.bat
```

It creates an isolated `.venv\` folder (does **not** touch your system Python), installs the
exact pinned dependency versions, and runs a full diagnostic + smoke test. If anything fails, it
prints the exact failed command and error, and writes the complete log to
`installation_setup_log.txt` — see [If installation fails](#if-installation-fails) below.

**Alternative (equivalent): `setup.ps1`** — the same nine steps with PowerShell-native error
handling, for people who prefer PowerShell. Windows blocks unsigned scripts by default, so run it as:

```
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

Both scripts perform the same steps in the same order, print the same final instructions, and
neither ever installs into your global Python. Pick one; do not mix them on the same `.venv`.

## After installation — use the `.venv` interpreter explicitly (no activation needed)

```
.venv\Scripts\python.exe stage_v_validation.py
.venv\Scripts\python.exe quantex_connectivity_check.py
.venv\Scripts\python.exe app.py          (or double-click run_dashboard.bat)
```

## Manual install (advanced, unsupported by the installers)

Only for non-Windows development. It performs none of the installers' checks (system
requirements, venv interpreter verification, diagnostics):

```
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python verify_installation.py
```

## Why a virtual environment, specifically

The project's previous install script (`install_requirements.bat`) installed directly into
whatever Python was on your system `PATH` — no isolation. If that Python already had different
versions of `numpy`/`pandas`/etc. installed from an unrelated project, installing QUANTEX's
requirements into the *same* environment could produce exactly the kind of unpredictable,
hard-to-diagnose conflict this remediation pass exists to fix. `setup_windows.bat`/`setup.ps1`
now create a dedicated `.venv\` folder so QUANTEX's dependencies never interact with anything
else on your machine.

## Why exact pinned versions, not `>=` ranges

The previous `requirements.txt` used open-ended lower bounds (e.g. `numpy>=1.24.0`) with no
upper bound. This is not reproducible: `pip` resolves to whatever the *newest* compatible
release happens to be on the day you install, which silently changes over time as packages
ship new versions. `requirements.txt` now pins the exact versions verified together this
session — same install, every time, on any machine.

## Dependency reference

| Package | Pinned version | Why it's needed | Where it's used |
|---|---|---|---|
| `flask` | 3.1.3 | Dashboard web server | `app.py` |
| `flask-socketio` | 5.6.1 | Live dashboard updates (WebSocket) | `app.py` |
| `python-socketio` | 5.16.4 | Transitive dependency of `flask-socketio` (pinned explicitly for reproducibility, never imported directly) | — |
| `numpy` | 2.5.2 | Core numerics | `quantex_engine.py`, throughout |
| `pandas` | 3.0.5 | OHLCV dataframes, all feature computation | `quantex_engine.py`, throughout |
| `scikit-learn` | 1.9.0 | `RobustScaler`, `RandomForestClassifier`, `TimeSeriesSplit` | `MetaModel`, `EnsemblePredictionEngine` |
| `xgboost` | 3.4.1 | Primary classifier | `MetaModel` |
| `lightgbm` | 4.7.0 | Secondary/ensemble classifier | `EnsemblePredictionEngine` |
| `joblib` | 1.6.0 | Model persistence (save/load trained artifacts) | `MetaModel`, `FeatureSelector` |
| `ccxt` | 4.5.77 | Exchange OHLCV fetch (public endpoints only) | `DataFetcher`, `historical_data_acquisition.py` |
| `ta` | 0.11.0 | Technical indicators (EMA, RSI, MACD, ADX, etc.) | `FeatureEngine`, `RegimeEngine` |
| `yfinance` | 1.7.0 | Cross-asset context (DXY, SPX, VIX) | Phase D intelligence layer |
| `requests` | 2.34.2 | Microstructure aggTrades fetch | Phase D |
| `psutil` | 7.2.2 | Optional `/api/runtime-health` memory/CPU fields | RS-1 runtime monitoring — degrades gracefully without it |
| `pyarrow` | 25.0.1 (commented out, optional) | Only needed for `--format parquet` in `historical_data_acquisition.py` (CSV is the default and needs nothing extra) | Found missing from the file entirely during this audit — a real gap, now documented |

## Development / validation tools

`setup_windows.bat` and `setup.ps1` install `requirements-dev.txt` (the runtime pins plus `pyflakes`). `stage_v_validation.py --strict`
FAILS if pyflakes is missing instead of silently skipping the lint checks. To add it to an existing venv:

```
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

`ruff` and `pytest` are optional and not used by the authoritative validation.

## Safety defaults on first run

`python app.py` starts the dashboard in a hard-safe configuration by default:
- `dry_run=True`, `testnet=False`, `market_data_mode=public`. The API layer forces these back
  unless `QUANTEX_ALLOW_LIVE_TRADING` is set (and the server refuses to start at all if you set
  that without `QUANTEX_API_TOKEN`). **Do not set either variable for this release.**
- This release is **paper-only at the engine level too**: `ExecutionEngine` and `BrokerAdapter` contain no exchange order, cancel, balance or
  authenticated-client code. `ExecutionEngine(dry_run=False)` raises `PaperOnlyReleaseError`, `dry_run` cannot be changed, and `/api/start`
  forces paper execution and public data even if `QUANTEX_ALLOW_LIVE_TRADING` is set (the variable has no effect in this release).
- Market data is real, public, unauthenticated Kraken OHLCV; execution is 100% simulated.
- Binds to `127.0.0.1` (localhost only) unless you explicitly set `QUANTEX_HOST=0.0.0.0`.
- The scanner does **not** auto-start — you start it explicitly from the dashboard or via
  `POST /api/start`.

## If installation fails

1. Run `python diagnose_installation.py` and save the printed report (it also writes
   `installation_diagnostic_report.txt` automatically).
2. If you used `setup_windows.bat`/`setup.ps1`, also save `installation_setup_log.txt` — it
   contains the complete, unfiltered output of every install step.
3. **Send exactly one file back**: `installation_diagnostic_report.txt`. It contains your
   Python/OS/pip versions, every package's install status (PASS/MISSING/FAILED/OPTIONAL), and
   whether the project's own files import cleanly — with all secret values (API keys, tokens)
   redacted to `SET`/`not set` only, safe to share. If the setup script itself failed before
   reaching that report, send `installation_setup_log.txt` instead.
