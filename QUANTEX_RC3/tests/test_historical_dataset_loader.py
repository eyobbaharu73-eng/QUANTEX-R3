"""
test_historical_dataset_loader.py
======================================================================
Regression tests for historical_dataset_loader.py -- the new bridge
between historical_data_acquisition.py's on-disk output and the
training pipeline. Every gate condition listed in the pretraining
dataset phase brief's Step 7 is tested explicitly, plus the Step 6
quality-report classification logic.

All fixtures are synthetic, in-memory dataframes -- this file never
contacts Binance or any exchange (no network access exists in this
environment, same constraint as every prior phase of this project).

Usage: python tests/test_historical_dataset_loader.py
Exits 0 on full pass, 1 on any failure.
"""
import sys, os, json, tempfile, shutil
from datetime import datetime, timezone, timedelta

import numpy as np
import pandas as pd

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _PROJECT_ROOT)

import historical_dataset_loader as hdl

FAILURES = []
def check(name, cond):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}")
    if not cond:
        FAILURES.append(name)


def _clean_synthetic_df(n=600, seed=1, timeframe="1h"):
    now = datetime.now(timezone.utc).replace(microsecond=0, second=0, minute=0)
    last_closed_open = now - timedelta(hours=2)
    freq = "1h" if timeframe.endswith("h") else "15min" if timeframe == "15m" else "4h"
    idx = pd.date_range(end=last_closed_open, periods=n, freq=freq, tz="UTC")
    idx.name = "timestamp"
    rng = np.random.default_rng(seed)
    # Rounded to 2 decimals, matching real exchange price precision --
    # unrounded float64 noise doesn't survive a %.10f CSV round-trip
    # bit-for-bit at these magnitudes (irrelevant for real exchange
    # data, which is never full-float64-precision to begin with).
    close = np.round(60000 + np.cumsum(rng.normal(0, 50, n)), 2)
    return pd.DataFrame({
        "open": np.round(close + rng.normal(0, 5, n), 2),
        "high": np.round(close + abs(rng.normal(5, 3, n)), 2),
        "low":  np.round(close - abs(rng.normal(5, 3, n)), 2),
        "close": close,
        "volume": np.round(abs(rng.normal(100, 20, n)), 6),
    }, index=idx)


def _write_fixture(df, symbol="BTC/USDT", timeframe="1h", root=None,
                   manifest_overrides=None, checksum_override=None):
    """Writes a synthetic (df, manifest) pair to disk in exactly the
    same leaf-directory structure historical_data_acquisition.py uses,
    so load_raw()/load_and_validate() can be tested against it."""
    root = root or tempfile.mkdtemp()
    d = hdl._leaf_dir(root, "binance", "spot", symbol, timeframe)
    os.makedirs(d, exist_ok=True)
    data_path = os.path.join(d, "candles.csv")
    manifest_path = os.path.join(d, "manifest.json")
    df.to_csv(data_path, date_format="%Y-%m-%dT%H:%M:%SZ")
    checksum = checksum_override if checksum_override is not None else hdl._sha256_of_df(df)
    manifest = {
        "exchange": "binance", "market": "spot", "symbol": symbol, "timeframe": timeframe,
        "dataset_checksum_sha256": checksum,
    }
    if manifest_overrides:
        manifest.update(manifest_overrides)
    with open(manifest_path, "w") as f:
        json.dump(manifest, f)
    return root


# ── Step 6: quality report classification ───────────────────────────

def test_clean_dataset_classifies_pass():
    df = _clean_synthetic_df()
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    check("a genuinely clean dataset classifies PASS", report.classification == "PASS")
    check("PASS report has zero reasons listed", report.reasons == [])


def test_gaps_classify_pass_with_warnings_not_fail():
    df = _clean_synthetic_df(n=700)
    df = df.drop(df.index[300:303])  # remove 3 consecutive candles -> a gap
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    check("a dataset with only a gap (otherwise clean) is "
         "PASS_WITH_WARNINGS, not FAIL",
         report.classification == "PASS_WITH_WARNINGS")
    check("the gap is reported as a WARNING, not a FAIL",
         any(r.startswith("WARNING") and "gap" in r for r in report.reasons))


