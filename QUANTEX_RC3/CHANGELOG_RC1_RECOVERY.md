> **Superseded in part by RC2** (`CHANGELOG_RC2.md`): item 1's `IdempotentOrderSubmitter`/`SimulatedOrderGateway` no longer exist in the runtime.

# RC1 recovery changelog (QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261028_RC1)

Baseline: `QUANTEX_ULTIMATE_PAPER_RELEASE_20261012` (frozen; ZIP SHA-256 `12c1696f7ec8ab0b47514af02940de3a0bc0d4cb704068afd2c38fe26cfe212d`). Full diff: `docs/RC1_CHANGES.diff`.

| # | sev | finding (evidence) | fix | regression test |
|---|---|---|---|---|
| 1 | P0 | `_place_live()` called an attached exchange's `create_market_order` under `dry_run=True` and returned `is_dry_run=False`; `place_bracket`/`emergency_kill`/`_init_exchange`/`BrokerAdapter._testnet_fill` also reached exchange methods when the flag or an attribute was altered (all reproduced with in-memory spies) | `ExecutionEngine`/`BrokerAdapter` contain no exchange order/cancel/balance/client code; helpers refuse; `dry_run` read-only; `set_mode` paper-only; app pins paper even with the env opt-in; retry/idempotency moved to `IdempotentOrderSubmitter` (simulated gateways only) | `test_paper_only_boundary_p0.py` (+`test_hostile_exchange_spy.py`, `test_security_fixes.py`) |
| 2 | P1 | installers trusted the `python` first on PATH (3.13.6 fails); `setup_check.py` accepted >=3.10 | installers select 64-bit 3.12 via `py -3.12`; `setup_check.py` demands 3.12 64-bit; batch `:FAIL` printed messages containing `>=` as redirections - now printed via delayed expansion; scripts normalized to ASCII + CRLF | `test_windows_scripts_consistency.py`, `test_recovery_fixes.py` |
| 3 | P2 | pyflakes undeclared, so lint silently skipped | `requirements-dev.txt`; installers install it; `stage_v_validation.py --strict` fails on skips | `test_recovery_fixes.py` |
| 4 | P2 | `process_candle()` used `_get_data()` (forming candle) | uses `_get_closed_data()` | `test_recovery_fixes.py` |
| 5 | P2 | registry `n_features` = `len(FEATURE_COLS)` (46) not fitted (34 in the review run) | records `len(model.fitted_features)` and `n_candidate_features` | `test_recovery_fixes.py` |
| 6 | P1/P2 | stop during a blocked fetch back-off stayed `stopping` for 30 s+ and, after a timed-out `stop()`, backup + worker shutdown never ran | interruptible back-off (`SHUTDOWN_EVENT`); shutdown finalized exactly once by whichever of `stop()`/scanner thread finishes last | `test_recovery_fixes.py`, real app start/stop |
| 7 | P2 | `tests/test_public_paper_mode.py` failed when run directly | `sys.path` setup | `test_recovery_fixes.py` |
| 8 | P2 | inherited Kraken/Python-3.13 report contradicted release notes | banner marking it unverified/superseded; release notes corrected | n/a (documentation) |

Behaviour intentionally unchanged: per-attempt fetch retry delay, strategy, features, models, accounting, dashboard.
