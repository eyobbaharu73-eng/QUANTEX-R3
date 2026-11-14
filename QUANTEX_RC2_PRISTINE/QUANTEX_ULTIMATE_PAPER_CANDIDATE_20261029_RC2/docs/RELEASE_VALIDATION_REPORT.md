# QUANTEX — Release Validation Report: Installation & Reproducibility Remediation

## 1. Original installation failure analysis

Reported: the last two ZIP releases failed during Python dependency/requirements setup on a
Windows PC, with no clear, actionable error message. This could **not be reproduced** in this
environment (Linux, Python 3.12.3 — the only interpreter available; no Windows machine
accessible). Stated plainly rather than glossed over, per the standing rule against claiming a
test ran when it didn't.

## 2. Root cause

**Not confirmed with certainty — no direct reproduction was possible.** The strongest,
evidence-backed candidate: `numpy==2.5.2` and `xgboost==3.4.1` (what the previous unbounded
`requirements.txt` would resolve to) both require Python **>=3.12** specifically — verified
directly against each package's published PyPI metadata, not assumed. If your Windows Python is
3.9–3.11 (common, plausible), pip's resolver would have needed to reconcile several
independently-resolved package versions simultaneously, which typically produces exactly the
kind of long, hard-to-parse `ResolutionImpossible` output that matches "no clear, actionable
error message" far better than a single missing compiler would.

Two other plausible hypotheses were investigated and **disproven with primary evidence**:
`coincurve` (via `ccxt`) has prebuilt Windows wheels across Python 3.9–3.13 — not the cause.
`nvidia-nccl-cu13` (via `xgboost`) is correctly platform-gated (`platform_system == "Linux"`,
confirmed by downloading and inspecting the actual Windows wheel's `METADATA` file directly) —
never even attempted on Windows, not the cause.

A separate, independent, architecture-level weakness was also found by reading the *existing*
`install_requirements.bat`: it installs directly into the system Python with **no virtual
environment at all** — a real, structural risk of silent conflict with any other Python project
on the same machine, regardless of which specific package triggered your failure.

Full investigation detail: `docs/INSTALLATION_DIAGNOSTIC_REPORT.md`.

## 3. Exact dependency changes

`requirements.txt`: every entry changed from an open-ended `>=` lower bound to an exact pinned
version (14 packages), verified together in a genuinely clean virtual environment this session.
Added `pyarrow` (commented, optional) — found genuinely missing from the file despite being
imported in `historical_data_acquisition.py` (correctly `try/except`-guarded, so this was a
documentation gap, not a functional one). Full package-by-package rationale in
`docs/INSTALLATION.md`'s dependency reference table.

## 4. Supported Python version

**Python 3.12.x, required.** Not a range — the exact pins above have a hard floor at 3.12
(numpy, xgboost). This is stated precisely in `docs/INSTALLATION.md`, and `setup_windows.bat`/
`setup.ps1` both check for exactly this before attempting any install step, so a mismatched
Python produces an immediate, clear, actionable message rather than a confusing failure three
steps later.

## 5. Environment tested

Linux (Ubuntu 24.04-based sandbox), Python 3.12.3, pip 26.2.1 (upgraded from 24.0 inside a
genuinely clean `venv`, not the pre-existing system environment). No Windows environment was
available — stated plainly.

## 6. Installation command

```
setup_windows.bat
```
(or `setup.ps1` for PowerShell; or the manual `python -m venv .venv && ... && pip install -r requirements.txt` sequence in `docs/INSTALLATION.md`)

## 7. Installation result

**PASS** (in the clean Linux venv tested — genuinely clean, dependencies installed with zero
errors, verified from scratch this session, not carried over from earlier work).

## 8. Import verification result

**PASS — 16/16 required checks**, via the new `verify_installation.py`, categorized exactly as
specified (CORE/WEB/EXCHANGE/DATA/ML/TEST), with EXCHANGE/ML/TEST correctly treated as optional
per the engine's own existing `CCXT_OK`/`XGB_OK`/`SKLEARN_OK` degraded-mode design — this
script mirrors that distinction rather than inventing a stricter one.

## 9. Application startup result

**PASS — genuinely tested, not just imported.** `python app.py` was actually launched as a real
process; confirmed via live HTTP requests: `GET /` → 200, `GET /api/config` → correct JSON,
`"started": false` confirming the scanner does not auto-start. Startup log confirms the exact
safe-defaults message (`dry_run`/`testnet` cannot be left by an unauthenticated request; the
server refuses to start at all if live trading is enabled without an API token) — the paper/demo
safety posture required by this phase is intact and was observed directly, not assumed from
reading the code.

## 10. Full test result

| Suite | Result |
|---|---|
| `tests/test_rs1_stabilization.py` | 202/202 |
| `tests/test_security_fixes.py` | 41/41 |
| `tests/test_data_acquisition.py` | 13 functions / 33 checks (was 12/29 — +1 function, +4 checks: the new F-11 regression test) |
| `tests/test_feature_selection_leak.py` | 34/34 (was 26 — +8 checks: the 3 new adversarial holdout-mutation tests) |
| `tests/test_historical_dataset_loader.py` | 29/29 |
| `stage_v_validation.py` | 19/19 applicable, 11 correctly skipped (pyflakes/ruff are dev-only tools, absent by design from a clean runtime venv — not a failure) |
| `verify_installation.py` (new) | 16/16 required |

**Total runtime-suite checks: 202+41+33+34+29 = 339**, all genuinely passing in the clean venv,
independently re-verified in a second, separately-built venv immediately before writing this
report. The count changed from the previously-reported 327 — explained precisely: +4 from the
new F-11 regression test, +8 from the 3 new adversarial leakage tests (327 + 12 = 339). No test
was weakened, skipped, or removed to preserve a number.

## 11. F-11 result

**FIXED.** Reproduced precisely first (realistic non-round OHLCV/volume precision — confirmed a
genuine checksum mismatch, `7.275957614183426e-12` drift, from two different serialization paths:
`_sha256_of_df()` used `float_format="%.10f"` while `_write()` used `to_csv()`'s different
default format). Fixed by making `_write()` use the exact same canonical serialization —
one representation for hashing, writing, and verification, not two. New regression test
(`test_f11_checksum_survives_real_write_and_reload`) performs a genuine disk write-and-reload
round trip with realistic precision (sub-cent price noise, 8-decimal volume) — the *existing*
checksum test never actually touched disk, so it never exercised the bug. Verified end-to-end
against the real acquisition-script write path feeding the real loader's read/verify path, not
just in isolation.

## 12. Feature-selection leakage result

**Reconfirmed FIXED** (fixed in an earlier session of this engagement, independently
re-verified here, not re-applied): `HOLDOUT_FRAC = 0.15` present at both `MetaModel.train()` and
`.update()`; the pre-holdout boundary is computed before `FeatureSelector` ever sees the data.
Not re-done from scratch — genuinely already fixed, confirmed rather than assumed.

## 13. Adversarial leakage test result

**PASS — 3 new tests, all passing, and by design would have failed against the
pre-remediation implementation.** Holdout data deliberately mutated (wildly different values,
different price regime) while training data stays byte-identical. Confirmed unaffected:
`feat_selector.selected` (identical feature list), `scaler.center_`/`scaler.scale_` (identical
RobustScaler parameters), and every individual feature's IC score (bit-for-bit identical, <1e-9
tolerance). The test log itself is good corroborating evidence: holdout accuracy swung from
90.8% to 47.9% between the two runs (expected — different holdout), while fold-CV accuracy and
every training-derived figure stayed exactly the same.

