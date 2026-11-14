# QUANTEX Ultimate - Release Notes (QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261029_RC2)

**STATUS: READY FOR WINDOWS SMOKE TEST.** Not Windows-verified. No real-market data run. No strategy-generated paper trade observed. No profitability claim.
Built on `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261028_RC1` (ZIP SHA-256 `6657a4360611234cd3ddf2b06de3f4248f4af359d709873803c13f87ab0d38f7`, unchanged) after its independent audit.

**REAL PUBLIC MARKET DATA + 100% SIMULATED PAPER EXECUTION.**
The runtime contains **no exchange order, cancel, balance, reconcile or authenticated-client code at all** (RC2 removed even the isolated retry helper; verified by an AST scan of every runtime module).
`ExecutionEngine(dry_run=False)` raises `PaperOnlyReleaseError`; `dry_run` is read-only; the former live helpers refuse; `BrokerAdapter` fills only in `paper`; `/api/start` always forces paper execution and public data even with `QUANTEX_ALLOW_LIVE_TRADING` set.
Boundary statement: this protects the production application and its supported interfaces; it cannot protect against code deliberately run by someone who controls the Python process. See `PAPER_ONLY_SAFETY_REPORT.md`.

**What RC2 changed** (details `CHANGELOG_RC2.md`, status table `RC2_AUDIT_FINDINGS_TABLE.md`): removal of the gateway/submitter (F-01); entry-delay fills use a real post-delay price observation (F-02); simulator failures fail closed (F-03); correct ATR/price units in the slippage model (F-04); scanner failure cleanup and truthful status (F-05); ONE shared kill switch for all simulated fills with API `POST /api/halt` and audited `POST /api/halt/release` (F-06); cold-start position sizing no longer ~zero (F-07).
**Evidence:** `VALIDATION_REPORT.md`, `END_TO_END_EVIDENCE_REPORT.md`. Research plan: `docs/QUANTEX_QUANT_RESEARCH_ROADMAP.md`.

## Requirements
- **64-bit Python 3.12.x** (3.12.0 is fine). You may keep Python 3.13 installed: the installers find 3.12 through the `py` launcher instead of trusting whichever `python` is first on PATH.
- No paid service, no LLM API, no exchange credentials. **Do NOT set** `QUANTEX_ALLOW_LIVE_TRADING` or `QUANTEX_API_TOKEN`.
- Windows 10/11 64-bit, x86-64 CPU, 4 GB RAM (8 GB recommended), 3 GB free disk (`check_system.py` verifies).

## Verify the download (optional)
```
certutil -hashfile QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261029_RC2.zip SHA256
```
must equal the value in the `.sha256` file shipped next to the ZIP. `RELEASE_MANIFEST.txt` lists the SHA-256 of every file inside.

## Commands (Windows, from the extracted folder)
```
py -0p                                                          (lists installed Pythons; a 3.12 entry must appear)
setup_windows.bat                                               (finds Python 3.12, creates .venv, installs requirements-dev.txt)
.venv\Scripts\python.exe stage_v_validation.py --strict          (expect: 48 passed, 0 failed, 0 skipped)
.venv\Scripts\python.exe quantex_connectivity_check.py           (public, read-only)
.venv\Scripts\python.exe app.py                                  (dashboard)
```
**Recommended installer: `setup_windows.bat`.** `setup.ps1` is an equivalent alternative (same nine steps); run it with
`powershell -ExecutionPolicy Bypass -File .\setup.ps1`. `run_dashboard.bat` runs `app.py` with the project `.venv`
(`run_engine.bat` / `run_paper_trade.bat` just call it); it does NOT start the scanner - you click Start in the dashboard.
`install_requirements.bat` is retired and only redirects to `setup_windows.bat`.
`--strict` makes the harness FAIL (not skip) if a tool such as pyflakes is missing. The check count grows as tests are added; trust the command's own output.

## Smoke-test procedure (short, bounded)
1. Run the commands above. The connectivity check should end `CONNECTIVITY RESULT: PASS`; if `PARTIAL`/`FAIL`, stop and send the exact output.
2. Open http://127.0.0.1:5000
3. Control tab: deselect every symbol except **BTC/USDT**, set Timeframe **5m**, leave Dry-run on, click Start.
4. Let about 3-6 completed 5m candles pass (15-30 minutes). **HOLD is completely acceptable. Do not force or wait for a trade.**
5. Click Stop and confirm the status reaches `stopped`, then Ctrl+C the terminal. Restart `app.py`, Start again, and confirm paper state (trades/equity) is retained.
6. Send back verbatim: data source, `market_data_mode`, `execution_backend`, `dry_run`, `testnet`, worker status, cycles, signals/HOLDs, paper trades, equity, every ERROR/WARNING line.

## Known limitations (evidence-backed)
- Exchange reachability was **not** verified in the build sandbox (DNS for exchange hosts fails). The smoke test is the first real-data test.
- Not tested on Windows; scripts were checked statically and `setup.ps1` was parsed by PowerShell 7 on Linux only.
- `python quantex_engine.py` (legacy CLI) refuses to run the old live loop; use `app.py`.
- The kill switch has an API (`/api/halt`) but no dashboard button; open paper positions are never closed by a halt.
- A scanner thread blocked in a network call or model training cannot be interrupted: Stop shows `stopping` until it returns, then finishes cleanup by itself.
- `QUANTEX_REAL_MARKET_DATA_PAPER_REPORT.md` (inherited) is **not** evidence for this candidate: it describes a Python 3.13.11 run, which this release does not support, and its claims were not reproduced here.
- Transitive dependencies are not pinned (reproducibility risk, P3).
- Paper P&L includes fees (0.1% per side) and conservative exits. A session that only produces HOLD proves the pipeline runs, not that the strategy works.
