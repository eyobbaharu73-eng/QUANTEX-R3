# QUANTEX RC3 Known Limitations & Residual Risks

**Release Candidate:** `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261112_RC3`

In strict adherence to forensic reporting standards, this document lists every verified limitation, environment boundary, and unresolved research constraint remaining in RC3.

---

## 1. Preserved Forensic Script Observations (Unmodified Probes)
- **`repro_engine.py` QX-04 Synthetic Literal:** Lines 53–57 of the preserved `repro_engine.py` script execute `units_zero = 0.0; clamped = max(units_zero, 0.000001)` directly inside the test script rather than invoking `QuantexUltimate._execute()`. As a result, unmodified `repro_engine.py` reports exit code `1` specifically on that synthetic local expression, while `QX-03` and `QX-05` pass inside the same script and genuine `QuantexUltimate._execute()` zero/NaN size rejection is verified in `tests/test_rc3_repairs.py`.
- **`stage_v_validation.py` Static `pyflakes` Findings on Immutable Forensic Probes:** All RC3 production modules (`app.py`, `quantex_engine.py`, `multi_symbol.py`, installers) and all 22 regression test scripts pass `pyflakes` cleanly with zero non-cosmetic warnings. However, `stage_v_validation.py` checks every root `.py` file and flags 3 unused local variables inside two unmodified forensic scripts (`repro_nan_gates.py` lines 28 & 33: `initial_equity`, `e`; `soak.py` line 40: `feat`), causing `stage_v_validation.py` to report `overall_status = FAIL` on those 2 static probe files even when 100% of regression suites and `PipelineParityValidator` pass. Per non-modification rules, those forensic scripts were preserved verbatim.

---

## 2. Environment & Platform Boundaries
- **Linux Sandbox vs Windows Production Target:** Full validation ran on 64-bit Linux with **Python 3.10.12** (`ccxt==4.5.92`, `Flask==3.1.3`, `numpy==2.2.6`, `pandas==2.3.3`, `scikit-learn==1.7.2`, `xgboost==3.2.0`, `ta==0.11.0`, `joblib==1.6.0`, `psutil==7.2.2`, `requests==2.34.2`, `tzdata==2026.6`).
- **Windows Installers Untested on Windows OS:** `setup_windows.bat`, `setup.ps1`, and Windows `.bat` runners are validated structurally via `tests/test_windows_scripts_consistency.py`, but have **not** been executed on a physical Windows 10/11 host.
- **Python 3.12 Pins in `requirements.txt`:** `requirements.txt` intentionally retains `numpy==2.5.2` and `xgboost==3.4.1` matching Python 3.12.x for the Windows installer contract. On Python 3.10 Linux, compatible runtime packages were installed separately and documented in `docs/evidence/pip_freeze_rc3_runtime.txt`.
- **Optional Dependencies (`yfinance`, `lightgbm`):** Neither `yfinance` nor `lightgbm` is installed in the Linux sandbox runtime; `CrossAssetIntelligence` and secondary ensemble components degrade cleanly without crashing.

---

## 3. Market Data, Concurrency & Research Scope Limits
- **Blocked Blocking-Call Thread Interruption:** Python background threads executing blocking HTTP `ccxt` requests or synchronous `xgboost`/`sklearn` training fits cannot be forcibly killed mid-call. Calling `/api/stop` signals `_stop_flag` + `SHUTDOWN_EVENT` and transitions accurately to `"stopping"` (HTTP 202) until the blocking operation returns.
- **Exchange Trade-Flow Availability (`MicrostructureEngineV2`):** Under Kraken public feeds where `fetchTrades` directional buy/sell tagging may differ from Binance `aggTrades`, `MicrostructureEngineV2` refuses to splice Binance trade flow onto Kraken OHLCV data and surfaces an explicit `ACTIVE:<exchange>` or `DISABLED_PROXY:<reason>` status.
- **Per-Process Halt State Persistence Boundary:** `PAPER_HALT` prevents new simulated fills within the running process and logs every halt transition atomically to `logs/execution_halt.jsonl`. A clean OS process restart begins un-halted unless a persistent corrupted state file triggers `CORRUPTED_ACCOUNT_STATE` halt on startup.
- **Multi-Candle Strategy & Profitability Disclaimer:** RC3 resolves engineering, accounting, safety, timing, and fail-closed defects. **No profitability claim or 60–65% win-rate claim is made.** Establishing statistical trading edge requires prolonged out-of-sample BTC/USDT paper trials across diverse volatility regimes after all engineering gates pass.
