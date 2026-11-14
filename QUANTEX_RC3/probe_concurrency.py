"""Forensic Probe: probe_concurrency.py
Tests QX-16 (Process-wide working-directory lock contention in multi_symbol.py).
"""
import sys
import os
import time
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import multi_symbol as ms

def run_probe():
    print("=" * 60)
    print("RUNNING PROBE: probe_concurrency.py (QX-16)")
    print("=" * 60)
    failures = []

    # Verify that holding symbol_workdir for 1.0s blocks another thread attempting symbol_workdir or root_workdir
    lock_held = threading.Event()
    wait_time = [0.0]

    def worker_holder():
        with ms.symbol_workdir("BTC/USDT"):
            lock_held.set()
            time.sleep(1.0)

    def worker_waiter():
        lock_held.wait()
        t0 = time.time()
        with ms.symbol_workdir("ETH/USDT"):
            wait_time[0] = time.time() - t0

    t1 = threading.Thread(target=worker_holder)
    t2 = threading.Thread(target=worker_waiter)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print(f"Wait time for second symbol worker: {wait_time[0]:.2f}s")
    if wait_time[0] >= 0.8:
        print("[VULNERABLE / UNREPAIRED] QX-16: MultiSymbolScanner held global process-wide chdir lock, blocking second symbol!")
        failures.append("QX-16: Global chdir lock serialized workers")
    else:
        print("[SAFE / REPAIRED] QX-16: Symbol workers operate concurrently without process-wide lock contention.")

    print("\nSummary probe_concurrency.py:")
    if failures:
        print(f"-> REPRODUCED: {failures}")
        return 1
    else:
        print("-> CONCURRENCY CONSTRAINTS SATISFIED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_probe())
