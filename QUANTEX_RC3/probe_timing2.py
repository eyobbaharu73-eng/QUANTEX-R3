"""Forensic Probe: probe_timing2.py
Tests QX-10 (_seconds_until_next_candle double-subtracting elapsed time).
"""
import sys
import os
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import multi_symbol as ms

def run_probe():
    print("=" * 60)
    print("RUNNING PROBE: probe_timing2.py (QX-10)")
    print("=" * 60)
    failures = []

    scanner = ms.MultiSymbolScanner.__new__(ms.MultiSymbolScanner)
    scanner.timeframe = "5m"
    interval = 300

    # Simulate cycle that took 30 seconds
    cycle_start = time.time() - 30.0
    now = datetime.utcnow()
    used = (now.hour * 3600 + now.minute * 60 + now.second) % interval
    true_remaining = interval - used

    calculated_sleep = scanner._seconds_until_next_candle(cycle_start)

    print(f"Current second within 5m candle: {used}s")
    print(f"True remaining seconds to boundary: {true_remaining}s")
    print(f"Scanner calculated sleep_for:       {calculated_sleep}s")

    # If elapsed was double-subtracted, calculated_sleep will be approximately true_remaining - 30
    if abs(calculated_sleep - (true_remaining - 30.0)) <= 2.0 and true_remaining > 35:
        print(f"[VULNERABLE / UNREPAIRED] QX-10: Elapsed time (30s) was subtracted twice! Scanner wakes {true_remaining - calculated_sleep:.1f}s early!")
        failures.append("QX-10: Elapsed double-subtracted in _seconds_until_next_candle")
    elif abs(calculated_sleep - true_remaining) <= 2.0:
        print("[SAFE / REPAIRED] QX-10: Scanner sleep aligns accurately with next candle boundary.")
    else:
        print(f"Calculated sleep: {calculated_sleep}, true_remaining: {true_remaining}")

    print("\nSummary probe_timing2.py:")
    if failures:
        print(f"-> REPRODUCED: {failures}")
        return 1
    else:
        print("-> TIMING BOUNDARY ACCURATELY ALIGNED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_probe())
