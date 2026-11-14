# QUANTEX - Validation Report (QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261029_RC2)

Generated 2026-10-29 19:02 UTC from the real output of the commands below, run on the exact source tree that is packaged (identity check in section 7).
Environment: Python 3.12.3, Linux x86_64 (build sandbox). **Not run on Windows. No exchange host is reachable from the sandbox, so no public market data was received.**
Compared with `QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261028_RC1` (ZIP SHA-256 `6657a4360611234cd3ddf2b06de3f4248f4af359d709873803c13f87ab0d38f7`): harness 46 passed / 0 failed / 0 skipped; 19 scripts / 744 assertions.

## 1. Commands, in the order required by the work order (all run in the fresh venv `venv_rc2 (fresh, installed from requirements-dev.txt)`)
| # | command | result |
|---|---|---|
| 1 | `python tests/test_paper_only_boundary_p0.py`; `test_hostile_exchange_spy.py`; `test_security_fixes.py`; `test_execution_safety_boundary.py` | PASS (97 / 28 / 42 / 37 assertions) |
| 2 | `python tests/test_rc2_execution_simulation.py` | PASS (95 assertions) |
| 3 | `python tests/test_rc2_halt_and_lifecycle.py` | PASS (77 assertions) |
| 4 | accounting / persistence / restart / recovery: `test_paper_accounting.py`, `test_restart_integrity.py`, `test_production_path_restart_integrity.py`, `test_startup_recovery.py`, `test_recovery_fixes.py`, `test_rs1_stabilization.py` | PASS (26 / 22 / 12 / 10 / 29 / 202) |
| 5 | `python -m compileall -q .` and pyflakes (inside the harness) | PASS - 36 Python files, 0 errors |
| 6 | all 21 scripts under `tests/` run directly | **21/21 exit 0**, 918 assertions passed, 0 failed, 0 skipped (table below) |
| 7 | `python stage_v_validation.py --strict` | **PASS**: 48 passed, 0 failed, 0 skipped, 48 total (static 27/27, regression 21/21); PipelineParity PASS |
| 8 | fresh venv, `pip install -r requirements-dev.txt`, `pip check` | PASS (install rc=0, no broken requirements); Python 3.12.3 64-bit |
| 9 | dashboard/API paper-mode checks (Flask test client: hostile `/api/start` payloads incl. the live-trading env opt-in, `/api/halt`, `/api/halt/release`, `/api/stop`, `/api/status`) | PASS (inside tests 1, 3) |
| 10 | public market data (read-only) | **NOT RUN - exchange hosts do not resolve from the sandbox** (`api.kraken.com: 000 Could not resolve host: api.kraken.com; api.binance.com: 000 Could not resolve host: api.binance.com; api.exchange.coinbase.com: 000 Could not resolve host: api.exchange.coinbase.com; www.okx.com: 000 Could not resolve host: www.okx.com; api.bybit.com: 000 Could not resolve host: api.bybit.com`) |

## 2. Individual test scripts (each run directly: `python tests/<script>.py`)
| script | result | assertions passed | failed | skipped |
|---|---|---|---|---|
| test_check_system.py | PASS | 17 | 0 | 0 |
| test_data_acquisition.py | PASS | 33 | 0 | 0 |
| test_execution_safety_boundary.py | PASS | 37 | 0 | 0 |
| test_feature_selection_leak.py | PASS | 34 | 0 | 0 |
| test_historical_dataset_loader.py | PASS | 29 | 0 | 0 |
| test_hostile_exchange_spy.py | PASS | 28 | 0 | 0 |
| test_legacy_cli_boundary.py | PASS | 23 | 0 | 0 |
| test_lookahead_integrity.py | PASS | 23 | 0 | 0 |
| test_model_lifecycle.py | PASS | 32 | 0 | 0 |
| test_paper_accounting.py | PASS | 26 | 0 | 0 |
| test_paper_only_boundary_p0.py | PASS | 97 | 0 | 0 |
| test_production_path_restart_integrity.py | PASS | 12 | 0 | 0 |
| test_public_paper_mode.py | PASS | 5 | 0 | 0 |
| test_rc2_execution_simulation.py | PASS | 95 | 0 | 0 |
| test_rc2_halt_and_lifecycle.py | PASS | 77 | 0 | 0 |
| test_recovery_fixes.py | PASS | 29 | 0 | 0 |
| test_restart_integrity.py | PASS | 22 | 0 | 0 |
| test_rs1_stabilization.py | PASS | 202 | 0 | 0 |
| test_security_fixes.py | PASS | 42 | 0 | 0 |
| test_startup_recovery.py | PASS | 10 | 0 | 0 |
| test_windows_scripts_consistency.py | PASS | 45 | 0 | 0 |
| **total (21 scripts)** | | **918** | **0** | **0** |

