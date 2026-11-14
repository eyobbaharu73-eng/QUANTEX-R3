#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════╗
║   QUANTEX — HISTORICAL DATA ACQUISITION & DATASET ENGINEERING        ║
║   Phase: data only. No training. No order placement. No broker.      ║
╚══════════════════════════════════════════════════════════════════════╝

Scope, by design (see QUANTEX_DATA_REQUIREMENTS_AUDIT.md for the full
source trace this script is built against):

  - Downloads Binance SPOT OHLCV candles via ccxt's public
    `fetch_ohlcv()` — the exact same call DataFetcher._raw_fetch()
    already uses live (quantex_engine.py:428) — so a downloaded
    historical dataframe is schema-identical to what the live engine
    fetches: a UTC tz-aware DatetimeIndex named by candle-OPEN time,
    columns open/high/low/close/volume as float64, deduped
    (keep="last"), sorted ascending.
  - Reuses quantex_engine.DataIntegrityEngine.validate() for price
    sanity / duplicate / ordering / gap / volume-anomaly checks
    instead of re-implementing them (quantex_engine.py:8435).
  - Reuses multi_symbol._CandleGate for the still-forming-candle rule
    (multi_symbol.py:245) — the exact same "now_utc >= open + interval
    + buffer" convention the live multi-symbol path already enforces.
  - Pulls PRIMARY_TF / MTF_TFS / exchange id straight from
    quantex_engine.CONFIG rather than re-hardcoding them, so this
    script cannot silently drift from the live engine's own config.
  - Requires no API key/secret (public REST endpoint only) and never
    touches ccxt order-placement methods, ExecutionEngine, BrokerAdapter,
    or any risk/position-sizing code.

Usage (run on a machine with real internet access to Binance — see
README note at the bottom of this file re: this project's own sandbox
network restrictions):

    python3 historical_data_acquisition.py --symbol BTC/USDT \\
        --timeframes 1h,15m,4h --months 24

    python3 historical_data_acquisition.py --validate-only \\
        --symbol BTC/USDT --timeframes 1h

Exit code 0 = all requested (timeframe) datasets ended "clean" or
"minor" severity. Exit code 1 = at least one ended "major"/"critical"
or could not be fetched — treat as a hard stop, per this phase's own
rules, not something to silently proceed past.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

try:
    import numpy as np
except ImportError:
    sys.exit("pip install numpy")

try:
    import pandas as pd
except ImportError:
    sys.exit("pip install pandas")

try:
    import ccxt
    CCXT_OK = True
except ImportError:
    CCXT_OK = False

try:
    import pyarrow  # noqa: F401  -- only used to decide CSV vs Parquet capability
    PYARROW_OK = True
except ImportError:
    PYARROW_OK = False

# ── Reuse the live engine's own definitions rather than duplicating
# them. Both modules are safe to import for this purpose: neither one
# opens a network connection, starts a broker, or spawns a thread at
# import time (verified by direct inspection of their module-level
# code before adding these imports).
import quantex_engine as qe
import multi_symbol as ms

log = qe.log  # reuse the engine's already-configured logger, don't spin up a second one


# ═══════════════════════════════════════════════════════════════════════
# CONFIG — sourced from quantex_engine.CONFIG, not re-hardcoded
# ═══════════════════════════════════════════════════════════════════════
DEFAULT_EXCHANGE = qe.CONFIG.get("exchange", "binance")
DEFAULT_SYMBOL   = qe.CONFIG.get("asset", "BTC/USDT")
PRIMARY_TF       = qe.CONFIG.get("timeframe", "1h")
MTF_TFS          = list(qe.CONFIG.get("timeframes_mtf", ["4h", "1h", "15m"]))
MARKET           = "spot"  # this script deliberately never supports futures — see AUDIT §5

DATA_ROOT = "data/historical"

