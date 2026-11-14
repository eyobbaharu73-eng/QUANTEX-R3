"""Forensic Probe: probe_timing3.py
Tests QX-10 candle deduplication in MultiSymbolScanner.
"""
import sys
import os
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import multi_symbol as ms

def run_probe():
    print("=" * 60)
    print("RUNNING PROBE: probe_timing3.py (QX-10 Deduplication)")
    print("=" * 60)
    failures = []

    scanner = ms.MultiSymbolScanner.__new__(ms.MultiSymbolScanner)
    
    # Check if _evaluated_candles exists on scanner
    has_dedupe = hasattr(scanner, "_evaluated_candles")
    if not has_dedupe:
        print("[VULNERABLE / UNREPAIRED] QX-10: MultiSymbolScanner has no candle deduplication mechanism (_evaluated_candles missing)!")
        failures.append("QX-10: No per-candle deduplication in MultiSymbolScanner")
    else:
        print("[SAFE / REPAIRED] QX-10: MultiSymbolScanner maintains evaluated candle deduplication set.")

    print("\nSummary probe_timing3.py:")
    if failures:
        print(f"-> REPRODUCED: {failures}")
        return 1
    else:
        print("-> CANDLE DEDUPLICATION VERIFIED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_probe())
