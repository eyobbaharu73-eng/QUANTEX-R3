#!/usr/bin/env python3
"""
QUANTEX Stage F1 — setup_check.py

Verifies every dependency the engine and dashboard actually import,
using the SAME import statements they use internally — not a guessed
package list. Run standalone (`python setup_check.py`) or via
run_quantex.bat, which calls this automatically before every start.

Exit code 0  = all mandatory checks passed, safe to start.
Exit code 1  = a mandatory dependency is missing.
(Optional/soft dependencies print a warning but do not block startup,
matching the engine's own graceful-degradation design — e.g. the
engine already runs without lightgbm, just with a smaller ensemble.)
"""

import sys
import importlib

MANDATORY = [
    ("python",  None,              "Python 3.10 or newer"),
    ("numpy",   "numpy",           "pip install numpy"),
    ("pandas",  "pandas",          "pip install pandas"),
    ("flask",   "flask",           "pip install flask"),
    ("flask_socketio", "flask_socketio", "pip install flask-socketio"),
]

# Soft dependencies: the engine degrades gracefully without these
# (documented in quantex_engine.py's own try/except import blocks),
# but F2 explicitly asks that CCXT/XGBoost/LightGBM/Scikit-Learn be
# verified — without them the system runs in a much weaker mode
# (no exchange data, no ML models at all), so we warn loudly.
SOFT = [
    ("ccxt",        "ccxt",        "pip install ccxt          (exchange market data)"),
    ("ta",          "ta",          "pip install ta             (technical indicators)"),
    ("xgboost",     "xgboost",     "pip install xgboost        (primary ML model)"),
    ("scikit-learn","sklearn",     "pip install scikit-learn   (ensemble + calibration)"),
    ("joblib",      "joblib",      "pip install joblib         (model persistence)"),
    ("lightgbm",    "lightgbm",    "pip install lightgbm       (ensemble diversity)"),
    ("requests",    "requests",    "pip install requests       (microstructure data)"),
    ("yfinance",    "yfinance",    "pip install yfinance       (cross-asset intelligence)"),
    ("psutil",      "psutil",      "pip install psutil         (RS-1 runtime-health memory/CPU)"),
]


def check_python_version() -> bool:
    # Must match check_system.py / setup scripts: this release is pinned to
    # exact dependency versions that need 64-bit Python 3.12.x.
    ok = sys.version_info[:2] == (3, 12) and sys.maxsize > 2 ** 32
    ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    bits = 64 if sys.maxsize > 2 ** 32 else 32
    print(f"  {'OK  ' if ok else 'FAIL'} Python {ver} ({bits}-bit) "
          f"{'' if ok else '(64-bit Python 3.12.x required - run setup_windows.bat)'}")
    return ok


def check_module(display_name: str, import_name: str) -> bool:
    try:
        importlib.import_module(import_name)
        print(f"  OK   {display_name}")
        return True
    except ImportError as exc:
        print(f"  FAIL {display_name} — {exc}")
        return False


def check_project_files() -> bool:
    """
    Stage F1 addition: beyond checking that third-party packages are
    installed, actually import quantex_engine.py and multi_symbol.py
    the same way app.py does, so a broken installation (wrong Python
    version quirk, corrupted file, etc.) is caught here rather than
    surfacing later as a confusing traceback when the dashboard starts.
    """
    ok = True
    try:
        import quantex_engine  # noqa: F401
        print("  OK   quantex_engine.py imports cleanly")
    except Exception as exc:
        print(f"  FAIL quantex_engine.py failed to import — {exc}")
        ok = False
    try:
        import multi_symbol  # noqa: F401
        print("  OK   multi_symbol.py imports cleanly")
    except Exception as exc:
        print(f"  FAIL multi_symbol.py failed to import — {exc}")
        ok = False
    return ok


def main() -> int:
    print("=" * 56)
    print("  QUANTEX SETUP CHECK")
    print("=" * 56)

    print("\n  MANDATORY (required to start):")
    all_mandatory_ok = True
    for display, import_name, _hint in MANDATORY:
        if display == "python":
            ok = check_python_version()
        else:
            ok = check_module(display, import_name)
        all_mandatory_ok = all_mandatory_ok and ok

    print("\n  RECOMMENDED (engine runs in a reduced mode without these):")
    soft_missing = []
    for display, import_name, hint in SOFT:
        ok = check_module(display, import_name)
        if not ok:
            soft_missing.append((display, hint))

    print("\n  PROJECT FILES:")
    project_files_ok = check_project_files() if all_mandatory_ok else False
    if not all_mandatory_ok:
        print("  SKIPPED — fix mandatory dependencies first")

    print("\n" + "=" * 56)
    if not all_mandatory_ok or not project_files_ok:
        print("  RESULT: FAILED — a mandatory dependency or project file is broken.")
        print("  Run install.bat, or install manually:")
        for display, import_name, hint in MANDATORY:
            if display != "python":
                print(f"    {hint}")
        print("=" * 56)
        return 1

    if soft_missing:
        print("  RESULT: OK (with reduced functionality)")
        print("  The following are missing — QUANTEX will start, but")
        print("  some engines will run in a degraded/fallback mode:")
        for display, hint in soft_missing:
            print(f"    - {display}: {hint}")
    else:
        print("  RESULT: ALL CHECKS PASSED — full functionality available.")
    print("=" * 56)
    return 0


if __name__ == "__main__":
    sys.exit(main())
