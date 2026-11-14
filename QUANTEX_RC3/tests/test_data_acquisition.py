"""
test_data_acquisition.py
======================================================================
Regression tests for historical_data_acquisition.py.

All fixtures here are SYNTHETIC (numpy-generated) -- they exist to
exercise the validation/gap-detection/candle-gate/manifest logic, and
are never presented as real market data and never used to train
anything. No network access required or attempted.

Usage: python tests/test_data_acquisition.py
Exits 0 on full pass, 1 on any failure.
"""
import sys, os
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, timezone

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _PROJECT_ROOT)

import historical_data_acquisition as hda

FAILURES = []


def check(name, condition):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}")
    if not condition:
        FAILURES.append(name)


def make_clean_df(n=300, tf="1h", start="2025-01-01T00:00:00Z", seed=42):
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start=start, periods=n,
                        freq=pd.Timedelta(seconds=hda.TIMEFRAME_SECONDS[tf]), tz="UTC")
    base = 60000 + np.cumsum(rng.normal(0, 50, n))
    open_ = base
    close = base + rng.normal(0, 20, n)
    high = np.maximum(open_, close) + np.abs(rng.normal(5, 5, n))
    low = np.minimum(open_, close) - np.abs(rng.normal(5, 5, n))
    volume = np.abs(rng.normal(100, 20, n))
    df = pd.DataFrame({"open": open_, "high": high, "low": low,
                       "close": close, "volume": volume}, index=idx)
    df.index.name = "timestamp"
    return df


# ── 1. valid dataset accepted ────────────────────────────────────────
def test_valid_dataset_accepted():
    df = make_clean_df(300)
    r = hda.validate_dataset(df, "1h")
    check("valid dataset -> severity clean", r["severity"] == "clean")
    check("valid dataset -> no rows dropped", r["rows_dropped"] == 0)
    check("valid dataset -> all rows kept", r["final_rows"] == 300)


# ── 2. duplicate candle detected ─────────────────────────────────────
def test_duplicate_candle_detected():
    df = make_clean_df(300)
    dup_row = df.iloc[[10]]
    df2 = pd.concat([df, dup_row]).sort_index()
    r = hda.validate_dataset(df2, "1h")
    check("duplicate candle -> flagged", any("duplicate" in i for i in r["issues_found"]))
    check("duplicate candle -> removed from clean_df", r["final_rows"] == 300)


# ── 3. timestamp gap detected ────────────────────────────────────────
def test_gap_detected():
    df = make_clean_df(300)
    df2 = pd.concat([df.iloc[:100], df.iloc[110:]])  # drop 10 candles -> a gap
    r = hda.validate_dataset(df2, "1h")
    check("gap -> flagged", any("gap" in i for i in r["issues_found"]))


# ── 4. malformed OHLC rejected (high < low) ──────────────────────────
def test_malformed_ohlc_rejected():
    df = make_clean_df(300)
    df.iloc[50, df.columns.get_loc("high")] = df.iloc[50]["low"] - 100  # high < low
    r = hda.validate_dataset(df, "1h")
    check("malformed OHLC -> flagged", any("invalid price" in i for i in r["issues_found"]))
    check("malformed OHLC -> row dropped", r["final_rows"] == 299)


# ── 5. NaN / Inf rejected ────────────────────────────────────────────
def test_nan_inf_rejected():
    df = make_clean_df(300)
    df.iloc[20, df.columns.get_loc("close")] = np.nan
    df.iloc[21, df.columns.get_loc("open")] = np.inf
    r = hda.validate_dataset(df, "1h")
    check("NaN/Inf -> flagged", any("invalid price" in i for i in r["issues_found"]))
    check("NaN/Inf -> 2 rows dropped", r["final_rows"] == 298)


# ── 6. negative volume rejected ──────────────────────────────────────
def test_negative_volume_rejected():
    df = make_clean_df(300)
    df.iloc[30, df.columns.get_loc("volume")] = -5.0
    r = hda.validate_dataset(df, "1h")
    check("negative volume -> flagged", any("negative volume" in i for i in r["issues_found"]))
    check("negative volume -> row dropped", r["final_rows"] == 299)


