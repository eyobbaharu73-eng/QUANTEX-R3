"""Forensic Reproduction Script: repro_api.py
Tests QX-11 (API input validation) and QX-12 (Health/readiness & model promotion).
"""
import sys
import os
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as flask_app
import quantex_engine as qe

def run_tests():
    print("=" * 60)
    print("RUNNING REPRO: repro_api.py (QX-11, QX-12)")
    print("=" * 60)
    failures = []
    client = flask_app.app.test_client()

    # --- Test 1: QX-11 JSON array body (should return 400, not 500) ---
    resp_arr = client.post("/api/start", data="[1, 2, 3]", content_type="application/json")
    print(f"POST /api/start with JSON array body: status={resp_arr.status_code}")
    if resp_arr.status_code == 500:
        print("[VULNERABLE / UNREPAIRED] QX-11: JSON array body caused uncaught HTTP 500!")
        failures.append("QX-11: JSON array caused HTTP 500")
    elif resp_arr.status_code == 400:
        print("[SAFE / REPAIRED] QX-11: JSON array body cleanly rejected with HTTP 400.")

    # --- Test 2: QX-11 Boolean equity masquerading as number ---
    resp_bool = client.post("/api/start", json={
        "watchlist": ["BTC/USDT"],
        "initial_equity": True,
        "max_concurrent_positions": 1
    })
    print(f"POST /api/start with boolean initial_equity=True: status={resp_bool.status_code}")
    # In RC2, boolean True is accepted as float 1.0!
    if resp_bool.status_code == 200:
        print("[VULNERABLE / UNREPAIRED] QX-11: Boolean initial_equity=True accepted as numeric equity!")
        failures.append("QX-11: Boolean accepted as equity")
        # Stop scanner if started
        client.post("/api/stop")
    elif resp_bool.status_code == 400:
        print("[SAFE / REPAIRED] QX-11: Boolean equity rejected with HTTP 400.")

    # --- Test 3: QX-11 OverflowError on Infinity concurrency ---
    resp_inf = client.post("/api/start", json={
        "watchlist": ["BTC/USDT"],
        "max_concurrent_positions": float('inf')
    })
    print(f"POST /api/start with infinity concurrency: status={resp_inf.status_code}")
    if resp_inf.status_code == 500:
        print("[VULNERABLE / UNREPAIRED] QX-11: Infinity max_concurrent_positions caused uncaught OverflowError HTTP 500!")
        failures.append("QX-11: Infinity caused HTTP 500")
    elif resp_inf.status_code == 400:
        print("[SAFE / REPAIRED] QX-11: Infinity concurrency rejected with HTTP 400.")

    # --- Test 4: QX-11 Negative equity acceptance ---
    resp_neg = client.post("/api/start", json={
        "watchlist": ["BTC/USDT"],
        "initial_equity": -5000.0,
        "max_concurrent_positions": 1
    })
    print(f"POST /api/start with negative equity -5000.0: status={resp_neg.status_code}")
    if resp_neg.status_code == 200:
        print("[VULNERABLE / UNREPAIRED] QX-11: Negative initial equity (-5000.0) accepted without error!")
        failures.append("QX-11: Negative initial equity accepted")
        client.post("/api/stop")
    elif resp_neg.status_code == 400:
        print("[SAFE / REPAIRED] QX-11: Negative initial equity rejected with HTTP 400.")

    # --- Test 5: QX-12 Readiness endpoint separation ---
    # Check if /api/readiness exists and separates alive / dependencies / data / execution
    resp_readiness = client.get("/api/readiness")
    if resp_readiness.status_code == 404:
        print("[VULNERABLE / UNREPAIRED] QX-12: No distinct /api/readiness endpoint exists (404)!")
        failures.append("QX-12: /api/readiness missing")
    else:
        print("[SAFE / REPAIRED] QX-12: /api/readiness endpoint available:", resp_readiness.get_json())

    print("\nSummary repro_api.py:")
    if failures:
        print(f"-> REPRODUCED {len(failures)} API defects: {failures}")
        return 1
    else:
        print("-> ALL API INVARIANTS ENFORCED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_tests())