# Candle-count thresholds, traced from source (not guessed) in
# QUANTEX_DATA_REQUIREMENTS_AUDIT.md §4, cross-checked directly against
# quantex_engine.py during this session:
#   - MetaModel.train() hard floor:        len(X) >= 200           (qe.py:1101)
#   - time_ordered_holdout_split():        n_train>=50 AND n_holdout>=50
#                                           at holdout_frac=0.15 => n>=~334  (qe.py:944-969)
#   - EMA200 warm-up (FeatureEngine._trend, longest lookback in FEATURE_COLS): 200 candles
#   - CONFIG["min_candles"] startup gate:  250                     (qe.py:96)
MIN_CANDLES_BARE_MINIMUM = 400    # 200 warm-up + 200 train floor -- code runs, no real holdout
MIN_CANDLES_REAL_HOLDOUT = 535    # 200 warm-up + ~334 -- real (thin) holdout + CV
MIN_CANDLES_RECOMMENDED_LOW  = 2200
MIN_CANDLES_RECOMMENDED_HIGH = 3200

TIMEFRAME_SECONDS = qe.TIMEFRAME_SECONDS  # single source of truth (qe.py:230)


# ═══════════════════════════════════════════════════════════════════════
# Small helpers
# ═══════════════════════════════════════════════════════════════════════
def binance_symbol_str(symbol: str) -> str:
    """'BTC/USDT' -> 'BTCUSDT' -- for directory/file names only. ccxt calls
    always keep the slashed form; only path construction uses this."""
    return symbol.replace("/", "")


def leaf_dir(root: str, exchange: str, market: str, symbol: str, timeframe: str) -> str:
    return os.path.join(root, exchange, market, binance_symbol_str(symbol), timeframe)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _sha256_of_df(df: pd.DataFrame) -> str:
    """Deterministic checksum: canonical CSV bytes (fixed column order,
    fixed float format, UTC ISO-8601 timestamps) so the same logical
    dataset always hashes the same regardless of index dtype quirks."""
    buf = df.copy()
    buf.index = buf.index.tz_convert("UTC") if buf.index.tz is not None else buf.index.tz_localize("UTC")
    csv_bytes = buf.to_csv(
        columns=["open", "high", "low", "close", "volume"],
        float_format="%.10f",
        date_format="%Y-%m-%dT%H:%M:%SZ",
    ).encode("utf-8")
    return hashlib.sha256(csv_bytes).hexdigest()


# ═══════════════════════════════════════════════════════════════════════
# FETCH — paginated, resumable, rate-limit aware, public endpoint only
# ═══════════════════════════════════════════════════════════════════════
def _make_exchange(exchange_id: str):
    if not CCXT_OK:
        raise RuntimeError("ccxt is not installed (pip install ccxt). This script "
                            "never falls back to synthetic data for a real acquisition run.")
    cls = getattr(ccxt, exchange_id)
    # Deliberately NO api_key/secret -- public OHLCV endpoint only. This
    # script must never be capable of placing an order, so it never even
    # constructs an authenticated client.
    ex = cls({"enableRateLimit": True})
    return ex


def fetch_range(exchange_id: str, symbol: str, timeframe: str,
                 since_ms: int, until_ms: Optional[int] = None,
                 page_limit: int = 1000,
                 max_pages: int = 100_000) -> pd.DataFrame:
    """
    Paginated historical fetch using ccxt's public fetch_ohlcv(), the
    same call DataFetcher._raw_fetch() uses live (quantex_engine.py:431).
    Resumable by construction: caller passes since_ms (typically "last
    stored candle's timestamp + one interval"), not "from the beginning."
    """
    ex = _make_exchange(exchange_id)
    interval_ms = TIMEFRAME_SECONDS[timeframe] * 1000
    until_ms = until_ms or int(utcnow().timestamp() * 1000)

    rows: List[list] = []
    cursor = since_ms
    pages = 0
    while cursor < until_ms and pages < max_pages:
        batch = ex.fetch_ohlcv(symbol, timeframe, since=cursor, limit=page_limit)
        pages += 1
        if not batch:
            break
        rows.extend(batch)
        last_ts = batch[-1][0]
        if last_ts < cursor:
            # Defensive: a misbehaving/mocked exchange returning
            # non-advancing data must not spin this loop forever.
            log.warning(f"fetch_range: cursor did not advance ({symbol}:{timeframe}), stopping")
            break
        next_cursor = last_ts + interval_ms
        if next_cursor <= cursor:
            break
        cursor = next_cursor
        if len(batch) < page_limit:
            break  # exchange returned less than a full page -> caught up
        time.sleep(max(ex.rateLimit, 200) / 1000.0)  # rate-limit aware

    if not rows:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    df = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
    # Identical convention to DataFetcher._raw_fetch (quantex_engine.py:428-438):
    # ms epoch -> UTC tz-aware index, float64, dedup keep-last, sorted.
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df.set_index("timestamp", inplace=True)
    df = df.astype(float)
    df = df[~df.index.duplicated(keep="last")]
    df.sort_index(inplace=True)
    return df


