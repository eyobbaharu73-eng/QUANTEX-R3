"""Forensic Probe: probe_failopen.py
Verifies QX-09 (Fail-open safety gates).
"""
import sys
import os
import math
import tempfile
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import quantex_engine as qe

def run_probe():
    print("=" * 60)
    print("RUNNING PROBE: probe_failopen.py (QX-09)")
    print("=" * 60)
    findings = []

    # 1. WalkForwardValidationEngine with empty / short dataframe
    wfv = qe.WalkForwardValidationEngine()
    empty_df = pd.DataFrame({"close": [100.0] * 10})
    res_wfv = wfv.validate(empty_df, ["f1", "f2"])
    if res_wfv.get("model_approved") is True:
        print("[VULNERABLE / UNREPAIRED] QX-09: WFV returned model_approved=True on insufficient data!")
        findings.append("WFV approved model on insufficient data")
    else:
        print("[SAFE / REPAIRED] QX-09: WFV correctly returned model_approved=False on insufficient data.")

    # 2. ExecutionIntelligenceEngine with fewer than 5 rows
    eie = qe.ExecutionIntelligenceEngine()
    short_df = pd.DataFrame({"close": [100.0] * 3, "high": [101.0] * 3, "low": [99.0] * 3})
    res_eie = eie.score(short_df, "BUY", 1, {})
    if res_eie.get("approved") is True:
        print("[VULNERABLE / UNREPAIRED] QX-09: ExecutionIntelligenceEngine approved trade on short df (<5 rows)!")
        findings.append("ExecutionIntelligence approved trade with no data")
    else:
        print("[SAFE / REPAIRED] QX-09: ExecutionIntelligence rejected trade when data < 5 rows.")

    # 3. PortfolioExposureGuardian with NaN risk
    peg = qe.PortfolioExposureGuardian(cfg={"max_group_exposure_pct": 3.0, "max_total_risk": 5.0})
    res_peg_nan = peg.check("BTC/USDT", float('nan'))
    if res_peg_nan.get("allowed") is True:
        print("[VULNERABLE / UNREPAIRED] QX-09: PortfolioExposureGuardian allowed proposed NaN risk!")
        findings.append("PortfolioExposureGuardian allowed NaN risk")
    else:
        print("[SAFE / REPAIRED] QX-09: PortfolioExposureGuardian rejected NaN risk.")

    # 4. PortfolioExposureGuardian with negative risk
    res_peg_neg = peg.check("BTC/USDT", -5.0)
    if res_peg_neg.get("allowed") is True:
        print("[VULNERABLE / UNREPAIRED] QX-09: PortfolioExposureGuardian allowed negative proposed risk!")
        findings.append("PortfolioExposureGuardian allowed negative risk")
    else:
        print("[SAFE / REPAIRED] QX-09: PortfolioExposureGuardian rejected negative risk.")

    print("\nSummary probe_failopen.py:")
    if findings:
        print(f"-> REPRODUCED {len(findings)} fail-open defects: {findings}")
        return 1
    else:
        print("-> ALL GATES ARE FAIL-CLOSED.")
        return 0

if __name__ == "__main__":
    sys.exit(run_probe())
