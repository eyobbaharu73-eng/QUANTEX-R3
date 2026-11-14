#!/usr/bin/env python3
"""
verify_installation.py
======================================================================
Installation & Reproducibility Remediation Pass.

Minimal categorized import smoke test. Distinguishes:

  PASS     -- imported successfully, required for this category
  MISSING  -- not installed, required for this category (blocks that
              category's functionality)
  FAILED   -- installed, but importing it raised an error (a real
              problem, different from simply not being installed)
  OPTIONAL -- not installed, but this project's architecture
              intentionally makes it optional; nothing in that
              category's REQUIRED functionality depends on it

Does not require every optional package for the minimal core check --
QUANTEX is intentionally designed to run in a reduced mode without
ccxt/xgboost/etc (confirmed: quantex_engine.py's own CCXT_OK/XGB_OK/
SKLEARN_OK flags gate this at runtime, this script mirrors that same
distinction rather than inventing a stricter one).

Usage: python verify_installation.py
Exit code: 0 if every REQUIRED category check passes (OPTIONAL/MISSING
in an optional category do not fail the run), 1 otherwise.
"""
import importlib
import sys

RESULTS = []  # (category, name, status, detail)


def _native_hint(exc):
    """Actionable advice when an installed package fails on a missing native
    library (typical for xgboost/lightgbm/scikit-learn/numpy on Windows)."""
    msg = f"{type(exc).__name__} {exc}".lower()
    if isinstance(exc, OSError) or any(k in msg for k in (
            "dll", "libgomp", "libomp", "openmp", "vcruntime", "msvcp", "shared object", "cannot open")):
        return ("\n      HINT: a native library required by this package is missing or broken. "
                "On Windows install the Microsoft Visual C++ Redistributable 2015-2022 (x64): "
                "https://aka.ms/vs/17/release/vc_redist.x64.exe  -- then re-run setup. "
                "On Linux install libgomp1 (apt install libgomp1).")
    return ""


def check(category, name, import_name=None, required=True):
    import_name = import_name or name
    try:
        importlib.import_module(import_name)
        RESULTS.append((category, name, "PASS", ""))
        return True
    except ImportError as exc:
        status = "MISSING" if required else "OPTIONAL"
        RESULTS.append((category, name, status, str(exc)))
        return not required  # optional-missing doesn't count as a failure
    except Exception as exc:
        # Installed, but importing it raised something other than
        # ImportError -- a real problem, distinct from "not installed".
        RESULTS.append((category, name, "FAILED", f"{type(exc).__name__}: {exc}{_native_hint(exc)}"))
        return False


def check_attr(category, name, module_name, attr_name, required=True):
    try:
        mod = importlib.import_module(module_name)
        if hasattr(mod, attr_name):
            RESULTS.append((category, name, "PASS", ""))
            return True
        status = "MISSING" if required else "OPTIONAL"
        RESULTS.append((category, name, status,
                        f"{module_name} imported but has no {attr_name}"))
        return not required
    except SystemExit as exc:
        # quantex_engine.py calls sys.exit() (not a normal ImportError)
        # when a hard dependency is missing -- caught explicitly here
        # for the same reason diagnose_installation.py catches it: a
        # bare `except Exception` does not catch SystemExit.
        RESULTS.append((category, name, "FAILED",
                        f"module exited during import: {exc}"))
        return False
    except Exception as exc:
        RESULTS.append((category, name, "FAILED", f"{type(exc).__name__}: {exc}"))
        return False


def main():
    # ── CORE: configuration, schemas, data validation, engine ────────
    core_ok = True
    core_ok &= check_attr("CORE", "engine module (quantex_engine)", "quantex_engine", "QuantexUltimate")
    core_ok &= check_attr("CORE", "configuration (CONFIG dict)", "quantex_engine", "CONFIG")
    core_ok &= check_attr("CORE", "data validation (DataValidator)", "quantex_engine", "DataValidator")
    core_ok &= check_attr("CORE", "data integrity (DataIntegrityEngine)", "quantex_engine", "DataIntegrityEngine")
    core_ok &= check_attr("CORE", "scanner (multi_symbol)", "multi_symbol", "MultiSymbolScanner")

    # ── WEB: Flask/application modules ────────────────────────────────
    web_ok = True
    web_ok &= check("WEB", "flask", "flask")
    web_ok &= check("WEB", "flask_socketio", "flask_socketio")
    web_ok &= check_attr("WEB", "dashboard app module", "app", "app")

    # ── EXCHANGE: ccxt ─────────────────────────────────────────────────
    # Intentionally OPTIONAL at the import-smoke-test level: confirmed
    # in quantex_engine.py's own CCXT_OK flag -- the engine is designed
    # to run in a reduced (no live/paper exchange data) mode without
    # it, not to refuse to start.
    check("EXCHANGE", "ccxt", "ccxt", required=False)

    # ── DATA: pandas, numpy, required scientific packages ─────────────
    data_ok = True
    data_ok &= check("DATA", "numpy", "numpy")
    data_ok &= check("DATA", "pandas", "pandas")

    # ── ML: every package actually required by the model ──────────────
    # Also intentionally optional at this level -- same CCXT_OK-style
    # gating exists for XGB_OK/SKLEARN_OK in quantex_engine.py.
    check("ML", "scikit-learn", "sklearn", required=False)
    check("ML", "xgboost", "xgboost", required=False)
    check("ML", "lightgbm", "lightgbm", required=False)
    check("ML", "joblib", "joblib", required=False)
    check("ML", "ta (technical indicators)", "ta", required=False)

    # ── TEST: pytest ───────────────────────────────────────────────────
    # Dev-only -- never required to RUN QUANTEX, only to use pytest's
    # own runner instead of this project's own check()-based test
    # scripts (which need nothing beyond the packages above).
    check("TEST", "pytest", "pytest", required=False)

    # ── Report ──────────────────────────────────────────────────────────
    print("=" * 70)
    print("  QUANTEX INSTALLATION VERIFICATION")
    print("=" * 70)
    current_category = None
    for category, name, status, detail in RESULTS:
        if category != current_category:
            print(f"\n[{category}]")
            current_category = category
        marker = {"PASS": "PASS    ", "MISSING": "MISSING ",
                  "FAILED": "FAILED  ", "OPTIONAL": "OPTIONAL"}[status]
        line = f"  {marker} {name}"
        if detail and status in ("MISSING", "FAILED"):
            line += f"  ({detail.splitlines()[0][:80]})"
        print(line)

    n_pass = sum(1 for _, _, s, _ in RESULTS if s == "PASS")
    n_missing = sum(1 for _, _, s, _ in RESULTS if s == "MISSING")
    n_failed = sum(1 for _, _, s, _ in RESULTS if s == "FAILED")
    n_optional = sum(1 for _, _, s, _ in RESULTS if s == "OPTIONAL")

    print("\n" + "=" * 70)
    print(f"  {n_pass} PASS, {n_missing} MISSING (required), "
         f"{n_failed} FAILED, {n_optional} OPTIONAL (not installed)")
    print("=" * 70)

    overall_ok = core_ok and web_ok and data_ok and n_failed == 0
    if overall_ok:
        print("RESULT: PASS -- required functionality is available.")
        if n_optional > 0:
            print(f"({n_optional} optional package(s) not installed -- "
                 f"engine will run in a reduced mode for those features. "
                 f"Run diagnose_installation.py for the full picture.)")
        return 0
    else:
        print("RESULT: FAIL -- required functionality is missing or broken.")
        print("Run diagnose_installation.py for full diagnostic detail.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