# ═══════════════════════════════════════════════════════════════════════
# FORMING-CANDLE RULE — reuses multi_symbol._CandleGate verbatim
# ═══════════════════════════════════════════════════════════════════════
def exclude_forming_candle(df: pd.DataFrame, timeframe: str) -> Tuple[pd.DataFrame, Optional[str]]:
    """
    Historical training data must contain only completed candles.
    Delegates to the exact same _CandleGate the live multi-symbol path
    uses (multi_symbol.py:245) so "closed" means the same thing here as
    it does live. Returns (clean_df, excluded_timestamp_iso_or_None).
    """
    gate = ms._CandleGate(close_buffer_sec=5)
    clean, dropped, detail = gate.enforce(df, timeframe)
    if dropped and len(df) > 0:
        log.info(f"Forming-candle excluded [{timeframe}]: {detail}")
        return clean, df.index[-1].isoformat()
    return clean, None


# ═══════════════════════════════════════════════════════════════════════
# VALIDATION — reuses DataIntegrityEngine.validate(), adds acquisition-
# specific checks that engine (a live, single-batch validator) doesn't
# need but a bulk historical download does.
# ═══════════════════════════════════════════════════════════════════════
def validate_dataset(df: pd.DataFrame, timeframe: str) -> Dict[str, Any]:
    engine = qe.DataIntegrityEngine()
    base = engine.validate(df, timeframe=timeframe)
    clean = base["clean_df"]
    issues = list(base["issues_found"])

    # ── Acquisition-only check 1: unexpected future timestamps.
    # DataIntegrityEngine has no "future" concept (a live batch's last
    # row IS "now-ish" by definition); a bulk historical file must not
    # contain candles past the current moment.
    future_n = 0
    if isinstance(clean.index, pd.DatetimeIndex) and len(clean) > 0:
        now = pd.Timestamp.utcnow()
        idx = clean.index.tz_convert("UTC") if clean.index.tz is not None else clean.index.tz_localize("UTC")
        future_mask = np.asarray(idx > now)
        future_n = int(future_mask.sum())
        if future_n > 0:
            issues.append(f"{future_n} candles with future timestamps -- dropped")
            clean = clean[~future_mask]

    # ── Acquisition-only check 2: negative volume rows are DROPPED, not
    # just flagged. DataIntegrityEngine reports zero/negative volume as
    # an issue but (correctly, for a live single-batch caller) does not
    # remove those rows -- a live candle with 0 volume can be a real,
    # if illiquid, candle. For a bulk historical *training* dataset,
    # negative volume specifically (never legitimate, unlike zero) is
    # treated as corrupt data and removed.
    neg_vol_n = 0
    if "volume" in clean.columns and len(clean) > 0:
        neg_mask = clean["volume"] < 0
        neg_vol_n = int(neg_mask.sum())
        if neg_vol_n > 0:
            issues.append(f"{neg_vol_n} candles with negative volume -- dropped")
            clean = clean[~neg_mask]

    # ── Acquisition-only check 3: exact interval spacing conformance
    # (DataIntegrityEngine's gap check only flags gaps > tolerance; this
    # additionally reports what fraction of intervals are exactly the
    # expected spacing, catching e.g. an exchange returning an odd
    # sub-interval candle without necessarily counting as a "gap").
    interval_conformance_pct = None
    if isinstance(clean.index, pd.DatetimeIndex) and len(clean) > 2:
        expected = pd.Timedelta(seconds=TIMEFRAME_SECONDS.get(timeframe, 3600))
        deltas = clean.index.to_series().diff().dropna()
        conforming = int((deltas == expected).sum())
        interval_conformance_pct = round(100.0 * conforming / max(len(deltas), 1), 3)
        if interval_conformance_pct < 100.0:
            issues.append(f"{100 - interval_conformance_pct:.2f}% of intervals are not exactly "
                          f"{expected} apart (includes any gaps already reported above)")

    # ── Acquisition-only check 4: insufficient-history classification
    # against the four thresholds traced in §4 of the audit.
    n = len(clean)
    if n < MIN_CANDLES_BARE_MINIMUM:
        history_status = "insufficient_for_training"
    elif n < MIN_CANDLES_REAL_HOLDOUT:
        history_status = "runs_but_no_real_holdout"
    elif n < MIN_CANDLES_RECOMMENDED_LOW:
        history_status = "real_holdout_thin_cv"
    elif n <= MIN_CANDLES_RECOMMENDED_HIGH:
        history_status = "recommended"
    else:
        history_status = "extended"

    # Re-derive severity including the acquisition-only findings above
    # (DataIntegrityEngine's own severity didn't know about these).
    severity = base["severity"]
    if future_n > 0 and severity == "clean":
        severity = "minor"

    return {
        "clean_df": clean,
        "issues_found": issues,
        "severity": severity,
        "rows_dropped": base["rows_dropped"] + future_n + neg_vol_n,
        "rows_fixed": base["rows_fixed"],
        "original_rows": base["original_rows"],
        "final_rows": len(clean),
        "future_timestamps_dropped": future_n,
        "negative_volume_dropped": neg_vol_n,
        "interval_conformance_pct": interval_conformance_pct,
        "history_status": history_status,
        "history_row_count": n,
    }