# ── 7. future candle rejected ────────────────────────────────────────
def test_future_candle_rejected():
    df = make_clean_df(300)
    future_ts = pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=5)
    future_row = pd.DataFrame({"open": [100.0], "high": [101.0], "low": [99.0],
                               "close": [100.5], "volume": [10.0]}, index=[future_ts])
    future_row.index.name = "timestamp"
    df2 = pd.concat([df, future_row])
    r = hda.validate_dataset(df2, "1h")
    check("future candle -> flagged", any("future timestamp" in i for i in r["issues_found"]))
    check("future candle -> dropped", r["final_rows"] == 300)


# ── 8. forming (still-open) latest candle excluded ───────────────────
def test_forming_candle_excluded():
    tf = "1h"
    now = datetime.now(timezone.utc)
    # last candle "opened" just now -- definitely not closed yet
    idx = pd.date_range(end=now.replace(minute=0, second=0, microsecond=0),
                        periods=50, freq="1h", tz="UTC")
    df = make_clean_df(50, tf=tf, start=idx[0].isoformat())
    df.index = idx
    clean, excluded_ts = hda.exclude_forming_candle(df, tf)
    check("forming candle -> excluded", excluded_ts is not None)
    check("forming candle -> clean_df is one shorter", len(clean) == len(df) - 1)

    # a dataset whose last candle closed well in the past should NOT be trimmed
    old_start = now - timedelta(days=10)
    idx_old = pd.date_range(start=old_start, periods=50, freq="1h", tz="UTC")
    df_old = make_clean_df(50, tf=tf, start=idx_old[0].isoformat())
    df_old.index = idx_old
    clean_old, excluded_old = hda.exclude_forming_candle(df_old, tf)
    check("closed candle -> NOT excluded", excluded_old is None)
    check("closed candle -> row count unchanged", len(clean_old) == len(df_old))


# ── 9. correct timeframe spacing ─────────────────────────────────────
def test_timeframe_spacing():
    df = make_clean_df(300, tf="1h")
    r = hda.validate_dataset(df, "1h")
    check("regular spacing -> 100% conformance", r["interval_conformance_pct"] == 100.0)

    df2 = make_clean_df(300, tf="1h")
    # shift one candle by 17 minutes -> two irregular gaps
    df2.index = df2.index.to_list()[:150] + [t + pd.Timedelta(minutes=17) for t in df2.index[150:]]
    df2 = df2.sort_index()
    r2 = hda.validate_dataset(df2, "1h")
    check("irregular spacing -> <100% conformance", r2["interval_conformance_pct"] < 100.0)


# ── 10. chronological ordering enforced ──────────────────────────────
def test_chronological_ordering():
    df = make_clean_df(300)
    shuffled = df.sample(frac=1.0, random_state=1)  # scramble order
    r = hda.validate_dataset(shuffled, "1h")
    check("shuffled input -> flagged", any("out of order" in i for i in r["issues_found"]))
    check("shuffled input -> output re-sorted", r["clean_df"].index.is_monotonic_increasing)


# ── 11. deterministic checksum / manifest ────────────────────────────
def test_deterministic_checksum():
    df_a = make_clean_df(300, seed=7)
    df_b = make_clean_df(300, seed=7)
    df_c = make_clean_df(300, seed=8)
    h_a, h_b, h_c = hda._sha256_of_df(df_a), hda._sha256_of_df(df_b), hda._sha256_of_df(df_c)
    check("identical data -> identical checksum", h_a == h_b)
    check("different data -> different checksum", h_a != h_c)

    m = hda.Manifest(
        exchange="binance", market="spot", symbol="BTC/USDT", timeframe="1h",
        first_timestamp=df_a.index[0].isoformat(), last_timestamp=df_a.index[-1].isoformat(),
        num_rows=len(df_a), expected_interval_sec=3600, gaps_found=0, duplicate_count=0,
        invalid_row_count=0, latest_completed_candle=df_a.index[-1].isoformat(),
        excluded_forming_candle=None, download_source="test", download_timestamp="test",
        validation_severity="clean", validation_issues=[], history_status="recommended",
        dataset_checksum_sha256=h_a, format="csv",
    )
    tmp_path = os.path.join(_THIS_DIR, "_tmp_manifest.json")
    try:
        m.save(tmp_path)
        import json
        with open(tmp_path) as f:
            reloaded = json.load(f)
        check("manifest round-trips checksum", reloaded["dataset_checksum_sha256"] == h_a)
        check("manifest round-trips row count", reloaded["num_rows"] == 300)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