New in RC2: `test_rc2_execution_simulation.py`, `test_rc2_halt_and_lifecycle.py`, `tests/_reference_order_protocol.py` (test-only), `tests/fixture_e2e_paper_session.py` (fixture runner, not a test).
Changed (fixtures/expectations updated for deliberate RC2 behaviour; no assertion removed or weakened): `test_paper_only_boundary_p0.py` (stronger: hostile gateway in every slot; empty AST allow-list),
`test_hostile_exchange_spy.py`, `test_security_fixes.py` (retry/idempotency tests now run against the test-only reference model), `test_recovery_fixes.py` (scanner fixture fields),
`test_rs1_stabilization.py` (route-path guard now expects the two intentional halt paths; `_execute` fixtures carry the `atr_pct` column the real feature frame always has).

## 3. Baseline reproduction of every audit finding (same script on RC1 and RC2, in-memory spies only)
`docs/evidence/repro_audit_findings.py`; output saved in `docs/evidence/audit_findings_RC1_vs_RC2.txt`.
```
RC1:
F-01 | REPRODUCED: hostile subclass accepted; spy saw ['create_market_order']; result.is_dry_run=True
F-02 | delayed entry (observed 50400): fill=50080.0  -> IGNORES the observed price (fill stays near the signal price 50000)
F-03 | FILLED at ideal price 50000.0 with zero simulated slippage (fail-OPEN)
F-04 | slippage applied = 0.1600%  (correct ATR/close model: 0.0200% ; old atr_ratio*0.01 model: 0.1600%)
F-05 | status=error; worker A shutdowns=0; backups=0; events=['worker_starting', 'worker_started', 'worker_starting', 'scanner_error']
F-06 | after ExecutionEngine.emergency_kill(): strategy fill ACCEPTED (not blocked); BrokerAdapter paper fill ACCEPTED (not blocked)

RC2:
F-01 | NOT REPRODUCIBLE: no submitter/gateway exists in the runtime (module 'quantex_engine' has no attribute 'SimulatedOrderGateway')
F-02 | delayed entry (observed 50400): fill=50410.08  -> uses the observed price
F-03 | no fill, no position (fail-closed); rejection=simulation
F-04 | slippage applied = 0.0200%  (correct ATR/close model: 0.0200% ; old atr_ratio*0.01 model: 0.1600%)
F-05 | status=error; worker A shutdowns=1; backups=1; events=['worker_starting', 'worker_started', 'worker_starting', 'scanner_error', 'scanner_cleanup_complete']
F-06 | after ExecutionEngine.emergency_kill(): strategy fill refused; BrokerAdapter paper fill refused
```

## 4. Stability
The two timing-sensitive suites (`test_rc2_halt_and_lifecycle.py`, `test_rc2_execution_simulation.py`) were each run 4 times consecutively with identical results (77 and 89 assertions at that time, 0 failures).

## 5. NOT RUN / not covered
- **Windows**: `setup_windows.bat`, `setup.ps1` under Windows PowerShell 5.1, `run_dashboard.bat`, `py -3.12` selection, browser rendering. (RC2 did not change any script; RC1's static checks still pass; `setup.ps1` parsed by PowerShell 7.4.6 on Linux in `test_windows_scripts_consistency.py`.)
- **Public market data / real candles / a strategy-generated paper trade**: not possible here (DNS failure for Kraken, Binance, Coinbase, OKX, Bybit). See `END_TO_END_EVIDENCE_REPORT.md`.
- Multi-hour stability; profitability (never claimed).
- Transitive dependencies are not pinned by `requirements.txt` (P3 reproducibility risk). Clean-venv versions are listed in `docs/evidence/pip_freeze_rc2_clean_venv.txt`.
- A Python thread blocked in a network call or model training cannot be interrupted by `stop()`; RC2 reports `stopping` truthfully and completes cleanup when the call returns (tested), but cannot shorten that call.

## 5b. What the evidence does NOT show
No test here proves profitability, a market edge, or that QUANTEX works against live exchange data. They prove the safety boundary, the simulation contract, accounting mechanics and the lifecycle.

## 6. Safety summary
See `PAPER_ONLY_SAFETY_REPORT.md` (routes inspected, hostile-object results, security-boundary statement).

## 7. Source identity
Every `.py`, `.bat`, `.ps1` and requirements file in this archive has the same SHA-256 as in the tree on which the regression and harness ran (checked by script before packaging and again after extracting the final ZIP). Only documentation files differ.
