# Stage V Validation Report

Generated: 2026-11-14T03:27:23.418192

**Overall status: FAIL**  
71/73 applicable checks passed (0 skipped — tool/dependency not installed in this environment, not counted as pass or fail). Pipeline parity validator: PASS.

## static

- ✅ **ast.parse: app.py**
- ✅ **ast.parse: check_system.py**
- ✅ **ast.parse: diagnose_installation.py**
- ✅ **ast.parse: historical_data_acquisition.py**
- ✅ **ast.parse: historical_dataset_loader.py**
- ✅ **ast.parse: multi_symbol.py**
- ✅ **ast.parse: probe_concurrency.py**
- ✅ **ast.parse: probe_failopen.py**
- ✅ **ast.parse: probe_leak.py**
- ✅ **ast.parse: probe_secret.py**
- ✅ **ast.parse: probe_timing2.py**
- ✅ **ast.parse: probe_timing3.py**
- ✅ **ast.parse: probe_window.py**
- ✅ **ast.parse: quantex_connectivity_check.py**
- ✅ **ast.parse: quantex_engine.py**
- ✅ **ast.parse: repro_accounting.py**
- ✅ **ast.parse: repro_api.py**
- ✅ **ast.parse: repro_engine.py**
- ✅ **ast.parse: repro_nan_gates.py**
- ✅ **ast.parse: runtime_validation.py**
- ✅ **ast.parse: setup_check.py**
- ✅ **ast.parse: soak.py**
- ✅ **ast.parse: verify_install.py**
- ✅ **ast.parse: verify_installation.py**
- ✅ **pyflakes: app.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: check_system.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: diagnose_installation.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: historical_data_acquisition.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: historical_dataset_loader.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: multi_symbol.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: probe_concurrency.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: probe_failopen.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: probe_leak.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: probe_secret.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: probe_timing2.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: probe_timing3.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: probe_window.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: quantex_connectivity_check.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: quantex_engine.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: repro_accounting.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: repro_api.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: repro_engine.py** — clean (cosmetic-only findings filtered)
- ❌ **pyflakes: repro_nan_gates.py** — 2 non-cosmetic finding(s)
  ```
  /app/applet/QUANTEX_RC3/repro_nan_gates.py:28:9: local variable 'initial_equity' is assigned to but never used
/app/applet/QUANTEX_RC3/repro_nan_gates.py:33:9: local variable 'e' is assigned to but never used
  ```
- ✅ **pyflakes: runtime_validation.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: setup_check.py** — clean (cosmetic-only findings filtered)
- ❌ **pyflakes: soak.py** — 1 non-cosmetic finding(s)
  ```
  /app/applet/QUANTEX_RC3/soak.py:40:9: local variable 'feat' is assigned to but never used
  ```
- ✅ **pyflakes: verify_install.py** — clean (cosmetic-only findings filtered)
- ✅ **pyflakes: verify_installation.py** — clean (cosmetic-only findings filtered)
- ✅ **import: quantex_engine**
- ✅ **import: multi_symbol**
- ✅ **import: app**

## regression

- ✅ **test_check_system.py**
- ✅ **test_data_acquisition.py**
- ✅ **test_execution_safety_boundary.py**
- ✅ **test_feature_selection_leak.py**
- ✅ **test_historical_dataset_loader.py**
- ✅ **test_hostile_exchange_spy.py**
- ✅ **test_legacy_cli_boundary.py**
- ✅ **test_lookahead_integrity.py**
- ✅ **test_model_lifecycle.py**
- ✅ **test_paper_accounting.py**
- ✅ **test_paper_only_boundary_p0.py**
- ✅ **test_production_path_restart_integrity.py**
- ✅ **test_public_paper_mode.py**
- ✅ **test_rc2_execution_simulation.py**
- ✅ **test_rc2_halt_and_lifecycle.py**
- ✅ **test_rc3_repairs.py**
- ✅ **test_recovery_fixes.py**
- ✅ **test_restart_integrity.py**
- ✅ **test_rs1_stabilization.py**
- ✅ **test_security_fixes.py**
- ✅ **test_startup_recovery.py**
- ✅ **test_windows_scripts_consistency.py**

