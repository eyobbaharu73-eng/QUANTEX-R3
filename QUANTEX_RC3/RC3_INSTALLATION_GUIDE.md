# QUANTEX RC3 Installation & Verification Guide

**Release Candidate:** `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261112_RC3`  
**Operating Mode:** Strictly Paper-Only Research System (Public Kraken Market Data + Local Simulated Execution)  
**Initial Validation Market:** `BTC/USDT` (`5m` baseline timeframe)

---

## 1. Windows Installation (Recommended Target)

### Prerequisites
- **OS:** Windows 10 or Windows 11 (64-bit)
- **Python:** 64-bit **Python 3.12.x** (`py -3.12` on PATH; required by `requirements.txt` pins `numpy==2.5.2` and `xgboost==3.4.1`)
- **Disk / RAM:** Minimum 4 GB RAM (8 GB recommended) and 3 GB free disk space

### Setup Steps
1. Extract `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261112_RC3.zip` into a short local path (e.g. `C:\QUANTEX_RC3\`).
2. Double-click **`setup_windows.bat`** (or run in PowerShell: `powershell -ExecutionPolicy Bypass -File .\setup.ps1`).
   - Runs `check_system.py` hardware/Python validation.
   - Creates an isolated `.venv\` virtual environment (never mutating global system Python).
   - Installs exact pinned packages from `requirements.txt` and `requirements-dev.txt`.
   - Executes diagnostics and installation checks (`installation_setup_log.txt`).

### Launching & Verifying (Windows)
Always invoke the isolated `.venv` Python executable directly:
```bat
.venv\Scripts\python.exe verify_installation.py
.venv\Scripts\python.exe quantex_connectivity_check.py
.venv\Scripts\python.exe stage_v_validation.py
.venv\Scripts\python.exe app.py
```
Then open **`http://127.0.0.1:5000`** in your browser. The scanner does **not** start automatically on boot; start a supervised `BTC/USDT` `5m` paper session manually from the dashboard or `POST /api/start`.

---

## 2. Linux Manual Installation (Verified Test Runtime)

On Linux 64-bit environments (verified on Python **3.10.12** and compatible with **3.12.x**):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
# On Python 3.12 use requirements.txt; on Python 3.10.12 use docs/evidence/pip_freeze_rc3_runtime.txt (excluding nvidia-nccl-cu12 if CPU-only)
python -m pip install -r docs/evidence/pip_freeze_rc3_runtime.txt
```

Run verification:
```bash
python quantex_connectivity_check.py
python tests/test_rc3_repairs.py
python stage_v_validation.py
```

---

## 3. Default Paper-Only Safety Posture
- Bound strictly to `127.0.0.1:5000` unless `QUANTEX_HOST` is explicitly overridden.
- `dry_run=True`, `testnet=False`, `execution_backend="paper"`, and `market_data_mode="public"` are enforced at engine and API layers (`ExecutionEngine(dry_run=False)` raises `PaperOnlyReleaseError`).
- `QUANTEX_ALLOW_LIVE_TRADING` has **no effect** in this paper-only release.
- Never enter exchange API keys or secrets; all public OHLCV checks and BTC/USDT paper scans operate strictly unauthenticated.
