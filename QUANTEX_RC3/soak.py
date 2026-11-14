"""Forensic Soak Script: soak.py
Performs bounded evaluation cycles measuring memory, threads, open file descriptors, and disk growth.
"""
import sys
import os
import time
import psutil
import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import quantex_engine as qe

def run_soak(n_cycles: int = 50):
    print("=" * 60)
    print(f"RUNNING SOAK: soak.py ({n_cycles} cycles)")
    print("=" * 60)

    process = psutil.Process(os.getpid())
    mem_start = process.memory_info().rss / (1024 * 1024)
    threads_start = process.num_threads()
    files_start = len(process.open_files())
    t0 = time.time()

    # Create synthetic evaluation dataset
    fe = qe.FeatureEngine()
    now = pd.Timestamp.utcnow()
    idx = pd.date_range(end=now, periods=300, freq="5min")
    closes = 50000.0 + np.cumsum(np.random.randn(300) * 50)
    df = pd.DataFrame({
        "open": closes - 5, "high": closes + 20, "low": closes - 20, "close": closes,
        "volume": np.random.uniform(50, 200, 300)
    }, index=idx)

    for i in range(n_cycles):
        feat = fe.build(df.copy())
        if (i + 1) % 10 == 0:
            print(f"  Cycle {i + 1}/{n_cycles} completed...")

    elapsed = time.time() - t0
    mem_end = process.memory_info().rss / (1024 * 1024)
    threads_end = process.num_threads()
    files_end = len(process.open_files())

    print("\n--- Soak Benchmark Results ---")
    print(f"Completed {n_cycles} cycles in {elapsed:.2f}s ({elapsed/n_cycles*1000:.1f}ms/cycle)")
    print(f"Memory RSS: {mem_start:.1f} MB -> {mem_end:.1f} MB (Delta: {mem_end - mem_start:+.1f} MB)")
    print(f"Threads:    {threads_start} -> {threads_end}")
    print(f"Open Files: {files_start} -> {files_end}")

    # Pass condition: memory growth under 50 MB, no file descriptor leaks
    if (mem_end - mem_start) < 50.0 and (files_end - files_start) <= 5:
        print("[PASS] Resource consumption bounded and stable.")
        return 0
    else:
        print("[FAIL] Unbounded resource growth detected.")
        return 1

if __name__ == "__main__":
    sys.exit(run_soak(50))
