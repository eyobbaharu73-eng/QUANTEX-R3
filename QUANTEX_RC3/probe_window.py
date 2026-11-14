"""Forensic Probe: probe_window.py
Verifies QX-06 (Stale candles caused by silent feature-row removal via dropna).
"""
import sys
import os
import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import quantex_engine as qe

def run_probe():
    print("=" * 60)
    print("RUNNING PROBE: probe_window.py (QX-06)")
    print("=" * 60)
    failures = []

    fe = qe.FeatureEngine()
    now = pd.Timestamp.utcnow()
    idx = pd.date_range(end=now, periods=300, freq="5min")
    
    # Generate clean synthetic OHLCV
    np.random.seed(42)
    closes = 50000.0 + np.cumsum(np.random.randn(300) * 50)
    highs = closes + 20.0
    lows = closes - 20.0
    opens = closes - 5.0
    volumes = np.random.uniform(50, 200, 300)

    df_clean = pd.DataFrame({
        "open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes
    }, index=idx)

    # Poison latest candle with NaN volume
    df_poisoned = df_clean.copy()
    df_poisoned.iloc[-1, df_poisoned.columns.get_loc("volume")] = float('nan')

    # Build features
    features = fe.build(df_poisoned)

    latest_source_ts = df_poisoned.index[-1]
    latest_feature_ts = features.index[-1] if len(features) > 0 else None

    print(f"Source latest candle timestamp:  {latest_source_ts}")
    print(f"Feature latest candle timestamp: {latest_feature_ts}")

    if latest_feature_ts is not None and latest_feature_ts < latest_source_ts:
        stale_diff = (latest_source_ts - latest_feature_ts).total_seconds() / 60
        print(f"[VULNERABLE / UNREPAIRED] QX-06: dropna dropped the latest candle! Decision would be on {stale_diff:.0f}m stale data!")
        failures.append(f"QX-06: Latest candle dropped, features are {stale_diff:.0f}m stale")
    else:
        print("[SAFE / REPAIRED] QX-06: Feature engine preserved or explicitly flagged stale window.")

    print("\nSummary probe_window.py:")
    if failures:
        print(f"-> REPRODUCED: {failures}")
        return 1
    else:
        print("-> STALE CANDLE DEFECT RESOLVED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_probe())