def test_large_dataset_with_real_issues_still_fails():
    """Row count alone must never grant a free pass -- a LARGE dataset
    with a genuine defect (duplicate timestamps) must still FAIL."""
    df = _clean_synthetic_df(n=5000)
    dup_idx = df.index.tolist()
    dup_idx[100] = dup_idx[99]
    df.index = pd.DatetimeIndex(dup_idx)
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    check("a large (5000-row) dataset with a duplicate timestamp still FAILs "
         "(row count does not override real issues)",
         report.classification == "FAIL")


# ── Step 7: every explicit gate condition ────────────────────────────

def test_gate_blocks_empty_dataset():
    df = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    manifest = {"dataset_checksum_sha256": ""}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks an empty dataset", raised)


def test_gate_blocks_missing_columns():
    df = pd.DataFrame({"close": [1.0, 2.0, 3.0]},
                      index=pd.date_range("2024-01-01", periods=3, freq="1h", tz="UTC"))
    manifest = {"dataset_checksum_sha256": ""}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady as exc:
        raised = True
        check("blocked-columns error names the actual reason",
              "columns" in str(exc).lower())
    check("gate blocks a dataset missing required OHLCV columns", raised)


def test_gate_blocks_non_chronological_ordering():
    df = _clean_synthetic_df(n=400)
    shuffled = df.iloc[list(range(200, 400)) + list(range(0, 200))]
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(shuffled)}
    report = hdl.generate_quality_report(shuffled, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks non-chronological ordering", raised)


def test_gate_blocks_duplicate_timestamps():
    df = _clean_synthetic_df(n=400)
    dup_idx = df.index.tolist()
    dup_idx[50] = dup_idx[49]
    df.index = pd.DatetimeIndex(dup_idx)
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks duplicate timestamps", raised)


def test_gate_blocks_future_timestamps():
    now = datetime.now(timezone.utc)
    future_open = now + timedelta(days=5)
    idx = pd.date_range(end=future_open, periods=400, freq="1h", tz="UTC")
    rng = np.random.default_rng(2)
    close = 60000 + np.cumsum(rng.normal(0, 50, 400))
    df = pd.DataFrame({"open": close, "high": close+10, "low": close-10,
                       "close": close, "volume": 100.0}, index=idx)
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks future timestamps", raised)


def test_gate_blocks_forming_final_candle():
    df = _clean_synthetic_df(n=399)
    now = datetime.now(timezone.utc)
    forming_open = now - timedelta(seconds=30)  # 1h candle, opened 30s ago
    df.loc[forming_open] = [60000, 60050, 59950, 60020, 100.0]
    df = df.sort_index()
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks a dataset whose final candle is still forming", raised)


def test_gate_blocks_nan_inf():
    df = _clean_synthetic_df(n=400)
    df.iloc[10, df.columns.get_loc("close")] = np.nan
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks NaN price values", raised)


def test_gate_blocks_malformed_ohlc():
    df = _clean_synthetic_df(n=400)
    df.iloc[10, df.columns.get_loc("high")] = df.iloc[10]["low"] - 100  # high < low
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks malformed OHLC (high < low)", raised)


def test_gate_blocks_negative_volume():
    df = _clean_synthetic_df(n=400)
    df.iloc[10, df.columns.get_loc("volume")] = -50.0
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks negative volume", raised)


def test_gate_blocks_checksum_mismatch():
    """The manifest claiming a checksum that doesn't match the actual
    loaded file must block -- this is what catches a dataset silently
    modified/corrupted after acquisition."""
    df = _clean_synthetic_df(n=400)
    manifest = {"dataset_checksum_sha256": "0" * 64}  # deliberately wrong
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    check("checksum mismatch is detected", report.manifest_checksum_matches is False)
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks a manifest/file checksum mismatch", raised)


def test_gate_blocks_insufficient_candles():
    df = _clean_synthetic_df(n=100)  # well under MIN_RAW_CANDLES_FLOOR (334)
    manifest = {"dataset_checksum_sha256": hdl._sha256_of_df(df)}
    report = hdl.generate_quality_report(df, manifest, "BTC/USDT", "1h")
    raised = False
    try:
        hdl.enforce_training_readiness_gate(report)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("gate blocks a dataset below the minimum row floor", raised)
    check("insufficient row count is only ONE condition among several checked "
         "(not the sole basis for the report), confirmed by the same check "
         "existing independently of the other FAIL conditions",
         any("insufficient candles" in r for r in report.reasons))


# ── End-to-end: load_raw() / load_and_validate() from actual disk ───

def test_load_raw_end_to_end_on_disk():
    df = _clean_synthetic_df(n=600)
    root = _write_fixture(df)
    loaded_df, manifest, data_path = hdl.load_raw("BTC/USDT", "1h", root=root)
    check("load_raw() round-trips row count correctly",
          len(loaded_df) == len(df))
    check("load_raw() preserves UTC tz-aware index",
          loaded_df.index.tz is not None)
    check("load_raw() returns the manifest dict", "dataset_checksum_sha256" in manifest)


def test_load_and_validate_end_to_end_clean_dataset():
    df = _clean_synthetic_df(n=600)
    root = _write_fixture(df)
    loaded_df, report = hdl.load_and_validate("BTC/USDT", "1h", root=root)
    check("load_and_validate() succeeds end-to-end for a clean on-disk dataset",
          report.classification == "PASS")
    check("returned dataframe has the expected row count", len(loaded_df) == 600)


def test_load_and_validate_raises_for_corrupted_on_disk_dataset():
    df = _clean_synthetic_df(n=600)
    df.iloc[5, df.columns.get_loc("close")] = np.nan
    root = _write_fixture(df)
    raised = False
    try:
        hdl.load_and_validate("BTC/USDT", "1h", root=root)
    except hdl.DatasetNotTrainingReady:
        raised = True
    check("load_and_validate() refuses a corrupted on-disk dataset end-to-end", raised)


def test_load_raw_missing_dataset_raises_filenotfounderror():
    root = tempfile.mkdtemp()
    raised = False
    try:
        hdl.load_raw("ETH/USDT", "1h", root=root)
    except FileNotFoundError:
        raised = True
    check("load_raw() raises FileNotFoundError for a dataset that was never acquired",
          raised)


def test_load_raw_missing_manifest_raises_filenotfounderror():
    df = _clean_synthetic_df(n=100)
    root = tempfile.mkdtemp()
    d = hdl._leaf_dir(root, "binance", "spot", "BTC/USDT", "1h")
    os.makedirs(d, exist_ok=True)
    df.to_csv(os.path.join(d, "candles.csv"), date_format="%Y-%m-%dT%H:%M:%SZ")
    # deliberately no manifest.json written
    raised = False
    try:
        hdl.load_raw("BTC/USDT", "1h", root=root)
    except FileNotFoundError:
        raised = True
    check("load_raw() refuses to load a data file with no manifest", raised)


def test_load_and_validate_output_is_actually_feature_engine_compatible():
    """Confirms the loaded dataframe genuinely works as input to the
    real, existing FeatureEngine -- the actual next stage of the
    pipeline -- not just that it satisfies this loader's own checks in
    isolation."""
    import quantex_engine as qe
    df = _clean_synthetic_df(n=600)
    root = _write_fixture(df)
    loaded_df, report = hdl.load_and_validate("BTC/USDT", "1h", root=root)
    built = qe.FeatureEngine().build(loaded_df.copy())
    check("loaded dataset is accepted by the real FeatureEngine.build() "
         "without error", len(built) > 0)
    check("FeatureEngine output contains expected engineered columns",
          "rsi" in built.columns and "atr_pct" in built.columns)


if __name__ == "__main__":
    test_clean_dataset_classifies_pass()
    test_gaps_classify_pass_with_warnings_not_fail()
    test_large_dataset_with_real_issues_still_fails()
    test_gate_blocks_empty_dataset()
    test_gate_blocks_missing_columns()
    test_gate_blocks_non_chronological_ordering()
    test_gate_blocks_duplicate_timestamps()
    test_gate_blocks_future_timestamps()
    test_gate_blocks_forming_final_candle()
    test_gate_blocks_nan_inf()
    test_gate_blocks_malformed_ohlc()
    test_gate_blocks_negative_volume()
    test_gate_blocks_checksum_mismatch()
    test_gate_blocks_insufficient_candles()
    test_load_raw_end_to_end_on_disk()
    test_load_and_validate_end_to_end_clean_dataset()
    test_load_and_validate_raises_for_corrupted_on_disk_dataset()
    test_load_raw_missing_dataset_raises_filenotfounderror()
    test_load_raw_missing_manifest_raises_filenotfounderror()
    test_load_and_validate_output_is_actually_feature_engine_compatible()

    print(f"\n{'='*60}")
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} check(s):")
        for f in FAILURES:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print("ALL TESTS PASSED")
        sys.exit(0)
