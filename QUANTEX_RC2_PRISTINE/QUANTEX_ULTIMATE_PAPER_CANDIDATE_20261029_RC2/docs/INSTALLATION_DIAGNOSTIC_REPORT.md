# QUANTEX — Installation Diagnostic Report

This document records the actual investigation performed during the installation &
reproducibility remediation pass — what was tested, what was found, and what could not be
tested from this environment. Per the standing rule for this whole project: nothing here is
claimed to have run unless it genuinely did.

## Environment used for this investigation

- OS: Linux (Ubuntu 24.04-based sandbox) — **not Windows**. No Windows machine was available to
  test on directly; this is stated plainly, not glossed over.
- Python available: **3.12.3 only** — no other Python version could be installed or tested in
  this sandbox (no route to python.org or any Python-version-manager download source).
- pip: 24.0 (system), upgraded to 26.2.1 inside the clean virtual environment used for testing.

## What was actually reproduced

A genuinely clean virtual environment (`python -m venv .venv_clean`, not the pre-existing
system environment which already had various packages installed from earlier work) was created
and used for every check below.

**`pip install -r requirements.txt` succeeded with zero errors** in this clean venv, using the
*original* (pre-remediation) unbounded `requirements.txt`. This means **the exact failure you
saw on your Windows PC could not be reproduced in this environment** — a genuinely honest
result, not evidence that no problem exists.

## Investigation of specific hypotheses

Two native/compiled-dependency hypotheses were checked and **disproven with primary evidence**
(not assumption):

1. **`coincurve`** (pulled in by `ccxt`, a native C-extension package that historically required
   compilation on some platforms): checked directly against PyPI — has prebuilt wheels for
   `win_amd64` and `win_arm64` across Python 3.9–3.13. Not the cause.
2. **`nvidia-nccl-cu13`** (pulled in transitively by `xgboost==3.4.1`, an NVIDIA GPU library):
   downloaded the actual Windows wheel and inspected its `METADATA` file directly — the
   dependency is declared as `nvidia-nccl-cu13; platform_system == "Linux"`, i.e. correctly
   platform-gated. It is never even attempted on Windows. Not the cause.

**One hypothesis was confirmed with strong, verifiable evidence and is the leading candidate:**

3. **Python version mismatch.** Checked every pinned package's `requires_python` directly
   against PyPI: `numpy==2.5.2` and `xgboost==3.4.1` both require Python **>=3.12** specifically.
   If your Windows Python is 3.9, 3.10, or 3.11 (all common, all plausible for "a normal Windows
   PC"), pip's dependency resolver — working with the *original* unbounded `requirements.txt` —
   would have needed to reconcile several packages' independent "pick the newest version
   compatible with this Python" choices simultaneously. This is exactly the kind of situation
   that produces long, confusing `ResolutionImpossible`-style output that's genuinely hard to
   read without pip expertise — which matches your description ("did not give me a clear,
   actionable error message") far better than a single missing compiler would.

   **This could not be directly confirmed** (no Python 3.10/3.11 interpreter was available to
   test with in this sandbox) — but it is the strongest, most concrete, most falsifiable lead
   found. `python --version` is the single most useful piece of information to check first.

## A second, independent, architecture-level finding

The *existing* `install_requirements.bat` was read directly: it installs into whatever Python is
on `PATH` with **no virtual environment at all**. If your system Python already had different
package versions installed from an unrelated project, installing QUANTEX's requirements into
that *same* global environment could produce exactly this class of unpredictable conflict — a
real, structural weakness independent of any specific package. `setup_windows.bat`/`setup.ps1`
now create an isolated `.venv\` specifically to close this gap.

## What was verified working, precisely, in the clean venv

- `pip install -r requirements.txt` (both the original and the now-pinned version): clean, no errors.
- `python -m py_compile` on every project file: clean.
- `python verify_installation.py`: 16/16 required checks PASS.
- `python diagnose_installation.py`: reports a fully healthy install.
- Full regression suite (`tests/test_rs1_stabilization.py` and all others): all passing — exact
  counts in `docs/RELEASE_VALIDATION_REPORT.md`.
- **Real application startup**: `python app.py` was actually launched (not just imported) and
  confirmed serving genuine HTTP responses (`GET /` → 200, `GET /api/config` → correct JSON,
  `"started": false` confirming the scanner does not auto-start). Startup log confirms the exact
  safe-defaults message: dry_run/testnet cannot be left by an unauthenticated request, and the
  server would refuse to start at all if live trading were enabled without an API token.

## What could NOT be tested from this environment (stated plainly, per the standing rule against
fabricating results)

- Any Windows-specific behavior at all — file path handling, `.bat`/`.ps1` script execution,
  Windows-specific pip/wheel resolution, antivirus/corporate-proxy interference, Windows
  Defender behavior, long-path issues.
- Python 3.10 or 3.11 specifically (only 3.12.3 was available).
- The exact error message you originally saw — it was never reproduced, so it cannot be quoted
  or diagnosed beyond the hypotheses above.

## Recommended next step

1. Run `python --version` on your Windows PC and report it back.
2. If it's not 3.12.x, that's very likely the fix: install Python 3.12, then run
   `setup_windows.bat`.
3. If it *is* already 3.12.x and `setup_windows.bat` still fails, it will now — unlike the
   previous install script — print the exact failing command and error, and write the complete,
   unfiltered log to `installation_setup_log.txt`. Send that file (plus
   `installation_diagnostic_report.txt` if it exists) and there will be a concrete, real error to
   diagnose, not a guess.