# ═══════════════════════════════════════════════════════════════════════
# MANIFEST
# ═══════════════════════════════════════════════════════════════════════
@dataclass
class Manifest:
    exchange: str
    market: str
    symbol: str
    timeframe: str
    first_timestamp: Optional[str]
    last_timestamp: Optional[str]
    num_rows: int
    expected_interval_sec: int
    gaps_found: int
    duplicate_count: int
    invalid_row_count: int
    latest_completed_candle: Optional[str]
    excluded_forming_candle: Optional[str]
    download_source: str
    download_timestamp: str
    validation_severity: str
    validation_issues: List[str]
    history_status: str
    dataset_checksum_sha256: str
    format: str

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(asdict(self), f, indent=2)


# ═══════════════════════════════════════════════════════════════════════
# ORCHESTRATION — one (symbol, timeframe) dataset end to end
# ═══════════════════════════════════════════════════════════════════════
def acquire_one(symbol: str, timeframe: str, exchange_id: str,
                 start: datetime, end: Optional[datetime],
                 out_root: str, fmt: str, resume: bool) -> Dict[str, Any]:
    d = leaf_dir(out_root, exchange_id, MARKET, symbol, timeframe)
    os.makedirs(d, exist_ok=True)
    data_path = os.path.join(d, f"candles.{fmt}")
    manifest_path = os.path.join(d, "manifest.json")

    existing = None
    since_ms = int(start.replace(tzinfo=timezone.utc).timestamp() * 1000)
    if resume and os.path.exists(data_path):
        existing = _load(data_path, fmt)
        if len(existing) > 0:
            last_have = existing.index[-1]
            since_ms = int(last_have.timestamp() * 1000) + TIMEFRAME_SECONDS[timeframe] * 1000
            log.info(f"Resuming {symbol}:{timeframe} from {last_have.isoformat()} "
                     f"({len(existing)} candles already on disk)")

    until_ms = int((end or utcnow()).replace(tzinfo=timezone.utc).timestamp() * 1000)
    if since_ms >= until_ms:
        new_df = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    else:
        new_df = fetch_range(exchange_id, symbol, timeframe, since_ms, until_ms)

    if existing is not None and len(existing) > 0:
        full = pd.concat([existing, new_df])
        full = full[~full.index.duplicated(keep="last")].sort_index()
    else:
        full = new_df

    full, excluded_ts = exclude_forming_candle(full, timeframe)
    result = validate_dataset(full, timeframe)
    clean = result["clean_df"]

    checksum = _sha256_of_df(clean) if len(clean) > 0 else ""
    _write(clean, data_path, fmt)

    manifest = Manifest(
        exchange=exchange_id, market=MARKET, symbol=symbol, timeframe=timeframe,
        first_timestamp=clean.index[0].isoformat() if len(clean) else None,
        last_timestamp=clean.index[-1].isoformat() if len(clean) else None,
        num_rows=len(clean),
        expected_interval_sec=TIMEFRAME_SECONDS[timeframe],
        gaps_found=sum(1 for i in result["issues_found"] if "gap" in i),
        duplicate_count=sum(1 for i in result["issues_found"] if "duplicate" in i),
        invalid_row_count=result["rows_dropped"],
        latest_completed_candle=clean.index[-1].isoformat() if len(clean) else None,
        excluded_forming_candle=excluded_ts,
        download_source=f"ccxt/{exchange_id} public fetch_ohlcv (spot)",
        download_timestamp=utcnow().isoformat(),
        validation_severity=result["severity"],
        validation_issues=result["issues_found"],
        history_status=result["history_status"],
        dataset_checksum_sha256=checksum,
        format=fmt,
    )
    manifest.save(manifest_path)

    return {
        "symbol": symbol, "timeframe": timeframe,
        "rows": len(clean), "new_rows_fetched": len(new_df),
        "severity": result["severity"], "history_status": result["history_status"],
        "issues": result["issues_found"], "data_path": data_path,
        "manifest_path": manifest_path, "checksum": checksum,
    }