# ── history-threshold classification (audit §4 figures) ─────────────
def test_history_status_thresholds():
    check("399 rows -> insufficient_for_training",
         hda.validate_dataset(make_clean_df(399), "1h")["history_status"] == "insufficient_for_training")
    check("450 rows -> runs_but_no_real_holdout",
         hda.validate_dataset(make_clean_df(450), "1h")["history_status"] == "runs_but_no_real_holdout")
    check("600 rows -> real_holdout_thin_cv",
         hda.validate_dataset(make_clean_df(600), "1h")["history_status"] == "real_holdout_thin_cv")
    check("2500 rows -> recommended",
         hda.validate_dataset(make_clean_df(2500), "1h")["history_status"] == "recommended")
    check("4000 rows -> extended",
         hda.validate_dataset(make_clean_df(4000), "1h")["history_status"] == "extended")


def test_f11_checksum_survives_real_write_and_reload():
    """
    F-11 regression test (installation & reproducibility remediation
    pass): the previous _write() used to_csv()'s DEFAULT float
    formatting for the actual persisted file, while _sha256_of_df()
    used a different canonical float_format="%.10f" for the checksum.
    For realistic non-round OHLCV/volume values (BTC/USDT routinely
    has sub-cent price noise and 6-8 decimal volume precision), those
    two serializations could disagree at the ~12th decimal place,
    making a checksum recorded in the manifest fail to match a
    checksum recomputed after genuinely reading the file back --
    despite nothing ever actually being corrupted. Confirmed via
    direct reproduction before this fix (0.0000000000073 abs diff in
    a realistic close price after write+reload); this test performs
    a REAL write-to-disk-and-reload round trip (the existing
    test_deterministic_checksum() above never did -- it only compared
    two independently-generated in-memory dataframes, which never
    exercised the actual file I/O path where the bug lived).
    """
    import tempfile
    # Deliberately realistic, non-round precision: sub-cent price
    # noise and multi-decimal volume, not the clean values a naive
    # fixture might use.
    df = make_clean_df(n=400, seed=11)
    df["close"] = df["close"] + np.random.default_rng(99).normal(0, 0.0013, len(df))
    df["volume"] = np.abs(np.random.default_rng(100).normal(1.23456789, 0.5, len(df)))

    checksum_before_write = hda._sha256_of_df(df)

    tmp_dir = tempfile.mkdtemp()
    csv_path = os.path.join(tmp_dir, "candles.csv")
    hda._write(df, csv_path, "csv")

    reloaded = pd.read_csv(csv_path, index_col=0, parse_dates=True)
    if reloaded.index.tz is None:
        reloaded.index = reloaded.index.tz_localize("UTC")
    checksum_after_reload = hda._sha256_of_df(reloaded)

    check("checksum survives a genuine write-to-disk-and-reload round "
         "trip with realistic (non-round) OHLCV/volume precision",
         checksum_before_write == checksum_after_reload)

    # Confirm the actual file bytes match the canonical %.10f format
    # too, not just that the two checksums happen to agree -- the fix
    # is "one canonical serialization everywhere", not "make the
    # checksum function lie about what's on disk".
    with open(csv_path) as f:
        first_data_line = f.readlines()[1]
    check("the actual persisted CSV file itself uses the canonical "
         "%.10f float format (not to_csv()'s old default)",
         any(len(part.split(".")[-1]) == 10 for part in first_data_line.split(",")[1:]
             if "." in part))


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print("\n" + "=" * 60)
    if FAILURES:
        print(f"RESULT: {len(FAILURES)} FAILURE(S): {FAILURES}")
        return 1
    print(f"RESULT: ALL TESTS PASSED ({len(tests)} test functions)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
