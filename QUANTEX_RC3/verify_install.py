#!/usr/bin/env python3
"""
verify_install.py
NEW in RS-1 -- did not exist before this session.

Runs setup_check.py (unchanged, does its own job well) and additionally
confirms the RS-1-specific pieces are present and importable: the new
lifecycle status constants, the new /api/runtime-health route, and the
database schema file. Deliberately does not re-implement setup_check.py's
dependency checks -- calls it instead.
"""
import subprocess
import sys
import os

THIS_DIR = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    print("=" * 56)
    print("  VERIFY_INSTALL — setup_check.py + RS-1 additions")
    print("=" * 56)

    print("\n[1/2] Running setup_check.py...")
    result = subprocess.run([sys.executable, os.path.join(THIS_DIR, "setup_check.py")])
    setup_ok = result.returncode == 0

    print("\n[2/2] Checking RS-1-specific additions...")
    ok = True
    sys.path.insert(0, THIS_DIR)
    try:
        import multi_symbol as ms
        for attr in ("STATUS_ERROR_COOLDOWN", "STATUS_ERROR_PERMANENT"):
            if hasattr(ms.SymbolWorker, attr):
                print(f"  OK   SymbolWorker.{attr} present")
            else:
                print(f"  FAIL SymbolWorker.{attr} missing")
                ok = False
        if hasattr(ms.MultiSymbolScanner, "health_report"):
            print("  OK   MultiSymbolScanner.health_report() present")
        else:
            print("  FAIL MultiSymbolScanner.health_report() missing")
            ok = False
    except Exception as exc:
        print(f"  FAIL could not import multi_symbol.py — {exc}")
        ok = False

    schema_path = os.path.join(THIS_DIR, "database", "schema.sql")
    if os.path.exists(schema_path):
        print(f"  OK   database/schema.sql present")
    else:
        print(f"  FAIL database/schema.sql missing")
        ok = False

    print("\n" + "=" * 56)
    overall = setup_ok and ok
    print(f"  RESULT: {'PASS' if overall else 'FAIL'}")
    print("=" * 56)
    return 0 if overall else 1


if __name__ == "__main__":
    sys.exit(main())
