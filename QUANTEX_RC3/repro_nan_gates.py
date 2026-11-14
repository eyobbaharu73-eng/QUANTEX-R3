"""Forensic Reproduction Script: repro_nan_gates.py
Tests QX-02 (NaN account equity & disabled drawdown protection) and QX-15 (NaN-blind risk calculations).
"""
import sys
import os
import math
import json
import tempfile
from pathlib import Path

# Ensure target tree is on path
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import quantex_engine as qe

def run_tests():
    print("=" * 60)
    print("RUNNING REPRO: repro_nan_gates.py (QX-02, QX-15)")
    print("=" * 60)
    failures = []
    
    # --- Test 1: AccountState NaN P&L injection (QX-02) ---
    with tempfile.TemporaryDirectory() as td:
        acct = qe.AccountState(initial_equity=10000.0)
        acct._path = os.path.join(td, "account_state.json")
        initial_equity = acct.current_equity
        
        # Inject NaN P&L
        try:
            acct.update(pnl_usd=float('nan'), won=False)
        except Exception as e:
            pass
            
        if math.isnan(acct.current_equity):
            print("[VULNERABLE / UNREPAIRED] QX-02: Account equity became NaN after NaN P&L!")
            failures.append("QX-02: Account equity became NaN")
        else:
            print("[SAFE / REPAIRED] QX-02: Account equity rejected NaN P&L; equity remained finite:", acct.current_equity)
            
        # Check drawdown guardian evaluate with NaN
        dp = qe.DrawdownProtector(cfg={"circuit_breaker": 15.0, "daily_limit_pct": 3.0, "weekly_limit_pct": 7.0})
        res = dp.evaluate(acct)
        if math.isnan(acct.current_equity) and res.get("state") == "normal":
            print("[VULNERABLE / UNREPAIRED] QX-02: DrawdownProtector returned normal (locked=False) on NaN equity!")
            failures.append("QX-02: Drawdown protector blind to NaN")

    # --- Test 2: Serialization of NaN (QX-02) ---
    with tempfile.TemporaryDirectory() as td:
        acct = qe.AccountState(initial_equity=10000.0)
        acct._path = os.path.join(td, "account_state.json")
        acct.current_equity = float('nan')
        try:
            acct._save()
            with open(acct._path, "r") as f:
                content = f.read()
            if "NaN" in content or "nan" in content.lower():
                print("[VULNERABLE / UNREPAIRED] QX-02: NaN successfully serialized to disk in account_state.json!")
                failures.append("QX-02: NaN serialized to disk")
        except (ValueError, TypeError):
            print("[SAFE / REPAIRED] QX-02: JSON serializer rejected NaN serialization.")

    # --- Test 3: Corrupted state file silent reset (QX-02) ---
    with tempfile.TemporaryDirectory() as td:
        sf = os.path.join(td, "account_state.json")
        with open(sf, "w") as f:
            f.write("CORRUPTED_JSON_DATA_!!!")
        acct = qe.AccountState(initial_equity=10000.0)
        acct._path = sf
        acct._load()
        # In RC2, load silently resets equity to initial_capital without error
        if acct.current_equity == 10000.0:
            # Check if corrupted backup was created or silent reset occurred
            backups = list(Path(td).glob("*.corrupted*"))
            if not backups:
                print("[VULNERABLE / UNREPAIRED] QX-02: Corrupted account state silently reset to 10000.0 without backup!")
                failures.append("QX-02: Corrupted state silently reset")
            else:
                print("[SAFE / REPAIRED] QX-02: Corrupted state file preserved to backup:", backups)

    # --- Test 4: PositionSizer NaN & Inf inputs (QX-15) ---
    sizer = qe.PositionSizer(cfg={})
    try:
        # Entry +inf
        sz_inf = sizer.calculate(entry=float('inf'), direction=1, atr=100.0, equity=10000.0)
        if math.isinf(sz_inf.get("position_size_usd", 0)) or sz_inf.get("position_size_usd", 0) > 0:
            print("[VULNERABLE / UNREPAIRED] QX-15: PositionSizer accepted +inf entry price!")
            failures.append("QX-15: Sizer accepted +inf entry")
    except ZeroDivisionError:
        print("[VULNERABLE / UNREPAIRED] QX-15: PositionSizer threw uncaught ZeroDivisionError on +inf entry!")
        failures.append("QX-15: Sizer threw ZeroDivisionError")
    except (ValueError, TypeError):
        print("[SAFE / REPAIRED] QX-15: PositionSizer cleanly rejected +inf entry price.")

    try:
        # Entry NaN
        sz_nan = sizer.calculate(entry=float('nan'), direction=1, atr=100.0, equity=10000.0)
        if math.isnan(sz_nan.get("position_size_usd", 0)):
            print("[VULNERABLE / UNREPAIRED] QX-15: PositionSizer returned NaN size for NaN entry price!")
            failures.append("QX-15: Sizer returned NaN size")
    except (ValueError, TypeError):
        print("[SAFE / REPAIRED] QX-15: PositionSizer cleanly rejected NaN entry price.")

    print("\nSummary repro_nan_gates.py:")
    if failures:
        print(f"-> REPRODUCED {len(failures)} defects: {failures}")
        return 1
    else:
        print("-> ALL DEFECTS REPAIRED / INVARIANTS ENFORCED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_tests())