def _write(df: pd.DataFrame, path: str, fmt: str) -> None:
    if fmt == "parquet":
        if not PYARROW_OK:
            raise RuntimeError("Parquet requested but pyarrow is not installed.")
        # Parquet is a binary format that stores float64 values exactly
        # (no string round-trip involved), so it was never affected by
        # F-11 -- to_parquet()/read_parquet() reconstitutes the same
        # bit pattern, and _sha256_of_df()'s %.10f string formatting of
        # an unchanged bit pattern is necessarily unchanged too.
        df.to_parquet(path)
    else:
        # F-11 fix: previously this used to_csv()'s DEFAULT float
        # formatting, which is a DIFFERENT serialization than
        # _sha256_of_df()'s canonical float_format="%.10f" used to
        # compute the manifest's checksum. For realistic non-round
        # OHLCV/volume values, the two serializations can disagree at
        # the ~12th decimal place -- meaning the checksum recorded in
        # the manifest (from the original in-memory df) would NOT
        # match a checksum recomputed after reading the actual file
        # back, even though nothing was ever actually corrupted. Now
        # using the exact same float_format/date_format/column order
        # as _sha256_of_df() for the real file too, so there is only
        # ONE canonical representation used everywhere: hashing,
        # writing, and later verification all agree by construction,
        # not by coincidence.
        buf = df.copy()
        buf.index = (buf.index.tz_convert("UTC") if buf.index.tz is not None
                    else buf.index.tz_localize("UTC"))
        buf.to_csv(
            path,
            columns=["open", "high", "low", "close", "volume"],
            float_format="%.10f",
            date_format="%Y-%m-%dT%H:%M:%SZ",
        )


def _load(path: str, fmt: str) -> pd.DataFrame:
    if fmt == "parquet":
        df = pd.read_parquet(path)
    else:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index.name = "timestamp"
    return df


