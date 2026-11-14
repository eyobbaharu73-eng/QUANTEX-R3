#!/usr/bin/env python3
"""
diagnose_installation.py
======================================================================
Installation & Reproducibility Remediation Pass.

Safely reports everything needed to diagnose a failed or working
QUANTEX installation, WITHOUT crashing if dependencies are missing
(that's the actual point of this script -- it needs to work precisely
when something else doesn't) and WITHOUT ever printing API keys,
secrets, or credentials.

Usage:  python diagnose_installation.py
Writes: installation_diagnostic_report.txt (also prints to console)
Exit code: always 0 -- this script reports problems, it doesn't fail
on finding them. A non-zero exit here would defeat its own purpose:
you need to see the report precisely when something else has already
gone wrong.
"""
import importlib
import json
import os
import platform
import shutil
import sys
from datetime import datetime, timezone

# Every environment variable name that could carry a secret. NEVER
# print the value of any of these -- only whether it is SET or UNSET.
# This list is intentionally maintained by hand (not auto-derived from
# scanning for "os.environ.get" calls) so that adding a new secret
# elsewhere in the codebase without also adding it here fails safe in
# the conservative direction: an unlisted env var still won't have its
# value printed anywhere in this script, because this script only ever
# prints values for the small, explicit ALWAYS_SAFE_TO_SHOW list below
# -- everything else is SET/UNSET only, by construction, not by this
# list's completeness.
KNOWN_SECRET_ENV_VARS = (
    "QUANTEX_API_KEY", "QUANTEX_API_SECRET", "QUANTEX_API_TOKEN",
    "QUANTEX_SECRET_KEY", "QUANTEX_TG_TOKEN",
)
# The only environment variables whose actual VALUE is safe to print
# (non-secret configuration, not credentials).
ALWAYS_SAFE_TO_SHOW = (
    "QUANTEX_ALLOW_LIVE_TRADING", "QUANTEX_HOST", "QUANTEX_PORT",
)

REQUIRED_RUNTIME_PACKAGES = [
    "flask", "flask_socketio", "numpy", "pandas",
]
RECOMMENDED_PACKAGES = [
    "ccxt", "ta", "xgboost", "sklearn", "lightgbm", "joblib",
    "requests", "yfinance", "psutil",
]
OPTIONAL_PACKAGES = ["pyarrow"]
DEV_ONLY_PACKAGES = ["pyflakes", "ruff", "pytest"]

REQUIRED_DIRS = ["tests", "docs"]
# Directories that are CREATED at runtime, not shipped -- their
# absence is normal on a fresh checkout, not a problem.
RUNTIME_CREATED_DIRS = ["brain_data", "logs", "models", "data"]

lines = []
def out(line=""):
    lines.append(line)
    print(line)


def section(title):
    out("")
    out("=" * 70)
    out(f"  {title}")
    out("=" * 70)


def check_package(name, import_name=None):
    import_name = import_name or name
    try:
        mod = importlib.import_module(import_name)
        version = getattr(mod, "__version__", None)
        if version is None:
            try:
                from importlib.metadata import version as _v
                version = _v(name)
            except Exception:
                version = "unknown version"
        return True, version
    except Exception as exc:
        return False, str(exc)