## 14. Security result

**PASS.** Secrets scan (API-key/secret-pattern grep across all `.py` files): clean. All three
prior safety mechanisms reconfirmed present and unmodified: `QUANTEX_ALLOW_LIVE_TRADING`'s
hard-coupling to `QUANTEX_API_TOKEN`, the MTF forming-candle gate, the train/holdout embargo.
`diagnose_installation.py` redacts every known secret-bearing environment variable to
`SET`/`not set` only — verified by reading its own source, not just its docstring claim.

## 15. Fresh ZIP extraction result

See the accompanying tool output — a completely fresh extraction into an independent directory,
followed by a full compile check and the complete regression battery, all re-run from that
isolated copy, not the working directory used to build it.

## 16. Remaining limitations

- **Windows itself was never tested** — no Windows machine was available in this environment.
  Everything Windows-specific (the `.bat`/`.ps1` scripts' actual execution, path handling,
  antivirus/proxy interference) was written carefully and reviewed, not run.
- Only Python 3.12.3 could be tested; 3.10/3.11 compatibility for this exact pinned set is
  unverified (and, per the root-cause analysis above, likely actually incompatible with these
  specific pins — a different pin set would be needed for those versions).
- The original failure's exact error text was never reproduced, so root cause 2 remains the
  strongest lead, not a certainty.
- No real historical market data has been downloaded — this phase was explicitly scoped to stop
  before that, per your instructions.

## 17. SHA256 checksum of final ZIP

See below, computed after packaging and independently re-verified via a fresh extraction.