# ═══════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════
def main() -> int:
    parser = argparse.ArgumentParser(
        description="QUANTEX historical OHLCV acquisition (data only -- no training, no orders)")
    parser.add_argument("--symbol", default=DEFAULT_SYMBOL)
    parser.add_argument("--timeframes", default=",".join(MTF_TFS),
                        help=f"comma-separated, default from CONFIG['timeframes_mtf']: {MTF_TFS}")
    parser.add_argument("--exchange", default=DEFAULT_EXCHANGE)
    parser.add_argument("--months", type=float, default=24.0,
                        help="how far back to backfill if no existing data (default 24, "
                             "the audit's 'extended' recommendation)")
    parser.add_argument("--out-dir", default=DATA_ROOT)
    parser.add_argument("--format", choices=["csv", "parquet"], default="csv")
    parser.add_argument("--no-resume", action="store_true",
                        help="ignore any existing on-disk data and redownload from --months back")
    parser.add_argument("--validate-only", action="store_true",
                        help="re-run validation against existing on-disk data; fetch nothing")
    args = parser.parse_args()

    if args.exchange != "binance":
        log.warning(f"This script has only been traced/tested against binance "
                    f"(CONFIG['exchange']); proceeding with '{args.exchange}' at your own risk.")

    timeframes = [t.strip() for t in args.timeframes.split(",") if t.strip()]
    for tf in timeframes:
        if tf not in TIMEFRAME_SECONDS:
            sys.exit(f"Unknown timeframe '{tf}'. Known: {sorted(TIMEFRAME_SECONDS)}")

    print("=" * 72)
    print("  QUANTEX HISTORICAL DATA ACQUISITION")
    print(f"  symbol={args.symbol}  exchange={args.exchange}  market={MARKET}")
    print(f"  timeframes={timeframes}  format={args.format}")
    print("  NO training will run. NO order-placement code will execute.")
    print("=" * 72)

    start = utcnow() - timedelta(days=int(args.months * 30.44))
    results = []
    overall_ok = True

    for tf in timeframes:
        d = leaf_dir(args.out_dir, args.exchange, MARKET, args.symbol, tf)
        data_path = os.path.join(d, f"candles.{args.format}")
        if args.validate_only:
            if not os.path.exists(data_path):
                print(f"  [{tf}] no existing dataset at {data_path} -- skipped")
                overall_ok = False
                continue
            df = _load(data_path, args.format)
            df, excluded_ts = exclude_forming_candle(df, tf)
            r = validate_dataset(df, tf)
            print(f"  [{tf}] validate-only: {r['final_rows']} rows, "
                 f"severity={r['severity']}, history={r['history_status']}")
            for issue in r["issues_found"]:
                print(f"        - {issue}")
            results.append({"timeframe": tf, "severity": r["severity"],
                            "history_status": r["history_status"]})
            if r["severity"] in ("major", "critical"):
                overall_ok = False
            continue

        try:
            r = acquire_one(args.symbol, tf, args.exchange, start, None,
                            args.out_dir, args.format, resume=not args.no_resume)
        except Exception as exc:
            log.error(f"[{tf}] acquisition failed: {exc}")
            print(f"  [{tf}] FAILED: {exc}")
            overall_ok = False
            continue

        print(f"  [{tf}] {r['rows']} total rows ({r['new_rows_fetched']} new) | "
             f"severity={r['severity']} | history={r['history_status']}")
        for issue in r["issues"]:
            print(f"        - {issue}")
        results.append(r)
        if r["severity"] in ("major", "critical"):
            overall_ok = False

    print("=" * 72)
    print(f"  OVERALL: {'OK' if overall_ok else 'BLOCKED -- see issues above'}")
    print("=" * 72)
    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main())


# ═══════════════════════════════════════════════════════════════════════
# NOTE ON WHERE THIS MUST BE RUN
# ═══════════════════════════════════════════════════════════════════════
# This script was written and unit-tested (see tests/test_data_acquisition.py)
# in a sandboxed development environment whose network egress is restricted
# to package registries (pypi, npm, github, etc.) -- it cannot reach
# api.binance.com or data.binance.vision from there (confirmed: HTTP 403,
# x-deny-reason: host_not_allowed). No real historical candles were
# downloaded or could have been downloaded from that environment. Run this
# script on a machine with normal internet access (the same one this
# project's own CONTINUITY_PACKAGE already designates for PC validation)
# to actually acquire data.