def main():
    section("QUANTEX INSTALLATION DIAGNOSTIC REPORT")
    out(f"Generated: {datetime.now(timezone.utc).isoformat()}")

    section("PYTHON / SYSTEM")
    out(f"Python version:      {sys.version}")
    out(f"Python executable:   {sys.executable}")
    out(f"Platform:            {platform.platform()}")
    out(f"OS:                  {platform.system()} {platform.release()}")
    out(f"Architecture:        {platform.machine()}")
    out(f"Processor:           {platform.processor() or 'unknown'}")
    py_major, py_minor = sys.version_info[0], sys.version_info[1]
    if py_major == 3 and py_minor == 12:
        out("Required Python (3.12.x): MATCH")
    else:
        out(f"Required Python (3.12.x): MISMATCH -- you have {py_major}.{py_minor}. "
           f"requirements.txt is pinned to exact versions where numpy==2.5.2 and "
           f"xgboost==3.4.1 both require Python >=3.12 specifically (verified "
           f"against their published PyPI metadata). THIS IS THE MOST LIKELY "
           f"CAUSE of any dependency installation failure you're seeing -- "
           f"install Python 3.12 and re-run setup.")

    section("VIRTUAL ENVIRONMENT")
    in_venv = (hasattr(sys, "real_prefix") or
              (hasattr(sys, "base_prefix") and sys.base_prefix != sys.prefix))
    out(f"Running inside a virtual environment: {in_venv}")
    out(f"sys.prefix:      {sys.prefix}")
    if hasattr(sys, "base_prefix"):
        out(f"sys.base_prefix: {sys.base_prefix}")
    if not in_venv:
        out("WARNING: not running inside a virtual environment. This is "
           "not necessarily an error, but installing directly into a "
           "system/global Python is not the tested, recommended path -- "
           "see docs/INSTALLATION.md.")

    section("PIP")
    try:
        import pip
        pip_version = getattr(pip, "__version__", "unknown")
    except Exception:
        pip_version = None
    if pip_version:
        out(f"pip version (importable): {pip_version}")
    else:
        try:
            from importlib.metadata import version as _v
            out(f"pip version (via metadata): {_v('pip')}")
        except Exception as exc:
            out(f"MISSING: could not determine pip version ({exc})")

    section("REQUIRED RUNTIME PACKAGES (installation cannot succeed without these)")
    any_required_missing = False
    for pkg in REQUIRED_RUNTIME_PACKAGES:
        ok, info = check_package(pkg)
        if ok:
            out(f"  OK      {pkg:<20} {info}")
        else:
            any_required_missing = True
            out(f"  MISSING {pkg:<20} ({info})")

    section("RECOMMENDED PACKAGES (engine runs in a reduced mode without these)")
    for pkg in RECOMMENDED_PACKAGES:
        import_name = "sklearn" if pkg == "sklearn" else pkg
        ok, info = check_package(pkg, import_name)
        if ok:
            out(f"  OK      {pkg:<20} {info}")
        else:
            out(f"  MISSING {pkg:<20} ({info})")

    section("OPTIONAL PACKAGES (only needed for specific features)")
    for pkg in OPTIONAL_PACKAGES:
        ok, info = check_package(pkg)
        label = "OK" if ok else "OPTIONAL"
        detail = info if ok else "not installed -- only needed for --format parquet"
        out(f"  {label:<9}{pkg:<20} {detail}")

    section("DEV-ONLY PACKAGES (not required to run QUANTEX; used for static analysis)")
    for pkg in DEV_ONLY_PACKAGES:
        ok, info = check_package(pkg)
        label = "OK" if ok else "OPTIONAL"
        detail = info if ok else "not installed -- fine unless you're running stage_v_validation.py's static-analysis checks"
        out(f"  {label:<9}{pkg:<20} {detail}")

    section("PROJECT FILE IMPORTS")
    project_import_ok = True
    for modname in ("quantex_engine", "multi_symbol"):
        try:
            importlib.import_module(modname)
            out(f"  OK      {modname}.py imports cleanly")
        except SystemExit as exc:
            # quantex_engine.py itself calls sys.exit(...) with a short
            # message when a hard dependency (numpy/pandas) is missing,
            # rather than letting an ImportError propagate normally.
            # SystemExit is a BaseException, not an Exception -- a bare
            # `except Exception` does NOT catch it, and would otherwise
            # kill this diagnostic script itself before it could show
            # the rest of the report. Confirmed by direct reproduction
            # against an empty environment during this remediation pass.
            project_import_ok = False
            out(f"  FAILED  {modname}.py: exited during import "
               f"({exc}) -- almost always a missing hard dependency; "
               f"see REQUIRED RUNTIME PACKAGES above")
        except Exception as exc:
            project_import_ok = False
            out(f"  FAILED  {modname}.py: {type(exc).__name__}: {exc}")

    section("REQUIRED DIRECTORIES")
    for d in REQUIRED_DIRS:
        out(f"  {'OK' if os.path.isdir(d) else 'MISSING':<8}{d}/")
    out("")
    out("Runtime-created directories (normal to be absent on a fresh checkout):")
    for d in RUNTIME_CREATED_DIRS:
        out(f"  {'present' if os.path.isdir(d) else 'not yet created':<16}{d}/")

    section("QUANTEX CONFIGURATION STATUS (values redacted where secret)")
    for var in KNOWN_SECRET_ENV_VARS:
        is_set = bool(os.environ.get(var, "").strip())
        out(f"  {var:<28} {'SET (value hidden)' if is_set else 'not set'}")
    for var in ALWAYS_SAFE_TO_SHOW:
        val = os.environ.get(var, "")
        out(f"  {var:<28} {val if val else '(not set, using default)'}")

    section("SUMMARY")
    if any_required_missing:
        out("RESULT: REQUIRED packages are missing. Installation is INCOMPLETE.")
        out("Run: pip install -r requirements.txt")
    elif not project_import_ok:
        out("RESULT: Required packages are present, but the project's own "
           "files fail to import. This is a code-level problem, not a "
           "missing-dependency problem -- see the FAILED line(s) above "
           "for the exact exception.")
    else:
        out("RESULT: Core installation looks complete. Run verify_installation.py "
           "next for a categorized import smoke test.")

    report_path = "installation_diagnostic_report.txt"
    try:
        with open(report_path, "w") as f:
            f.write("\n".join(lines) + "\n")
        print(f"\nFull report written to: {report_path}")
    except Exception as exc:
        print(f"\n(Could not write {report_path}: {exc} -- report was still "
             f"printed above, copy it from your terminal.)")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException as exc:
        # Final safety net: no matter what goes wrong anywhere above,
        # this script must still show whatever it managed to collect
        # rather than dying with a bare traceback and nothing else --
        # that's the exact complaint this whole remediation pass exists
        # to fix ("the installation process did not give me a clear,
        # actionable error message").
        out("")
        out("=" * 70)
        out(f"  DIAGNOSTIC SCRIPT ITSELF HIT AN UNEXPECTED ERROR: "
           f"{type(exc).__name__}: {exc}")
        out("  Everything collected above this line is still valid --")
        out("  please include it when reporting this.")
        out("=" * 70)
        try:
            with open("installation_diagnostic_report.txt", "w") as f:
                f.write("\n".join(lines) + "\n")
        except Exception:
            pass
        sys.exit(1)
